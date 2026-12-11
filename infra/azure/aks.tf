locals {
  # The ranges k3s gives pods and services by default. The NetworkPolicies
  # under cluster/ name both in their egress rules, so the cluster here uses
  # the same two and those policies mean the same thing on either.
  pod_cidr       = "10.42.0.0/16"
  service_cidr   = "10.43.0.0/16"
  dns_service_ip = "10.43.0.10"
}

# The control plane's identity, made before the cluster so its grant on the
# node subnet exists when the cluster first joins nodes and load balancers to
# a subnet it does not own.
resource "azurerm_user_assigned_identity" "aks" {
  name                = "${local.name}-aks"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "aks_nodes_subnet" {
  scope                = azurerm_subnet.nodes.id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_user_assigned_identity.aks.principal_id
  principal_type       = "ServicePrincipal"
}

# The cluster's one outbound address, made here rather than by AKS so that the
# API's allowlist can name it: AKS adds its own outbound address to that list
# only when the list is set at creation, and this cluster's was set later.
# Its pods, Flux and External Secrets reach the API from it.
# The cluster's one outbound address. Cloudflare tokens admit it alone
# (infra/cloudflare): the Postgres backup's R2 token, and the token
# administrator, which admit-operators.sh changes from inside the cluster. A
# new address would be refused by both until infra/cloudflare is applied and
# the administrator's filter is set by hand, so neither a plan nor the portal
# may delete it (locks.tf); a change of zones, which replaces it, is refused.
resource "azurerm_public_ip" "egress" {
  name                = "${local.name}-egress"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"
  zones               = var.zones
  tags                = local.tags

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_role_assignment" "aks_egress" {
  scope                = azurerm_public_ip.egress.id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_user_assigned_identity.aks.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_kubernetes_cluster" "main" {
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  node_resource_group = "${local.name}-nodes"
  dns_prefix          = local.name
  kubernetes_version  = var.kubernetes_version

  # The tier with an uptime guarantee on the API server.
  sku_tier = "Standard"

  automatic_upgrade_channel = "patch"
  node_os_upgrade_channel   = "NodeImage"

  # Sunday, 09:00 to 13:00 UTC: before dawn in US time zones.
  maintenance_window_auto_upgrade {
    frequency   = "Weekly"
    interval    = 1
    day_of_week = "Sunday"
    start_time  = "09:00"
    utc_offset  = "+00:00"
    duration    = 4
  }

  maintenance_window_node_os {
    frequency   = "Weekly"
    interval    = 1
    day_of_week = "Sunday"
    start_time  = "09:00"
    utc_offset  = "+00:00"
    duration    = 4
  }

  # Everyone reaches the API as themselves through Entra, and what they may do
  # is an Azure role assignment. There is no shared admin credential to
  # download.
  local_account_disabled = true

  # The API admits operators' addresses and the cluster's own outbound
  # address. That bounds a stolen token or kubeconfig, not an Azure role:
  # whoever may write the cluster through Resource Manager can change this
  # list, and the activity log records it.
  api_server_access_profile {
    authorized_ip_ranges = concat(local.operator_ip_ranges, ["${azurerm_public_ip.egress.ip_address}/32"])
  }

  # Run command executes kubectl inside the cluster on behalf of whoever may
  # call it through Resource Manager, from any address, around the list above.
  run_command_enabled = false

  azure_active_directory_role_based_access_control {
    tenant_id          = data.azurerm_client_config.current.tenant_id
    azure_rbac_enabled = true
  }

  # Pods act as Entra identities without a stored secret.
  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.aks.id]
  }

  # The core pool runs the control plane's services, Ory, Flux, Tekton's
  # controllers and monitoring, one node at least in each zone it reaches.
  default_node_pool {
    name                        = "core"
    temporary_name_for_rotation = "corenext"
    vm_size                     = var.core_vm_size
    zones                       = var.zones
    vnet_subnet_id              = azurerm_subnet.nodes.id
    auto_scaling_enabled        = true
    min_count                   = var.core_min_count
    max_count                   = var.core_max_count
    tags                        = local.tags

    # What manifests pin to a node that does not evaporate. Every core node
    # is one: the autoscaler removes them only by draining.
    node_labels = {
      "chuggy.dev/durable" = "true"
    }

    upgrade_settings {
      max_surge = "10%"
    }
  }

  # The Azure Files CSI driver's node plugin may read every Secret, from every
  # node, and no volume here uses Azure Files. A layer that needs Azure Files
  # turns it back on here, and lists the reader in
  # cluster/aks/secret-readers.json.
  storage_profile {
    file_driver_enabled = false
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    network_data_plane  = "cilium"
    network_policy      = "cilium"
    pod_cidr            = local.pod_cidr
    service_cidr        = local.service_cidr
    dns_service_ip      = local.dns_service_ip

    # Outbound traffic leaves through the cluster's load balancer. Nothing
    # comes in through it: ingress is the Cloudflare tunnel.
    outbound_type     = "loadBalancer"
    load_balancer_sku = "standard"

    load_balancer_profile {
      outbound_ip_address_ids = [azurerm_public_ip.egress.id]
    }
  }

  tags = local.tags

  # Making the cluster again would change its OIDC issuer, and with it break
  # every workload identity's federation.
  lifecycle {
    prevent_destroy = true

    precondition {
      condition     = length(local.operator_ip_ranges) > 0
      error_message = "The account layer names no operator address, and AKS reads an empty list as admitting every address."
    }
  }

  depends_on = [azurerm_role_assignment.aks_nodes_subnet, azurerm_role_assignment.aks_egress]
}

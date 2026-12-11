# The Entra identities workloads in the cluster sign in as, by workload
# identity: each is federated with one Kubernetes service account, so a pod
# running as that account, and nothing else, acts as it. What each may do is
# the role assignments beside it, and nothing more.
locals {
  workload_identities = {
    # External Secrets Operator, which copies Key Vault secrets into the
    # cluster.
    external-secrets = {
      namespace       = "external-secrets"
      service_account = "external-secrets"
    }
    # The GitHub App token minter. It reads the App keys it mints from, which
    # are granted to it by secret once the secrets exist.
    token-minter = {
      namespace       = "github-app-token-minter"
      service_account = "minter"
    }
    # Loki, writing chunks and index to its container.
    loki = {
      namespace       = "monitoring"
      service_account = "loki"
    }
    # Build pods, pushing images and release artifacts to the registry.
    build-push = {
      namespace       = "chuggy-build"
      service_account = "builder"
    }
    # The credit milestone's daily spend check, reading cost.
    spend-check = {
      namespace       = "milestone"
      service_account = "spend-check"
    }
  }
}

resource "azurerm_user_assigned_identity" "workload" {
  for_each = local.workload_identities

  name                = "${local.name}-${each.key}"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "workload" {
  for_each = local.workload_identities

  name                      = "${each.value.namespace}-${each.value.service_account}"
  user_assigned_identity_id = azurerm_user_assigned_identity.workload[each.key].id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject                   = "system:serviceaccount:${each.value.namespace}:${each.value.service_account}"
}

resource "azurerm_role_assignment" "external_secrets" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "loki" {
  scope                = azurerm_storage_container.loki.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.workload["loki"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "build_push" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPush"
  principal_id         = azurerm_user_assigned_identity.workload["build-push"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "spend_check" {
  scope                = "/subscriptions/${data.azurerm_client_config.current.subscription_id}"
  role_definition_name = "Cost Management Reader"
  principal_id         = azurerm_user_assigned_identity.workload["spend-check"].principal_id
  principal_type       = "ServicePrincipal"
}

# Release images and artifacts. Premium for zone redundancy and repository-
# scoped permissions; it is also the tier whose daily price counts toward the
# credit milestone's Container Registry category.
#
# Who may read or write is granted per repository (ABAC): a role on the
# registry with a condition naming the repositories. A pipeline that builds
# one repository's images can then push those and nothing else, and above
# all no release artifact Flux applies.
resource "azurerm_container_registry" "main" {
  name                = replace(local.name, "-", "")
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  sku                 = "Premium"
  tags                = local.tags

  admin_enabled           = false
  anonymous_pull_enabled  = false
  zone_redundancy_enabled = true
  role_assignment_mode    = "AbacRepositoryPermissions"

  # Nodes and build pods reach it through its private endpoint
  # (private-endpoints.tf). The public endpoint admits operators' addresses
  # alone, and no Azure service by exception. Members' runners never pull
  # from it: they pull through the cluster's own read-only front, as on gtr.
  network_rule_bypass_option = "None"
  network_rule_set = [{
    default_action = "Deny"
    ip_rule        = [for cidr in local.operator_ip_ranges : { action = "Allow", ip_range = cidr }]
  }]

  # No retention policy. It deletes untagged manifests, and the cluster pulls
  # by digest, so it would delete what a running pod names. It also skips OCI
  # media types, which every image and artifact here uses.

  lifecycle {
    prevent_destroy = true
  }
}

# Nodes pull any repository as the cluster's kubelet identity. Pushes are
# granted per repository, beside each pushing identity.
resource "azurerm_role_assignment" "kubelet_acr_pull" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "Container Registry Repository Reader"
  principal_id         = azurerm_kubernetes_cluster.main.kubelet_identity[0].object_id
  principal_type       = "ServicePrincipal"
}

# What each identity of the build system may write, and read, by repository:
# registry-pushes.json, whose `write` lists README.md's table ("The build
# system") holds row for row (tests/aks-build-system.py). A name ending in /
# is every repository under it. The builder writes staging/ and nothing else;
# the publisher reads staging/ and writes the release repositories, and no
# repository is on both identities' write lists.
#
# Each grant is a role on the registry with a condition: every action the
# role grants is allowed only on the named repositories.
locals {
  registry_pushes = jsondecode(file("${path.module}/registry-pushes.json"))

  registry_roles = {
    read  = "Container Registry Repository Reader"
    write = "Container Registry Repository Writer"
  }

  registry_role_actions = {
    read = [
      "Microsoft.ContainerRegistry/registries/repositories/metadata/read",
      "Microsoft.ContainerRegistry/registries/repositories/content/read",
    ]
    write = [
      "Microsoft.ContainerRegistry/registries/repositories/metadata/read",
      "Microsoft.ContainerRegistry/registries/repositories/content/read",
      "Microsoft.ContainerRegistry/registries/repositories/metadata/write",
      "Microsoft.ContainerRegistry/registries/repositories/content/write",
    ]
  }

  registry_grants = merge([
    for identity, lists in local.registry_pushes : {
      for access in ["read", "write"] : "${identity}-${access}" => {
        identity     = identity
        access       = access
        repositories = lists[access]
      } if length(lookup(lists, access, [])) > 0
    }
  ]...)
}

resource "azurerm_role_assignment" "registry_repositories" {
  for_each = local.registry_grants

  scope                = azurerm_container_registry.main.id
  role_definition_name = local.registry_roles[each.value.access]
  principal_id         = azurerm_user_assigned_identity.workload[each.value.identity].principal_id
  principal_type       = "ServicePrincipal"
  description          = "${each.value.access} on ${join(", ", each.value.repositories)} (registry-pushes.json)"

  condition_version = "2.0"
  condition = join("\n", [
    "(",
    " (",
    join("\n  AND\n", [for action in local.registry_role_actions[each.value.access] : "  !(ActionMatches{'${action}'})"]),
    " )",
    " OR",
    " (",
    join("\n  OR\n", [
      for repository in each.value.repositories :
      endswith(repository, "/")
      ? "  @Request[Microsoft.ContainerRegistry/registries/repositories:name] StringStartsWithIgnoreCase '${repository}'"
      : "  @Request[Microsoft.ContainerRegistry/registries/repositories:name] StringEqualsIgnoreCase '${repository}'"
    ]),
    " )",
    ")",
  ])
}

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

# Nodes pull any repository as the cluster's kubelet identity. The build
# system's identities are granted per repository, below.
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
# role grants, as Azure defines the role, is allowed only on the named
# repositories. A role that gained an action outside the condition's reach, a
# control-plane one, stops the plan.
#
# The read-only front members' runners and chat hosts pull through
# (cluster/aks/registry-public/) reads, as `registry-front`, the repositories
# README.md's table for it names ("The read-only registry front"), and
# writes none. Its grant is data, in registry-front.json, so that
# tests/aks-registry-public.py reads what Terraform reads rather than parsing
# this file. Its descriptions name this file as their source because they
# did before the grant moved, and a role assignment's description cannot
# change in place.
#
# Beside these, chug.tf's `chug_registry_push` grants the orchestrator's own
# builder `chug/`.
locals {
  registry_pushes = jsondecode(file("${path.module}/registry-pushes.json"))
  registry_front  = jsondecode(file("${path.module}/registry-front.json"))

  registry_access = merge(local.registry_pushes, {
    registry-front = merge(local.registry_front, { source = "registry.tf" })
  })

  registry_roles = {
    read  = "Container Registry Repository Reader"
    write = "Container Registry Repository Writer"
  }

  registry_grants = merge([
    for identity, lists in local.registry_access : {
      for access in ["read", "write"] : "${identity}-${access}" => {
        identity     = identity
        access       = access
        repositories = lists[access]
        source       = lookup(lists, "source", "registry-pushes.json")
      } if length(lookup(lists, access, [])) > 0
    }
  ]...)
}

data "azurerm_role_definition" "registry" {
  for_each = local.registry_roles

  name  = each.value
  scope = "/subscriptions/${data.azurerm_client_config.current.subscription_id}"
}

resource "azurerm_role_assignment" "registry_repositories" {
  for_each = local.registry_grants

  scope                = azurerm_container_registry.main.id
  role_definition_name = local.registry_roles[each.value.access]
  principal_id         = azurerm_user_assigned_identity.workload[each.value.identity].principal_id
  principal_type       = "ServicePrincipal"
  description          = "${each.value.access} on ${join(", ", each.value.repositories)} (${each.value.source})"

  condition_version = "2.0"
  condition = join("\n", [
    "(",
    " (",
    join("\n  AND\n", [for action in sort(data.azurerm_role_definition.registry[each.value.access].permissions[0].data_actions) : "  !(ActionMatches{'${action}'})"]),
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

  lifecycle {
    # The grants name, beside each identity, the account it is federated
    # with: a grant whose identity is not that account's, the build's and the
    # publisher's swapped, stops the plan rather than letting a build write a
    # release.
    precondition {
      condition     = local.registry_access[each.value.identity].account == "${local.workload_identities[each.value.identity].namespace}/${local.workload_identities[each.value.identity].service_account}"
      error_message = "The grants name ${local.registry_access[each.value.identity].account} for ${each.value.identity}, which is federated with ${local.workload_identities[each.value.identity].namespace}/${local.workload_identities[each.value.identity].service_account}."
    }

    # The front serves the internet. Its grant is registry-front.json's
    # reads and nothing more: no write, and no repository matched by prefix.
    precondition {
      condition = each.value.identity != "registry-front" || (
        each.value.access == "read"
        && toset(each.value.repositories) == toset(local.registry_front.read)
        && alltrue([for repository in each.value.repositories : !endswith(repository, "/")])
      )
      error_message = "The front's grant is ${each.value.access} on ${join(", ", each.value.repositories)}; it may only read registry-front.json's repositories, each by its whole name."
    }

    precondition {
      condition     = length(data.azurerm_role_definition.registry[each.value.access].permissions[0].actions) == 0
      error_message = "${local.registry_roles[each.value.access]} grants control-plane actions, which a repository condition does not reach."
    }
  }
}

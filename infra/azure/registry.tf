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

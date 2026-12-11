# Release images and artifacts. Premium for zone redundancy and for untagged
# manifests to expire; it is also the tier whose daily price counts toward the
# credit milestone's Container Registry category.
resource "azurerm_container_registry" "main" {
  name                = replace(local.name, "-", "")
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  sku                 = "Premium"
  tags                = local.tags

  admin_enabled           = false
  anonymous_pull_enabled  = false
  zone_redundancy_enabled = true

  # A manifest no tag names is deleted a week after it lost its last tag.
  retention_policy_in_days = 7
}

# Nodes pull as the cluster's kubelet identity. The build system pushes as
# its own identity, granted with it.
resource "azurerm_role_assignment" "kubelet_acr_pull" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_kubernetes_cluster.main.kubelet_identity[0].object_id
  principal_type       = "ServicePrincipal"
}

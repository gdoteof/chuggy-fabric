# Audit logs kept outside the cluster, where someone with the cluster cannot
# erase them: changes made through the Kubernetes API, schema and role
# changes in Postgres, every access to a Key Vault secret, and sign-ins to
# and changes in the Container Registry.
resource "azurerm_log_analytics_workspace" "main" {
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days
  tags                = local.tags

  # A ceiling on a runaway source, several times the expected volume. Past
  # it, ingestion stops, audit logs included, until the workspace's daily
  # reset (08:00 UTC for this one).
  daily_quota_gb = var.log_daily_quota_gb

  lifecycle {
    prevent_destroy = true
  }
}

# kube-audit-admin is the API server's audit log without reads (get, list,
# watch), which are most of its volume and say little.
resource "azurerm_monitor_diagnostic_setting" "aks" {
  name                           = "audit"
  target_resource_id             = azurerm_kubernetes_cluster.main.id
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.main.id
  log_analytics_destination_type = "Dedicated"

  enabled_log {
    category = "kube-audit-admin"
  }
}

resource "azurerm_monitor_diagnostic_setting" "postgres" {
  name                       = "audit"
  target_resource_id         = azurerm_postgresql_flexible_server.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id

  enabled_log {
    category = "PostgreSQLLogs"
  }
}

resource "azurerm_monitor_diagnostic_setting" "key_vault" {
  name                       = "audit"
  target_resource_id         = azurerm_key_vault.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id

  enabled_log {
    category = "AuditEvent"
  }
}

resource "azurerm_monitor_diagnostic_setting" "registry" {
  name                       = "audit"
  target_resource_id         = azurerm_container_registry.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id

  enabled_log {
    category = "ContainerRegistryLoginEvents"
  }

  enabled_log {
    category = "ContainerRegistryRepositoryEvents"
  }
}

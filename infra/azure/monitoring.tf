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

  # The workspace's shared keys, which the state holds, are refused: they
  # would let whoever has read it send records in among the audit logs.
  # Diagnostic settings and data collection rules, all that sends here, use
  # neither key.
  local_authentication_enabled = false

  # A ceiling on a runaway source, several times the expected volume. Past
  # it, ingestion stops, audit logs included, until the workspace's daily
  # reset (16:00 UTC for this one).
  daily_quota_gb = var.log_daily_quota_gb

  data_collection_rule_id = azurerm_monitor_data_collection_rule.workspace.id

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

# Every read and write of the Terraform state, as the vault's are. Of each
# Cloudflare token it holds only a value since rolled dead (infra/cloudflare).
# It is in the account layer's storage account, which backend.tf names and
# which has no workspace of its own.
resource "azurerm_monitor_diagnostic_setting" "state" {
  name                       = "audit"
  target_resource_id         = "/subscriptions/${data.azurerm_client_config.current.subscription_id}/resourceGroups/tfstate/providers/Microsoft.Storage/storageAccounts/chuggystate/blobServices/default"
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id

  enabled_log {
    category = "StorageRead"
  }

  enabled_log {
    category = "StorageWrite"
  }

  enabled_log {
    category = "StorageDelete"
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

# The workspace's default rule, which filters what the diagnostic settings
# send. It drops two kinds of row from the Kubernetes audit log, about half of
# it, and neither is audit: a dry-run patch, nearly all of them Flux's, which
# is never persisted; and an update of a Lease, which is a leader election's
# renewal. A Lease's create and delete are kept.
#
# Only a patch's `dryRun` parameter is believed, because the API server reads
# a patch's options from the query alone. A delete that sends a body has its
# query ignored, and a service account's token is issued whatever `dryRun`
# says, so either could carry the parameter and still take effect.
#
# Both are matched anchored, on the parameter and the path themselves. A
# query parameter's value is the client's to choose, so matching the text
# anywhere in the URI would let a real write carry it in another parameter
# and go unaudited.
#
# The parameters around `dryRun` are counted because the API server reads a
# query of more than 10,000 as empty: padded past that, a patch is persisted
# while its URI still says `dryRun=All`. Flux sends three.
#
# A transformation takes only the operators Azure lists for one, and `not()`
# is not among them, so each kind is a case that is false.
#
# The workspace names this rule, so its ID is written from its parts here: a
# reference would be a cycle.
resource "azurerm_monitor_data_collection_rule" "workspace" {
  name                = "${local.name}-workspace"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  kind                = "WorkspaceTransforms"
  description         = "Leaves dry-run patches and lease renewals out of the Kubernetes audit log."
  tags                = local.tags

  destinations {
    log_analytics {
      name                  = "workspace"
      workspace_resource_id = "/subscriptions/${data.azurerm_client_config.current.subscription_id}/resourceGroups/${azurerm_resource_group.main.name}/providers/Microsoft.OperationalInsights/workspaces/${local.name}"
    }
  }

  data_flow {
    streams       = ["Microsoft-Table-AKSAuditAdmin"]
    destinations  = ["workspace"]
    transform_kql = <<-KQL
      source
      | where case(
          Verb == "patch", iif(RequestUri matches regex @"^[^?]*\?([^&]*&){0,20}dryRun=All(&[^&]*){0,20}$", false, true),
          Verb == "update", iif(RequestUri matches regex @"^/apis/coordination\.k8s\.io/v1/namespaces/[^/]+/leases/[^/?]+(\?|$)", false, true),
          true)
    KQL
  }
}

# A year of every audit log, where the workspace keeps the rest 30 days. The
# Kubernetes audit log, most of the volume, is on the Basic plan: about a
# fifth of the Analytics price to take in, searchable for 30 days, then kept
# for the rest of the year and restored or searched as a job when an audit
# needs it. The others are small, and stay on Analytics so alerts can read
# them. Key Vault's AuditEvent and Postgres's logs land in AzureDiagnostics,
# and the Terraform state's reads and writes in StorageBlobLogs.
resource "azurerm_log_analytics_workspace_table" "audit" {
  for_each = {
    AKSAuditAdmin                     = "Basic"
    AzureDiagnostics                  = "Analytics"
    ContainerRegistryLoginEvents      = "Analytics"
    ContainerRegistryRepositoryEvents = "Analytics"
    StorageBlobLogs                   = "Analytics"
  }

  workspace_id            = azurerm_log_analytics_workspace.main.id
  name                    = each.key
  plan                    = each.value
  total_retention_in_days = 365

  # The searchable span: the workspace's for Analytics, which the provider
  # otherwise plans to clear on every run; fixed at 30 days for Basic.
  retention_in_days = each.value == "Analytics" ? var.log_retention_days : null
}

# The daily cap stops every log, audit logs included, until the reset. Tell
# the operators when it does, so a gap in the audit log is never silent.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "ingestion_cap" {
  name                = "${local.name}-log-cap"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "The Log Analytics workspace reached its daily cap and stopped taking in logs, audit logs included, until its daily reset."
  severity            = 1
  scopes              = [azurerm_log_analytics_workspace.main.id]

  # A window longer than the frequency, so a late-ingested event is still in
  # the next one.
  evaluation_frequency = "PT15M"
  window_duration      = "PT30M"

  criteria {
    query                   = <<-KQL
      _LogOperation
      | where Category =~ "Ingestion"
      | where Detail has "OverQuota"
    KQL
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  tags = local.tags
}

# The cap stops audit logs as well as the rest, so whatever floods the
# workspace can blind it until the reset. This warns at 80% of the cap over
# the last 24 hours, which is never less than what the workspace has taken in
# since its last reset, so it fires before the cap does, and sometimes early.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "ingestion_near_cap" {
  name                = "${local.name}-log-near-cap"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "The Log Analytics workspace took in over 80% of its daily cap in the last 24 hours. At the cap it stops taking in logs, audit logs included, until its daily reset."
  severity            = 2
  scopes              = [azurerm_log_analytics_workspace.main.id]

  evaluation_frequency              = "PT1H"
  window_duration                   = "P1D"
  mute_actions_after_alert_duration = "PT6H"

  criteria {
    query                   = <<-KQL
      Usage
      | where IsBillable
      | summarize GB = sum(Quantity) / 1000
    KQL
    time_aggregation_method = "Total"
    metric_measure_column   = "GB"
    operator                = "GreaterThan"
    threshold               = var.log_daily_quota_gb * 0.8
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  tags = local.tags
}

# Records the cluster's workloads send to the workspace through the Logs
# Ingestion API, each by a data collection rule of its own, as its workload
# identity: the milestone's spend check (milestone.tf) and the Postgres
# backup's report (postgres-backup.tf). The endpoint is free, and public: it
# takes only an Entra token that a rule's role admits.
resource "azurerm_monitor_data_collection_endpoint" "main" {
  name                          = local.name
  resource_group_name           = azurerm_resource_group.main.name
  location                      = var.location
  public_network_access_enabled = true
  tags                          = local.tags
}

# Sending records by a rule it is assigned on, and nothing else: no read of
# the workspace. Monitoring Metrics Publisher would also carry
# Microsoft.Support/*.
resource "azurerm_role_definition" "records_writer" {
  name        = "${local.name} records writer"
  scope       = azurerm_resource_group.main.id
  description = "Sends records through a data collection rule, and nothing else."

  permissions {
    data_actions = ["Microsoft.Insights/Telemetry/Write"]
  }

  assignable_scopes = [azurerm_resource_group.main.id]
}

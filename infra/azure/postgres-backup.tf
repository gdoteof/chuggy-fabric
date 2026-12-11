# The daily Postgres backup (cluster/aks/postgres-backup/) ends by sending one
# record here, as its workload identity, once its copy is in R2, and Azure
# Monitor alerts the operators when none has arrived. The alert is evaluated
# here and not in the cluster, so a cluster that is down, a CronJob that never
# fires, and a run that fails at any step all reach the operators the same
# way: as a day with no record.

locals {
  # One row a copy uploaded. The report writes these columns, the rule
  # declares them, and the table keeps them.
  postgres_backup_columns = {
    TimeGenerated = "datetime"
    Object        = "string"
    Bytes         = "long"
  }
}

resource "azurerm_log_analytics_workspace_table_custom_log" "postgres_backup" {
  name         = "PostgresBackup_CL"
  workspace_id = azurerm_log_analytics_workspace.main.id
  description  = "The daily Postgres backup's records: the R2 object each run uploaded, and its size."
  plan         = "Analytics"

  # A year of which days had a copy, searchable with a plain query. A few
  # hundred bytes a day.
  retention_in_days       = 365
  total_retention_in_days = 365

  # The table's type names spell `dateTime` where the rule's spell `datetime`.
  dynamic "column" {
    for_each = local.postgres_backup_columns

    content {
      name = column.key
      type = column.value == "datetime" ? "dateTime" : column.value
    }
  }
}

resource "azurerm_monitor_data_collection_rule" "postgres_backup" {
  name                        = "${local.name}-postgres-backup"
  resource_group_name         = azurerm_resource_group.main.name
  location                    = var.location
  data_collection_endpoint_id = azurerm_monitor_data_collection_endpoint.main.id
  description                 = "The daily Postgres backup's records, into PostgresBackup_CL as they are sent."
  tags                        = local.tags

  destinations {
    log_analytics {
      name                  = "workspace"
      workspace_resource_id = azurerm_log_analytics_workspace.main.id
    }
  }

  stream_declaration {
    stream_name = "Custom-PostgresBackup_CL"

    dynamic "column" {
      for_each = local.postgres_backup_columns

      content {
        name = column.key
        type = column.value
      }
    }
  }

  data_flow {
    streams       = ["Custom-PostgresBackup_CL"]
    destinations  = ["workspace"]
    output_stream = "Custom-PostgresBackup_CL"
    # The alert's window runs on TimeGenerated, so it is when the record
    # arrived, whatever the sender wrote.
    transform_kql = "source | extend TimeGenerated = now()"
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.postgres_backup]
}

resource "azurerm_role_assignment" "postgres_backup_records" {
  scope              = azurerm_monitor_data_collection_rule.postgres_backup.id
  role_definition_id = azurerm_role_definition.records_writer.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.workload["postgres-backup"].principal_id
  principal_type     = "ServicePrincipal"
}

# No record of an uploaded copy in 30 hours. The run starts at 03:17 UTC, up
# to an hour late (`startingDeadlineSeconds`), and its Job, retries included,
# lasts up to four hours (`activeDeadlineSeconds`), so the latest a good run
# reports is 08:17: 30 hours from the earliest, 03:17, covers it, and a day
# whose run failed is mailed by 09:17 the next at the latest. Mailed at most
# once a day for as long as no copy arrives.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "postgres_backup_missing" {
  name                = "${local.name}-postgres-backup-missing"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "The daily Postgres backup reported no copy uploaded to R2 in 30 hours: the run failed, did not start, or the cluster is down. `kubectl -n postgres-backup get jobs` shows a failed run."
  severity            = 1
  scopes              = [azurerm_log_analytics_workspace.main.id]

  evaluation_frequency              = "PT1H"
  window_duration                   = "P2D"
  mute_actions_after_alert_duration = "P1D"

  criteria {
    query                   = <<-KQL
      PostgresBackup_CL
      | where ingestion_time() > ago(30h)
      | where isnotempty(Object) and Bytes > 0
    KQL
    time_aggregation_method = "Count"
    operator                = "LessThan"
    threshold               = 1
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.postgres_backup]
  tags       = local.tags
}

# The credit milestone's spend check (cluster/aks/milestone/) sends each run's
# records here, as its workload identity, through the Logs Ingestion API, and
# Azure Monitor alerts the operators from them. Nothing in the cluster holds a
# mail credential, the alerts reach the same action group as every other
# platform alert, and the records are kept a year, past the milestone's
# deadline, as its evidence.

locals {
  # One row a category a settled day. The check writes these columns, the
  # rule declares them, and the table keeps them.
  spend_check_columns = {
    TimeGenerated    = "datetime"
    Day              = "datetime"
    Category         = "string"
    Watched          = "boolean"
    CostUsd          = "real"
    Run              = "int"
    RunReachesWindow = "boolean"
    Dip              = "boolean"
  }
}

resource "azurerm_log_analytics_workspace_table_custom_log" "spend_check" {
  name         = "SpendCheck_CL"
  workspace_id = azurerm_log_analytics_workspace.main.id
  description  = "The milestone spend check's daily records: each category's cost a settled day and its run of days at $1 or more."
  plan         = "Analytics"

  # Searchable the whole year, so a 60-day run can be shown with a plain
  # query. A few KB a day costs nothing.
  retention_in_days       = 365
  total_retention_in_days = 365

  # The table's type names spell `dateTime` where the rule's spell `datetime`.
  dynamic "column" {
    for_each = local.spend_check_columns

    content {
      name = column.key
      type = column.value == "datetime" ? "dateTime" : column.value
    }
  }
}

# Free. Its ingestion endpoint is public and takes only an Entra token that
# a rule's role admits.
resource "azurerm_monitor_data_collection_endpoint" "main" {
  name                          = local.name
  resource_group_name           = azurerm_resource_group.main.name
  location                      = var.location
  public_network_access_enabled = true
  tags                          = local.tags
}

resource "azurerm_monitor_data_collection_rule" "spend_check" {
  name                        = "${local.name}-spend-check"
  resource_group_name         = azurerm_resource_group.main.name
  location                    = var.location
  data_collection_endpoint_id = azurerm_monitor_data_collection_endpoint.main.id
  description                 = "The milestone spend check's records, into SpendCheck_CL as they are sent."
  tags                        = local.tags

  destinations {
    log_analytics {
      name                  = "workspace"
      workspace_resource_id = azurerm_log_analytics_workspace.main.id
    }
  }

  stream_declaration {
    stream_name = "Custom-SpendCheck_CL"

    dynamic "column" {
      for_each = local.spend_check_columns

      content {
        name = column.key
        type = column.value
      }
    }
  }

  data_flow {
    streams       = ["Custom-SpendCheck_CL"]
    destinations  = ["workspace"]
    output_stream = "Custom-SpendCheck_CL"
    # The alerts' windows run on TimeGenerated, so it is when the record
    # arrived, whatever the sender wrote.
    transform_kql = "source | extend TimeGenerated = now()"
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.spend_check]
}

# Sending records by this rule, and nothing else: no read of the workspace.
# Monitoring Metrics Publisher would also carry Microsoft.Support/*.
resource "azurerm_role_definition" "records_writer" {
  name        = "${local.name} records writer"
  scope       = azurerm_resource_group.main.id
  description = "Sends records through a data collection rule, and nothing else."

  permissions {
    data_actions = ["Microsoft.Insights/Telemetry/Write"]
  }

  assignable_scopes = [azurerm_resource_group.main.id]
}

resource "azurerm_role_assignment" "spend_check_records" {
  scope              = azurerm_monitor_data_collection_rule.spend_check.id
  role_definition_id = azurerm_role_definition.records_writer.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.workload["spend-check"].principal_id
  principal_type     = "ServicePrincipal"
}

# A watched category spent under $1.50 on a settled day: under $1 has
# restarted its run. Each evaluation looks back three hours, so a late or
# missed one still sees a record, and a category is mailed at most once in
# six hours, twice the lookback, however many evaluations see it; the check
# runs once a day. The alert names the category. It waits for
# var.spend_check_dip_alert: before every watched category spends daily,
# every day is a dip and the milestone's run cannot start.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "spend_check_dip" {
  name                = "${local.name}-spend-dip"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "A watched Azure service category spent under $1.50 on a settled day. Under $1 restarts its run of days toward the credit milestone."
  severity            = 1
  scopes              = [azurerm_log_analytics_workspace.main.id]
  enabled             = var.spend_check_dip_alert

  evaluation_frequency              = "PT1H"
  window_duration                   = "PT3H"
  mute_actions_after_alert_duration = "PT6H"

  criteria {
    query                   = <<-KQL
      SpendCheck_CL
      | where ingestion_time() > ago(3h)
      | where Dip
      | project TimeGenerated, Day, Category, CostUsd, Run
    KQL
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0

    dimension {
      name     = "Category"
      operator = "Include"
      values   = ["*"]
    }
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.spend_check]
  tags       = local.tags
}

# No well-formed record of a watched category has arrived in 26 hours: the
# daily run failed, did not run, could not send, or sent rows the rule could
# not fill, which would otherwise hide a dip. It does not wait for the dip
# alert: a run that fails before the platform spends daily is still a run
# that failed.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "spend_check_missing" {
  name                = "${local.name}-spend-check-missing"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "The milestone spend check sent no record in 26 hours, so no dip that day would be seen."
  severity            = 2
  scopes              = [azurerm_log_analytics_workspace.main.id]

  evaluation_frequency              = "PT1H"
  window_duration                   = "P2D"
  mute_actions_after_alert_duration = "P1D"

  criteria {
    query                   = <<-KQL
      SpendCheck_CL
      | where ingestion_time() > ago(26h)
      | where Watched and isnotnull(Dip) and isnotnull(CostUsd) and isnotnull(Day)
    KQL
    time_aggregation_method = "Count"
    operator                = "LessThan"
    threshold               = 1
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.spend_check]
  tags       = local.tags
}

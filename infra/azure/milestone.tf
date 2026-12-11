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

  retention_in_days       = var.log_retention_days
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
    transform_kql = "source"
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.spend_check]
}

# Sending records by this rule, and nothing else: no read of the workspace.
resource "azurerm_role_assignment" "spend_check_records" {
  scope                = azurerm_monitor_data_collection_rule.spend_check.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.workload["spend-check"].principal_id
  principal_type       = "ServicePrincipal"
}

# A watched category spent under $1.50 on a settled day: under $1 has
# restarted its run. Each record is counted in the hour it arrives, and the
# alert names the category.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "spend_check_dip" {
  name                = "${local.name}-spend-dip"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "A watched Azure service category spent under $1.50 on a settled day. Under $1 restarts its run of days toward the credit milestone."
  severity            = 1
  scopes              = [azurerm_log_analytics_workspace.main.id]

  evaluation_frequency = "PT1H"
  window_duration      = "PT2H"

  criteria {
    query                   = <<-KQL
      SpendCheck_CL
      | where ingestion_time() > ago(1h)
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

# No record has arrived in 26 hours: the daily run failed, did not run, or
# could not send. On until the check reports, it would fire on the empty
# table, so var.spend_check_reporting turns it on.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "spend_check_missing" {
  name                = "${local.name}-spend-check-missing"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "The milestone spend check sent no record in 26 hours, so no dip that day would be seen."
  severity            = 2
  scopes              = [azurerm_log_analytics_workspace.main.id]
  enabled             = var.spend_check_reporting

  evaluation_frequency              = "PT1H"
  window_duration                   = "P2D"
  mute_actions_after_alert_duration = "P1D"

  criteria {
    query                   = <<-KQL
      SpendCheck_CL
      | where ingestion_time() > ago(26h)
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

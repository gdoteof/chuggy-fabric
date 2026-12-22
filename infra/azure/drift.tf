# The nightly drift checks (README "Drift") each send one record here: the
# check, the fabric commit it read, and how many resources and outputs
# differ. A plan-mode run of `apply-azure` sends `infra/azure`, as the account
# layer's azure-applier, and the nightly plan of infra/cloudflare sends
# `infra/cloudflare`, as the account layer's cloudflare-planner. The account
# layer grants both their right to send by this rule, since neither identity
# is this layer's to grant. Azure Monitor mails the operators when a record
# has differences and, once var.drift_missing_alert is on, when a check is
# silent. The alerts are evaluated here and not in the cluster, so a check
# that fails at any step, one that never starts and a cluster that is down
# all reach the operators the same way: as a day with no record.

locals {
  # One row a check's run. The checks write these columns, the rule
  # declares them, and the table keeps them.
  drift_columns = {
    TimeGenerated = "datetime"
    Check         = "string"
    Commit        = "string"
    Differences   = "long"
  }
}

resource "azurerm_log_analytics_workspace_table_custom_log" "drift" {
  name         = "Drift_CL"
  workspace_id = azurerm_log_analytics_workspace.main.id
  description  = "The nightly drift checks' records: the check, the fabric commit it planned, and how many resources and outputs differ from production."
  plan         = "Analytics"

  # A year of which nights production matched main, searchable with a plain
  # query. A few hundred bytes a day.
  retention_in_days       = 365
  total_retention_in_days = 365

  # The table's type names spell `dateTime` where the rule's spell `datetime`.
  dynamic "column" {
    for_each = local.drift_columns

    content {
      name = column.key
      type = column.value == "datetime" ? "dateTime" : column.value
    }
  }
}

resource "azurerm_monitor_data_collection_rule" "drift" {
  name                        = "${local.name}-drift"
  resource_group_name         = azurerm_resource_group.main.name
  location                    = var.location
  data_collection_endpoint_id = azurerm_monitor_data_collection_endpoint.main.id
  description                 = "The nightly drift checks' records, into Drift_CL as they are sent."
  tags                        = local.tags

  destinations {
    log_analytics {
      name                  = "workspace"
      workspace_resource_id = azurerm_log_analytics_workspace.main.id
    }
  }

  stream_declaration {
    stream_name = "Custom-Drift_CL"

    dynamic "column" {
      for_each = local.drift_columns

      content {
        name = column.key
        type = column.value
      }
    }
  }

  data_flow {
    streams       = ["Custom-Drift_CL"]
    destinations  = ["workspace"]
    output_stream = "Custom-Drift_CL"
    # The alerts' windows run on TimeGenerated, so it is when the record
    # arrived, whatever the sender wrote.
    transform_kql = "source | extend TimeGenerated = now()"
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.drift]
}

# A check found production differing from main. Each evaluation looks back
# three hours, so a late or missed one still sees the record, and a record is
# mailed once, muted for six hours, twice the lookback; while the difference
# is unresolved, the next morning's record mails again. The mail names the
# check and how many differ.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "drift" {
  name                = "${local.name}-drift"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "A nightly drift check found production differing from main: a hand change, or a merge not yet applied. README \"Drift\" says how to read the records."
  severity            = 2
  scopes              = [azurerm_log_analytics_workspace.main.id]

  evaluation_frequency              = "PT1H"
  window_duration                   = "PT3H"
  mute_actions_after_alert_duration = "PT6H"

  criteria {
    query                   = <<-KQL
      Drift_CL
      | where ingestion_time() > ago(3h)
      | where Differences > 0
      | project TimeGenerated, Check, Commit, Differences
    KQL
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0

    dimension {
      name     = "Check"
      operator = "Include"
      values   = ["*"]
    }

    dimension {
      name     = "Differences"
      operator = "Include"
      values   = ["*"]
    }
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.drift]
  tags       = local.tags
}

# A check that has sent no record in 26 hours: it failed at some step, did not
# start, or could not send. Any run that sends is a check here, whatever it
# found. Mailed at most once a day for as long as the check is silent, naming
# it. It waits for var.drift_missing_alert until both checks have sent: before
# then every night is a silent one.
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "drift_missing" {
  name                = "${local.name}-drift-missing"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  description         = "A nightly drift check sent no record in 26 hours: it failed, did not start, or could not send, so a hand change to production would go unseen. README \"Drift\" says what each check is."
  severity            = 2
  scopes              = [azurerm_log_analytics_workspace.main.id]
  enabled             = var.drift_missing_alert

  evaluation_frequency              = "PT1H"
  window_duration                   = "P2D"
  mute_actions_after_alert_duration = "P1D"

  criteria {
    query                   = <<-KQL
      datatable(Check: string) ["infra/azure", "infra/cloudflare"]
      | join kind=leftanti (Drift_CL | where ingestion_time() > ago(26h)) on Check
    KQL
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0

    dimension {
      name     = "Check"
      operator = "Include"
      values   = ["*"]
    }
  }

  action {
    action_groups = [local.operators_action_group_id]
  }

  depends_on = [azurerm_log_analytics_workspace_table_custom_log.drift]
  tags       = local.tags
}

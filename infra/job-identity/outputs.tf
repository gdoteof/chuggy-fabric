output "google_audience" {
  description = "The audience a cloud-identity resource of kind GoogleCloud gives in its settings."
  value       = local.google_audience
}

output "runner_credentials" {
  description = "Not a secret: the line a runner's credentials file holds to give Claude the login by federation."
  value = "CLAUDE_FEDERATION_JSON=${jsonencode({
    organization_id    = var.anthropic_organization_id
    workspace_id       = var.anthropic_workspace_id
    service_account_id = anthropic_service_account.agents.id
    federation_rule_id = anthropic_federation_rule.tenant.id
  })}"
}

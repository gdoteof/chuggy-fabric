# Claude's login by federation: a token of the reserved identity `anthropic`,
# exchanged by Claude Code. A runner's credentials name the ids below, so each
# is imported and none is replaced.
import {
  to = anthropic_service_account.agents
  id = var.anthropic_ids.service_account
}

resource "anthropic_service_account" "agents" {
  name              = "chuggy-gumbo-agents"
  organization_role = "developer"

  lifecycle {
    prevent_destroy = true
  }
}

import {
  to = anthropic_federation_issuer.orchestrator
  id = var.anthropic_ids.issuer
}

resource "anthropic_federation_issuer" "orchestrator" {
  name       = "chuggy-gumbo"
  issuer_url = local.issuer

  jwks = {
    type      = "inline"
    keys_json = jsonencode(local.jwks["keys"])
  }

  lifecycle {
    prevent_destroy = true
  }
}

import {
  to = anthropic_federation_rule.tenant
  id = var.anthropic_ids.rule
}

resource "anthropic_federation_rule" "tenant" {
  name      = "chuggy-gumbo-agents"
  issuer_id = anthropic_federation_issuer.orchestrator.id

  match = {
    audience = "urn:chuggy:${var.tenant_id}:anthropic"
    claims = {
      tenant   = var.tenant_id
      identity = "anthropic"
    }
  }

  target = {
    service_account_id = anthropic_service_account.agents.id
  }

  workspace_id           = var.anthropic_workspace_id
  oauth_scope            = "workspace:developer"
  token_lifetime_seconds = 3600

  # The API does not answer the workspace, so an imported rule reads as having
  # none, which would replace it.
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [workspace_id, applies_to_all_workspaces]
  }
}

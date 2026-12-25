locals {
  # What a token carries as `iss`: the orchestrator's configuration's
  # `jobIdentity.issuer`, a slash and the tenant's id.
  issuer = "https://chug.chug.gy/job-identity/${var.tenant_id}"

  # The public half of the vault's `chug-job-identity-rsa-key`, as the
  # orchestrator publishes it.
  jwks = jsondecode(file("${path.module}/jwks.json"))
}

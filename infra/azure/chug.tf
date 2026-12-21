# The orchestrator at chug.chug.gy: chuggy-ai/chuggy's server, the `chug` app.
# It is not the older chuggy, and shares nothing with it. Everything of its
# here is in this file and named `chug`, and its identity is tagged
# `app = "chug"` (README.md, "The orchestrator at chug.chug.gy").
#
# NO SECRET VALUE IS TERRAFORM'S. Each secret below is declared here, and its
# value is only ever given through the API, by an operator with
# `az keyvault secret set`. They are Azure Resource Manager resources
# (azapi), which Resource Manager answers without a value, so no plan, state
# or Terraform identity holds or reads one. A secret is loaded before it is
# declared, and declared by `import`: Terraform never makes or changes one,
# and ignores every attribute of each, since a write through Resource
# Manager without a value is no way to keep one.
locals {
  chug_secrets = toset([
    # `chug_owner`'s password, which the Job that makes the role reads too,
    # through External Secrets (cluster/aks/secrets/chug.yaml).
    "chug-database-password",
    # The server's own keys, copied from where it ran before. The server
    # reads an `application/octet-stream` secret as base64 and decodes it,
    # and any other as text.
    "chug-files-signing-key",
    "chug-github-app-key",
    "chug-job-identity-key",
    "chug-session-key",
    "chug-web-client-secret",
    # The company account's DNS token for chug.gy, which infra/cloudflare is
    # given as TF_VAR_company_dns_token to declare chug.chug.gy's record
    # (infra/cloudflare/chug.tf). Nothing in the cluster reads it.
    "cloudflare-token-company-dns",
  ])

  # What the server reads by workload identity, as its configuration names
  # them (its `secrets` of kind AzureKeyVault), and no other.
  chug_reads = setsubtract(local.chug_secrets, ["cloudflare-token-company-dns"])
}

# The identity the server signs in as, federated with the service account
# `chug` in the namespace `chug` and nothing else.
resource "azurerm_user_assigned_identity" "chug" {
  name                = "${local.name}-chug"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = merge(local.tags, { app = "chug" })
}

resource "azurerm_federated_identity_credential" "chug" {
  name                      = "chug-chug"
  user_assigned_identity_id = azurerm_user_assigned_identity.chug.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject                   = "system:serviceaccount:chug:chug"
}

resource "azapi_resource" "chug_secret" {
  for_each = local.chug_secrets

  type      = "Microsoft.KeyVault/vaults/secrets@2023-07-01"
  name      = each.key
  parent_id = azurerm_key_vault.main.id
  body      = { properties = {} }

  lifecycle {
    ignore_changes = all
  }
}

import {
  for_each = local.chug_secrets

  to = azapi_resource.chug_secret[each.key]
  id = "${azurerm_key_vault.main.id}/secrets/${each.key}"
}

# Key Vault Secrets User on each secret the server reads, one assignment
# each, and on no other secret.
resource "azurerm_role_assignment" "chug" {
  for_each = local.chug_reads

  scope                = azapi_resource.chug_secret[each.key].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.chug.principal_id
  principal_type       = "ServicePrincipal"
}

# External Secrets reads the database password, and no other of these, for
# the Job in `postgres-setup` that gives it to the role.
resource "azurerm_role_assignment" "external_secrets_chug" {
  scope                = azapi_resource.chug_secret["chug-database-password"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

output "chug_client_id" {
  description = "The client ID the orchestrator at chug.chug.gy signs in with."
  value       = azurerm_user_assigned_identity.chug.client_id
}

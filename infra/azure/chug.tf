# The orchestrator at chug.chug.gy: chuggy-ai/chuggy's server, the `chug` app.
# It is not the older chuggy, and shares nothing with it. Everything of its
# here is in this file and named `chug`, and what Terraform makes for it is
# tagged `app = "chug"`; the keys it takes over keep the tags they were
# loaded with (README.md, "The orchestrator at chug.chug.gy").
locals {
  chug_tags = merge(local.tags, { app = "chug" })

  # The secrets the server reads itself, by workload identity, as its
  # configuration names them (its `secrets` of kind AzureKeyVault), with the
  # content type each is kept as: the server reads an
  # `application/octet-stream` secret as base64 and decodes it, any other as
  # text. These five are the server's own keys, copied from where it ran
  # before, so their values are not Terraform's: Terraform holds that each
  # secret exists and who may read it, and never its value.
  chug_copied_secrets = {
    "chug-files-signing-key" = "application/octet-stream"
    "chug-github-app-key"    = "application/x-pem-file"
    "chug-job-identity-key"  = "application/x-pem-file"
    "chug-session-key"       = "application/octet-stream"
    "chug-web-client-secret" = "application/octet-stream"
  }

  # Each secret as it was first loaded, by the version Terraform takes it
  # over at.
  chug_imported_versions = {
    "chug-database-password" = "dcb59cbea19f47378d3146884146bcaa"
    "chug-files-signing-key" = "d5258434cccc442f89a96c6a2cdc758a"
    "chug-github-app-key"    = "f3b58dd16a66427fa57197f5edafa942"
    "chug-job-identity-key"  = "2a7d5b5fe37744f89d40c6b01e041520"
    "chug-session-key"       = "51d8940a95864e4cb384076d24c29c2d"
    "chug-web-client-secret" = "5c49af418268444fb35118ea5a6bf5aa"
  }
}

# The identity the server signs in as, federated with the service account
# `chug` in the namespace `chug` and nothing else.
resource "azurerm_user_assigned_identity" "chug" {
  name                = "${local.name}-chug"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = local.chug_tags
}

resource "azurerm_federated_identity_credential" "chug" {
  name                      = "chug-chug"
  user_assigned_identity_id = azurerm_user_assigned_identity.chug.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject                   = "system:serviceaccount:chug:chug"
}

# `chug_owner`'s password, made here as the administrator's is
# (postgres.tf). The Job that makes the role reads it through External
# Secrets (cluster/aks/secrets/chug.yaml), and the server from the vault.
resource "random_password" "chug_database" {
  length  = 64
  special = false
}

resource "azurerm_key_vault_secret" "chug_database_password" {
  name         = "chug-database-password"
  key_vault_id = azurerm_key_vault.main.id
  value        = random_password.chug_database.result
  content_type = "text/plain"
  tags         = local.chug_tags
}

# The server's own keys. Their values are loaded into the vault by an
# operator, never by Terraform: `value` is required of the resource and
# ignored, and so is every other attribute, because the provider writes a
# changed content type or tag as a new version holding `value`. A new
# value, or a new content type, is a new version an operator loads with
# `az keyvault secret set`.
resource "azurerm_key_vault_secret" "chug" {
  for_each = local.chug_copied_secrets

  name         = each.key
  key_vault_id = azurerm_key_vault.main.id
  value        = "loaded by an operator"
  content_type = each.value

  lifecycle {
    ignore_changes = all
  }
}

import {
  to = azurerm_key_vault_secret.chug_database_password
  id = "${azurerm_key_vault.main.vault_uri}secrets/chug-database-password/${local.chug_imported_versions["chug-database-password"]}"
}

import {
  for_each = local.chug_copied_secrets

  to = azurerm_key_vault_secret.chug[each.key]
  id = "${azurerm_key_vault.main.vault_uri}secrets/${each.key}/${local.chug_imported_versions[each.key]}"
}

# Key Vault Secrets User on each of the six, one assignment each, and on no
# other secret.
resource "azurerm_role_assignment" "chug" {
  for_each = merge(
    { for name, secret in azurerm_key_vault_secret.chug : name => secret.resource_versionless_id },
    { "chug-database-password" = azurerm_key_vault_secret.chug_database_password.resource_versionless_id },
  )

  scope                = each.value
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.chug.principal_id
  principal_type       = "ServicePrincipal"
}

# External Secrets reads the database password, and no other of these, for
# the Job in `postgres-setup` that gives it to the role.
resource "azurerm_role_assignment" "external_secrets_chug" {
  scope                = azurerm_key_vault_secret.chug_database_password.resource_versionless_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

output "chug_client_id" {
  description = "The client ID the orchestrator at chug.chug.gy signs in with."
  value       = azurerm_user_assigned_identity.chug.client_id
}

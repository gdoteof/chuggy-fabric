# The Key Vault secrets that hold the credential of a token made here, each
# declared without its value, as infra/azure/chug.tf declares its secrets:
# roll-tokens.py writes them, with their expiry, and no plan, state or
# Terraform identity reads one. A new token's secret is made by its first roll
# and declared here after, since an import of a secret that is not there fails.
locals {
  token_secrets = toset([
    "chuggy-hosting-api-cloudflare-api-token",
    "cloudflare-token-cutover",
    "cloudflare-token-readers",
    "postgres-backup-r2-access-key-id",
    "postgres-backup-r2-secret-access-key",
  ])
}

resource "azapi_resource" "token_secret" {
  for_each = local.token_secrets

  type      = "Microsoft.KeyVault/vaults/secrets@2023-07-01"
  name      = each.key
  parent_id = data.azurerm_key_vault.main.id
  body      = { properties = {} }

  lifecycle {
    ignore_changes = all
  }
}

import {
  for_each = local.token_secrets

  to = azapi_resource.token_secret[each.key]
  id = "${data.azurerm_key_vault.main.id}/secrets/${each.key}"
}

# Forgotten and not destroyed: each held its secret's value in state.
removed {
  from = azurerm_key_vault_secret.hosting_api_cloudflare_api_token

  lifecycle {
    destroy = false
  }
}

removed {
  from = azurerm_key_vault_secret.cutover_token

  lifecycle {
    destroy = false
  }
}

removed {
  from = azurerm_key_vault_secret.readers

  lifecycle {
    destroy = false
  }
}

removed {
  from = azurerm_key_vault_secret.postgres_backup_r2_access_key_id

  lifecycle {
    destroy = false
  }
}

removed {
  from = azurerm_key_vault_secret.postgres_backup_r2_secret_access_key

  lifecycle {
    destroy = false
  }
}

# The postgres-backup layer's R2 credential (cluster/aks/postgres-backup),
# which its upload writes with and its restore rehearsal reads with: Object
# Read & Write on the bucket chuggy-postgres-backups alone, the narrowest R2
# has, and only from the address the cluster's traffic leaves from. A stolen
# copy is of no use anywhere else. The bucket, its lock and its lifecycle are
# made once with wrangler (README.md, "Postgres backups").
#
# R2's S3 credential is the token's ID and the SHA-256, in hex, of its value.
# Each goes from here into the Key Vault, which the secrets layer maps into
# postgres-backup-r2; nobody reads it on the way. Rotating it (README.md)
# makes the new token before deleting the old.

data "cloudflare_account_api_token_permission_groups_list" "bucket_item_write" {
  account_id = local.account_id
  name       = "Workers R2 Storage Bucket Item Write"
}

resource "cloudflare_account_token" "postgres_backup" {
  account_id = local.account_id
  name       = "chuggy-postgres-backup"

  policies = [{
    effect = "allow"
    permission_groups = [{
      id = one([for group in data.cloudflare_account_api_token_permission_groups_list.bucket_item_write.result : group.id if group.name == "Workers R2 Storage Bucket Item Write"])
    }]
    resources = jsonencode({
      "com.cloudflare.edge.r2.bucket.${local.account_id}_default_chuggy-postgres-backups" = "*"
    })
  }]

  condition = {
    request_ip = {
      in = ["${data.azurerm_public_ip.egress.ip_address}/32"]
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "azurerm_key_vault_secret" "postgres_backup_r2_endpoint" {
  name         = "postgres-backup-r2-endpoint"
  key_vault_id = data.azurerm_key_vault.main.id
  value        = "https://${local.account_id}.r2.cloudflarestorage.com"
  content_type = "R2's S3 endpoint for the account"
}

resource "azurerm_key_vault_secret" "postgres_backup_r2_access_key_id" {
  name         = "postgres-backup-r2-access-key-id"
  key_vault_id = data.azurerm_key_vault.main.id
  value        = cloudflare_account_token.postgres_backup.id
  content_type = "R2 access key ID: the token chuggy-postgres-backup's ID"
}

resource "azurerm_key_vault_secret" "postgres_backup_r2_secret_access_key" {
  name         = "postgres-backup-r2-secret-access-key"
  key_vault_id = data.azurerm_key_vault.main.id
  value        = sha256(cloudflare_account_token.postgres_backup.value)
  content_type = "R2 secret access key: the SHA-256 of the token chuggy-postgres-backup's value"
}

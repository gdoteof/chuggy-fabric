# The readers: one token, chuggy-reader, in each account a token administrator
# here signs in to. The nightly drift check plans this directory with them in
# place of the administrators, so what it holds can make, change or roll no
# token. Every permission is a Read (tests/cloudflare-readers.py), and each
# token is admitted from the cluster's egress address alone.
#
# Their values are one Key Vault secret, a JSON object keyed by the environment
# name each provider reads its token from. An account added here adds its
# reader and its key, and what reads the object changes with neither.
locals {
  # Everything a plan here refreshes through an administrator's provider: each
  # resource made through one is a token or a Key Vault secret, so Cloudflare's
  # part is each account's tokens. chug.tf's record is made through
  # cloudflare.company_dns, which is no administrator and has no reader here.
  # A resource of a new kind made through an administrator adds its Read.
  reader_permissions = ["Account API Tokens Read"]
}

resource "cloudflare_account_token" "reader" {
  account_id = local.account_id
  name       = "chuggy-reader"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in local.reader_permissions : { id = local.permission_groups["com.cloudflare.api.account/${name}"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.${local.account_id}" = "*"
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

resource "cloudflare_account_token" "reader_personal" {
  provider   = cloudflare.personal
  account_id = local.personal_account_id
  name       = "chuggy-reader"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in local.reader_permissions : { id = local.personal_permission_groups["com.cloudflare.api.account/${name}"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.${local.personal_account_id}" = "*"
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

resource "cloudflare_account_token" "reader_company" {
  provider   = cloudflare.company
  account_id = local.company_account_id
  name       = "chuggy-reader"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in local.reader_permissions : { id = local.company_permission_groups["com.cloudflare.api.account/${name}"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.${local.company_account_id}" = "*"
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

resource "azurerm_key_vault_secret" "readers" {
  name         = "cloudflare-token-readers"
  key_vault_id = data.azurerm_key_vault.main.id
  value = jsonencode({
    CLOUDFLARE_API_TOKEN        = cloudflare_account_token.reader.value
    TF_VAR_personal_token_admin = cloudflare_account_token.reader_personal.value
    TF_VAR_company_token_admin  = cloudflare_account_token.reader_company.value
  })
  content_type = "Cloudflare API tokens: each account's chuggy-reader, keyed by the environment name its provider reads"
}

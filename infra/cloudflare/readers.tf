# The readers: one token, chuggy-reader, in each account a token administrator
# here signs in to, and one, chuggy-reader-dns, for the provider that signs in
# with chug.gy's DNS token. The nightly drift check plans this directory with
# them in place of the administrators and that token, so what it holds can
# make, change or roll no token and write no record. Every permission is a Read
# (tests/cloudflare-readers.py), and each token is admitted from the cluster's
# egress address alone.
#
# Their values are one Key Vault secret, a JSON object keyed by the environment
# name each provider reads its token from. A provider added here adds its
# reader and its key, and what reads the object changes with neither.
locals {
  # Everything a plan here refreshes through an administrator's provider: each
  # resource made through one is a token or a Key Vault secret, so Cloudflare's
  # part is each account's tokens. A resource of a new kind made through an
  # administrator adds its Read.
  reader_permissions = ["Account API Tokens Read"]

  # Everything a plan here refreshes through a zone's provider: chug.tf's and
  # identity.tf's records, through cloudflare.company_dns.
  zone_reader_permissions = ["DNS Read"]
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

# company_dns's reader: DNS Read on chug.gy alone, made through the company
# administrator as the DNS token is (company.tf).
resource "cloudflare_account_token" "reader_company_dns" {
  provider   = cloudflare.company
  account_id = local.company_account_id
  name       = "chuggy-reader-dns"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in local.zone_reader_permissions : { id = local.company_permission_groups["com.cloudflare.api.account.zone/${name}"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.zone.${var.company_zones["chug.gy"]}" = "*"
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
    TF_VAR_company_dns_token    = cloudflare_account_token.reader_company_dns.value
  })
  content_type = "Cloudflare API tokens: the readers, each keyed by the environment name its provider reads"
}

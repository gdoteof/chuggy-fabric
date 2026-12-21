# The cutover's token (cutover/README.md, cutover/cloudflare.py): vteng.io is
# in a second Cloudflare account, not the Chuggy one, so it is made by that
# account's own token administrator (README.md, "The second account").
# chug.gy left that account for the company account on 2026-12-18, and the
# token no longer names it, since Cloudflare deletes a moved zone.

# The administrator sees the one account it administers, so the account is
# named in no file here, neither its ID nor its name.
data "cloudflare_accounts" "personal" {
  provider = cloudflare.personal
}

data "cloudflare_account_api_token_permission_groups_list" "personal" {
  provider   = cloudflare.personal
  account_id = local.personal_account_id
}

locals {
  personal_account_id = one(data.cloudflare_accounts.personal.result[*].id)
  personal_permission_groups = merge([
    for group in data.cloudflare_account_api_token_permission_groups_list.personal.result :
    { for scope in group.scopes : "${scope}/${group.name}" => group.id }
  ]...)
  # What cloudflare.py calls: vteng.io and its DNS records, and its dynamic
  # redirect rules (http_request_dynamic_redirect). And what the runbook's
  # After reads, not cloudflare.py: vteng.io's analytics, whose requests by
  # client address show who still reaches the bridge's names
  # (cutover/README.md, "After").
  cutover_zone_permissions  = ["Zone Read", "DNS Write"]
  cutover_vteng_permissions = ["Dynamic URL Redirects Write", "Analytics Read"]
  cutover_expires           = "2027-01-31T04:59:59Z"
}

resource "cloudflare_account_token" "cutover" {
  provider   = cloudflare.personal
  account_id = local.personal_account_id
  name       = "chuggy-cutover"
  expires_on = local.cutover_expires

  policies = [
    {
      effect            = "allow"
      permission_groups = [for name in local.cutover_zone_permissions : { id = local.personal_permission_groups["com.cloudflare.api.account.zone/${name}"] }]
      resources = jsonencode({
        for zone in values(var.cutover_zones) : "com.cloudflare.api.account.zone.${zone}" => "*"
      })
    },
    {
      effect            = "allow"
      permission_groups = [for name in local.cutover_vteng_permissions : { id = local.personal_permission_groups["com.cloudflare.api.account.zone/${name}"] }]
      resources = jsonencode({
        "com.cloudflare.api.account.zone.${var.cutover_zones["vteng.io"]}" = "*"
      })
    },
  ]

  condition = {
    request_ip = {
      in = local.operator_ip_ranges
    }
  }
}

resource "azurerm_key_vault_secret" "cutover_token" {
  name            = "cloudflare-token-cutover"
  key_vault_id    = data.azurerm_key_vault.main.id
  value           = cloudflare_account_token.cutover.value
  content_type    = "Cloudflare API token chuggy-cutover: cutover/cloudflare.py's CLOUDFLARE_API_TOKEN"
  expiration_date = local.cutover_expires
}

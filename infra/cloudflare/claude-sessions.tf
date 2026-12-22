# The token Claude sessions on an operator's machine work with: the account's
# Workers, D1, KV, R2, DNS and zones. It was made in the dashboard and is
# governed here since. It admits the operators' addresses alone, so applying
# here after one changes admits the new one.
#
# Workers R2 Storage Write is every bucket's settings in this account, a lock
# among them, which is why the bucket the Postgres backups are written to is
# not here but in the company account, where no token may hold it (company.tf).
locals {
  # In the order Cloudflare keeps them, so that a plan shows only a change.
  claude_sessions = {
    "com.cloudflare.api.account" = [
      "Workers Tail Read",
      "D1 Write",
      "Account Settings Write",
      "Billing Read",
      "Logs Write",
      "Workers Admin",
      "Account Analytics Read",
      "Workers R2 Storage Write",
      "Workers Editor",
      "Workers Scripts Write",
      "Workers KV Storage Write",
    ]
    "com.cloudflare.api.account.zone" = [
      "Workers Routes Write",
      "DNS Write",
      "SSL and Certificates Read",
      "SSL and Certificates Write",
      "Zone Write",
    ]
  }
}

resource "cloudflare_account_token" "claude_sessions" {
  account_id = local.account_id
  name       = "claude-sessions"
  expires_on = "2027-12-06T04:59:59Z"

  policies = [
    {
      effect            = "allow"
      permission_groups = [for name in local.claude_sessions["com.cloudflare.api.account"] : { id = local.permission_groups["com.cloudflare.api.account/${name}"] }]
      resources = jsonencode({
        "com.cloudflare.api.account.${local.account_id}" = "*"
      })
    },
    {
      effect            = "allow"
      permission_groups = [for name in local.claude_sessions["com.cloudflare.api.account.zone"] : { id = local.permission_groups["com.cloudflare.api.account.zone/${name}"] }]
      resources = jsonencode({
        "com.cloudflare.api.account.${local.account_id}" = { "com.cloudflare.api.account.zone.*" = "*" }
      })
    },
  ]

  condition = {
    request_ip = {
      in = local.operator_ip_ranges
    }
  }
}

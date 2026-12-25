# The Hosting API's token (cluster/aks/chuggy-hosting), with which it deploys
# and runs apps on this account: Workers Scripts Write, which covers the
# dispatch namespace and its scripts' assets, D1, KV and Queues Write, R2
# Storage Write, with which an app's file store is a bucket, and Account
# Analytics Read, on the account alone, and nothing on a zone. It is admitted
# from the cluster's egress address alone, so a copy is of no use outside the
# cluster.
#
# The value the API uses is the one roll-tokens.py rolled, from Cloudflare into
# the Key Vault, which the secrets layer maps into chuggy-hosting-api; the
# state holds only the one it was made with, dead since. Rotating it is that
# roll, which also syncs the ExternalSecret and restarts the API, as the API
# reads it at start.
locals {
  hosting_api = [
    "Workers Scripts Write",
    "D1 Write",
    "Workers KV Storage Write",
    "Queues Write",
    "Account Analytics Read",
    "Workers R2 Storage Write",
  ]
}
resource "cloudflare_account_token" "hosting_api" {
  account_id = local.account_id
  name       = "chuggy-hosting-api"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in local.hosting_api : { id = local.permission_groups["com.cloudflare.api.account/${name}"] }]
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

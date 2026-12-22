# The Hosting API's token (cluster/aks/chuggy-hosting), with which it deploys
# and runs apps on this account: Workers Scripts Write, which covers the
# dispatch namespace and its scripts' assets, D1, KV and Queues Write, and
# Account Analytics Read, on the account alone, and nothing on a zone. It
# holds no R2 permission, as no token here may (README.md), so an app that
# declares a file store fails its deploy. It is admitted from the cluster's
# egress address alone, so a copy is of no use outside the cluster.
#
# Its value goes from here into the Key Vault, which the secrets layer maps
# into chuggy-hosting-api; nobody reads it on the way. Rotating it is the
# README's `-replace`, then the force-sync of the ExternalSecret the
# ClusterExternalSecret `chuggy-hosting-api` makes, as the README's rotation
# does, then a restart of the API, which reads it at start.
locals {
  hosting_api = [
    "Workers Scripts Write",
    "D1 Write",
    "Workers KV Storage Write",
    "Queues Write",
    "Account Analytics Read",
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
resource "azurerm_key_vault_secret" "hosting_api_cloudflare_api_token" {
  name         = "chuggy-hosting-api-cloudflare-api-token"
  key_vault_id = data.azurerm_key_vault.main.id
  value        = cloudflare_account_token.hosting_api.value
  content_type = "Cloudflare API token: chuggy-hosting-api's value"
}

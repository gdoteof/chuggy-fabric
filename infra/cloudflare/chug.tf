# The orchestrator at chug.chug.gy: chuggy-ai/chuggy's server, the `chug` app,
# which is not the older chuggy (infra/azure/chug.tf). Its two names,
# chug.chug.gy and, through the door, next.chug.gy, each proxied to the company
# account's tunnel, whose rule for it routes to its Ingress in the namespace
# `chug`.
resource "cloudflare_dns_record" "chug" {
  provider = cloudflare.company_dns

  zone_id = var.company_zones["chug.gy"]
  name    = "chug.chug.gy"
  type    = "CNAME"
  content = "${var.company_tunnel}.cfargotunnel.com"
  proxied = true
  ttl     = 1
  comment = "chug app (chuggy-ai/chuggy), fabric infra/cloudflare/chug.tf"
}

resource "cloudflare_dns_record" "chug_next" {
  provider = cloudflare.company_dns

  zone_id = var.company_zones["chug.gy"]
  name    = "next.chug.gy"
  type    = "CNAME"
  content = "${var.company_tunnel}.cfargotunnel.com"
  proxied = true
  ttl     = 1
  comment = "chug app (chuggy-ai/chuggy) through the door, fabric infra/cloudflare/chug.tf"
}

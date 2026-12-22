# The identity service at identity.chug.gy: chuggy-ai/identity's server,
# through the door. Its name is proxied to the company account's tunnel, whose
# rule for it routes to its Ingress in the namespace `identity`
# (cluster/aks/identity/route.yaml).
resource "cloudflare_dns_record" "identity" {
  provider = cloudflare.company_dns

  zone_id = var.company_zones["chug.gy"]
  name    = "identity.chug.gy"
  type    = "CNAME"
  content = "${var.company_tunnel}.cfargotunnel.com"
  proxied = true
  ttl     = 1
  comment = "identity service (chuggy-ai/identity) through the door, fabric infra/cloudflare/identity.tf"
}

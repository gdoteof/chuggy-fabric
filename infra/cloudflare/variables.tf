variable "account_name" {
  description = "The Cloudflare account, by name, so that its ID is in no file here."
  type        = string
}

variable "resource_group" {
  description = "infra/azure's resource group, which holds the Key Vault and the cluster's egress address."
  type        = string
}

variable "key_vault" {
  description = "infra/azure's Key Vault, into which each token's credential is written."
  type        = string
}

variable "egress_address" {
  description = "infra/azure's public IP resource that the cluster's outbound traffic leaves from."
  type        = string
}

variable "cutover_zones" {
  description = "The zone the cutover's token may change, vteng.io, by name to ID. The second account's token administrator may not read zones, so its ID is given here. chug.gy left that account on 2026-12-18."
  type        = map(string)

  validation {
    condition     = toset(keys(var.cutover_zones)) == toset(["vteng.io"]) && alltrue([for id in values(var.cutover_zones) : can(regex("^[0-9a-f]{32}$", id))])
    error_message = "cutover_zones names vteng.io alone, by its 32-hex zone ID."
  }
}

variable "personal_token_admin" {
  description = "The second account's token administrator, the Key Vault secret cloudflare-token-admin-personal. Given as TF_VAR_personal_token_admin, never in a file."
  type        = string
  sensitive   = true
}

variable "company_token_admin" {
  description = "The company account's token administrator, the Key Vault secret cloudflare-token-admin-company. Given as TF_VAR_company_token_admin, never in a file."
  type        = string
  sensitive   = true
}

variable "company_dns_token" {
  description = "The company account's DNS token for chug.gy, the Key Vault secret cloudflare-token-company-dns. Given as TF_VAR_company_dns_token, never in a file."
  type        = string
  sensitive   = true
}

variable "company_zones" {
  description = "The company account's zones whose records are declared here, by name to ID. Its DNS token may not list zones beyond its own, so the IDs are given here."
  type        = map(string)

  validation {
    condition     = toset(keys(var.company_zones)) == toset(["chug.gy"]) && alltrue([for id in values(var.company_zones) : can(regex("^[0-9a-f]{32}$", id))])
    error_message = "company_zones names chug.gy, by its 32-hex zone ID."
  }
}

variable "company_tunnel" {
  description = "The ID of the company account's tunnel, which the cluster's cloudflared-company connects as and chug.gy's proxied names point at."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", var.company_tunnel))
    error_message = "company_tunnel is a tunnel's UUID."
  }
}

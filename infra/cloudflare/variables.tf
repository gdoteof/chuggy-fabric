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

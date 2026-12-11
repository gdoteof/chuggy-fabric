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

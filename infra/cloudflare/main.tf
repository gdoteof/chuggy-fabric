data "cloudflare_accounts" "main" {
  name = var.account_name
}

data "azurerm_key_vault" "main" {
  name                = var.key_vault
  resource_group_name = var.resource_group
}

data "azurerm_public_ip" "egress" {
  name                = var.egress_address
  resource_group_name = var.resource_group
}

locals {
  account_id = one([for account in data.cloudflare_accounts.main.result : account.id if account.name == var.account_name])
}

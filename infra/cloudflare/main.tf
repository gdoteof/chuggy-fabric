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

data "cloudflare_account_api_token_permission_groups_list" "all" {
  account_id = local.account_id
}

# Where operators work from, from the Azure account layer (a private
# repository, chuggy-ai/chuggy-azure), as infra/azure reads it.
data "terraform_remote_state" "account" {
  backend = "azurerm"

  config = {
    resource_group_name  = "tfstate"
    storage_account_name = "chuggystate"
    container_name       = "tfstate"
    key                  = "chuggy.tfstate"
    use_azuread_auth     = true
  }
}

locals {
  account_id = one([for account in data.cloudflare_accounts.main.result : account.id if account.name == var.account_name])

  # Each permission group's ID by "<scope>/<name>": a name alone is not
  # unique (Logs Write is both an account's and a zone's).
  permission_groups = merge([
    for group in data.cloudflare_account_api_token_permission_groups_list.all.result :
    { for scope in group.scopes : "${scope}/${group.name}" => group.id }
  ]...)

  operator_ip_ranges = data.terraform_remote_state.account.outputs.operator_ip_ranges
}

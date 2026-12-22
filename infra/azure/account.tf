# What the account layer (a private repository, chuggy-ai/chuggy-azure) holds
# that does not belong in this public one: where operators work from, who
# alerts reach, the identity the run that applies this layer after a merge
# signs in as, and the one the nightly plan of infra/cloudflare reads as. It is
# read from that layer's state, beside this one's.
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
  # IPv4 CIDRs. AKS reads an empty list as no restriction at all, so an
  # empty one stops the plan (aks.tf) instead.
  operator_ip_ranges           = data.terraform_remote_state.account.outputs.operator_ip_ranges
  operators_action_group_id    = data.terraform_remote_state.account.outputs.operators_action_group_id
  azure_applier_client_id      = data.terraform_remote_state.account.outputs.azure_applier_client_id
  cloudflare_planner_client_id = data.terraform_remote_state.account.outputs.cloudflare_planner_client_id
}

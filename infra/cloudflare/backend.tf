# State is kept beside infra/azure's, in the storage account the Azure account
# layer makes, by Entra identity. environments/<name>.backend.hcl names the
# file. The state holds a token's value only as the token was made with it,
# which is dead once roll-tokens.py has rolled it (README.md, "Rolling").
terraform {
  backend "azurerm" {
    resource_group_name  = "tfstate"
    storage_account_name = "chuggystate"
    container_name       = "tfstate"
    use_azuread_auth     = true
  }
}

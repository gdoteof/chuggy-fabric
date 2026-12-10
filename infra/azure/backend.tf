# State is kept in the storage account the Azure account layer makes, beside
# that layer's own. Access is by Entra identity; the account has no shared key.
# Each environment keeps its own file there, named by
# environments/<name>.backend.hcl.
terraform {
  backend "azurerm" {
    resource_group_name  = "tfstate"
    storage_account_name = "chuggystate"
    container_name       = "tfstate"
    use_azuread_auth     = true
  }
}

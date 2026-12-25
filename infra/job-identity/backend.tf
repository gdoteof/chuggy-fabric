# State is kept beside infra/azure's, in the storage account the Azure account
# layer makes, by Entra identity. environments/<name>.backend.hcl names the
# file. It holds identifiers and public keys, and no credential.
terraform {
  backend "azurerm" {
    resource_group_name  = "tfstate"
    storage_account_name = "chuggystate"
    container_name       = "tfstate"
    use_azuread_auth     = true
  }
}

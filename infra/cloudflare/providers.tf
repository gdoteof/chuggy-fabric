# CLOUDFLARE_API_TOKEN is the account's token administrator, the Key Vault
# secret cloudflare-token-admin (README.md); ARM_TENANT_ID and
# ARM_SUBSCRIPTION_ID are infra/azure's.
provider "cloudflare" {}

provider "azurerm" {
  features {}

  resource_provider_registrations = "none"
}

# CLOUDFLARE_API_TOKEN is the account's token administrator, the Key Vault
# secret cloudflare-token-admin (README.md); ARM_TENANT_ID and
# ARM_SUBSCRIPTION_ID are infra/azure's.
provider "cloudflare" {}

# The second account's token administrator, the Key Vault secret
# cloudflare-token-admin-personal (README.md, "The second account").
provider "cloudflare" {
  alias     = "personal"
  api_token = data.azurerm_key_vault_secret.personal_token_admin.value
}

provider "azurerm" {
  features {}

  resource_provider_registrations = "none"
}

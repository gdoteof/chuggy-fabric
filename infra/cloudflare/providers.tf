# CLOUDFLARE_API_TOKEN is the account's token administrator, the Key Vault
# secret cloudflare-token-admin (README.md); ARM_TENANT_ID and
# ARM_SUBSCRIPTION_ID are infra/azure's.
provider "cloudflare" {}

# The second account's token administrator, the Key Vault secret
# cloudflare-token-admin-personal (README.md, "The second account"), given as
# TF_VAR_personal_token_admin as the first is given in the environment, so
# that no state holds either.
provider "cloudflare" {
  alias     = "personal"
  api_token = var.personal_token_admin
}

# The company account's token administrator, the Key Vault secret
# cloudflare-token-admin-company (README.md, "The company account"), given as
# TF_VAR_company_token_admin as the second is.
provider "cloudflare" {
  alias     = "company"
  api_token = var.company_token_admin
}

# The company account's DNS token for chug.gy, which the administrator above
# does not hold: the Key Vault secret
# cloudflare-token-company-dns (README.md, "The company account's DNS"),
# given as TF_VAR_company_dns_token as the administrators are, so that no state
# holds it.
provider "cloudflare" {
  alias     = "company_dns"
  api_token = var.company_dns_token
}

provider "azurerm" {
  features {}

  resource_provider_registrations = "none"
}

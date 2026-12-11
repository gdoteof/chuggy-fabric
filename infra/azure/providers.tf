# The provider acts as whoever is signed in to the Azure CLI. The tenant and
# subscription come from ARM_TENANT_ID and ARM_SUBSCRIPTION_ID, so this public
# repository names neither.
provider "azurerm" {
  features {
    # The storage account allows no shared key, so the provider manages it
    # and its containers through Azure Resource Manager alone and never calls
    # the Blob endpoint.
    storage {
      data_plane_available = false
    }
  }

  resource_provider_registrations = "core"
  resource_providers_to_register = [
    "Microsoft.Communication",
    "Microsoft.ContainerRegistry",
    "Microsoft.ContainerService",
    "Microsoft.DBforPostgreSQL",
    # Lower case: the API names this one `microsoft.insights`, and the
    # provider matches the name it is given against that exactly, skipping
    # the registration when they differ.
    "microsoft.insights",
    "Microsoft.KeyVault",
    "Microsoft.OperationalInsights",
  ]
}

# Reading the state account fails in any subscription but the one that holds
# it, so a plan run with ARM_SUBSCRIPTION_ID naming another account stops here
# before it proposes anything.
data "azurerm_storage_account" "state" {
  name                = "chuggystate"
  resource_group_name = "tfstate"
}

data "azurerm_client_config" "current" {}

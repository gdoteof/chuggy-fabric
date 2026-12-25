terraform {
  required_version = ">= 1.9, <= 1.17.3"

  required_providers {
    azapi = {
      source  = "azure/azapi"
      version = "= 2.14.0"
    }
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 4.81.0"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "= 5.30.0"
    }
  }
}

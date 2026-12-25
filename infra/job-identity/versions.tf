terraform {
  required_version = ">= 1.9, <= 1.17.3"

  required_providers {
    anthropic = {
      source  = "frank-bee/anthropic"
      version = "= 0.7.3"
    }
    google = {
      source  = "hashicorp/google"
      version = "= 6.50.0"
    }
  }
}

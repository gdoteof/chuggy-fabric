# An operator's own sign-ins: Google's application default credentials, and
# ANTHROPIC_OAUTH_TOKEN, a token of the scope org:admin (README.md).
provider "google" {
  project = var.google_project_id
}

provider "anthropic" {}

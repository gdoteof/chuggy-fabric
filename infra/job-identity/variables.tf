# The identifiers here are no secrets, but this repository is public, so they
# are given in a file kept outside it (README.md).
variable "tenant_id" {
  type        = string
  description = "The orchestrator tenant's id, which its issuer ends in and every token carries as its tenant claim. Tokens of another tenant are refused."
}

variable "google_project_id" {
  type        = string
  description = "The id of the Google Cloud project made here for the job identity pool."
}

variable "google_organization_id" {
  type        = string
  description = "The number of the Google Cloud organization the project is in."
}

variable "google_browsers" {
  type = map(object({
    project_id = string
    identity   = string
  }))
  default     = {}
  description = "Job identities granted roles/browser on the Google project: an orchestrator project's id and the name of its cloud-identity resource, by a name of this directory's own."
}

variable "anthropic_workspace_id" {
  type        = string
  description = "The workspace the federation rule is enabled in."
}

variable "anthropic_organization_id" {
  type        = string
  description = "The Anthropic organization, for the output runner_credentials alone."
}

variable "anthropic_ids" {
  type = object({
    service_account = string
    issuer          = string
    rule            = string
  })
  description = "The ids the three Anthropic resources are imported by."
}

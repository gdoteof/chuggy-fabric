# The project holds the trust and nothing else, so what a job identity is
# granted elsewhere is granted there, to the principal below.
locals {
  google_services = ["cloudresourcemanager.googleapis.com", "iam.googleapis.com", "sts.googleapis.com"]
  google_audience = "//iam.googleapis.com/${google_iam_workload_identity_pool_provider.orchestrator.name}"
}

resource "google_project" "jobs" {
  project_id      = var.google_project_id
  name            = var.google_project_id
  org_id          = var.google_organization_id
  deletion_policy = "PREVENT"
}

resource "google_project_service" "apis" {
  for_each = toset(local.google_services)

  project            = google_project.jobs.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_iam_workload_identity_pool" "jobs" {
  project                   = google_project.jobs.project_id
  workload_identity_pool_id = "chug-jobs"
  display_name              = "chug jobs"
  description               = "Tasks of the orchestrator's tenant, each as its project's cloud-identity resource."

  depends_on = [google_project_service.apis]
}

# Each `cloud-identity` resource of kind GoogleCloud names this provider in its
# audience, so replacing it is a change to every catalog that has one.
resource "google_iam_workload_identity_pool_provider" "orchestrator" {
  project                            = google_project.jobs.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.jobs.workload_identity_pool_id
  workload_identity_pool_provider_id = "chug"
  display_name                       = "chug"

  attribute_condition = "assertion.tenant == '${var.tenant_id}'"

  attribute_mapping = {
    "google.subject"     = "assertion.sub"
    "attribute.tenant"   = "assertion.tenant"
    "attribute.project"  = "assertion.project"
    "attribute.identity" = "assertion.identity"
  }

  oidc {
    issuer_uri = local.issuer
    # Written out, since the provider's own name is known only once it is made.
    allowed_audiences = ["//iam.googleapis.com/${google_iam_workload_identity_pool.jobs.name}/providers/chug"]
    # The file is laid out as Google answers it, or every plan would change it.
    jwks_json = file("${path.module}/jwks.json")
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "google_project_iam_member" "browser" {
  for_each = var.google_browsers

  project = google_project.jobs.project_id
  role    = "roles/browser"
  member  = "principal://iam.googleapis.com/${google_iam_workload_identity_pool.jobs.name}/subject/project:${each.value.project_id}:identity:${each.value.identity}"
}

# The Entra identities workloads in the cluster sign in as, by workload
# identity: each is federated with one Kubernetes service account, so a pod
# running as that account, and nothing else, acts as it. What each may do is
# the role assignments beside it, and nothing more.
locals {
  workload_identities = {
    # External Secrets Operator, which copies Key Vault secrets into the
    # cluster.
    external-secrets = {
      namespace       = "external-secrets"
      service_account = "external-secrets"
    }
    # The GitHub App token minter. It reads the App keys it mints from, which
    # are granted to it by secret once the secrets exist.
    token-minter = {
      namespace       = "github-app-token-minter"
      service_account = "minter"
    }
    # Loki, writing chunks and index to its container.
    loki = {
      namespace       = "monitoring"
      service_account = "loki"
    }
    # Every build, chuggy's included, pushing to staging/ alone
    # (registry-pushes.json, registry.tf).
    build-push = {
      namespace       = "chuggy-build"
      service_account = "builder"
    }
    # The steps that publish chuggy's releases, which Flux applies with
    # cluster-wide rights, and chuggy's images. Only those steps run as it,
    # in a namespace of their own: whatever may create a pod or a TaskRun in a
    # namespace may run it as any service account there, so sharing
    # `chuggy-build` would let any build's trigger publish a release, and a
    # build runs the code of whatever commit it was given. It reads staging/
    # and writes the release repositories (registry-pushes.json,
    # registry.tf).
    release-publish = {
      namespace       = "chuggy-publish"
      service_account = "release-publisher"
    }
    # The read-only registry front members' runners and chat hosts pull
    # through, as on gtr: the registry itself is private to the cluster.
    # Repository Reader on the repositories runners pull (registry.tf).
    registry-front = {
      namespace       = "chuggy-registry"
      service_account = "registry-public"
    }
    # The credit milestone's daily spend check, reading cost.
    spend-check = {
      namespace       = "milestone"
      service_account = "spend-check"
    }
    # The daily Postgres backup's last step, which sends one record once a
    # copy is in R2, and does nothing else as it (postgres-backup.tf).
    postgres-backup = {
      namespace       = "postgres-backup"
      service_account = "postgres-backup"
    }
    # The orchestrator, chuggy-ai/chuggy, served at chug.chug.gy. It reads
    # its own secrets from the vault by name, as its configuration names
    # them, and no other (`chug_reads` below).
    chug = {
      namespace       = "chug"
      service_account = "chug"
    }
  }
}

resource "azurerm_user_assigned_identity" "workload" {
  for_each = local.workload_identities

  name                = "${local.name}-${each.key}"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "workload" {
  for_each = local.workload_identities

  name                      = "${each.value.namespace}-${each.value.service_account}"
  user_assigned_identity_id = azurerm_user_assigned_identity.workload[each.key].id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject                   = "system:serviceaccount:${each.value.namespace}:${each.value.service_account}"
}

locals {
  # Every Key Vault secret cluster/aks/secrets/ maps into the cluster, and
  # nothing else: External Secrets reads each by its own grant, so it reaches
  # these and no other secret in the vault. A secret must exist before it can
  # be granted, so a name here holds the vault to having its secret before
  # infra/azure is next applied.
  external_secrets_reads = toset([
    "anthropic-api-api-key",
    "chug-gy-oidc-client-secret",
    "chuggy-github-app-portal-private-key",
    "chuggy-github-app-worker-private-key",
    "chug-gy-oidc-session-key",
    "chug-gy-admin-token",
    "chug-database-password",
    "chuggy-finalizer-credentials-rig-git",
    "chuggy-git-worker-password",
    "chuggy-hosting-source-identity",
    "chuggy-api-idempotency-keying",
    "chuggy-github-app-portal-client-client-secret",
    "chuggy-identity-keys-key-1",
    "chuggy-recovery-epoch-epoch",
    "chuggy-postgres-credentials-access-plane-password",
    "chuggy-postgres-credentials-agreement-plane-password",
    "chuggy-postgres-credentials-api-password",
    "chuggy-postgres-credentials-configuration-importer-password",
    "chuggy-postgres-credentials-finalizer-password",
    "chuggy-postgres-credentials-metrics-plane-password",
    "chuggy-postgres-credentials-owner-password",
    "chuggy-postgres-credentials-pool-plane-password",
    "chuggy-postgres-credentials-scheduler-password",
    "chuggy-postgres-credentials-selector-service-password",
    "chuggy-postgres-credentials-ticket-service-password",
    "chuggy-postgres-credentials-worker-plane-password",
    "chuggy-report-azure-token",
    "chuggy-report-build-token",
    "chuggy-report-flux-token",
    "claude-code-oauth-token",
    "cloudflared-tunnel-company-token",
    "cloudflared-tunnel-token",
    "git-credentials-readers",
    "git-credentials-writers",
    "grafana-admin-admin-password",
    "grafana-admin-admin-user",
    "grafana-oauth-client-secret",
    "headlamp-oidc-oidc-client-secret",
    "hydra-app-password",
    "hydra-owner-password",
    "hydra-secrets-cookie",
    "hydra-secrets-pagination",
    "hydra-secrets-system",
    "keto-app-password",
    "keto-owner-password",
    "kratos-app-password",
    "kratos-courier-smtp-token",
    "kratos-github-app-portal-client-client-secret",
    "kratos-owner-password",
    "kratos-secrets-cipher",
    "kratos-secrets-cookie",
    "kratos-secrets-default",
    "ory-ui-cookie-secret",
    "ory-ui-csrf-cookie-secret",
    # The server administrator's, for the Job that makes Ory's databases.
    "postgres-admin-password",
    "postgres-backup-password",
    "postgres-backup-r2-access-key-id",
    "postgres-backup-r2-endpoint",
    "postgres-backup-r2-secret-access-key",
    "sirdocalot-agent-key",
    "sirdocalot-password",
    "spicedb-app-password",
    "spicedb-owner-password",
    "spicedb-read-key",
    "spicedb-read-password",
    "spicedb-write-key",
    "track-record-chuggy-runners-token",
    "track-record-chuggy-token",
  ])
}

resource "azurerm_role_assignment" "external_secrets" {
  for_each = local.external_secrets_reads

  scope                = "${azurerm_key_vault.main.id}/secrets/${each.value}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

# The GitHub App keys the token minter signs with (cluster/aks/github-app-
# token-minter): it reads these and no other secret. The admit App's key goes
# into no Kubernetes Secret, so External Secrets never reads it.
locals {
  token_minter_reads = toset([
    "chuggy-github-app-portal-private-key",
    "chuggy-github-app-admit-private-key",
  ])
}

resource "azurerm_role_assignment" "token_minter" {
  for_each = local.token_minter_reads

  scope                = "${azurerm_key_vault.main.id}/secrets/${each.value}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["token-minter"].principal_id
  principal_type       = "ServicePrincipal"
}

# The secrets the orchestrator reads itself, by workload identity, as its
# configuration names them (chuggy-ai/chuggy's `secrets` of kind
# AzureKeyVault): it reads these and no other secret, and none of them goes
# into a Kubernetes Secret but its database password, which External Secrets
# also reads for the Job that gives it to the role (cluster/aks/postgres-
# setup/chug.yaml). A secret must exist before it can be granted, as above.
locals {
  chug_reads = toset([
    "chug-database-password",
    "chug-files-signing-key",
    "chug-github-app-key",
    "chug-job-identity-key",
    "chug-session-key",
    "chug-web-client-secret",
  ])
}

resource "azurerm_role_assignment" "chug" {
  for_each = local.chug_reads

  scope                = "${azurerm_key_vault.main.id}/secrets/${each.value}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["chug"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "loki" {
  scope                = azurerm_storage_container.loki.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.workload["loki"].principal_id
  principal_type       = "ServicePrincipal"
}

# Cost Management Reader without the rest of what that built-in role
# carries, which includes reading and acting on the subscription's support
# requests.
resource "azurerm_role_definition" "cost_reader" {
  name        = "${local.name} cost reader"
  scope       = "/subscriptions/${data.azurerm_client_config.current.subscription_id}"
  description = "Reads cost and usage, and nothing else."

  permissions {
    actions = [
      "Microsoft.Consumption/*/read",
      "Microsoft.CostManagement/*/read",
      "Microsoft.Billing/billingPeriods/read",
      "Microsoft.Resources/subscriptions/read",
    ]
  }

  assignable_scopes = ["/subscriptions/${data.azurerm_client_config.current.subscription_id}"]
}

resource "azurerm_role_assignment" "spend_check" {
  scope              = "/subscriptions/${data.azurerm_client_config.current.subscription_id}"
  role_definition_id = azurerm_role_definition.cost_reader.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.workload["spend-check"].principal_id
  principal_type     = "ServicePrincipal"
}

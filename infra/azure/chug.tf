# The orchestrator at chug.chug.gy: chuggy-ai/chuggy's server, the `chug` app.
# It is not the older chuggy, and shares nothing with it. Everything of its
# here is in this file and named `chug`, and each of its resources that takes
# tags is tagged `app = "chug"` (README.md, "The orchestrator at
# chug.chug.gy").
#
# ITS PUSH IS ITS OWN GRANT. The orchestrator is built by its own layer,
# cluster/aks/chug-build/, and pushed to the shared registry under `chug/`,
# by the grant below and not by a row of registry-pushes.json: every change to
# that list replaces the publisher's grant (registry.tf), which only an
# approval from app.chug.gy lets through, and the orchestrator is not bound by
# app.chug.gy. Nodes pull it as they pull every repository there
# (`kubelet_acr_pull`).
#
# NO SECRET VALUE IS TERRAFORM'S. Each secret below is declared here, and its
# value is only ever given through the API, by an operator with
# `az keyvault secret set`. They are Azure Resource Manager resources
# (azapi), which Resource Manager answers without a value, so no plan, state
# or Terraform identity holds or reads one. A secret is loaded before it is
# declared, and declared by `import`: Terraform never makes or changes one,
# and ignores every attribute of each, since a write through Resource
# Manager without a value is no way to keep one.
locals {
  chug_secrets = toset([
    # `chug_owner`'s password, which the Job that makes the role reads too,
    # through External Secrets (cluster/aks/secrets/chug.yaml).
    "chug-database-password",
    # The server's own keys, copied from where it ran before. The server
    # reads an `application/octet-stream` secret as base64 and decodes it,
    # and any other as text.
    "chug-files-signing-key",
    "chug-github-app-key",
    "chug-job-identity-key",
    "chug-session-key",
    "chug-web-client-secret",
    # The GitHub App's OAuth client secret, made on the App's settings page.
    # The server signs a person in at GitHub with it, to learn whether they
    # administer a repository before it is added as a destination.
    "chug-github-app-client-secret",
    # The P-256 private key the server signs its Web Push notifications with. A
    # browser's subscription is bound to its public half, so with another key
    # every device would have to turn notifications on again.
    "chug-push-key",
    # The RSA key that takes the place of `chug-job-identity-key`: Microsoft
    # Entra ID takes RS256 tokens alone, and that one is a P-256 key. The
    # server's configuration names the one it signs job identity tokens with.
    "chug-job-identity-rsa-key",
    # The company account's DNS token for chug.gy, which infra/cloudflare is
    # given as TF_VAR_company_dns_token to declare chug.chug.gy's record
    # (infra/cloudflare/chug.tf). Nothing in the cluster reads it.
    "cloudflare-token-company-dns",
    # The private half of a read-only deploy key on chuggy-ai/chuggy, with
    # which the orchestrator's own build in `chug-build` fetches the server's
    # source (cluster/aks/chug-build/), through External Secrets
    # (cluster/aks/secrets/chug.yaml). The server never reads it.
    "chug-source-identity",
    # The server's whole configuration, its server.json, as text: it holds the
    # web client's secret inline and the tenant's identifiers, which this
    # public repository does not. External Secrets copies it into the Secret
    # the server mounts as a file (cluster/aks/secrets/chug.yaml), so the
    # server does not read it from the vault.
    "chug-server-config",
    # The address of the Discord webhook the orchestrator's failed builds and
    # deploys are sent to, which lets whoever has it post there. Alertmanager
    # reads it, through External Secrets (cluster/aks/secrets/chug.yaml). The
    # server never reads it.
    "chug-alert-discord",
  ])

  # What the server reads by workload identity, as its configuration names
  # them (its `secrets` of kind AzureKeyVault), and no other.
  chug_reads = setsubtract(local.chug_secrets, ["cloudflare-token-company-dns", "chug-source-identity", "chug-server-config", "chug-alert-discord"])
}

# The identity the server signs in as, federated with the service account
# `chug` in the namespace `chug` and nothing else.
resource "azurerm_user_assigned_identity" "chug" {
  name                = "${local.name}-chug"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = merge(local.tags, { app = "chug" })
}

resource "azurerm_federated_identity_credential" "chug" {
  name                      = "chug-chug"
  user_assigned_identity_id = azurerm_user_assigned_identity.chug.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject                   = "system:serviceaccount:chug:chug"
}

resource "azapi_resource" "chug_secret" {
  for_each = local.chug_secrets

  type      = "Microsoft.KeyVault/vaults/secrets@2023-07-01"
  name      = each.key
  parent_id = azurerm_key_vault.main.id
  body      = { properties = {} }

  lifecycle {
    ignore_changes = all
  }
}

import {
  for_each = local.chug_secrets

  to = azapi_resource.chug_secret[each.key]
  id = "${azurerm_key_vault.main.id}/secrets/${each.key}"
}

# Key Vault Secrets User on each secret the server reads, one assignment
# each, and on no other secret.
resource "azurerm_role_assignment" "chug" {
  for_each = local.chug_reads

  scope                = azapi_resource.chug_secret[each.key].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.chug.principal_id
  principal_type       = "ServicePrincipal"
}

# External Secrets reads four of these and no other, each by its own
# assignment: the database password, for the Job in `postgres-setup` that
# gives it to the role; the build's deploy key, for the fetch in
# `chug-build`; the server's configuration, for the server in `chug`; and the
# Discord webhook's address, for Alertmanager in `monitoring`.
resource "azurerm_role_assignment" "external_secrets_chug" {
  scope                = azapi_resource.chug_secret["chug-database-password"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "external_secrets_chug_source" {
  scope                = azapi_resource.chug_secret["chug-source-identity"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "external_secrets_chug_server_config" {
  scope                = azapi_resource.chug_secret["chug-server-config"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "external_secrets_chug_alert_discord" {
  scope                = azapi_resource.chug_secret["chug-alert-discord"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.workload["external-secrets"].principal_id
  principal_type       = "ServicePrincipal"
}

# The identity the orchestrator's build pushes as, federated with the service
# account `builder` in the namespace `chug-build` and nothing else
# (cluster/aks/chug-build/).
resource "azurerm_user_assigned_identity" "chug_builder" {
  name                = "${local.name}-chug-builder"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tags                = merge(local.tags, { app = "chug" })
}

resource "azurerm_federated_identity_credential" "chug_builder" {
  name                      = "chug-build-builder"
  user_assigned_identity_id = azurerm_user_assigned_identity.chug_builder.id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject                   = "system:serviceaccount:chug-build:builder"
}

# Container Registry Repository Writer on the shared registry, on the
# repositories under `chug/` and no other, in the shape registry.tf gives its
# grants: every action the role grants, as Azure defines the role, is allowed
# only on those repositories.
resource "azurerm_role_assignment" "chug_registry_push" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "Container Registry Repository Writer"
  principal_id         = azurerm_user_assigned_identity.chug_builder.principal_id
  principal_type       = "ServicePrincipal"
  description          = "write on chug/ (chug.tf)"

  condition_version = "2.0"
  condition = join("\n", [
    "(",
    " (",
    join("\n  AND\n", [for action in sort(data.azurerm_role_definition.registry["write"].permissions[0].data_actions) : "  !(ActionMatches{'${action}'})"]),
    " )",
    " OR",
    " (",
    "  @Request[Microsoft.ContainerRegistry/registries/repositories:name] StringStartsWithIgnoreCase 'chug/'",
    " )",
    ")",
  ])

  lifecycle {
    precondition {
      condition     = length(data.azurerm_role_definition.registry["write"].permissions[0].actions) == 0
      error_message = "Container Registry Repository Writer grants control-plane actions, which a repository condition does not reach."
    }
  }
}

output "chug_builder_client_id" {
  description = "The client ID the orchestrator's build in chug-build pushes as."
  value       = azurerm_user_assigned_identity.chug_builder.client_id
}

output "chug_client_id" {
  description = "The client ID the orchestrator at chug.chug.gy signs in with."
  value       = azurerm_user_assigned_identity.chug.client_id
}

# The orchestrator's project files: the screenshots and logs a ticket
# carries, each named by its sha256, in one private container. Clients
# outside the cluster put and get them directly, by URLs the server signs for
# minutes with a user delegation key: chug on a person's machine, the
# runners, and the browser showing the console. So, unlike the cluster's own
# account (storage.tf), its public endpoint admits any address. It still
# takes no shared key and serves nothing anonymously: every request carries
# such a signature or an Entra token.
resource "azurerm_storage_account" "chug" {
  name                     = "${replace(local.name, "-", "")}chug"
  resource_group_name      = azurerm_resource_group.main.name
  location                 = var.location
  account_kind             = "StorageV2"
  account_tier             = "Standard"
  account_replication_type = "ZRS"
  tags                     = merge(local.tags, { app = "chug" })

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  public_network_access_enabled   = true

  # A file deleted or overwritten, and a container deleted, can be brought
  # back for this many days. It covers a mistake, not the loss of the account.
  blob_properties {
    delete_retention_policy {
      days = 30
    }

    container_delete_retention_policy {
      days = 30
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_storage_container" "chug_files" {
  name                  = "files"
  storage_account_id    = azurerm_storage_account.chug.id
  container_access_type = "private"
}

# How long an agent's session is kept after it was last written. The server
# keeps sessions beside the files, under the prefix sessions/, and deletes
# none itself. A deleted session can still be brought back for the account's
# 30 days of soft delete, and is gone after them.
locals {
  chug_session_days = 14
}

resource "azurerm_storage_management_policy" "chug" {
  storage_account_id = azurerm_storage_account.chug.id

  rule {
    name    = "delete-old-sessions"
    enabled = true

    filters {
      prefix_match = ["${azurerm_storage_container.chug_files.name}/sessions/"]
      blob_types   = ["blockBlob"]
    }

    actions {
      base_blob {
        delete_after_days_since_modification_greater_than = local.chug_session_days
      }
    }
  }
}

# The server reaches the account at a private endpoint in the cluster's blob
# zone (private-endpoints.tf). That zone is linked to the network and answers
# for every blob.core.windows.net name inside it, so an account without a
# record there does not resolve from the cluster at all.
resource "azurerm_private_endpoint" "chug_files" {
  name                = "${local.name}-chug-files"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  subnet_id           = azurerm_subnet.endpoints.id
  tags                = merge(local.tags, { app = "chug" })

  private_service_connection {
    name                           = "chug-files"
    private_connection_resource_id = azurerm_storage_account.chug.id
    subresource_names              = ["blob"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "chug-files"
    private_dns_zone_ids = [azurerm_private_dns_zone.endpoint["blob"].id]
  }
}

# Storage Blob Data Contributor on the files container alone, which reads a
# file's size and writes and reads its bytes; and Storage Blob Delegator on
# the account, which only asks for the user delegation keys the server signs
# its URLs with. A URL can grant no more than the identity holds.
resource "azurerm_role_assignment" "chug_files" {
  scope                = azurerm_storage_container.chug_files.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.chug.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "chug_files_delegator" {
  scope                = azurerm_storage_account.chug.id
  role_definition_name = "Storage Blob Delegator"
  principal_id         = azurerm_user_assigned_identity.chug.principal_id
  principal_type       = "ServicePrincipal"
}

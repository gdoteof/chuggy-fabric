output "resource_group" {
  description = "The resource group holding the environment's network and cluster."
  value       = azurerm_resource_group.main.name
}

output "cluster_name" {
  description = "The AKS cluster's name, for az aks get-credentials."
  value       = azurerm_kubernetes_cluster.main.name
}

output "oidc_issuer_url" {
  description = "The issuer workload identities federate with."
  value       = azurerm_kubernetes_cluster.main.oidc_issuer_url
}

output "postgres_subnet_id" {
  description = "The subnet delegated to the Postgres flexible server."
  value       = azurerm_subnet.postgres.id
}

output "postgres_private_dns_zone_id" {
  description = "The private DNS zone the Postgres server registers in."
  value       = azurerm_private_dns_zone.postgres.id
}

output "registry_login_server" {
  description = "The Container Registry's login server, which image references name."
  value       = azurerm_container_registry.main.login_server
}

output "registry_id" {
  description = "The Container Registry, for role assignments on it."
  value       = azurerm_container_registry.main.id
}

output "key_vault_uri" {
  description = "The Key Vault's address, which External Secrets reads from."
  value       = azurerm_key_vault.main.vault_uri
}

output "key_vault_id" {
  description = "The Key Vault, for role assignments on it or its secrets."
  value       = azurerm_key_vault.main.id
}

output "storage_blob_endpoint" {
  description = "The storage account's Blob endpoint."
  value       = azurerm_storage_account.main.primary_blob_endpoint
}

output "storage_account_name" {
  description = "The storage account's name."
  value       = azurerm_storage_account.main.name
}

output "loki_container" {
  description = "The Blob container Loki stores to."
  value       = azurerm_storage_container.loki.name
}

output "log_analytics_workspace_id" {
  description = "The Log Analytics workspace audit logs go to."
  value       = azurerm_log_analytics_workspace.main.id
}

output "postgres_fqdn" {
  description = "The Postgres server's host name, which resolves only inside the virtual network."
  value       = azurerm_postgresql_flexible_server.main.fqdn
}

output "postgres_admin_login" {
  description = "The Postgres administrator's login. Its password is the Key Vault secret postgres_admin_password_secret names."
  value       = azurerm_postgresql_flexible_server.main.administrator_login
}

output "postgres_admin_password_secret" {
  description = "The Key Vault secret holding the Postgres administrator's password."
  value       = azurerm_key_vault_secret.postgres_admin_password.name
}

output "subscription_id" {
  description = "The subscription, for clients that query it, such as the spend check."
  value       = data.azurerm_client_config.current.subscription_id
}

output "external_secrets_client_id" {
  description = "The client ID External Secrets Operator signs in with."
  value       = azurerm_user_assigned_identity.workload["external-secrets"].client_id
}

output "token_minter_client_id" {
  description = "The client ID the GitHub App token minter signs in with."
  value       = azurerm_user_assigned_identity.workload["token-minter"].client_id
}

output "loki_client_id" {
  description = "The client ID Loki signs in with."
  value       = azurerm_user_assigned_identity.workload["loki"].client_id
}

output "build_push_client_id" {
  description = "The client ID build pods push to the registry with."
  value       = azurerm_user_assigned_identity.workload["build-push"].client_id
}

output "spend_check_client_id" {
  description = "The client ID the milestone spend check signs in with."
  value       = azurerm_user_assigned_identity.workload["spend-check"].client_id
}

output "release_publish_client_id" {
  description = "The client ID the release pipelines push releases and chuggy's images with."
  value       = azurerm_user_assigned_identity.workload["release-publish"].client_id
}

output "registry_front_client_id" {
  description = "The client ID the read-only registry front for members' runners reads the registry with."
  value       = azurerm_user_assigned_identity.workload["registry-front"].client_id
}

output "logs_ingestion_endpoint" {
  description = "The data collection endpoint the cluster's workloads send records to Log Analytics through."
  value       = azurerm_monitor_data_collection_endpoint.main.logs_ingestion_endpoint
}

output "spend_check_rule_id" {
  description = "The immutable ID of the data collection rule the spend check's records go in by, as the ingestion API names it."
  value       = azurerm_monitor_data_collection_rule.spend_check.immutable_id
}

output "postgres_backup_client_id" {
  description = "The client ID the Postgres backup's report signs in with."
  value       = azurerm_user_assigned_identity.workload["postgres-backup"].client_id
}

output "postgres_backup_rule_id" {
  description = "The immutable ID of the data collection rule the Postgres backup's records go in by, as the ingestion API names it."
  value       = azurerm_monitor_data_collection_rule.postgres_backup.immutable_id
}

output "drift_rule_id" {
  description = "The immutable ID of the data collection rule the nightly drift checks' records go in by, as the ingestion API names it."
  value       = azurerm_monitor_data_collection_rule.drift.immutable_id
}

output "azure_applier_client_id" {
  description = "The client ID the run that applies infra/azure after a merge signs in with. The identity is the account layer's, not this one's."
  value       = local.azure_applier_client_id
}

output "cloudflare_planner_client_id" {
  description = "The client ID the nightly plan of infra/cloudflare signs in as. The identity is the account layer's, not this one's."
  value       = local.cloudflare_planner_client_id
}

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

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

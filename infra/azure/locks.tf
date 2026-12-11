# A delete lock on what holds state Terraform cannot make again: the cluster,
# whose deletion takes its node resource group and the retained volumes in
# it; the Postgres server; and the audit workspace. prevent_destroy stops a
# Terraform plan; a lock also stops the portal and the CLI. Lifting one is a
# change here.
#
# The Key Vault, the registry and the storage account have none, because a
# lock on a resource also forbids deleting a role assignment scoped to it or
# beneath it, so it would hold every grant on a secret, a repository or a
# container in place until the lock is lifted. Revoking access must not wait
# on that. The vault keeps deleted secrets for 90 days with purge protection,
# and a deleted storage account can be recovered for 14 days.
locals {
  locked = {
    cluster   = azurerm_kubernetes_cluster.main.id
    postgres  = azurerm_postgresql_flexible_server.main.id
    audit-log = azurerm_log_analytics_workspace.main.id
  }
}

resource "azurerm_management_lock" "delete" {
  for_each = local.locked

  name       = "do-not-delete"
  scope      = each.value
  lock_level = "CanNotDelete"
  notes      = "Holds state Terraform cannot make again. infra/azure/locks.tf in chuggy-fabric."
}

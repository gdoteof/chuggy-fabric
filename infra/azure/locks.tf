# A delete lock on what holds state Terraform cannot make again and that
# nothing is granted on: the Postgres server and the audit workspace; and the
# cluster's egress address, which Cloudflare tokens admit (aks.tf), and on
# which only the cluster's own identity is granted.
# prevent_destroy stops a Terraform plan; a lock also stops the portal and the
# CLI. Lifting one is a change here.
#
# A lock on a resource also forbids deleting anything beneath it, a role
# assignment included, so it would hold a grant in place until the lock is
# lifted, and revoking access must not wait on that. So there is none on the
# Key Vault, the registry or the storage account, whose secrets, repositories
# and container are granted one by one, nor on the cluster, which authorizes
# through Azure roles and rotates its node pools by deleting them. The vault
# keeps deleted secrets for 90 days with purge protection, and a deleted
# storage account can be recovered for 14 days.
#
# An Entra administrator on the Postgres server, if one is ever added, is a
# group: removing someone is then a change of membership, which the lock does
# not hold.
locals {
  locked = {
    postgres  = azurerm_postgresql_flexible_server.main.id
    audit-log = azurerm_log_analytics_workspace.main.id
    egress    = azurerm_public_ip.egress.id
  }
}

resource "azurerm_management_lock" "delete" {
  for_each = local.locked

  name       = "do-not-delete"
  scope      = each.value
  lock_level = "CanNotDelete"
  notes      = "Holds state Terraform cannot make again. infra/azure/locks.tf in chuggy-fabric."
}

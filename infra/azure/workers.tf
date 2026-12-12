# Hosted workers: chuggy's scheduler runs a project's work here when the
# project chose this cluster over its members' own runners. Worker images
# before 0.62 are amd64 alone and its offers are labelled amd64, so this pool
# is x86, which the scheduler selects by architecture. It scales to none
# between runs. It carries no taint, since the scheduler's pods tolerate
# none; the core pool is Arm, so an amd64-only pod lands nowhere else.
resource "azurerm_kubernetes_cluster_node_pool" "worker_amd64" {
  name                  = "workeramd64"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.main.id
  vm_size               = var.worker_amd64_vm_size
  zones                 = length(var.worker_amd64_zones) == 0 ? null : var.worker_amd64_zones
  vnet_subnet_id        = azurerm_subnet.nodes.id
  mode                  = "User"
  tags                  = local.tags

  auto_scaling_enabled = true
  min_count            = 0
  max_count            = var.worker_max_count

  # Each worker may write 20GiB of its own (CHUG_SCHEDULER_WORKER_RESOURCES),
  # beside the worker image's layers.
  os_disk_size_gb = 128

  node_labels = { "chuggy.dev/node-role" = "worker" }

  upgrade_settings {
    max_surge = "10%"
  }
}

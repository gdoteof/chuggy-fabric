# Hosted workers: chuggy's scheduler runs a project's work here when the
# project chose this cluster over its members' own runners. A worker runs
# code an agent wrote, so no workload but the per-node DaemonSets shares its
# node: the pool is tainted, and of the cluster's workloads only worker and
# session pods carry the toleration, which an admission policy in AKS's
# chuggy layer adds to them in `chuggy-work` along with a selector for this
# pool's label. The pool is x86 because worker images before 0.62 are amd64 alone.
# It scales to none between runs.
resource "azurerm_kubernetes_cluster_node_pool" "worker_amd64" {
  name = "workeramd64"
  # A change of size or disk is made by moving to a pool of this name and
  # back, which is nothing to move while the pool has no node.
  temporary_name_for_rotation = "workerrotate"
  kubernetes_cluster_id       = azurerm_kubernetes_cluster.main.id
  vm_size                     = var.worker_amd64_vm_size
  zones                       = length(var.worker_amd64_zones) == 0 ? null : var.worker_amd64_zones
  vnet_subnet_id              = azurerm_subnet.nodes.id
  mode                        = "User"
  tags                        = local.tags

  auto_scaling_enabled = true
  min_count            = 0
  max_count            = var.worker_max_count

  # A worker pod asks for 24GiB of the node's disk, 20GiB for itself and 4GiB
  # for its Postgres sidecar (CHUG_SCHEDULER_WORKER_RESOURCES), and image
  # layers come on top: four workers fill about what this leaves free.
  os_disk_size_gb = 128

  node_labels = { "chuggy.dev/node-role" = "worker" }
  node_taints = ["chuggy.dev/node-role=worker:NoSchedule"]

  upgrade_settings {
    max_surge = "10%"
  }
}

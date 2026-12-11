# Build nodes, one pool per architecture, so each half of a two-platform
# image is built natively. Both scale to none between builds. The label and
# taint are the ones gtr's build runs already select and tolerate, so only
# build pods land here.
locals {
  builder_label = { "chuggy.dev/node-role" = "builder" }
  builder_taint = ["chuggy.dev/node-role=builder:NoSchedule"]

  builders = {
    buildarm64 = {
      vm_size = var.builder_arm64_vm_size
      zones   = var.builder_arm64_zones
    }
    buildamd64 = {
      vm_size = var.builder_amd64_vm_size
      zones   = var.builder_amd64_zones
    }
  }
}

resource "azurerm_kubernetes_cluster_node_pool" "builder" {
  for_each = local.builders

  name                  = each.key
  kubernetes_cluster_id = azurerm_kubernetes_cluster.main.id
  vm_size               = each.value.vm_size
  zones                 = length(each.value.zones) == 0 ? null : each.value.zones
  vnet_subnet_id        = azurerm_subnet.nodes.id
  mode                  = "User"
  tags                  = local.tags

  auto_scaling_enabled = true
  min_count            = 0
  max_count            = var.builder_max_count

  # Image layers and BuildKit's cache live on the node's disk.
  os_disk_size_gb = 128

  node_labels = local.builder_label
  node_taints = local.builder_taint

  upgrade_settings {
    max_surge = "10%"
  }
}

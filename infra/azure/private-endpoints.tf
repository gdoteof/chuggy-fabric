# The cluster reaches the Key Vault, the registry and Blob storage at private
# addresses in this network, never across the internet. Each service's
# public endpoint then admits nothing but operators' addresses (account.tf),
# so a workload identity's stolen token is no use from anywhere else. An Azure
# role that may change these rules through Resource Manager, which is not
# restricted, can still open them, and the activity log records it.
#
# Each private DNS zone is linked to the network, so a name such as
# chuggy-production-kv.vault.azure.net resolves, inside it, through the
# privatelink zone to the endpoint's address. Outside it, the same name
# resolves to the public endpoint as before.
resource "azurerm_subnet" "endpoints" {
  name                 = "endpoints"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = [cidrsubnet(var.address_space, 8, 9)]
}

locals {
  private_endpoints = {
    vault = {
      resource_id = azurerm_key_vault.main.id
      subresource = "vault"
      zone        = "privatelink.vaultcore.azure.net"
    }
    registry = {
      resource_id = azurerm_container_registry.main.id
      subresource = "registry"
      zone        = "privatelink.azurecr.io"
    }
    blob = {
      resource_id = azurerm_storage_account.main.id
      subresource = "blob"
      zone        = "privatelink.blob.core.windows.net"
    }
  }
}

resource "azurerm_private_dns_zone" "endpoint" {
  for_each = local.private_endpoints

  name                = each.value.zone
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "endpoint" {
  for_each = local.private_endpoints

  name                  = local.name
  resource_group_name   = azurerm_resource_group.main.name
  private_dns_zone_name = azurerm_private_dns_zone.endpoint[each.key].name
  virtual_network_id    = azurerm_virtual_network.main.id
  tags                  = local.tags
}

resource "azurerm_private_endpoint" "main" {
  for_each = local.private_endpoints

  name                = "${local.name}-${each.key}"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  subnet_id           = azurerm_subnet.endpoints.id
  tags                = local.tags

  private_service_connection {
    name                           = each.key
    private_connection_resource_id = each.value.resource_id
    subresource_names              = [each.value.subresource]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = each.key
    private_dns_zone_ids = [azurerm_private_dns_zone.endpoint[each.key].id]
  }
}

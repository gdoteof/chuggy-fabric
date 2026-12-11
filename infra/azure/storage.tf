# Object storage for the cluster: Loki's chunks and index. Clients sign in
# through Entra; the account accepts no shared key and serves nothing
# anonymously.
resource "azurerm_storage_account" "main" {
  name                     = replace(local.name, "-", "")
  resource_group_name      = azurerm_resource_group.main.name
  location                 = var.location
  account_kind             = "StorageV2"
  account_tier             = "Standard"
  account_replication_type = "ZRS"
  tags                     = local.tags

  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_storage_container" "loki" {
  name                  = "loki"
  storage_account_id    = azurerm_storage_account.main.id
  container_access_type = "private"
}

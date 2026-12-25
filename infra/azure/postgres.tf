# chuggy's and Ory's databases. Reached only from inside the virtual network,
# through the subnet delegated to it in network.tf; it has no public address.
resource "azurerm_postgresql_flexible_server" "main" {
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  version             = var.postgres_version
  sku_name            = var.postgres_sku
  zone                = var.postgres_zone
  tags                = local.tags

  storage_mb        = var.postgres_storage_mb
  auto_grow_enabled = true

  backup_retention_days        = var.postgres_backup_retention_days
  geo_redundant_backup_enabled = false

  delegated_subnet_id           = azurerm_subnet.postgres.id
  private_dns_zone_id           = azurerm_private_dns_zone.postgres.id
  public_network_access_enabled = false

  # The administrator's password is in the Key Vault secret below, where the
  # setup jobs read it, and never here: a value given here is kept in state.
  administrator_login = "chuggyadmin"

  authentication {
    password_auth_enabled         = true
    active_directory_auth_enabled = true
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  dynamic "high_availability" {
    for_each = var.postgres_standby_zone == null ? [] : [var.postgres_standby_zone]

    content {
      mode                      = "ZoneRedundant"
      standby_availability_zone = high_availability.value
    }
  }

  # Sunday, 10:00 UTC, inside the cluster's own maintenance window.
  maintenance_window {
    day_of_week  = 0
    start_hour   = 10
    start_minute = 0
  }

  lifecycle {
    prevent_destroy = true
  }

  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]
}

# Azure allows only the extensions named here. Ory's migrations make three
# (cluster/apps/ory-namespace.yaml); pgaudit is the audit log below.
resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  name      = "azure.extensions"
  server_id = azurerm_postgresql_flexible_server.main.id
  value     = "BTREE_GIN,PG_TRGM,PGAUDIT,UUID-OSSP"
}

# pgaudit, loaded beside Azure's defaults. Changing this restarts the server.
resource "azurerm_postgresql_flexible_server_configuration" "preload" {
  name      = "shared_preload_libraries"
  server_id = azurerm_postgresql_flexible_server.main.id
  value     = "pg_cron,pg_stat_statements,pgaudit"
}

# Who changed the schema and who changed a role or grant, in the server's
# log and so in Log Analytics. Reads and writes of rows are not logged.
resource "azurerm_postgresql_flexible_server_configuration" "audit" {
  name      = "pgaudit.log"
  server_id = azurerm_postgresql_flexible_server.main.id
  value     = "ddl,role"

  depends_on = [azurerm_postgresql_flexible_server_configuration.preload]
}

# Passwords are checked by SCRAM alone; md5 is refused.
resource "azurerm_postgresql_flexible_server_configuration" "password_methods" {
  name      = "azure.accepted_password_auth_method"
  server_id = azurerm_postgresql_flexible_server.main.id
  value     = "scram-sha-256"
}

# The administrator's password, declared without its value as chug.tf declares
# its secrets: an operator gives it, to the server and to the vault.
resource "azapi_resource" "postgres_admin_password" {
  type      = "Microsoft.KeyVault/vaults/secrets@2023-07-01"
  name      = "postgres-admin-password"
  parent_id = azurerm_key_vault.main.id
  body      = { properties = {} }

  lifecycle {
    ignore_changes = all
  }
}

import {
  to = azapi_resource.postgres_admin_password
  id = "${azurerm_key_vault.main.id}/secrets/postgres-admin-password"
}

import {
  to = azurerm_postgresql_flexible_server.main
  id = "${azurerm_resource_group.main.id}/providers/Microsoft.DBforPostgreSQL/flexibleServers/${local.name}"
}

# Forgotten and not destroyed: the state that held the value is what goes.
removed {
  from = random_password.postgres_admin

  lifecycle {
    destroy = false
  }
}

removed {
  from = azurerm_key_vault_secret.postgres_admin_password

  lifecycle {
    destroy = false
  }
}

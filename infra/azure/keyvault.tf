# Every secret the cluster's workloads read. What may read or write a secret is
# an Azure role assignment: superadmins hold Key Vault Secrets Officer over the
# subscription from the account layer, and each workload identity is granted
# only the secrets it reads, beside that identity.
#
# Its name is not local.name, which a deleted vault holds under purge
# protection until 2027-03-11, and a vault's name is global.
resource "azurerm_key_vault" "main" {
  name                = "${local.name}-kv"
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"
  tags                = local.tags

  rbac_authorization_enabled = true
  purge_protection_enabled   = true
  soft_delete_retention_days = 90

  # The cluster reads it through its private endpoint (private-endpoints.tf),
  # which this does not restrict. The public endpoint admits operators'
  # addresses alone, and no Azure service by exception.
  network_acls {
    default_action = "Deny"
    bypass         = "None"
    ip_rules       = local.operator_ip_ranges
  }

  lifecycle {
    prevent_destroy = true
  }
}

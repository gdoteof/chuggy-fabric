# Mail the cluster sends, such as the milestone spend check's alerts, goes
# through Azure Communication Services as a workload identity: there is no
# SMTP password to store or rotate. The domain is one Azure manages, so the
# sender is DoNotReply at an azurecomm.net address and no DNS is ours to keep.
# Azure holds such a domain to 5 messages a minute and 10 an hour across the
# subscription, which alerts are far under.
resource "azurerm_email_communication_service" "main" {
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  data_location       = "United States"
  tags                = local.tags
}

resource "azurerm_email_communication_service_domain" "azure_managed" {
  name              = "AzureManagedDomain"
  email_service_id  = azurerm_email_communication_service.main.id
  domain_management = "AzureManaged"
  tags              = local.tags
}

resource "azurerm_communication_service" "main" {
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  data_location       = "United States"
  tags                = local.tags
}

resource "azurerm_communication_service_email_domain_association" "main" {
  communication_service_id = azurerm_communication_service.main.id
  email_service_domain_id  = azurerm_email_communication_service_domain.azure_managed.id
}

# Sending mail through the one Communication Services resource. Azure defines
# no data action for it: a send is authorized on these management actions,
# the ones Microsoft's SMTP custom role names. Write also lets the holder
# change that resource's own settings, such as which domains it links; it
# reaches no key, no other resource and no other channel.
resource "azurerm_role_definition" "email_sender" {
  name        = "${local.name} email sender"
  scope       = azurerm_communication_service.main.id
  description = "Sends email through one Communication Services resource, and nothing else."

  permissions {
    actions = [
      "Microsoft.Communication/CommunicationServices/Read",
      "Microsoft.Communication/CommunicationServices/Write",
      "Microsoft.Communication/EmailServices/write",
    ]
  }

  assignable_scopes = [azurerm_communication_service.main.id]
}

locals {
  email_senders = toset(["spend-check"])
}

resource "azurerm_role_assignment" "email_sender" {
  for_each = local.email_senders

  scope              = azurerm_communication_service.main.id
  role_definition_id = azurerm_role_definition.email_sender.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.workload[each.key].principal_id
  principal_type     = "ServicePrincipal"
}

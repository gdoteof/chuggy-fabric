# The company account's tokens: chug.gy, its tunnel, chuggy's mail, and the
# Postgres backup's R2 bucket (README.md, "The company account").
# Its token administrator sees that one account alone, so the account is named
# in no file here, neither its ID nor its name. The tokens it imports were made
# before they were governed here, so each is imported by its ID.
#
# IT HOLDS THE POSTGRES BACKUP'S BUCKET, AND NO TOKEN IN IT WRITES R2 BUT BY
# OBJECT. Workers R2 Storage Write is every bucket's settings, the backup
# bucket's lock among them, so a token holding it could lift the lock and let
# the backups be deleted; any other `Workers R2 ... Write` is no more a
# token's here. tests/cloudflare-tokens.py refuses one declared here, and
# every plan lists the account's tokens, those made outside Terraform
# included, into company_r2_writers; a precondition on postgres-backup.tf's
# token refuses the plan while it names any.

data "cloudflare_accounts" "company" {
  provider = cloudflare.company
}

data "cloudflare_account_api_token_permission_groups_list" "company" {
  provider   = cloudflare.company
  account_id = local.company_account_id
}

data "cloudflare_account_tokens" "company" {
  provider   = cloudflare.company
  account_id = local.company_account_id
}

locals {
  company_account_id = one(data.cloudflare_accounts.company.result[*].id)
  company_permission_groups = merge([
    for group in data.cloudflare_account_api_token_permission_groups_list.company.result :
    { for scope in group.scopes : "${scope}/${group.name}" => group.id }
  ]...)

  # The company account's tokens that may write R2 beyond a bucket's objects,
  # by name.
  company_r2_writers = sort([
    for token in data.cloudflare_account_tokens.company.result : token.name
    if anytrue([
      for policy in token.policies : policy.effect == "allow" && anytrue([
        for group in policy.permission_groups :
        startswith(group.name, "Workers R2 ") && endswith(group.name, " Write") && group.name != "Workers R2 Storage Bucket Item Write"
      ])
    ])
  ])

  # In the order the provider reads them on import, by ascending group ID, so
  # that a plan shows only what changes.
  company_claude_sessions = {
    "com.cloudflare.api.account" = [
      "Tag Write",
      "Cloudflare One Connector: cloudflared Write",
      "Field Extractors Write",
      "D1 Write",
      "Magic Network Monitoring Config Write",
      "K2 Config Write",
      "Magic Transit Write",
      "DDoS Botnet Feed Write",
      "Trust and Safety Write",
      "Network Quality Write",
      "Disable ESC Write",
      "Observability Write",
      "Access: Apps and Policies Write",
      "Select Configuration Write",
      "Cloudchamber Write",
      "Workers Observability Telemetry Write",
      "Access: Mutual TLS Certificates Write",
      "URL Scanner Write",
      "IP Prefixes: BGP On Demand Write",
      "Workers CI Write",
      "Account Rule Lists Write",
      "MoQ Write",
      "Access: Device Posture Write",
      "Cloud Workload Security Write",
      "Queues Write",
      "AI Search Write",
      "Custom Dashboards Write",
      "Load Balancers Account Write",
      "HTTP Applications Write",
      "Websearch Write",
      "Access: Custom Pages Write",
      "Magic Firewall Packet Captures - Write PCAPs API",
      "OAuth Client Write",
      "Flagship Write",
      "Access: SAML Certificates Write",
      "Access: Identity Providers Write",
      "Account Rulesets Write",
      "Agent Memory Write",
      "Cloudflare One Connector: WARP Write",
      "DNS View Write",
      "Email Sending Write",
      "Account API Gateway",
      "Images Write",
      "Rule Policies Write",
      "Vectorize Write",
      "Cloudforce One Write",
      "AI Gateway Write",
      "Access: Policy Test Write",
      "Account Custom Asset Write",
      "Address Maps Write",
      "Stream Write",
      "Hyperdrive Write",
      "Turnstile Sites Write",
      "Fraud Events Write",
      "L4 DDoS Managed Ruleset Write",
      "Constellation Write",
      "Billing Read",
      "DLS: Write",
      "Auto Rag Write",
      "Workers Observability Write",
      "IOT Write",
      "Account Security Insights Partner Integrations Write",
      "Account Custom Pages Write",
      "Magic Firewall Write",
      "Pages Write",
      "Pubsub Configuration Write",
      "Intel Write",
      "IP Prefixes: Write",
      "Cloudflare DEX Write",
      "Logs Write",
      "Cloudflare CDS Compute Account Write",
      "Zero Trust: Seats Write",
      "Magic WAN Write",
      "Access: Service Tokens Write",
      "Cloud Email Security: Write",
      "Account Firewall Access Rules Write",
      "Cloudflare One Connectors Write",
      "Mass URL Redirects Write",
      "Access: Apps Write",
      "Secrets Store Write",
      "Browser Run Write",
      "Transform Rules Write",
      "Access: Organizations Write",
      "Zero Trust Write",
      "Delta Write",
      "Calls Write",
      "Email Routing Suppressions Write",
      "CASB Write",
      "Account Custom Error Rules Write",
      "Workers AI Write",
      "Access: SCIM Population Write",
      "Workers Containers Write",
      "Access: Organizations, Identity Providers, and Groups Write",
      "Cloudflare Tunnel Write",
      "Account Settings Read",
      "Notifications Write",
      "Trust API Assessments Write",
      "Fraud Feedback Write",
      "China Network Steering Write",
      "Integration Write",
      "CF Agents Write",
      "Zero Trust Resilience Write",
      "Account WAF Write",
      "Account Security Center Insights Write",
      "Load Balancing: Monitors and Pools Write",
      "Access: SSH Auditing Write",
      "Access: Tags Write",
      "Access: Users Write",
      "DDoS Protection Write",
      "DNS Firewall Write",
      "Account: SSL and Certificates Write",
      "MCP Portals Write",
      "Account DNS Settings Write",
      "Switchboard Write",
      "Workers Scripts Write",
      "Cloudflare One Networks Write",
      "Pipelines Write",
      "Email Routing Addresses Write",
      "Access: Keys Write",
      "Agents Gateway Write",
      "Access: Policies Write",
      "Account API Tokens Read",
      "Resource Library Write",
      "Access: Groups Write",
      "Workers KV Storage Write",
      "Artifacts Write",
    ]
    "com.cloudflare.api.account.zone" = [
      "Config Settings Write",
      "Apps Write",
      "Zone Transform Rules Write",
      "Managed headers Write",
      "AI Audit Write",
      "Bot Management Feedback Report Write",
      "Waiting Rooms Write",
      "Workers Routes Write",
      "Email Security DMARC Reports Write",
      "Zone Settings Write",
      "Bot Management Write",
      "Logs Write",
      "Firewall Services Write",
      "DNS Write",
      "Precursor Write",
      "Response Compression Write",
      "Firewall for AI Write",
      "Payments Gateway Write",
      "Web3 Hostnames Write",
      "Fraud Detection Write",
      "Zone Observability Write",
      "Load Balancers Write",
      "Dynamic URL Redirects Write",
      "Email Routing Rules Write",
      "Zone Security Center Insights Write",
      "Page Shield Write",
      "Hostname Bindings Write",
      "Sanitize Write",
      "Disable ESC Write",
      "Access: Apps and Policies Write",
      "Cache Settings Write",
      "Origin Write",
      "Custom Errors Write",
      "HTTP DDoS Managed Ruleset Write",
      "SSL and Certificates Write",
      "Custom Pages Write",
      "Zone DNS Settings Write",
      "Zone Versioning Write",
      "Zaraz Admin",
      "Snippets Write",
      "Health Checks Write",
      "Cache Purge",
      "Zone Write",
      "Cloud Connector Write",
      "Page Rules Write",
      "Domain API Gateway",
      "Zone Custom Asset Write",
      "Zone WAF Write",
    ]
  }
}

# The token Claude sessions on an operator's machine work with in the company
# account: every account and zone permission there but Account API Tokens,
# Account Settings and Billing, which it may only read, SCIM and SSO, and any
# R2 that writes. It was made in the dashboard. Workers R2 Storage Write is
# every bucket's settings, the backup bucket's lock among them, which no token
# a session holds may lift, and Workers R2 Data Catalog Write is no more a
# session's; tests/cloudflare-tokens.py holds that no token in this account
# holds either.
# It admits the operators' addresses alone, so applying here after one changes
# admits the new one.
import {
  to = cloudflare_account_token.company_claude_sessions
  id = "${local.company_account_id}/28455d902289b0004cec875b68650e23"
}

resource "cloudflare_account_token" "company_claude_sessions" {
  provider   = cloudflare.company
  account_id = local.company_account_id
  name       = "claude-sessions"
  expires_on = "2027-12-19T04:59:59Z"

  policies = [
    {
      effect            = "allow"
      permission_groups = [for name in local.company_claude_sessions["com.cloudflare.api.account"] : { id = local.company_permission_groups["com.cloudflare.api.account/${name}"] }]
      resources = jsonencode({
        "com.cloudflare.api.account.${local.company_account_id}" = "*"
      })
    },
    {
      effect            = "allow"
      permission_groups = [for name in local.company_claude_sessions["com.cloudflare.api.account.zone"] : { id = local.company_permission_groups["com.cloudflare.api.account.zone/${name}"] }]
      resources = jsonencode({
        "com.cloudflare.api.account.${local.company_account_id}" = { "com.cloudflare.api.account.zone.*" = "*" }
      })
    },
  ]

  condition = {
    request_ip = {
      in = local.operator_ip_ranges
    }
  }
}

# Kratos's courier signs in to Cloudflare's SMTP relay with this token's value
# to send every sign-in mail. It never expires, as a lapsed one would stop
# those mails without a word. Its value is the Key Vault's
# kratos-courier-smtp-token and is not in this state: an update in place keeps
# it.
import {
  to = cloudflare_account_token.kratos_courier
  id = "${local.company_account_id}/b2874c3e0776737f5648cbf672ec54ac"
}

resource "cloudflare_account_token" "kratos_courier" {
  provider   = cloudflare.company
  account_id = local.company_account_id
  name       = "kratos-courier"

  policies = [{
    effect            = "allow"
    permission_groups = [{ id = local.company_permission_groups["com.cloudflare.api.account/Email Sending Write"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.${local.company_account_id}" = "*"
    })
  }]

  condition = {
    request_ip = {
      in = concat(["${data.azurerm_public_ip.egress.ip_address}/32"], local.operator_ip_ranges)
    }
  }
}

# The company_dns provider writes chug.gy's records with this token's value
# (README.md, "The company account's DNS"). It is DNS Write on chug.gy alone,
# which the company administrator does not hold, and it was made in the
# dashboard. It admits the operators' addresses alone, as nothing in the
# cluster uses it, so after one changes, applying here admits the new one, the
# targeted apply first (README.md, "When an operator's address changes"). Its
# value is the Key Vault's cloudflare-token-company-dns and is not in this
# state: an update in place keeps it.
import {
  to = cloudflare_account_token.company_dns
  id = "${local.company_account_id}/ca70929eb9eaa29601b3f5e7ce5cf013"
}

resource "cloudflare_account_token" "company_dns" {
  provider   = cloudflare.company
  account_id = local.company_account_id
  name       = "terraform-chug-gy-dns"
  expires_on = "2027-12-22T04:59:59Z"

  policies = [{
    effect            = "allow"
    permission_groups = [{ id = local.company_permission_groups["com.cloudflare.api.account.zone/DNS Write"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.zone.${var.company_zones["chug.gy"]}" = "*"
    })
  }]

  condition = {
    request_ip = {
      in = local.operator_ip_ranges
    }
  }
}

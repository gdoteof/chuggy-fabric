# Cloudflare tokens

The Cloudflare API tokens chuggy's workloads use, each scoped to what it does
and declared here, so a plan shows what a token may do before it exists. Each
token's credential goes from Cloudflare into infra/azure's Key Vault in the
same apply, and nobody reads it on the way.

| Token | May | From | Into the Key Vault as |
|---|---|---|---|
| `chuggy-postgres-backup` | Object Read & Write on the R2 bucket `chuggy-postgres-backups` | the cluster's egress address alone | `postgres-backup-r2-endpoint`, `-access-key-id`, `-secret-access-key` |

A token restricted to the egress address is of no use anywhere else: R2
refuses it, S3 API included. A token is rotated with
`terraform apply -replace=cloudflare_account_token.<name>`; External Secrets
picks up the new credential within its refresh.

## The token administrator

Terraform signs in to Cloudflare with one account-owned token, made once in
the dashboard and held in the Key Vault as `cloudflare-token-admin`:

- **Account API Tokens Write** on the Chuggy account, and nothing else. A
  token that may make tokens may make one with any permission on the
  account, so it is as much as the account itself, and it is bounded instead:
- **only from the operators' addresses** (`operator_ip_ranges` in the Azure
  account layer) **and the cluster's egress address**, the addresses the AKS
  API admits. The cluster's is there so that the filter can always be
  changed: an operator's address is dynamic, and a token that no longer
  admits it would otherwise need the dashboard. No workload in the cluster
  can read the token, so admitting the cluster's address lets in no one who
  does not already hold it;
- **read from the Key Vault alone**, which records every read in Log
  Analytics (`AuditEvent`); Cloudflare's audit log records every token it
  makes or changes.

It expires 2027-12-11. Its value is rolled, and its expiry moved, by the API
with the token itself; the dashboard is needed again only if it is lost or
expires. It is not in this Terraform: a token cannot be made by itself, and a
plan that changed it could lock it out.

## When an operator's address changes

Apply the account layer and infra/azure with the new address, as the account
layer's README says (Azure Resource Manager admits any address, and
infra/azure's README has the commands that admit a new one before then),
and then:

    ./admit-operators.sh

It sets the filter to the addresses the AKS API admits, sending the request
from a pod in the cluster (`admit-operators.py`), which the filter admits
whatever the operator's address. The token goes to the pod on its standard
input and is in no pod spec, argument or file.

## Running it

From this directory, signed in as for infra/azure:

    export ARM_TENANT_ID=$(az account show --query tenantId --output tsv)
    export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
    export CLOUDFLARE_API_TOKEN=$(az keyvault secret show --vault-name chuggy-production \
      --name cloudflare-token-admin --query value --output tsv)
    terraform init -backend-config=environments/production.backend.hcl
    terraform plan -var-file=environments/production.tfvars -out=plan.tfplan

It reads infra/azure's Key Vault and egress address by name, so infra/azure
is applied first, and the account's ID is looked up by name, so it is in no
file here. infra/azure grants External Secrets read on each credential
(`external_secrets_reads`), once it exists.

The state, beside infra/azure's, holds each token's value, as infra/azure's
holds the Postgres administrator's password.

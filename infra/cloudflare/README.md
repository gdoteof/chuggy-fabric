# Cloudflare tokens

The Cloudflare API tokens chuggy's workloads use, each scoped to what it does.
The Chuggy account's are declared here, so a plan shows what a token may do
before it exists, and each one's credential goes from Cloudflare into
infra/azure's Key Vault in the same apply, and nobody reads it on the way. The
company account's are not declared here yet: they are made by that account's
token administrator, and the table says where each one's credential is.

| Token | May | From | Into the Key Vault as |
|---|---|---|---|
| `chuggy-postgres-backup` | Object Read & Write on the R2 bucket `chuggy-postgres-backups` | the cluster's egress address alone | `postgres-backup-r2-endpoint`, `-access-key-id`, `-secret-access-key` |
| `chuggy-hosting-api` | Workers Scripts, D1, Workers KV Storage and Queues Write, and Account Analytics Read, on the account; no zone and no R2 | the cluster's egress address alone | `chuggy-hosting-api-cloudflare-api-token` |
| `claude-sessions` | the account's Workers, D1, KV, DNS and zones, and no R2 | the operators' addresses alone | nowhere: made in the dashboard, held by Claude sessions on an operator's machine, and governed here since |
| `kratos-courier` | Email Sending Write on the company account | the operators' addresses and the cluster's egress address alone | `kratos-courier-smtp-token`: made through the company account's token administrator, not here |
| `chuggy-cutover` | Zone Read and DNS Write on chug.gy and vteng.io alone, and Dynamic URL Redirects Write and Analytics Read on vteng.io alone, in the second account; expires 2027-01-31 04:59 UTC | the operators' addresses alone | `cloudflare-token-cutover`, `cutover/cloudflare.py`'s `CLOUDFLARE_API_TOKEN` |

No token here may change an R2 bucket's settings, so none can lift the
backup bucket's lock; checked for Workers Admin, Workers Editor, Workers
Scripts Write and Account Settings Write with probe tokens. The token
administrator could make one that may, and a plan here would show it.

A token restricted to the egress address is of no use anywhere else: R2
refuses it, S3 API included. The egress address is infra/azure's
`chuggy-production-egress`, which neither a plan nor the portal may delete; a
change to the cluster's outbound addresses is applied here straight after,
or every request from the cluster is refused.

A token is rotated by making the new one before deleting the old, then
having External Secrets read the new credential at once rather than within
its hour:

    CLOUDFLARE_API_TOKEN=$(az keyvault secret show --vault-name chuggy-production-kv \
      --name cloudflare-token-admin --query value --output tsv) \
    TF_VAR_personal_token_admin=$(az keyvault secret show --vault-name chuggy-production-kv \
      --name cloudflare-token-admin-personal --query value --output tsv) \
      terraform apply -replace=cloudflare_account_token.postgres_backup \
      -var-file=environments/production.tfvars
    kubectl --context chuggy-production annotate --overwrite \
      clusterexternalsecret postgres-backup-r2 force-sync="$(date +%s)"

The annotation goes on the ClusterExternalSecret, which copies it to the
ExternalSecret it makes; one put on the ExternalSecret itself is removed. The
context is the one `az aks get-credentials` names for the AKS cluster
(infra/azure/README.md), so that the command reaches no other cluster.

## The token administrator

Terraform signs in to Cloudflare with one account-owned token, made once in
the dashboard, named `aks-cloudflare-admin` in Cloudflare (and so in its
audit log) and held in the Key Vault as `cloudflare-token-admin`:

- **Account API Tokens Write** on the Chuggy account, and nothing else. A
  token that may make tokens may make one with any permission on the
  account, so it is as much as the account itself, and it is bounded instead:
- **only from the operators' addresses** (`operator_ip_ranges` in the Azure
  account layer) **and the cluster's egress address**, the addresses the AKS
  API admits, never one wider than a /24. The cluster's is there so that the
  filter can always be changed: an operator's address is dynamic, and a token
  that no longer admits it would otherwise need the dashboard. No workload in
  the cluster can read the token, but a value that leaked from an operator's
  machine would work from any pod in the cluster as well as from an
  operator's address, builds included, which share the cluster's one
  outbound address;
- **read from the Key Vault alone**, which records every read in Log
  Analytics (`AuditEvent`); Cloudflare's audit log records every token it
  makes or changes.

It expires 2027-12-11, and so does its Key Vault secret. Its value is
rolled, and its expiry moved, by the API with the token itself, and the
secret's value and expiry with it; the dashboard is needed again only if it
is lost or expires, or if the cluster's egress address and every operator's
change at once. It is not in this Terraform: a token cannot be made by itself, and a
plan that changed it could lock it out.

## The second account

chug.gy and vteng.io, and both tunnels, are not in the Chuggy account but in
a second one, which the token administrator above cannot reach. That account
has its own administrator, made once in the dashboard and held in the Key
Vault as `cloudflare-token-admin-personal`, bounded as the first is: Account
API Tokens Write on that account alone, from the operators' addresses and the
cluster's egress address, and it and its secret expire 2027-12-11. It is
given to Terraform as `TF_VAR_personal_token_admin` (the `personal`
provider), as the first is given in the environment, so that no state holds
either. It sees the one account it administers, so that account is named in
no file here, its ID nor its name. It cannot read zones, so the zones a token
here may change are given by ID (`cutover_zones`). Only the names and the
IDs' form are checked here; an ID of the wrong zone shows when
`cloudflare.py` finds no zone.

`admit-operators.sh` sets both administrators' filters, so every plan here,
which reads through both, works again once it has run.

## When an operator's address changes

Apply the account layer and infra/azure with the new address, as the account
layer's README says (Azure Resource Manager admits any address, and
infra/azure's README has the commands that admit a new one before then),
and then:

    ./admit-operators.sh

It sets both administrators' filters to the addresses the AKS API admits,
sending the requests from pods in the cluster (`admit-operators.py`), which
the filters admit whatever the operator's address. It makes its own
kubeconfig from Azure and refuses to go on unless its server is the AKS
cluster's, so the tokens never go to another cluster whatever context is
active. Each token goes to its pod on its standard input and is in no pod
spec, argument or file. It refuses a range wider than a /24.

When it is the cluster's egress address that has changed, and this machine's
is still admitted, `./admit-operators.sh --from-here` sends the same request
from here.

Then apply this directory, which admits the new address to `claude-sessions`
(and, for a new egress address, to the backup's token).

## Running it

From this directory, signed in as for infra/azure. The token is given to each
command that needs it, and not left in the shell:

    export ARM_TENANT_ID=$(az account show --query tenantId --output tsv)
    export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
    terraform init -lockfile=readonly -backend-config=environments/production.backend.hcl
    CLOUDFLARE_API_TOKEN=$(az keyvault secret show --vault-name chuggy-production-kv \
      --name cloudflare-token-admin --query value --output tsv) \
    TF_VAR_personal_token_admin=$(az keyvault secret show --vault-name chuggy-production-kv \
      --name cloudflare-token-admin-personal --query value --output tsv) \
      terraform plan -var-file=environments/production.tfvars -out="$XDG_RUNTIME_DIR/plan.tfplan"

The plan file holds the second administrator's value, as every plan file
holds its variables: write it to a tmpfs such as `$XDG_RUNTIME_DIR` rather
than this directory, and delete it once it is applied or abandoned.

It reads infra/azure's Key Vault and egress address by name, so infra/azure
is applied first, and the account's ID is looked up by name, so it is in no
file here. infra/azure grants External Secrets read on each credential
(`external_secrets_reads`), once it exists.

The state, beside infra/azure's, holds each token's value, as infra/azure's
holds the Postgres administrator's password.

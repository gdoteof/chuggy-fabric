# Cloudflare tokens

The Cloudflare API tokens chuggy's workloads use, each scoped to what it does.
The Chuggy account's are declared here, so a plan shows what a token may do
before it exists, and each one's credential is put in infra/azure's Key Vault
by `roll-tokens.py`, after the apply that makes the token ([Rolling](#rolling)).
The company account's `claude-sessions`, `kratos-courier` and
`terraform-chug-gy-dns` were made before they were governed here, so each is
imported (below), and the table says where each one's credential is.

| Token | May | From | In the Key Vault as |
|---|---|---|---|
| `chuggy-postgres-backup` | Object Read & Write on the R2 bucket `chuggy-postgres-backups`, in the company account | the cluster's egress address alone | `postgres-backup-r2-endpoint`, `-access-key-id`, `-secret-access-key` |
| `chuggy-hosting-api` | Workers Scripts, D1, Workers KV Storage and Queues Write, and Workers R2 Storage Write and Account Analytics Read, on the account; no zone | the cluster's egress address alone | `chuggy-hosting-api-cloudflare-api-token` |
| `claude-sessions` | the account's Workers, D1, KV, R2, DNS and zones | the operators' addresses alone | nowhere: made in the dashboard, held by Claude sessions on an operator's machine, and governed here since |
| `kratos-courier` | Email Sending Write on the company account | the operators' addresses and the cluster's egress address alone | `kratos-courier-smtp-token`: made through the company account's token administrator, and governed here since |
| `claude-sessions` (company) | every account and zone permission in the company account but Account API Tokens, Account Settings and Billing, which it may only read, SCIM and SSO, and any R2 that writes | the operators' addresses alone | nowhere: made in the dashboard, held by Claude sessions on an operator's machine, and governed here since |
| `terraform-chug-gy-dns` | DNS Write on chug.gy alone, in the company account; expires 2027-12-22 04:59 UTC | the operators' addresses alone | `cloudflare-token-company-dns`, the `company_dns` provider's: made in the dashboard, and governed here since |
| `chuggy-reader`, one in each account here | the Read of each kind a plan here refreshes through an administrator, and nothing that writes: now Account API Tokens Read | the cluster's egress address alone | `cloudflare-token-readers`, one JSON object of all of them, read by the nightly plan |
| `chuggy-reader-dns` | DNS Read on chug.gy alone, in the company account | the cluster's egress address alone | `cloudflare-token-readers`, the `company_dns` provider's reader |
| `chuggy-cutover` | Zone Read, DNS Write, Dynamic URL Redirects Write and Analytics Read on vteng.io alone, in the second account; expires 2027-01-31 04:59 UTC | the operators' addresses alone | `cloudflare-token-cutover`, `cutover/cloudflare.py`'s `CLOUDFLARE_API_TOKEN` |

No token in the company account, which holds the backup bucket, may hold a
group named `Workers R2 ... Write` but Workers R2 Storage Bucket Item Write,
which is a bucket's objects alone, so none can lift the bucket's lock.
`tests/cloudflare-tokens.py` refuses one declared here, and every plan lists
the account's tokens, those made outside Terraform included, and refuses to
go on while one does, naming it. The remedy is to narrow or delete it, through
the company administrator, or here if it is declared here; `-target`, which
skips the check, is for an apply that cannot wait. That no other group reaches
a bucket's settings rests on the groups' names and descriptions and on the API
reference, which names no permission for a lock or a lifecycle; none was
probed by writing. The Chuggy account's tokens may write R2, since an app's
file store is a bucket there, and the backups are restored from the company
account's bucket; the Chuggy account's `chuggy-postgres-backups` holds nothing
that bucket lacks, until its lifecycle empties it.

A token restricted to the egress address is of no use anywhere else: R2
refuses it, S3 API included. The egress address is infra/azure's
`chuggy-production-egress`, which neither a plan nor the portal may delete; a
change to the cluster's outbound addresses is applied here straight after,
or every request from the cluster is refused.

## Rolling

A token's live value is in the Key Vault, and in what reads it from there,
alone. Terraform keeps the value it made a token with in its state, so a token
made here is rolled after the apply that makes or replaces it, and rotated the
same way, with no `-replace`:

    ./roll-tokens.py                    # every token made here
    ./roll-tokens.py postgres_backups   # one, as Terraform names it

**The order is apply, then roll, and never the other way.** The apply also
takes out of the state the vault secrets it once wrote (`secrets.tf`). While
they are still there, an apply would write a dead value over a rolled one, so
the script refuses a state that lists one.

For each token it asks Cloudflare for a new value, which refuses the old one
from then on, and writes the new one into the vault with the token's own
expiry. It then has External Secrets read it at once rather than within its
hour, and restarts the Hosting API, which reads its key only as it starts.
The four readers share one secret, so naming one rolls all four. It ends at
the first failure, naming what it rolled; a token it could not roll keeps its
value in the vault. Its header says the rest.

It runs signed in and initialised as in [Running it](#running-it), without the
providers' tokens, which it reads from the vault itself, from an operator's
address, with `kubectl`'s context `chuggy-production`, the one
`az aks get-credentials` names for the AKS cluster (infra/azure/README.md). Its
annotation goes on the ExternalSecret, the one the ClusterExternalSecret makes
in the namespace: one put on the ClusterExternalSecret is not copied to it.

A token added here is added to the script's tables, and its secret is made by
its first roll and declared in `secrets.tf` after, as the import of a secret
that is not there fails. `tests/roll-tokens.py` holds the tables to the tree.

**What a plan here reads from the vault** is one secret's value, that of
`postgres-backup-r2-endpoint`, which Terraform still writes and which is a URL.
The others are declared without a value and read through Azure Resource
Manager, which returns none. The nightly plan also reads
`cloudflare-token-readers`, to sign in ([The readers](#the-readers)). So its
identity, `cloudflare-planner`, needs those two secrets and no other.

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

vteng.io and the first tunnel are not in the Chuggy account but in a second
one, which the token administrator above cannot reach; chug.gy moved from it
to the company account (below), and the cutover token names vteng.io alone.
That account has its own administrator, made
once in the dashboard and held in the Key Vault as
`cloudflare-token-admin-personal`, bounded as the first is: Account
API Tokens Write on that account alone, from the operators' addresses and the
cluster's egress address, and it and its secret expire 2027-12-11. It is
given to Terraform as `TF_VAR_personal_token_admin` (the `personal`
provider), as the first is given in the environment, so that no state holds
either. It sees the one account it administers, so that account is named in
no file here, its ID nor its name. It cannot read zones, so the zone a token
here may change is given by ID (`cutover_zones`). Only the name and the
ID's form are checked here; an ID of the wrong zone shows when
`cloudflare.py` finds no zone.

## The company account

The company account holds chug.gy, its tunnel, chuggy's mail, and the
Postgres backup's R2 bucket. Its administrator, made once in the
dashboard and held in the Key Vault as `cloudflare-token-admin-company`, is
bounded as the others are: Account API Tokens Write on that account alone,
from the operators' addresses and the cluster's egress address, and it
expires 2027-12-20. It is given to Terraform as `TF_VAR_company_token_admin`
(the `company` provider), and it too sees the one account it administers, so
that account is named in no file here.

The tokens it imports, `claude-sessions`, `kratos-courier` and
`terraform-chug-gy-dns`, predate this Terraform, and `company.tf` imports
each by its ID; once imported, each is updated in place and keeps its value.
A token made outside Terraform, while still in no plan here, is listed by
every plan, which refuses to go on while it writes R2 (above).

`admit-operators.sh` sets the three administrators' filters, so a plan that
reads through them alone, the targeted one below among them, works again once
it has run; a whole plan also reads through `terraform-chug-gy-dns` (below).

## The company account's DNS

The company administrator holds no DNS right, so the records declared here
in the company account's chug.gy zone (`chug.tf`, `chug.chug.gy`, the
orchestrator's, and `identity.tf`, `identity.chug.gy`, the identity
service's, both through the door)
are written with a token made once in that account's dashboard and governed here
since (`company.tf`), `terraform-chug-gy-dns`:
DNS Write on chug.gy alone, from the operators' addresses and not the
cluster's egress address, since nothing in the cluster uses it, expiring
2027-12-22 04:59 UTC. It was imported, so its value is in no state. It is
the Key Vault secret `cloudflare-token-company-dns`, loaded with
`az keyvault secret set` and declared in infra/azure/chug.tf without its
value, and is given to Terraform as `TF_VAR_company_dns_token` (the
`company_dns` provider). It cannot list zones beyond its own, so the zone is
given by ID (`company_zones`), not `cutover_zones`'s, which is the second
account's chug.gy, and the company account's tunnel, which every proxied
chug.gy name points at, by its ID (`company_tunnel`). It is not an
administrator and `admit-operators.sh` does not set its filter; applying
here does (below). The nightly plan reads the zone with its reader,
`chuggy-reader-dns`, not with it.

## The backup bucket

The company account's `chuggy-postgres-backups`, its lock and lifecycle
(cluster/aks/postgres-backup/r2/) and the copies of the backups already made
are made by an operator with `backup-bucket.sh`, from main at a named commit;
its header says how, and which token does what. Each token it makes lasts an
hour and admits this machine's address alone, and is deleted when it exits,
whatever the path; `./backup-bucket.sh tidy` deletes one it could not.

They are not declared here. A plan could read them with Workers R2 Storage
Read, but changing them takes Workers R2 Storage Write in the account that
holds the backups, held by whoever applies for as long as the apply runs, and
no token there may hold it (above). A hand apply would make the same
exception `make` makes; an applier could hold no such token, so it could plan
a drift it could never apply. Declared, they would add only that drift, which
a check reading them with Storage Read shows as well.

## The readers

The nightly drift check plans this directory as the readers, not as the
administrators or `terraform-chug-gy-dns`, so it can make, change or roll no
token and write no record either. `readers.tf` makes one, `chuggy-reader`, in
each account a token administrator here signs in to, and one,
`chuggy-reader-dns`, for the `company_dns` provider, made through the company
administrator. `roll-tokens.py` writes the four into one Key Vault secret,
`cloudflare-token-readers`: a JSON object keyed by the environment name each
provider reads its token from. `readers.json` says which reader each name gets.
A provider added here adds its reader and its key there in one change, and
`tests/cloudflare-readers.py` refuses one without the others; what reads the
object changes with none of them. The nightly plan then fails until the change
is applied and the readers are rolled.

Each reader has one policy of Reads alone, an administrator's on its own
account and a zone's on its one zone, and is admitted from the cluster's
egress address alone; no token here may write tokens, which the same test
holds. The state the plan reads holds a token's live value only from the apply
that made it until the roll after it.

The lock holds each provider's linux_arm64 `h1:`, since the cluster's nodes
are Arm: the exception infra/azure/README.md describes.

## When an operator's address changes

Apply the account layer and infra/azure with the new address, as the account
layer's README says (Azure Resource Manager admits any address, and
infra/azure's README has the commands that admit a new one before then),
and then:

    ./admit-operators.sh

It sets the three administrators' filters to the addresses the AKS API admits,
sending the requests from pods in the cluster (`admit-operators.py`), which
the filters admit whatever the operator's address. It makes its own
kubeconfig from Azure and refuses to go on unless its server is the AKS
cluster's, so the tokens never go to another cluster whatever context is
active. Each token goes to its pod on its standard input and is in no pod
spec, argument or file. It refuses a range wider than a /24.

When it is the cluster's egress address that has changed, and this machine's
is still admitted, `./admit-operators.sh --from-here` sends the same request
from here.

Then apply this directory, which admits the new address to both
`claude-sessions` tokens, the Chuggy account's and the company's, to
`kratos-courier` and to `terraform-chug-gy-dns` (and, for a new egress
address, to `kratos-courier`, the backup's token, the Hosting API's token and
the readers, as well).

A plan here reads chug.gy's records through `terraform-chug-gy-dns`, so from
an address it does not yet admit, a plan of the whole directory fails, and
one with `-target=cloudflare_account_token.company_dns`, which reads through
the administrators alone, does not. That one is applied first, then the whole
directory.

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
    TF_VAR_company_token_admin=$(az keyvault secret show --vault-name chuggy-production-kv \
      --name cloudflare-token-admin-company --query value --output tsv) \
    TF_VAR_company_dns_token=$(az keyvault secret show --vault-name chuggy-production-kv \
      --name cloudflare-token-company-dns --query value --output tsv) \
      terraform plan -var-file=environments/production.tfvars -out="$XDG_RUNTIME_DIR/plan.tfplan"

The plan file holds the second and the company administrators' values and
the company DNS token's, as every plan file holds its variables: write it to a tmpfs such as
`$XDG_RUNTIME_DIR` rather than this directory, and delete it once it is
applied or abandoned.

It reads infra/azure's Key Vault and egress address by name, so infra/azure
is applied first, and the account's ID is looked up by name, so it is in no
file here. infra/azure grants External Secrets read on each credential
(`external_secrets_reads`), once it exists.

The state, beside infra/azure's, and a plan hold the value each token was made
with, which is live only from the apply that made it until the roll after it
([Rolling](#rolling)), and dead after. A refresh reads back the last four
characters of the live one and no more. An imported token's value is in
neither.

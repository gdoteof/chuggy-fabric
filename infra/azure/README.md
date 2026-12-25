# infra/azure

Terraform for the cloud environment on Azure: the network, the AKS cluster
that `cluster/` will run on, and the services beside it. One root module,
instantiated once per environment from `environments/<name>.tfvars` and
`environments/<name>.backend.hcl`. Only `production` exists.

The Azure account itself, meaning who administers it, its budget and the
storage account this module keeps state in, is outside this repository.

## Running it

Sign in as yourself, a superadmin of the account, then name the tenant and
subscription for Terraform from the CLI's own:

```sh
az login --tenant <tenant id>
export ARM_TENANT_ID=$(az account show --query tenantId -o tsv)
export ARM_SUBSCRIPTION_ID=$(az account show --query id -o tsv)

cd infra/azure
terraform init -lockfile=readonly -backend-config=environments/production.backend.hcl
terraform plan -var-file=environments/production.tfvars -out=production.tfplan
terraform apply production.tfplan
```

Nothing here names the tenant or subscription. A plan against any other
subscription fails while reading the state account (`providers.tf`) before
it proposes a change.

**Versions are exact.** `versions.tf`, here and in `infra/cloudflare`, names
one version of each provider, the one `.terraform.lock.hcl` holds with its
hashes, and a highest Terraform. `terraform init` installs those builds alone
and refuses one whose hash differs, and `-upgrade` cannot move them. An honest
newer CLI refuses to run; a tampered one would not, so a new Terraform binary
needs the same evidence as a provider build. Init with `-lockfile=readonly`:
otherwise a download writes into the lock every hash the registry's checksums
list, other platforms' included, so a lock that changes at an unchanged
version is refused in review. The exception is a `h1:` of a package whose
`zh:` the lock already records, such as the linux_arm64 lines `terraform
providers lock -platform=linux_arm64` adds at these versions, and the
darwin_arm64 lines: the applier (`cluster/aks/azure-apply`) runs on Arm
nodes, an operator may run a layer from an Apple silicon Mac, and Terraform
refuses a provider whose unpacked directory matches no `h1:`. No build is new, so no new
evidence is owed. An upgrade is one pull request that changes both files.
`tests/terraform-pins.py` refuses a `versions.tf` in any shape but one CLI
range and one exact version of each provider, anything else under
`infra/` that could change what a layer requires (an override, a `.tf.json`
file, a module, a provider no `versions.tf` names), and a lock that differs.

`terraform init` accepts a build signed by whatever key the registry serves
for it, HashiCorp's own providers included, so the lock takes a new build only
once its hashes match a record outside HashiCorp's publishing path, timed by
someone other than its author. For a partner's provider, such as Cloudflare's,
that is the SHA256SUMS on the publisher's own GitHub release. For HashiCorp's,
its SHA256SUMS and their signature (key `C874 011F 0AB4 0511 0D02 1055 3436
5D94 72D7 468F`) are that path, which the CI breach HashiCorp found on
2026-12-05 (HCSEC-2026-64) may have reached; HashiCorp reports no sign that the
key was used, but a signer sets a signature's date, and so does a commit's
author. While that bulletin is open, the record is the same version's lock in
an unrelated public repository, with a time GitHub recorded before the breach:
a pull request's merge or a push in the repository's activity. A version with
none is not taken.

The Terraform binary the applier runs is pinned in
`cluster/aks/azure-apply/fetch-terraform.py`: 1.9.8, by the SHA-256 of each
architecture's archive, with the two records it rests on in its header. It
moves under the same rule and stays inside `versions.tf`'s `required_version`.

**Work from an operator's address.** The AKS API, and the data planes of the
Key Vault, registry and storage account, admit only the addresses in the
account layer's `operator_ip_ranges`, which this reads from that layer's state
(`account.tf`). The account layer is applied first, and exports that list,
`operators_action_group_id`, `azure_applier_client_id`, the client ID of the
identity the run that applies this layer after a merge signs in as, and
`cloudflare_planner_client_id`, the one the nightly plan of `infra/cloudflare`
reads as; without them a plan here fails before proposing anything. The API also admits the cluster's own outbound address,
`chuggy-production-egress` (`aks.tf`), which its pods reach it from.

From anywhere else, the API refuses a token or kubeconfig, and a plan here
fails reading the data planes. This bounds stolen credentials, not Azure
roles: Azure Resource Manager is not restricted, so the portal and `az`
commands that manage resources still work, and whoever may write a resource's
network rules there can open them. The activity log records it. Run command,
which would run kubectl through Resource Manager from anywhere, is off.

A new address goes into the account layer's `operator_ip_ranges`, which is
applied, and then this layer. From an address not yet listed, this layer's
plan cannot run, so first open the data planes and the API to it through
Resource Manager, with `NEW` the address and `RANGES` the API's current
list (`az aks show ... --query apiServerAccessProfile.authorizedIpRanges`):

```sh
az keyvault network-rule add --name chuggy-production-kv --ip-address "$NEW/32"
az storage account network-rule add --resource-group chuggy-production \
  --account-name chuggyproduction --ip-address "$NEW"
az acr network-rule add --name chuggyproduction --ip-address "$NEW/32"
az aks update --resource-group chuggy-production --name chuggy-production \
  --api-server-authorized-ip-ranges "$RANGES,$NEW/32"
```

Then apply the account layer and this one, which set every list back to
exactly the account layer's addresses and the cluster's own.

To reach the cluster's API:

```sh
az aks get-credentials --resource-group chuggy-production --name chuggy-production
kubelogin convert-kubeconfig -l azurecli
kubectl get nodes
```

The cluster has no local admin account. A superadmin's right to the API is an
Azure role assignment the account layer makes; anyone else needs one too.

## What it makes

- A virtual network, `10.60.0.0/16`, with three subnets: `nodes`; `postgres`,
  which is delegated to Azure Database for PostgreSQL; and `endpoints`. The
  `postgres` subnet and its private DNS zone exist ahead of the server because
  a server cannot change subnet after it is made.
- Private endpoints in `endpoints` for the Key Vault, the registry and Blob
  storage, each with a `privatelink` DNS zone linked to the network, so the
  cluster reaches all three at private addresses (`private-endpoints.tf`).
  Each one's public endpoint denies everything but operators' addresses,
  with no exception for Azure's trusted services. Postgres has no public
  endpoint at all. Members' runners never reach the registry: they pull
  through the cluster's own read-only front, as on gtr.
- An AKS cluster on the Standard tier, with:
  - Azure CNI in overlay mode with Cilium. Pods and services use k3s's
    ranges, `10.42.0.0/16` and `10.43.0.0/16`, which the NetworkPolicies
    under `cluster/` name.
  - A core node pool on Cobalt 200 (Arm) across zones 1 to 3, autoscaled
    between 2 and 6 nodes.
  - Two build pools, `buildarm64` and `buildamd64`, which scale between none
    and `builder_max_count` nodes. They carry the label and taint gtr's build
    runs select and tolerate (`chuggy.dev/node-role=builder`), so nothing else
    lands on them. Both span zones 1 to 3.
  - A pool for hosted workers, `workeramd64`, on AMD across zones 1 to 3,
    which scales between none and `worker_max_count` nodes. A worker runs
    code an agent wrote, so the pool is labelled and tainted
    `chuggy.dev/node-role=worker`, and only the worker and session pods
    AKS's chuggy layer admits in `chuggy-work` tolerate it and select it. It
    is x86 for worker images, which are amd64 alone before 0.62.
  - Sign-in through Entra with Azure RBAC, and workload identity.
  - An API that admits operators' addresses alone, and, by AKS, the
    cluster's own outbound address.
  - Patch and node-image upgrades in a Sunday 09:00 to 13:00 UTC window.
  - Outbound traffic through the cluster's load balancer. Inbound traffic
    comes through the Cloudflare tunnel, not the load balancer.
- A Container Registry, Premium tier, zone-redundant, with no admin user and
  no anonymous pulls. Access is granted per repository (ABAC): the cluster's
  nodes read every repository as its kubelet identity, and each pushing
  identity writes only the repositories named in its grant. Owner over the
  subscription reaches no repository under ABAC: superadmins list, pull, push
  and delete through two registry data roles the account layer grants them.
  There is no
  retention policy: it would delete untagged manifests the cluster pulls by
  digest, and it skips the OCI media types every image here uses.
- A Key Vault that decides access by Azure role alone, with purge protection.
  Superadmins hold Key Vault Secrets Officer over the subscription from the
  account layer; each workload identity is granted only the secrets it reads,
  one role assignment a secret.
- A storage account (StorageV2, zone-redundant) that accepts no shared key and
  serves nothing anonymously, with one container, `loki`.
- Postgres 18 Flexible Server, General Purpose `D2ds_v5`, in zone 1, reached
  only from inside the virtual network. It keeps 14 days of point-in-time
  restore, grows its storage on its own, and allows the extensions Ory's
  migrations make. It runs without a standby until signup opens, when
  `postgres_standby_zone` gives it a zone-redundant one.
- A Log Analytics workspace keeping a year of audit logs:
  - the Kubernetes API's (`kube-audit-admin`, which leaves out reads), less
    dry-run patches and lease renewals, which the workspace's default data
    collection rule drops before they are taken in (`monitoring.tf`);
  - Postgres's, with pgaudit logging DDL and role changes;
  - every Key Vault secret access;
  - the Container Registry's sign-ins and repository events.

  Each is searchable for 30 days and kept for the rest of the year, to be
  restored or searched as a job when an audit asks. The Kubernetes audit log,
  most of the volume, is on the Basic plan. Intake, audit logs included, stops
  past `log_daily_quota_gb`, 5 GB, until the workspace's daily reset at 16:00
  UTC, and an alert emails every superadmin when it does (the account layer's
  action group `operators`).

  The workspace refuses shared-key sign-in.
- Postgres accepts SCRAM passwords only, not md5.
- `prevent_destroy` on the cluster, the registry, the vault, the storage
  account, the Postgres server and the audit workspace: a plan that would
  replace one fails instead.
- A delete lock on the Postgres server and the audit workspace, which stops
  the portal and the CLI as well (`locks.tf`). Not on the vault, the registry,
  the storage account or the cluster: a lock also forbids deleting a role
  assignment beneath it, and revoking access must not wait on lifting one.

- The credit milestone's records and alerts (`milestone.tf`): the table
  `SpendCheck_CL`, kept a year, which the spend check sends each run's
  records to through a data collection endpoint and rule, as its workload
  identity; and two Azure Monitor alerts to the operators' action group, one
  when a watched category dips under $1.50 and one when no record has
  arrived in 26 hours. The dip alert waits for `spend_check_dip_alert`, set
  once a run first reports every watched category at $1.50 or more: until
  the platform runs whole, every day is a dip and the milestone's run cannot
  start. The spend check holds no mail credential: the alerts are Azure
  Monitor's.
- The Postgres backup's records and alert (`postgres-backup.tf`): the table
  `PostgresBackup_CL`, kept a year, which the backup's last step sends a
  record a run to, the copy it uploaded to R2 (two where a send that timed
  out had arrived and was sent again), through the same endpoint and
  a rule of its own, as its workload identity; and an Azure Monitor alert to
  the operators' action group when no record has arrived in 30 hours.
- The nightly drift checks' records and alerts (`drift.tf`): the table
  `Drift_CL`, kept a year, which each check sends a record a night to, the
  check, the fabric commit it planned and how many resources and outputs
  differ, through the same endpoint and a rule of its own. The senders are
  the account layer's `azure-applier` and `cloudflare-planner`, and the
  account layer grants each its right to send: neither is this layer's to
  grant. Two Azure Monitor alerts go to the operators' action group, one on
  a record with differences and one on a check that has sent nothing in 26
  hours; the second waits for `drift_missing_alert`, set once both checks
  have sent. README "Drift" says more.

The Postgres administrator's password is in the Key Vault secret
`postgres-admin-password` alone, declared here without its value, so no plan
or state holds it. An operator changes it with
`az postgres flexible-server update --admin-password` and
`az keyvault secret set`, both, since neither follows the other. Setting the
secret needs Key Vault Secrets Officer, which the account layer grants every
superadmin.

## What it costs

List prices in Central US, before credits:

| What | A day |
|---|---|
| Container Registry, Premium | $1.67, plus $0.10 a GiB a month stored |
| Postgres, 2 vCores | $1.84 on Burstable `B2s`, plus storage at about $0.14 for 32 GiB; $4.82 on General Purpose `D2ds_v5`, and twice that with a standby |
| Log Analytics | $2.76 a GiB ingested on Analytics, about a fifth of that on Basic, which the Kubernetes audit log's 1.5 GiB a day uses; the first 31 days kept are free, and the year's rest $0.025 a GiB a month |
| Private endpoints | $0.24 each, three, plus about $0.05 for their three DNS zones |
| Outbound address | $0.12, one static Standard public IP, which replaced the one AKS made |
| Load balancer | about $0.60, for its one outbound rule |
| Persistent volumes | about $0.40 for monitoring's seven zone-redundant SSDs (Prometheus, Loki, Alertmanager, Grafana), 67 GiB together |
| AKS control plane, Standard tier | $2.40 |
| Core nodes, 2 to 6 | about $3.00 each: $2.35 for a `D2ps_v7` and $0.65 for its 128 GiB Premium OS disk |
| Build pools | nothing when idle; about $0.22 an hour a node while building, its OS disk included |
| Hosted workers' pool | nothing when idle; about $0.39 an hour a node while any worker runs, a `D8as_v7` and its OS disk, and each scale-up keeps a node about ten minutes past its last worker |
| Key Vault, storage | cents |
| Milestone and backup records and alerts | cents: the endpoint and rules are free, the records a few KB a day, and each alert rule about $0.02 |

## Workload identities

`identities.tf` makes one Entra identity for each workload that calls Azure, except `azure-applier`, which applies this layer and is the account layer's, so that nothing applied here can widen its grants. Each is federated with a single Kubernetes service account, and holds only the roles listed here.

| Identity | Service account | Role |
|---|---|---|
| `external-secrets` | `external-secrets/external-secrets` | Key Vault Secrets User on each secret in `external_secrets_reads`, and on `chug-database-password`, `chug-source-identity`, `chug-server-config` and `chug-alert-discord` (`chug.tf`), and no other |
| `token-minter` | `github-app-token-minter/minter` | Key Vault Secrets User on each secret in `token_minter_reads`, the GitHub App keys it signs with, and no other |
| `loki` | `monitoring/loki` | Storage Blob Data Contributor on the `loki` container |
| `build-push` | `chuggy-build/builder` | Container Registry Repository Writer on `staging/` alone (`registry-pushes.json`) |
| `release-publish` | `chuggy-publish/release-publisher` | Container Registry Repository Reader on `staging/`, and Writer on the release repositories `registry-pushes.json` lists |
| `registry-front` | `chuggy-registry/registry-public` | Container Registry Repository Reader on `chuggy/chat`, `chuggy/worker`, `chuggy/worker-generic` and `chuggy/worker-runtime` alone (`registry.tf`), the repositories the root README names for the front |
| `spend-check` | `milestone/spend-check` | `chuggy-production cost reader` on the subscription: cost and usage reads only, unlike Cost Management Reader, which also reaches support requests; `chuggy-production records writer` on the spend check's data collection rule, `Microsoft.Insights/Telemetry/Write` alone, which sends records by it and reads nothing |
| `postgres-backup` | `postgres-backup/postgres-backup` | `chuggy-production records writer` on the backup's data collection rule, and no other: it sends the record of a run's copy, and reads nothing |

`external_secrets_reads` is every Key Vault secret `cluster/aks/secrets/` maps
but the orchestrator's, which `chug.tf` declares and grants External Secrets
apart, one assignment each: `chug-database-password`,
`chug-source-identity`, `chug-server-config` and `chug-alert-discord`. A mapping added there adds its name here, and its
secret is in the vault before `infra/azure` is next applied.

## Settings the cluster reads from here

The cluster takes what only Terraform knows from these outputs, never from
Git. `cluster/aks/settings.py` turns them into the `azure-settings`
ConfigMap, and its `SETTINGS` is the list of which it reads: the README's
"Settings from Terraform" section has the table. `storage_account_name`,
`subscription_id`, `logs_ingestion_endpoint`, `spend_check_rule_id`,
`postgres_backup_rule_id` and each identity's `<name>_client_id` are there for
the layers that will read them. The rest are for operators: `loki_container`,
`postgres_admin_login`, `postgres_admin_password_secret`,
`oidc_issuer_url`.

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
terraform init -backend-config=environments/production.backend.hcl
terraform plan -var-file=environments/production.tfvars -out=production.tfplan
terraform apply production.tfplan
```

Nothing here names the tenant or subscription. A plan against any other
subscription fails while reading the state account (`providers.tf`) before
it proposes a change.

To reach the cluster's API:

```sh
az aks get-credentials --resource-group chuggy-production --name chuggy-production
kubelogin convert-kubeconfig -l azurecli
kubectl get nodes
```

The cluster has no local admin account. A superadmin's right to the API is an
Azure role assignment the account layer makes; anyone else needs one too.

## What it makes

- A virtual network, `10.60.0.0/16`, with two subnets: `nodes`, and `postgres`,
  which is delegated to Azure Database for PostgreSQL. The `postgres` subnet
  and its private DNS zone exist ahead of the server because a server cannot
  change subnet after it is made.
- An AKS cluster on the Standard tier, with:
  - Azure CNI in overlay mode with Cilium. Pods and services use k3s's
    ranges, `10.42.0.0/16` and `10.43.0.0/16`, which the NetworkPolicies
    under `cluster/` name.
  - A core node pool on Ampere Altra (Arm) across zones 1 to 3, autoscaled
    between 2 and 6 nodes.
  - Two build pools, `buildarm64` and `buildamd64`, which scale between none
    and `builder_max_count` nodes. They carry the label and taint gtr's build
    runs select and tolerate (`chuggy.dev/node-role=builder`), so nothing else
    lands on them. The x86 pool is placed in the region without a zone: this
    subscription may not place Intel or AMD v5 sizes in a zone in West US 2.
  - Sign-in through Entra with Azure RBAC, and workload identity.
  - Patch and node-image upgrades in a Sunday 09:00 to 13:00 UTC window.
  - Outbound traffic through the cluster's load balancer. Inbound traffic
    comes through the Cloudflare tunnel, not the load balancer.
- A Container Registry, Premium tier, zone-redundant, with no admin user and
  no anonymous pulls. The cluster's nodes pull as its kubelet identity.
  Untagged manifests are deleted after seven days.
- A Key Vault that decides access by Azure role alone, with purge protection.
  Superadmins hold Key Vault Secrets Officer over the subscription from the
  account layer; each workload identity is granted only the secrets it reads.
- A storage account (StorageV2, zone-redundant) that accepts no shared key and
  serves nothing anonymously, with one container, `loki`.
- Postgres 18 Flexible Server, General Purpose `D2ds_v5`, in zone 1, reached
  only from inside the virtual network. It keeps 14 days of point-in-time
  restore, grows its storage on its own, and allows the extensions Ory's
  migrations make. It runs without a standby until `postgres_standby_zone`
  is set: Microsoft has yet to allow a zone-redundant standby for this
  subscription in West US 2.
- A Log Analytics workspace keeping 30 days of the Kubernetes API's audit log
  (`kube-audit-admin`, which leaves out reads) and Postgres's logs.

The Postgres administrator's password is generated here. It is kept in state
and in the Key Vault secret `postgres-admin-password`, and nowhere else; no
output prints it. Making that secret needs Key Vault Secrets Officer, which
the account layer grants every superadmin.

## What it costs

List prices in West US 2, before credits:

| What | A day |
|---|---|
| Container Registry, Premium | $1.67, plus $0.10 a GiB a month stored |
| Postgres, 2 vCores | $4.27, plus storage at about $0.12 for 32 GiB |
| Log Analytics | $2.30 a GiB ingested; the first 31 days kept are free |
| Build pools | nothing when idle; under $0.20 an hour a node while building |
| Key Vault, storage | cents |

## Workload identities

`identities.tf` makes one Entra identity for each workload that calls Azure. Each is federated with a single Kubernetes service account, and holds only the roles listed here.

| Identity | Service account | Role |
|---|---|---|
| `external-secrets` | `external-secrets/external-secrets` | Key Vault Secrets User on the vault |
| `token-minter` | `github-app-token-minter/minter` | none yet; read on the App key secrets once they exist |
| `loki` | `monitoring/loki` | Storage Blob Data Contributor on the `loki` container |
| `build-push` | `chuggy-build/builder` | AcrPush on the registry |
| `spend-check` | `milestone/spend-check` | Cost Management Reader on the subscription |

## Settings the cluster reads from here

The cluster takes what only Terraform knows from these outputs, never from
Git. `cluster/aks/settings.py` turns them into the `azure-settings`
ConfigMap: `registry_login_server`, `key_vault_uri`, `storage_blob_endpoint`,
`storage_account_name`, `loki_container`, `postgres_fqdn`,
`postgres_admin_login`, `postgres_admin_password_secret`, `oidc_issuer_url`,
`subscription_id`, and each identity's `<name>_client_id`.

## Not yet here

A pool for hosted workers, which run on x86.

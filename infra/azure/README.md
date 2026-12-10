# infra/azure

Terraform for the cloud environment on Azure: the network and the AKS cluster
that `cluster/` will run on. One root module, instantiated once per environment
from `environments/<name>.tfvars` and `environments/<name>.backend.hcl`. Only
`production` exists.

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
  - Sign-in through Entra with Azure RBAC, and workload identity.
  - Patch and node-image upgrades in a Sunday 09:00 to 13:00 UTC window.
  - Outbound traffic through the cluster's load balancer. Inbound traffic
    comes through the Cloudflare tunnel, not the load balancer.

## Not yet here

The Postgres server, the container registry, Log Analytics, object storage,
Key Vault and the build node pools.

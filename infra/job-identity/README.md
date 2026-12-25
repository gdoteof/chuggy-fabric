# Who trusts the orchestrator's job identity tokens

The orchestrator at chug.chug.gy signs a token for a task that needs a cloud,
and the cloud takes it for a credential of its own. This directory is what
makes Google Cloud and Anthropic trust those tokens: the workload identity pool
and provider a `cloud-identity` resource of kind `GoogleCloud` names, and the
issuer, service account and rule that give Claude a login by federation.

Both hold the issuer's address, `https://chug.chug.gy/job-identity/<tenant
id>`, and a copy of its public key set, `jwks.json`. They change with the
orchestrator's configuration, the vault's `chug-server-config`: its
`jobIdentity` names the issuer and the vault secret of the private key, and a
token signed by another key or from another issuer is refused by both until
this is applied. `jwks.json` is what
`https://chug.chug.gy/job-identity/<tenant id>/jwks` answers.

Catalogs name the Google provider, and runners the Anthropic rule, by id, so
neither may be replaced. The Anthropic resources were made from another
repository, for the orchestrator's first host, and keep its name,
`chuggy-gumbo`; each is imported here. Google's are in a project of their own,
made here.

The service account's membership of the rule's workspace is in no Terraform:
the provider does not manage it. It was added once, by the API.

## Running it

An operator applies it by hand; no pipeline plans or applies it, and the
nightly drift check does not read it. The variables are identifiers, kept in a
file outside this public repository.

    gcloud auth application-default login
    ant auth login --profile chug-admin --scope org:admin
    export ARM_TENANT_ID=$(az account show --query tenantId --output tsv)
    export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
    terraform init -lockfile=readonly -backend-config=environments/production.backend.hcl
    ANTHROPIC_OAUTH_TOKEN=$(ant auth print-credentials --profile chug-admin --access-token) \
      terraform plan -var-file=<file>

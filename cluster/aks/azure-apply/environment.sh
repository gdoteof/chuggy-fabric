# What plan.sh and apply.sh run Terraform with; each sources this first.
#
# SOURCE_DIR is the fabric checked out at the merged commit, WORK_DIR a memory
# volume only this run reads, TOOLS_DIR where fetch-terraform.py put
# `terraform`, which is called by that name with TOOLS_DIR first on PATH, and
# PROVIDERS_DIR a disk volume Terraform's plugin cache is in.
#
# AKS workload identity gives the pod AZURE_CLIENT_ID, AZURE_TENANT_ID and
# AZURE_FEDERATED_TOKEN_FILE. The azurerm backend of Terraform 1.17.2 signs in
# by the ARM_ names below, so they are set from the pod's: the token's path and
# never its value. Told by ARM_USE_AKS_WORKLOAD_IDENTITY that it runs under
# workload identity, it reads the pod's three as well, and fails where one
# differs from its ARM_ name. ARM_USE_CLI=false keeps it from the Azure CLI,
# which it would otherwise be allowed. The provider at 4.81.0 takes the same
# names. ARM_SUBSCRIPTION_ID is whatever runs these to supply. Nothing starts
# where any of those four is unset or empty.
#
# THE TOKEN'S LIFETIME IS NOT HELD HERE. Terraform reads the token file once in
# each process, and the kubelet replaces a token only once four fifths of its
# life has gone, so the token a process read may have a fifth of its life left.
# Whatever runs these asks, with the service account's
# `azure.workload.identity/service-account-token-expiration`, for a token that
# lives at least five times as long as the longest Terraform process: apply.sh's
# apply, bounded at 100 minutes and killed 30 after that, so 650 minutes.
#
# The root filesystem is read-only, /tmp included, and the checkout is left as
# it was fetched: Terraform's data directory, where init puts the backend's
# settings and a link to each provider for the steps after it, and the HOME
# and TMPDIR it downloads each provider through and starts it on a socket in,
# are under WORK_DIR.
#
# THE PROVIDERS ARE ON DISK. init unpacks each into the plugin cache,
# PROVIDERS_DIR, and links it from the data directory: they are no secret, and
# unpacked they are larger than the memory volume (azapi alone is about
# 400 MB on linux_arm64). `plan` writes the cache and `apply` reads it.

: "${SOURCE_DIR:?is unset or empty}" "${WORK_DIR:?is unset or empty}" "${TOOLS_DIR:?is unset or empty}"
: "${PROVIDERS_DIR:?is unset or empty}"
: "${AZURE_CLIENT_ID:?is unset or empty}" "${AZURE_TENANT_ID:?is unset or empty}"
: "${AZURE_FEDERATED_TOKEN_FILE:?is unset or empty}" "${ARM_SUBSCRIPTION_ID:?is unset or empty}"

export ARM_USE_OIDC=true
export ARM_OIDC_TOKEN_FILE_PATH="$AZURE_FEDERATED_TOKEN_FILE"
export ARM_CLIENT_ID="$AZURE_CLIENT_ID"
export ARM_TENANT_ID="$AZURE_TENANT_ID"
export ARM_SUBSCRIPTION_ID
export ARM_USE_AKS_WORKLOAD_IDENTITY=true
export ARM_USE_CLI=false

export TF_IN_AUTOMATION=1
export CHECKPOINT_DISABLE=1
export TF_DATA_DIR="$WORK_DIR/terraform-data"
export TF_PLUGIN_CACHE_DIR="$PROVIDERS_DIR"
export HOME="$WORK_DIR/home"
export TMPDIR="$WORK_DIR/tmp"
mkdir -p "$TF_DATA_DIR" "$HOME" "$TMPDIR"

export PATH="$TOOLS_DIR:$PATH"

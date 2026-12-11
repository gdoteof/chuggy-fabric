#!/usr/bin/env bash
# Sets the Cloudflare token administrator's address filter to the addresses
# the AKS API admits: the operators' (the Azure account layer's
# operator_ip_ranges) and the cluster's egress address.
#
# The request is sent from a pod in the cluster (admit-operators.py), whose
# egress address the filter always admits, so this works after an operator's
# address has changed and the filter no longer admits it. The token goes to
# the pod on its standard input, from the Key Vault, and is in no pod spec,
# argument or file.
#
# Run it after the account layer and infra/azure are applied with the new
# address, which admit it to the Key Vault and the AKS API (the account
# layer's README, "Operator addresses and alerts").
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
resource_group=chuggy-production
cluster=chuggy-production
vault=chuggy-production
egress=chuggy-production-egress
account_name=Chuggy
# The spend check's image, which the cluster already runs.
image=python:3.15.3-slim-trixie@sha256:3d798c82cc312c95993cb79b1b22b02c838fc5fa6f43beb5cffe75d067cadc4e

admitted=$(az aks show --resource-group "$resource_group" --name "$cluster" \
  --query apiServerAccessProfile.authorizedIpRanges --output json)
egress_ip=$(az network public-ip show --resource-group "$resource_group" \
  --name "$egress" --query ipAddress --output tsv)

overrides=$(
  ADMITTED="$admitted" EGRESS="$egress_ip/32" ACCOUNT="$account_name" IMAGE="$image" \
    PROGRAM="$(cat "$here/admit-operators.py")" python3 - <<'EOF'
import ipaddress
import json
import os
import sys

ranges = json.loads(os.environ["ADMITTED"] or "null") or []
if not ranges:
    sys.exit("the AKS API admits no address ranges, so the token would admit none")
for cidr in ranges:
    ipaddress.ip_network(cidr)
if os.environ["EGRESS"] not in ranges:
    sys.exit("the AKS API does not admit the egress address of the cluster: apply infra/azure first")

print(json.dumps({"spec": {
    "automountServiceAccountToken": False,
    "securityContext": {
        "runAsNonRoot": True, "runAsUser": 65532, "runAsGroup": 65532,
        "seccompProfile": {"type": "RuntimeDefault"},
    },
    "containers": [{
        "name": "admit-operators",
        "image": os.environ["IMAGE"],
        "stdin": True,
        "stdinOnce": True,
        "command": ["python3", "-c", os.environ["PROGRAM"]],
        "env": [
            {"name": "RANGES", "value": json.dumps(sorted(ranges))},
            {"name": "ACCOUNT", "value": os.environ["ACCOUNT"]},
        ],
        "securityContext": {
            "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
        },
    }],
}}))
EOF
)

az keyvault secret show --vault-name "$vault" --name cloudflare-token-admin \
  --query value --output tsv |
  kubectl --namespace default run "cloudflare-admit-operators-$(date +%s)" \
    --image="$image" --restart=Never --rm --stdin --quiet \
    --overrides="$overrides"

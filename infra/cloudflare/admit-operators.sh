#!/usr/bin/env bash
# Sets each Cloudflare token administrator's address filter, the Chuggy
# account's (cloudflare-token-admin), the second account's
# (cloudflare-token-admin-personal) and the company account's
# (cloudflare-token-admin-company, README.md), to the addresses the AKS API
# admits: the operators' (the Azure account layer's operator_ip_ranges) and
# the cluster's egress address.
#
# By default the request is sent from a pod in the cluster
# (admit-operators.py), whose egress address the filter admits, so this works
# after an operator's address has changed and the filter no longer admits it.
# With --from-here it is sent from this machine instead, for when the cluster's
# egress address has changed and this machine's is still admitted. The token
# goes to the program on its standard input, from the Key Vault, and is in no
# pod spec, argument or file.
#
# The pod runs on the AKS cluster alone: the script makes its own kubeconfig
# from Azure and refuses to go on unless its server is the cluster's, whatever
# context the caller has.
#
# Run it after the account layer and infra/azure are applied with the new
# address, which admit it to the Key Vault and the AKS API (the account
# layer's README, "Operator addresses and alerts").
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
resource_group=chuggy-production
cluster=chuggy-production
vault=chuggy-production-kv
egress=chuggy-production-egress
# Each administrator's Key Vault secret and its account's name, empty for the
# one account the token sees, which is named in no file.
administrators="cloudflare-token-admin:Chuggy cloudflare-token-admin-personal: cloudflare-token-admin-company:"
# The spend check's image, which the cluster already runs.
image=python:3.15.3-slim-trixie@sha256:3d798c82cc312c95993cb79b1b22b02c838fc5fa6f43beb5cffe75d067cadc4e

from_here=false
case "${1:-}" in
  "") ;;
  --from-here) from_here=true ;;
  *) echo "usage: $0 [--from-here]" >&2; exit 2 ;;
esac

admitted=$(az aks show --resource-group "$resource_group" --name "$cluster" \
  --query apiServerAccessProfile.authorizedIpRanges --output json)
egress_ip=$(az network public-ip show --resource-group "$resource_group" \
  --name "$egress" --query ipAddress --output tsv)

# The ranges, checked: none shorter than /24, which would open the token to
# far more than an operator's address, and the cluster's egress among them.
ranges=$(ADMITTED="$admitted" EGRESS="$egress_ip/32" python3 - <<'EOF'
import ipaddress
import json
import os
import sys

ranges = json.loads(os.environ["ADMITTED"] or "null") or []
if not ranges:
    sys.exit("the AKS API admits no address ranges, so the token would admit none")
for cidr in ranges:
    network = ipaddress.ip_network(cidr)
    if network.version != 4 or network.prefixlen < 24:
        sys.exit(f"the AKS API admits {cidr}, wider than a /24: refusing to admit it to the token")
if os.environ["EGRESS"] not in ranges:
    sys.exit("the AKS API does not admit the egress address of the cluster: apply infra/azure first")
print(json.dumps(sorted(ranges)))
EOF
)

token() {
  az keyvault secret show --vault-name "$vault" --name "$1" \
    --query value --output tsv
}

if $from_here; then
  for administrator in $administrators; do
    token "${administrator%%:*}" |
      RANGES="$ranges" ACCOUNT="${administrator#*:}" python3 "$here/admit-operators.py"
  done
  exit
fi

kubeconfig=$(mktemp)
trap 'rm -f "$kubeconfig"' EXIT
az aks get-credentials --resource-group "$resource_group" --name "$cluster" \
  --file "$kubeconfig" --overwrite-existing --only-show-errors
kubelogin convert-kubeconfig --login azurecli --kubeconfig "$kubeconfig"
fqdn=$(az aks show --resource-group "$resource_group" --name "$cluster" --query fqdn --output tsv)
server=$(kubectl --kubeconfig "$kubeconfig" config view --minify --output jsonpath='{.clusters[0].cluster.server}')
if [ "$server" != "https://$fqdn:443" ]; then
  echo "the kubeconfig's server is not the AKS cluster's: refusing to send the token" >&2
  exit 1
fi

overrides() {
  RANGES="$ranges" ACCOUNT="$1" IMAGE="$image" \
    PROGRAM="$(cat "$here/admit-operators.py")" python3 - <<'EOF'
import json
import os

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
            {"name": "RANGES", "value": os.environ["RANGES"]},
            {"name": "ACCOUNT", "value": os.environ["ACCOUNT"]},
        ],
        "securityContext": {
            "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
        },
    }],
}}))
EOF
}

for administrator in $administrators; do
  # Made before the pipe, where set -e stops on a failure: an empty
  # --overrides would run the image's own python3 on the token.
  spec=$(overrides "${administrator#*:}")
  [ -n "$spec" ] || { echo "no pod spec for ${administrator%%:*}: refusing to send it" >&2; exit 1; }
  token "${administrator%%:*}" |
    kubectl --kubeconfig "$kubeconfig" --namespace default \
      run "cloudflare-admit-operators-$(date +%s)-$RANDOM" \
      --image="$image" --restart=Never --rm --stdin --quiet \
      --overrides="$spec"
done

#!/usr/bin/env bash
# Copy into the Key Vault the value of every gtr Secret that guards data the
# cutover moves, so AKS reads what the moved data was written under
# (cutover/README.md, "Data: secrets").
#
#     secrets.sh <gtr-context> <key-vault-name> [--apply]
#
# For each entry below it reads gtr's value and the vault's, and prints only
# whether they are the same, differ, or the vault has none. No value is
# printed, put in a variable, an argument or a file: each is piped from
# kubectl to `az`. With --apply it writes gtr's value over each that is not
# already gtr's (Key Vault keeps the old one as a version) and reads it back.
# Every gtr Secret is read before any is written, so a missing one stops the
# run before it changes anything.
set -o errexit -o nounset -o pipefail

# <vault name> <gtr namespace> <gtr Secret> <key> <why it must be gtr's>
ENTRIES=$(cat <<'EOF'
hydra-secrets-system ory hydra secrets-system Hydra encrypts the signing keys and client data it stores with it
hydra-secrets-cookie ory hydra secrets-cookie Hydra's, as the restored database was written beside it
hydra-secrets-pagination ory hydra secrets-pagination Hydra's, as the restored database was written beside it
kratos-secrets-default ory kratos secrets-default Kratos signs what it stores with it
kratos-secrets-cookie ory kratos secrets-cookie Kratos's, as the restored database was written beside it
kratos-secrets-cipher ory kratos secrets-cipher Kratos encrypts each identity's stored GitHub tokens with it
chuggy-recovery-epoch-epoch chuggy chuggy-recovery-epoch epoch the restored recovery_epoch row carries this value
chuggy-api-idempotency-keying chuggy chuggy-api idempotency-keying stored idempotency keys are HMACs under it
grafana-oauth-client-secret monitoring grafana-oauth client-secret the restored Hydra client holds its hash
headlamp-oidc-oidc-client-secret headlamp headlamp-oidc OIDC_CLIENT_SECRET the restored Hydra client holds its hash
chug-gy-oidc-client-secret chug-gy chug-gy-oidc client-secret the restored Hydra client holds its hash
chug-gy-oidc-session-key chug-gy chug-gy-oidc session-key the site keys what it keeps of a session with it
chug-gy-admin-token chug-gy chug-gy-admin token the copied site data and its callers use it
track-record-chuggy-runners-token chuggy track-record-chuggy-runners token a row of the copied Track Record database
track-record-chuggy-token chuggy-work track-record-chuggy token a row of the copied Track Record database
sirdocalot-agent-key sirdocalot sirdocalot agent-key the agents calling sirdocalot are configured with it
git-credentials-readers chuggy-git git-credentials readers the copied repositories' readers
git-credentials-writers chuggy-git git-credentials writers the copied repositories' writers
chuggy-git-worker-password chuggy-work chuggy-git-worker password a writer git-credentials-writers names
chuggy-finalizer-credentials-rig-git chuggy chuggy-finalizer-credentials rig-git a writer git-credentials-writers names
claude-code-oauth-token chuggy-work claude-code oauth-token hosted workers' credential, which AKS makes none of
anthropic-api-api-key chuggy-work anthropic-api api-key hosted workers' credential, which AKS makes none of
EOF
)

usage() { sed -n 's/^#     //p' "$0" >&2; exit 2; }
refuse() { echo "secrets.sh: $*" >&2; exit 1; }

[ $# -ge 2 ] && [ $# -le 3 ] || usage
gtr=$1 vault=$2 apply=
case ${3-} in --apply) apply=1 ;; '') ;; *) usage ;; esac

gtr_value() {
  kubectl --context "$gtr" -n "$1" get secret "$2" -o "go-template={{index .data \"$3\"}}" | base64 -d
}
vault_value() {
  az keyvault secret show --vault-name "$vault" --name "$1" --output json |
    python3 -c 'import json, sys; sys.stdout.write(json.load(sys.stdin)["value"])'
}
digest() { sha256sum | cut -d' ' -f1; }

declare -A state
while read -r name ns secret key why; do
  # An absent Secret or key is an empty read, which no Secret here may be.
  have=$(gtr_value "$ns" "$secret" "$key" | wc -c) || refuse "cannot read $ns/$secret on $gtr"
  [ "$have" -gt 0 ] || refuse "gtr's $ns/$secret has no $key"
  ours=$(gtr_value "$ns" "$secret" "$key" | digest)
  if theirs=$(vault_value "$name" 2>/dev/null | digest); then
    [ "$ours" = "$theirs" ] && state[$name]=same || state[$name]=differs
  else
    state[$name]=absent
  fi
  printf '%-40s <- %-45s %-8s %s\n' "$name" "$ns/$secret[$key]" "${state[$name]}" "$why"
done <<<"$ENTRIES"

if [ -z "$apply" ]; then
  echo "# dry run: --apply writes gtr's value over each that is absent or differs"
  exit 0
fi
while read -r name ns secret key _; do
  [ "${state[$name]}" != same ] || continue
  echo "+ kubectl --context $gtr -n $ns get secret $secret (key $key) | az keyvault secret set --vault-name $vault --name $name --file /dev/stdin"
  gtr_value "$ns" "$secret" "$key" |
    az keyvault secret set --vault-name "$vault" --name "$name" --file /dev/stdin --encoding utf-8 --output none
  [ "$(vault_value "$name" | digest)" = "$(gtr_value "$ns" "$secret" "$key" | digest)" ] ||
    refuse "$name does not read back as gtr's"
done <<<"$ENTRIES"
echo "# every value is gtr's; External Secrets writes each into its Secret at its next refresh"

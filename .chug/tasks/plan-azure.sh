#!/bin/sh
# Plan a ticket's infra/azure against production, read-only, for a person to
# approve before it lands.
#
#     sh plan-azure.sh <main's commit>
#
# Run from the ticket's checkout by the `plan-azure` workload, which fetches
# `origin main` and runs this file and its helpers from main's tree, never the
# ticket's: what decides whether, and how, a ticket's Terraform is planned is
# not the ticket's to change. Beside it plan-azure.py, and from
# cluster/aks/azure-apply fetch-terraform.py, environment.sh and guard.py's
# `effect`, all main's.
#
# FIRST it runs main's applier-apart.sh in mode `azure`, beside it: a ticket
# changing both what applies infra/azure and infra/azure itself fails the job
# there, before anything is planned or a token minted, whatever catalog
# revision the ticket was filed on.
#
# WHAT IT PLANS. A directory built outside the checkout: the ticket's
# infra/azure, with .terraform.lock.hcl and environments/production.backend.hcl
# taken from main, and nothing else named `.terraform*`, no `terraform.d`, no
# `*.tf.json`, no `override.tf` and no `*_override.tf`. Both commits' trees are
# read through `git archive`.
#
# WHEN IT PLANS NOTHING, it hands back the one change `infra/azure`, Replace,
# and a document saying why, where:
#
#   (a) any `terraform`, `provider`, `data`, `ephemeral`, `action`,
#       `action_trigger`, `module`, `import` or `check` block, at any depth,
#       differs from main's or is added or removed, an `action` with no label,
#       such as an alert's, aside;
#   (b) a call of `file`, any `file*` function, `templatefile` or
#       `nonsensitive` is written otherwise than one of main's;
#   (c) the ticket's tree holds a file the directory leaves out, other than the
#       lock and the backend file, whose copies are main's;
#   (d) the plan holds an action set guard.py's `effect` cannot map, such as
#       `forget`, an address longer than 512 code points or holding a control
#       character, more than 1,024 changes, or anything in
#       `action_invocations`, `deferred_action_invocations` or
#       `deferred_changes`.
#
# The comparison is textual, over tokens with comments dropped, and refuses
# what it cannot read, a symbolic link among it: a false refusal only plans
# nothing. (a) to (c) are decided before any token is minted.
#
# HOW IT PLANS. `init -input=false -lockfile=readonly` with main's backend
# file, then `plan -input=false -refresh=false -lock=false -detailed-exitcode`
# with environments/production.tfvars, bounded as cluster/aks/azure-apply/
# plan.sh bounds its plan, then `show -json` and `show -no-color` of the saved
# plan, each into a file. A plan exiting 0 or 2 is a plan, and anything else,
# or either show failing, fails the job. The planner holds no lease on the state and
# may read no platform resource, so `-lock=false` and `-refresh=false` are
# required, not tuning.
#
# AUTH. The `azure` connector gives the job the planner identity's
# AZURE_FEDERATED_TOKEN_FILE, AZURE_CLIENT_ID, AZURE_TENANT_ID and
# AZURE_AUTHORITY_HOST, and no subscription. The federated token is exchanged
# with curl for an ARM token (a client assertion), and ARM_SUBSCRIPTION_ID is
# the one subscription ARM's list answers it; none, or more than one, fails the
# job. environment.sh then sets the ARM_ names (OIDC from the token file,
# ARM_USE_CLI=false), and ARM_USE_AKS_WORKLOAD_IDENTITY is unset after it: this
# is not an AKS pod. No token is printed or put on a command line.
#
# WHAT LEAVES THE JOB. The saved plan, its JSON and every token stay in a
# directory outside the checkout that is removed on exit, and out of the log,
# since the state holds the Postgres administrator's password and the JSON
# prints it in full. Terraform's own output goes to the log, where it masks
# sensitive values. The handoffs are azure-plan/changes.json,
# `{"version":1,"changes":[{"subject","effect"}]}`, made from the JSON alone,
# with each subject the resource change's `address` exactly, as the applier's
# guard matches it, the effect guard.py's `effect`, data sources and no-ops
# left out and pairs deduplicated; and azure-plan/plan.md, naming main's
# commit, the ticket's and Terraform's version, then each change's address and
# effect, and no value taken from the JSON; then Terraform's readable plan, as
# `show -no-color` prints it with sensitive values masked, in a fence longer
# than any run of backticks in it and with every control character but newline
# and tab replaced. That text is never parsed. Where it would take plan.md past
# 1,000,000 bytes it is cut at a line's end, and plan.md says so above it: the
# log holds all of it. A plan changing nothing, and a refusal, carry no text.
# azure-plan is removed and both are written fresh on every path, a refusal
# included, which exits 0; a failed run hands back nothing.
#
# WHAT IT CANNOT SEE. A value the ticket's resources carry in an instance key or
# a name, such as a `for_each` key built from state, is in an address, and so
# in both handoffs. The `review` stage runs before this one for that.
#
# tests/plan-azure.py holds these rules.
set -eu

main_commit=${1:?usage: plan-azure.sh <main commit>}
tasks=$(cd "$(dirname "$0")" && pwd)
applier=$(cd "$tasks/../../cluster/aks/azure-apply" && pwd)
checkout=$(pwd)
ticket_commit=$(git rev-parse --verify 'HEAD^{commit}')
main_commit=$(git rev-parse --verify "$main_commit^{commit}")
handoff="$checkout/azure-plan"

rm -rf "$handoff"
sh "$tasks/applier-apart.sh" azure "$main_commit"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/ticket" "$work/main" "$work/source" "$work/tools" "$work/providers"
git archive "$ticket_commit" infra/azure | tar -x -C "$work/ticket"
git archive "$main_commit" infra/azure | tar -x -C "$work/main"

status=0
python3 -I "$tasks/plan-azure.py" prepare "$work/ticket/infra/azure" "$work/main/infra/azure" \
  "$work/source/infra/azure" "$handoff" "$main_commit" "$ticket_commit" || status=$?
case $status in
  0) ;;
  3) echo "plan-azure.sh: no plan was made, and azure-plan/plan.md says why"; exit 0 ;;
  *) echo "plan-azure.sh: the directory to plan could not be built" >&2; exit 1 ;;
esac

: "${AZURE_CLIENT_ID:?is unset or empty}" "${AZURE_TENANT_ID:?is unset or empty}"
: "${AZURE_FEDERATED_TOKEN_FILE:?is unset or empty}" "${AZURE_AUTHORITY_HOST:?is unset or empty}"
case $AZURE_AUTHORITY_HOST in
  https://*) ;;
  *) echo "plan-azure.sh: AZURE_AUTHORITY_HOST is not an https URL" >&2; exit 1 ;;
esac

SOURCE_DIR="$work/source"
WORK_DIR="$work"
TOOLS_DIR="$work/tools"
PROVIDERS_DIR="$work/providers"
export TOOLS_DIR PROVIDERS_DIR
python3 -I "$applier/fetch-terraform.py"

python3 -I "$tasks/plan-azure.py" request "$work/token-request"
curl --fail --silent --show-error --proto =https --max-time 60 \
  --data-binary "@$work/token-request" --output "$work/token-response" \
  "${AZURE_AUTHORITY_HOST%/}/$AZURE_TENANT_ID/oauth2/v2.0/token"
python3 -I "$tasks/plan-azure.py" bearer "$work/token-response" "$work/arm-header"
curl --fail --silent --show-error --proto =https --max-time 60 \
  --header "@$work/arm-header" --output "$work/subscriptions" \
  "https://management.azure.com/subscriptions?api-version=2022-12-01"
rm -f "$work/token-request" "$work/token-response" "$work/arm-header"
ARM_SUBSCRIPTION_ID=$(python3 -I "$tasks/plan-azure.py" subscription "$work/subscriptions")

. "$applier/environment.sh"
unset ARM_USE_AKS_WORKLOAD_IDENTITY

cd "$SOURCE_DIR/infra/azure"
terraform init -input=false -lockfile=readonly -backend-config=environments/production.backend.hcl

status=0
timeout --foreground --signal=INT --kill-after=5m 30m \
  terraform plan -input=false -refresh=false -lock=false -detailed-exitcode \
  -var-file=environments/production.tfvars -out="$work/production.tfplan" ||
  status=$?
case $status in
  0 | 2) ;;
  *) echo "plan-azure.sh: terraform plan exited $status" >&2; exit 1 ;;
esac
terraform show -json "$work/production.tfplan" >"$work/plan.json"
terraform show -no-color "$work/production.tfplan" >"$work/plan.txt"

cd "$checkout"
status=0
python3 -I "$tasks/plan-azure.py" summarize "$work/plan.json" "$handoff" "$main_commit" "$ticket_commit" \
  "$work/plan.txt" || status=$?
case $status in
  0) echo "plan-azure.sh: planned, and azure-plan/plan.md lists the changes" ;;
  3) echo "plan-azure.sh: the plan cannot be summarized, and azure-plan/plan.md says why" ;;
  *) echo "plan-azure.sh: the plan could not be summarized" >&2; exit 1 ;;
esac

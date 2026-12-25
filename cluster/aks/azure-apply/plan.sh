#!/bin/sh
# Plan ROOT at the merged commit: infra/azure for record.py and guard.py to
# read and apply.sh to apply, or another root under infra/ to be read alone.
#
# ROOT is `infra/<one segment>`, the directory of the checkout to plan. MODE is
# `apply`, a plan apply.sh will apply, or `plan`, one nothing applies. Anything
# else in either is refused before Terraform runs.
#
# The plan goes to $WORK_DIR/production.tfplan and its JSON, which record.py
# and guard.py read, to $WORK_DIR/plan.json; whether it changes anything goes
# to $WORK_DIR/changes, `none` or `some`, written last, so a run that stopped
# before it leaves apply.sh nothing to apply. The plan as Terraform prints it
# goes to the log, where Terraform masks sensitive values. Neither file is
# printed: both hold in clear what the root's state holds and the variables it
# was given, for infra/cloudflare the tokens it signs in with and the value each
# token it makes was made with, live until the roll after its apply.
#
# AN `ephemeral` BLOCK IS REFUSED BEFORE THE PLAN. Terraform opens an ephemeral
# resource while it plans and again while it applies, one of azapi's opens by
# sending Azure a POST, and neither the plan nor its JSON names it, so guard.py
# could not see it. It is looked for as text, in ROOT and in the modules init
# installed.
#
# A PLAN-MODE PLAN TAKES NO LEASE. An apply that meets a held lease fails after
# its `-lock-timeout`, and is not retried, so a plan nothing applies must not
# hold one. It writes no state, so it needs none; but planned while an apply is
# going it may read that apply's part-written state, and find a difference the
# apply is about to make.
#
# Exit 0 for a plan that changes nothing and for one that changes something,
# and non-zero for anything else.
#
# The plan is bounded at thirty minutes by one interrupt, on which Terraform
# stops and releases any lease it holds, and killed five minutes after that.
# `--foreground` keeps it to one: without it GNU `timeout` signals the child
# and then its whole group, and a second interrupt makes Terraform exit at once,
# leaving the lease held.
set -eu

refuse() {
  echo "plan.sh: $*" >&2
  exit 1
}

case ${MODE:-} in
  apply) lock=-lock-timeout=5m ;;
  plan) lock=-lock=false ;;
  *) refuse "MODE '${MODE:-}' is neither plan nor apply" ;;
esac
case ${ROOT:-} in
  infra/ | infra/.* | infra/*/*) refuse "ROOT '$ROOT' is not infra/<one directory>" ;;
  infra/*) ;;
  *) refuse "ROOT '${ROOT:-}' is not infra/<one directory>" ;;
esac

. "$(dirname "$0")/environment.sh"

cd "$SOURCE_DIR/$ROOT"
terraform init -input=false -lockfile=readonly -backend-config=environments/production.backend.hcl

found=0
grep -rlE --include='*.tf' --include='*.tf.json' \
  -e '^(.*\*/)?[[:space:]]*ephemeral([[:space:]]*["/]|[[:space:]]+[[:alpha:]_]).*\{' \
  -e '"ephemeral"[[:space:]]*:[[:space:]]*[[{]' . "$TF_DATA_DIR" >&2 || found=$?
case $found in
  0) refuse "the files above hold an ephemeral block, which guard.py cannot see" ;;
  1) ;;
  *) refuse "the Terraform could not be searched for ephemeral blocks" ;;
esac

status=0
timeout --foreground --signal=INT --kill-after=5m 30m \
  terraform plan -input=false "$lock" -detailed-exitcode \
  -var-file=environments/production.tfvars -out="$WORK_DIR/production.tfplan" ||
  status=$?
case $status in
  0) changes=none ;;
  2) changes=some ;;
  *) echo "plan.sh: terraform plan exited $status" >&2; exit 1 ;;
esac

terraform show -json "$WORK_DIR/production.tfplan" >"$WORK_DIR/plan.json"
echo "$changes" >"$WORK_DIR/changes"
echo "plan.sh: changes: $changes"

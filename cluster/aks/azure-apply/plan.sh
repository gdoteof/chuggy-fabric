#!/bin/sh
# Plan infra/azure at the merged commit, for guard.py to read and apply.sh to
# apply.
#
# The plan goes to $WORK_DIR/production.tfplan and its JSON, which guard.py
# reads, to $WORK_DIR/plan.json; whether it changes anything goes to
# $WORK_DIR/changes, `none` or `some`, written last, so a run that stopped
# before it leaves apply.sh nothing to apply. The plan as Terraform prints it
# goes to the log, where Terraform masks sensitive values. Neither file is
# printed: both hold the Postgres administrator's password in clear.
#
# Exit 0 for a plan that changes nothing and for one that changes something,
# and non-zero for anything else.
#
# The plan is bounded at thirty minutes by one interrupt, on which Terraform
# stops and releases the state's lease, and killed five minutes after that.
# `--foreground` keeps it to one: without it GNU `timeout` signals the child
# and then its whole group, and a second interrupt makes Terraform exit at once,
# leaving the lease held.
set -eu

. "$(dirname "$0")/environment.sh"

cd "$SOURCE_DIR/infra/azure"
terraform init -input=false -lockfile=readonly -backend-config=environments/production.backend.hcl

status=0
timeout --foreground --signal=INT --kill-after=5m 30m \
  terraform plan -input=false -lock-timeout=5m -detailed-exitcode \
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

#!/bin/sh
# Apply the plan plan.sh saved, and nothing else, then write the outputs
# render.sh reads.
#
# MODE is `plan`, which applies nothing, or `apply`; anything else is refused.
# Where plan.sh found nothing to change, nothing is applied either. Otherwise
# the saved plan is applied from infra/azure, where a saved plan and
# `terraform output` find the lock and the backend, and `terraform output
# -json` goes to $WORK_DIR/outputs.json, which is never printed. A failed apply
# writes no outputs, so nothing is rendered or applied after it.
#
# infra/azure has to be writable: where a state write fails Terraform leaves
# errored.tfstate there, and where it cannot it prints the whole state to the
# log.
#
# The apply is bounded at 100 minutes by one interrupt, on which Terraform
# stops, saves state and releases the state's lease, and killed thirty minutes
# after that. `--foreground` keeps it to one: without it GNU `timeout` signals
# the child and then its whole group, and a second interrupt makes Terraform
# exit at once. A lease left held is an operator's to read and break.
set -eu

case ${MODE:-} in
  plan) echo "apply.sh: MODE is plan, so nothing is applied"; exit 0 ;;
  apply) ;;
  *) echo "apply.sh: MODE is '${MODE:-}', not plan or apply" >&2; exit 1 ;;
esac

. "$(dirname "$0")/environment.sh"

changes=$(cat "$WORK_DIR/changes" 2>/dev/null || true)
case $changes in
  none) echo "apply.sh: the plan changes nothing, so nothing is applied"; exit 0 ;;
  some) ;;
  *) echo "apply.sh: plan.sh recorded no plan to apply" >&2; exit 1 ;;
esac

cd "$SOURCE_DIR/infra/azure"
[ -w . ] || { echo "apply.sh: $PWD is not writable, where a failed state write is saved" >&2; exit 1; }

status=0
timeout --foreground --signal=INT --kill-after=30m 100m \
  terraform apply -input=false -lock-timeout=5m "$WORK_DIR/production.tfplan" ||
  status=$?
[ "$status" -eq 0 ] || { echo "apply.sh: terraform apply exited $status" >&2; exit 1; }

terraform output -json >"$WORK_DIR/outputs.json.partial"
mv "$WORK_DIR/outputs.json.partial" "$WORK_DIR/outputs.json"
echo "apply.sh: applied, and the outputs are written"

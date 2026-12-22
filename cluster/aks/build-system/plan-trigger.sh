#!/bin/sh
# Start the night's plan-mode run of infra/azure, and expire the old ones.
#
# The CronJob `plan-trigger` runs this once a night (triggers.yaml). The run is
# the Pipeline `apply-azure` in `plan` mode, which applies nothing and whose
# step `record` sends what differs to the drift table (README.md, "Drift").
#
# A RUN IS FOR WHAT THE SOURCE HOLDS. The URL, the commit and the digest are
# read off SOURCE at once, so they are one artifact's, and each is refused
# where it is not what admission holds a run to: a refused run would be a
# night with no record and no word here of why.
#
# AN APPLY GOING ON IS NOT PLANNED OVER. While an apply-mode run has not
# finished nothing is started: a plan takes no lease, so it would read that
# apply's part-written state and mail the operators a difference the apply is
# making. An unfinished plan-mode run holds nothing up.
#
# THE MODE IS THE ONE EDIT TO THE RUN FILE. RUN_MANIFEST is in apply mode, for
# run-trigger.sh, so what is created is read first and refused unless its mode
# was rewritten: the failure this prevents is an apply nobody asked for.
#
# ONLY FINISHED PLAN-MODE RUNS ARE EXPIRED, those older than the newest
# KEEP_RUNS plan-mode runs, oldest first. An apply-mode run is
# run-trigger.sh's to expire and a person's to delete, since deleting a failed
# one is its retry.
set -eu

say() {
  echo "plan-trigger: $*"
}

refuse() {
  echo "plan-trigger: $*" >&2
  exit 1
}

: "${SOURCES_NAMESPACE:?}" "${SOURCE:?}" "${RUNS_NAMESPACE:?}" "${RUN_MANIFEST:?}" "${KEEP_RUNS:?}"
case $KEEP_RUNS in
  *[!0-9]*) refuse "KEEP_RUNS '$KEEP_RUNS' is not a count" ;;
esac
[ "$KEEP_RUNS" -ge 1 ] || refuse "KEEP_RUNS of $KEEP_RUNS would delete the run this starts"

# Whether $1 is $2 lowercase hexadecimal digits.
is_hex() {
  case $1 in
    *[!0-9a-f]*) return 1 ;;
  esac
  [ "${#1}" -eq "$2" ]
}

# An assignment of its own: a command that fails inside a longer line does not
# fail the line.
held=$(kubectl --namespace "$SOURCES_NAMESPACE" get gitrepositories.source.toolkit.fluxcd.io "$SOURCE" \
  --output 'jsonpath={.spec.url}{"|"}{.status.artifact.revision}{"|"}{.status.artifact.digest}{"\n"}')
IFS='|' read -r url revision digest <<EOF
$held
EOF
case $url in
  '' | *[!A-Za-z0-9:/._-]*) refuse "source address '$url' is not one this writes into a manifest" ;;
esac
case $revision in
  ?*@sha1:*) commit=${revision##*@sha1:} ;;
  *) refuse "$SOURCE holds revision '$revision', not a ref and a commit" ;;
esac
is_hex "$commit" 40 || refuse "revision '$revision' names no full commit hash"
case $digest in
  sha256:*) ;;
  *) refuse "digest '$digest' is not a sha256" ;;
esac
is_hex "${digest#sha256:}" 64 || refuse "digest '$digest' is not a full sha256"

# The runs of `apply-azure` in mode $1, a line each, oldest first: when it was
# created, its name, its Pipeline, its mode, and whether it succeeded (`True`,
# `False`, or neither while it runs).
runs_in_mode() {
  listed=$(kubectl --namespace "$RUNS_NAMESPACE" get pipelineruns.tekton.dev \
    --output 'jsonpath={range .items[*]}{.metadata.creationTimestamp}{"|"}{.metadata.name}{"|"}{.spec.pipelineRef.name}{"|"}{.spec.params[?(@.name=="mode")].value}{"|"}{.status.conditions[?(@.type=="Succeeded")].status}{"\n"}{end}')
  printf '%s\n' "$listed" | awk -F '|' -v mode="$1" '$3 == "apply-azure" && $4 == mode' | LC_ALL=C sort
}

applies=$(runs_in_mode apply)
unfinished=$(printf '%s\n' "$applies" | awk -F '|' 'NF && $5 != "True" && $5 != "False" { print $2 }')
if [ -n "$unfinished" ]; then
  # shellcheck disable=SC2086
  say "$(echo $unfinished) has not finished: no plan is started tonight"
  exit 0
fi

run=$(sed \
  -e "s|@source-url@|$url|" \
  -e "s|@source-commit@|$commit|" \
  -e "s|@source-inputs@|$digest|" \
  -e "s|value: apply|value: plan|" \
  "$RUN_MANIFEST")
case $run in
  *"value: apply"*) refuse "$RUN_MANIFEST is still in apply mode once rewritten: nothing is started" ;;
  *"value: plan"*) ;;
  *) refuse "$RUN_MANIFEST has no mode this rewrites to plan: nothing is started" ;;
esac
created=$(printf '%s\n' "$run" | kubectl create --filename - --output name)
say "started ${created##*/} in plan mode at $commit"

plans=$(runs_in_mode plan)
expired=$(printf '%s\n' "$plans" | awk -F '|' -v keep="$KEEP_RUNS" '
  NF { name[++count] = $2; status[count] = $5 }
  END {
    for (i = 1; i <= count - keep; i++)
      if (status[i] == "True" || status[i] == "False") print name[i]
  }')
if [ -n "$expired" ]; then
  # shellcheck disable=SC2086
  kubectl --namespace "$RUNS_NAMESPACE" delete pipelineruns.tekton.dev --wait=false $expired
fi

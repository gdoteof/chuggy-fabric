#!/bin/sh
# Whether a publish of what a build built is started now, and the publishes
# that are kept.
#
# triggers.sh runs this for each publish `publish-trigger` starts in
# `chuggy-publish`. It reads the runs of BUILD in BUILDS_NAMESPACE, and
# creates at most one run of TASK in RUNS_NAMESPACE, from RUN_MANIFEST.
#
# A PUBLISH FOLLOWS A BUILD THAT SUCCEEDED, NOT A SOURCE. A build started for
# a commit the source has since moved past is still the build of that commit,
# and the image under its staging tag is still that commit's; a publish
# started from the source instead would ask for a commit nothing built, which
# is the worker's case whenever a commit leaves its inputs as they were. So
# what a publish is for is a build run, by name, written on the publish as
# `fabric.chuggy.dev/build-run`, and the newest build of SUBJECT that
# succeeded is what the newest publish is compared with.
#
# WHAT A PUBLISH TAKES FROM THE BUILD IS WHAT ITS CREATOR WROTE: its `url` and
# `commit` parameters, and each annotation ANNOTATIONS names, separated by
# commas, written into
# RUN_MANIFEST as `@build-run@`, `@url@`, `@commit@` and `@<the part of the
# annotation's name after its slash>@`. A run in BUILDS_NAMESPACE is created
# by `build-trigger`, which admission holds to its source, or by a person
# with the rights to; a build pod holds no credential for the API server and
# cannot write one. A build's results are not read: the publish step reads
# the staging tag itself (image.sh).
#
# THE REST IS trigger.sh's, argued there: one unfinished publish at a time, a
# run this created deleted again when another has not finished, a failed one
# retried after RETRY_DELAY_SECONDS for as long as it is still the newest
# build's, and the newest KEEP_RUNS of TASK for RUN_SUBJECT kept.
#
# SUBJECT_PARAM AND RUN_SUBJECT_PARAM NAME THE PARAMETER that says which image
# a run is of; empty, every run of BUILD or TASK is of the one subject, as
# chuggy's release is.
set -eu

say() {
  echo "follow: $*"
}

refuse() {
  echo "follow: $*" >&2
  exit 1
}

: "${BUILDS_NAMESPACE:?}" "${BUILD_KIND:?}" "${BUILD:?}" "${RUNS_NAMESPACE:?}" "${KIND:?}" "${TASK:?}"
: "${RUN_MANIFEST:?}" "${RETRY_DELAY_SECONDS:?}" "${KEEP_RUNS:?}"
SUBJECT_PARAM=${SUBJECT_PARAM:-}
SUBJECT=${SUBJECT:-}
RUN_SUBJECT_PARAM=${RUN_SUBJECT_PARAM:-}
RUN_SUBJECT=${RUN_SUBJECT:-}
# Comma-separated, because triggers.sh splits a line's variables on spaces.
ANNOTATIONS=$(printf '%s' "${ANNOTATIONS:-}" | tr ',' ' ')

for kind in "$BUILD_KIND" "$KIND"; do
  case $kind in
    taskruns | pipelineruns) ;;
    *) refuse "'$kind' is neither taskruns nor pipelineruns" ;;
  esac
done
case $RETRY_DELAY_SECONDS$KEEP_RUNS in
  *[!0-9]*) refuse "RETRY_DELAY_SECONDS and KEEP_RUNS are counts" ;;
esac
[ "$KEEP_RUNS" -ge 1 ] || refuse "KEEP_RUNS of $KEEP_RUNS would delete the run the next comparison reads"
for key in $ANNOTATIONS; do
  case $key in
    fabric.chuggy.dev/*) ;;
    *) refuse "ANNOTATIONS names '$key', which is not one of the fabric's" ;;
  esac
done

# Every run of KIND in NAMESPACE that names REF, of SUBJECT by PARAM when
# PARAM is set, a line each, oldest first: when it was created, its name,
# whether it succeeded (`True`, `False`, or neither while it runs), when that
# was decided, its `url` and `commit` parameters, and then the value of each
# annotation in the last argument, `-` where there is none.
runs_of() {
  # The read is an assignment of its own, so a read the API server refuses
  # fails this rather than reading as no runs.
  listed=$(kubectl --namespace "$2" get "$1.tekton.dev" --output json)
  printf '%s' "$listed" | jq -r \
    --arg reference "$( [ "$1" = taskruns ] && echo taskRef || echo pipelineRef )" \
    --arg ref "$3" --arg param "$4" --arg subject "$5" --arg annotations "$6" '
    def param($name): ((.spec.params // []) | map(select(.name == $name)) | .[0].value // "-");
    def condition: ((.status.conditions // []) | map(select(.type == "Succeeded")) | .[0] // {});
    [ .items[]
      | select(.spec[$reference].name == $ref)
      | select($param == "" or param($param) == $subject) ]
    | sort_by(.metadata.creationTimestamp, .metadata.name)
    | .[]
    | [ .metadata.creationTimestamp, .metadata.name, (condition.status // "-"),
        (condition.lastTransitionTime // "-"), param("url"), param("commit") ]
      + [ ($annotations | split(" ") | map(select(. != "")))[] as $key
          | ((.metadata.annotations // {})[$key] // "-") ]
    | map(tostring)
    | if any(.[]; test("[|\\s]")) then error("a field of a run holds | or whitespace") else join("|") end'
}

builds=$(runs_of "$BUILD_KIND" "$BUILDS_NAMESPACE" "$BUILD" "$SUBJECT_PARAM" "$SUBJECT" "$ANNOTATIONS")
list_runs() {
  runs_of "$KIND" "$RUNS_NAMESPACE" "$TASK" "$RUN_SUBJECT_PARAM" "$RUN_SUBJECT" fabric.chuggy.dev/build-run
}
runs=$(list_runs)

unfinished_of() {
  printf '%s\n' "$1" | awk -F '|' 'NF && $3 != "True" && $3 != "False" { print $2 }'
}

built=$(printf '%s\n' "$builds" | awk -F '|' '$3 == "True"' | tail -n 1)

start() {
  IFS='|' read -r _ build _ _ url commit rest <<EOF
$built
EOF
  for value in "$build" "$url" "$commit" $(printf '%s' "$rest" | tr '|' ' '); do
    case $value in
      *[!A-Za-z0-9:/._@-]*) refuse "'$value', read off $build, is not one this writes into a manifest" ;;
    esac
  done
  set -- -e "s|@build-run@|$build|g" -e "s|@url@|$url|g" -e "s|@commit@|$commit|g"
  for key in $ANNOTATIONS; do
    value=${rest%%|*}
    rest=${rest#*|}
    set -- "$@" -e "s|@${key#*/}@|$value|g"
  done
  created=$(sed "$@" "$RUN_MANIFEST" | kubectl create --filename - --output name)
  created=${created##*/}
  say "started $created for $build"

  runs=$(list_runs)
  others=$(unfinished_of "$runs" | awk -v created="$created" '$0 != created')
  if [ -n "$others" ]; then
    kubectl --namespace "$RUNS_NAMESPACE" delete "$KIND.tekton.dev" --wait=false "$created"
    say "$(echo $others) had not finished either: $created is deleted, and the next minute decides again"
    runs=$(printf '%s\n' "$runs" | awk -F '|' -v created="$created" '$2 != created')
  fi
}

if [ -z "$built" ]; then
  say "no run of $BUILD${SUBJECT:+ for $SUBJECT} has succeeded: nothing is started"
else
  build=$(printf '%s' "$built" | cut -d '|' -f 2)
  unfinished=$(unfinished_of "$runs")
  IFS='|' read -r _ newest succeeded decided _ _ for_build <<EOF
$(printf '%s\n' "$runs" | tail -n 1)
EOF
  if [ -n "$unfinished" ]; then
    say "$(echo $unfinished) has not finished: nothing is started"
  elif [ "${for_build:-}" != "$build" ]; then
    say "$build is the newest build that succeeded, and the newest publish ${newest:-(there is none)} was for '${for_build:-}'"
    start
  elif [ "$succeeded" = True ]; then
    say "$newest published $build: nothing is started"
  else
    retry_after=$(date -u -d "@$(($(date +%s) - RETRY_DELAY_SECONDS))" +%Y-%m-%dT%H:%M:%SZ)
    if awk -v decided="$decided" -v after="$retry_after" 'BEGIN { exit !(decided "" > after "") }'; then
      say "$newest failed on $build at $decided, inside the retry delay: nothing is started"
    else
      say "$newest failed on $build at $decided: retrying"
      start
    fi
  fi
fi

expired=$(printf '%s\n' "$runs" | awk -F '|' -v keep="$KEEP_RUNS" '
  NF { line[++count] = $0 }
  END {
    for (i = 1; i <= count - keep; i++) {
      split(line[i], field, "|")
      if (field[3] == "True" || field[3] == "False") print field[2]
    }
  }')
if [ -n "$expired" ]; then
  # shellcheck disable=SC2086
  kubectl --namespace "$RUNS_NAMESPACE" delete "$KIND.tekton.dev" --wait=false $expired
fi

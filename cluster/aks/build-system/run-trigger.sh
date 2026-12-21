#!/bin/sh
# Whether a run of one Pipeline or Task for one image is started now, and the
# runs that are kept: gtr's image-trigger.sh, over KIND, with three rules a
# line may add.
#
# triggers.sh runs this for each run `build-trigger` starts but chuggy's
# release, which gtr's trigger.sh starts: the builds, and the apply of
# infra/azure, whose `mode` is its SUBJECT_PARAM. Every rule but the three
# below is image-trigger.sh's, and argued in its header: one source, at most
# one unfinished run of the image, a run for the commit or the inputs the
# source holds, a failed run retried after RETRY_DELAY_SECONDS, the newest
# KEEP_RUNS kept.
#
# KIND IS WHAT DIFFERS. A two-platform image is two pods, one a platform, so
# its build is a PipelineRun of `build-two-platform-image`; a stage of a
# release is a TaskRun. KIND is `taskruns` or `pipelineruns`, and TASK the
# Task or the Pipeline its runs name, read off `taskRef` or `pipelineRef`
# accordingly. gtr's file is held to gtr's render, so this is a
# copy rather than an edit of it.
#
# NO_RETRY=true IS FOR A RUN THAT MUST NOT BE REPEATED BY A TIMER. A run that
# applies something and failed has left it partly changed, and running it
# again unread may change it further; a build that failed only wastes the
# minute. With it, a failed run for the commit or the inputs the source holds
# starts nothing at any age, and a person retries by deleting that run.
# Another commit or other inputs start a run as without it.
#
# WAIT_FOR_LAYER=<Kustomization> IS FOR A RUN THAT USES WHAT A LAYER APPLIES.
# The run reads its commit from one source, and the Task and scripts it runs
# from the cluster, which Flux applies from another reading of that commit; a
# run started first would run the new commit with the old Task. With it,
# nothing is started until that Kustomization in `flux-system` has
# `status.lastAppliedRevision` the revision the source holds. The read needs
# `get` on it, which triggers.yaml grants on `azure-apply` alone, the one
# layer a line waits for: a line that waits for another is refused by the
# API server, and starts nothing.
#
# NOT_ON=<day>[,<day>]... IS FOR A RUN A NODE'S DRAIN MUST NOT MEET. A run
# whose pod is evicted part way has left what it changes partly changed, and
# the days a line names are those on which its node may be drained. Each day
# is Monday to Sunday as UTC has it, read off the `date +%s` the retry delay
# is measured from; on a day it names nothing is started, a retry included,
# and the line is decided again the next minute. What has started runs on.
#
# A line that sets none is decided as image-trigger.sh decides it.
set -eu

say() {
  echo "trigger: $*"
}

refuse() {
  echo "trigger: $*" >&2
  exit 1
}

: "${SOURCES_NAMESPACE:?}" "${SOURCE:?}" "${RUNS_NAMESPACE:?}" "${KIND:?}" "${TASK:?}" "${IMAGE:?}"
: "${RUN_MANIFEST:?}" "${RETRY_DELAY_SECONDS:?}" "${KEEP_RUNS:?}"

case $KIND in
  taskruns) reference=taskRef ;;
  pipelineruns) reference=pipelineRef ;;
  *) refuse "KIND '$KIND' is neither taskruns nor pipelineruns" ;;
esac
case $RETRY_DELAY_SECONDS$KEEP_RUNS in
  *[!0-9]*) refuse "RETRY_DELAY_SECONDS and KEEP_RUNS are counts" ;;
esac
SUBJECT_PARAM=${SUBJECT_PARAM:-image}
case $SUBJECT_PARAM in
  *[!a-z]* | "") refuse "SUBJECT_PARAM '$SUBJECT_PARAM' is not a parameter name this writes into a query" ;;
esac
INPUTS_ANNOTATION=${INPUTS_ANNOTATION:-}
case $INPUTS_ANNOTATION in
  *[!A-Za-z0-9./-]*) refuse "INPUTS_ANNOTATION '$INPUTS_ANNOTATION' is not an annotation name this writes into a query" ;;
esac
[ "$KEEP_RUNS" -ge 1 ] || refuse "KEEP_RUNS of $KEEP_RUNS would delete the run the next comparison reads"
NO_RETRY=${NO_RETRY:-}
case $NO_RETRY in
  '' | true) ;;
  *) refuse "NO_RETRY '$NO_RETRY' is neither true nor unset" ;;
esac
WAIT_FOR_LAYER=${WAIT_FOR_LAYER:-}
case $WAIT_FOR_LAYER in
  *[!a-z0-9.-]*) refuse "WAIT_FOR_LAYER '$WAIT_FOR_LAYER' is not a Kustomization's name" ;;
esac
NOT_ON=${NOT_ON:-}
case $NOT_ON in
  ,* | *, | *,,* | *[!A-Za-z,]*) refuse "NOT_ON '$NOT_ON' is not days separated by commas" ;;
esac
for named in $(printf '%s\n' "$NOT_ON" | tr , ' '); do
  case $named in
    Sunday | Monday | Tuesday | Wednesday | Thursday | Friday | Saturday) ;;
    *) refuse "NOT_ON '$NOT_ON' names '$named', which is not a day" ;;
  esac
done
# The clock, read once: the day NOT_ON is held to, and the retry delay.
now=$(date +%s)

# The URL the source fetches, and the revision and the digest of the artifact
# it holds, the last two empty until it holds one.
source_of() {
  kubectl --namespace "$SOURCES_NAMESPACE" get gitrepositories.source.toolkit.fluxcd.io "$1" \
    --output 'jsonpath={.spec.url}{"|"}{.status.artifact.revision}{"|"}{.status.artifact.digest}{"\n"}'
}

# The commit of a revision Flux writes as `<branch>@sha1:<commit>`.
commit_of() {
  case $1 in
    *@sha1:*) ;;
    *) refuse "revision '$1' is not a branch and a commit" ;;
  esac
  commit=${1##*@sha1:}
  case $commit in
    *[!0-9a-f]*) refuse "revision '$1' names no commit hash" ;;
  esac
  [ "${#commit}" -eq 40 ] || refuse "revision '$1' names no full commit hash"
  printf '%s\n' "$commit"
}

# The read is an assignment of its own: a command substituted into a longer
# line fails without failing the line, and a read that failed would then be a
# source with no artifact.
held=$(source_of "$SOURCE")
IFS='|' read -r url revision digest <<EOF
$held
EOF

# Every run of KIND in the namespace, a line each: when it was created, its name,
# its Task, the image it was given, whether it succeeded (`True`, `False`, or
# neither while it runs), when that was decided, the commit it was given, and
# the inputs annotation, empty where there is none to read.
list_runs() {
  inputs_path=
  if [ -n "$INPUTS_ANNOTATION" ]; then
    inputs_path='{.metadata.annotations.'$(printf '%s' "$INPUTS_ANNOTATION" | sed 's/\./\\./g')'}'
  fi
  kubectl --namespace "$RUNS_NAMESPACE" get "$KIND.tekton.dev" \
    --output 'jsonpath={range .items[*]}{.metadata.creationTimestamp}{"|"}{.metadata.name}{"|"}{.spec.'"$reference"'.name}{"|"}{.spec.params[?(@.name=="'"$SUBJECT_PARAM"'")].value}{"|"}{.status.conditions[?(@.type=="Succeeded")].status}{"|"}{.status.conditions[?(@.type=="Succeeded")].lastTransitionTime}{"|"}{.spec.params[?(@.name=="commit")].value}{"|"}'"$inputs_path"'{"\n"}{end}'
}

# The runs of the image among those lines, oldest first.
of_the_image() {
  printf '%s\n' "$1" | awk -F '|' -v task="$TASK" -v image="$IMAGE" '$3 == task && $4 == image' | LC_ALL=C sort
}

# The names of the runs among those lines that have not finished.
unfinished_of() {
  printf '%s\n' "$1" | awk -F '|' 'NF && $5 != "True" && $5 != "False" { print $2 }'
}

listed=$(list_runs)
runs=$(of_the_image "$listed")

# The revision a Kustomization in flux-system last applied, empty until it
# has applied one.
applied_by() {
  kubectl --namespace flux-system get kustomizations.kustomize.toolkit.fluxcd.io "$1" \
    --output 'jsonpath={.status.lastAppliedRevision}{"\n"}'
}

start() {
  if [ -n "$NOT_ON" ]; then
    # 1970-01-01, day 0, was a Thursday.
    set -- Sunday Monday Tuesday Wednesday Thursday Friday Saturday
    shift $(( (now / 86400 + 4) % 7 ))
    day=$1
    case ,$NOT_ON, in
      *,"$day",*)
        say "it is $day, UTC, and no run of $IMAGE starts on $NOT_ON: nothing is started"
        return
        ;;
    esac
  fi
  if [ -n "$WAIT_FOR_LAYER" ]; then
    # An assignment of its own, as the source's read is.
    applied=$(applied_by "$WAIT_FOR_LAYER")
    if [ "$applied" != "$revision" ]; then
      say "$WAIT_FOR_LAYER has applied '$applied', not $revision: nothing is started"
      return
    fi
  fi
  case $url in
    *[!A-Za-z0-9:/._-]*) refuse "source address '$url' is not one this writes into a manifest" ;;
  esac
  created=$(sed \
    -e "s|@source-url@|$url|g" \
    -e "s|@source-commit@|$commit|g" \
    -e "s|@source-inputs@|$digest|g" \
    "$RUN_MANIFEST" | kubectl create --filename - --output name)
  created=${created##*/}
  say "started $created"

  listed=$(list_runs)
  runs=$(of_the_image "$listed")
  others=$(unfinished_of "$runs" | awk -v created="$created" '$0 != created')
  if [ -n "$others" ]; then
    kubectl --namespace "$RUNS_NAMESPACE" delete "$KIND.tekton.dev" --wait=false "$created"
    say "$(echo $others) had not finished either: $created is deleted, and the next minute decides again"
    runs=$(printf '%s\n' "$runs" | awk -F '|' -v created="$created" '$2 != created')
  fi
}

if [ -z "$revision" ]; then
  say "$SOURCE holds no artifact yet: nothing is started"
else
  commit=$(commit_of "$revision")
  # What the newest run is compared with: the commit the source holds, or the
  # digest of its inputs where INPUTS_ANNOTATION says that is what a run is for.
  held=$commit
  if [ -n "$INPUTS_ANNOTATION" ]; then
    case $digest in
      sha256:*) ;;
      *) refuse "digest '$digest' is not a sha256" ;;
    esac
    case ${digest#sha256:} in
      *[!0-9a-f]*) refuse "digest '$digest' is not a sha256" ;;
    esac
    [ "${#digest}" -eq 71 ] || refuse "digest '$digest' is not a full sha256"
    held=$digest
  fi
  unfinished=$(unfinished_of "$runs")
  IFS='|' read -r _ newest _ _ succeeded decided for_commit for_inputs <<EOF
$(printf '%s\n' "$runs" | tail -n 1)
EOF
  for_what=$for_commit
  [ -z "$INPUTS_ANNOTATION" ] || for_what=$for_inputs
  if [ -n "$unfinished" ]; then
    say "$(echo $unfinished) has not finished: nothing is started"
  elif [ "$for_what" != "$held" ]; then
    say "$SOURCE holds $held, and the newest run of $IMAGE ${newest:-(there is none)} was started for '$for_what'"
    start
  elif [ "$succeeded" = True ]; then
    say "$newest built $IMAGE at $held: nothing is started"
  elif [ -n "$NO_RETRY" ]; then
    say "$newest failed on $held at $decided, and is not retried: nothing is started until it is deleted"
  else
    retry_after=$(date -u -d "@$((now - RETRY_DELAY_SECONDS))" +%Y-%m-%dT%H:%M:%SZ)
    if awk -v decided="$decided" -v after="$retry_after" 'BEGIN { exit !(decided "" > after "") }'; then
      say "$newest failed on $held at $decided, inside the retry delay: nothing is started"
    else
      say "$newest failed on $held at $decided: retrying"
      start
    fi
  fi
fi

# Oldest first, so everything before the last KEEP_RUNS lines is older than
# every run kept. A run that has not finished is never deleted, wherever it
# sorts.
expired=$(printf '%s\n' "$runs" | awk -F '|' -v keep="$KEEP_RUNS" '
  NF { line[++count] = $0 }
  END {
    for (i = 1; i <= count - keep; i++) {
      split(line[i], field, "|")
      if (field[5] == "True" || field[5] == "False") print field[2]
    }
  }')
if [ -n "$expired" ]; then
  # shellcheck disable=SC2086
  kubectl --namespace "$RUNS_NAMESPACE" delete "$KIND.tekton.dev" --wait=false $expired
fi

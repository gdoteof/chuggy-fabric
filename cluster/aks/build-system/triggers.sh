#!/bin/sh
# Every trigger one CronJob runs, one after another, each minute.
#
# TRIGGERS is a file of lines `<name> <script> <VARIABLE=value>...`, `#`
# starting a comment: the script under /scripts, run with those variables over
# the CronJob's own environment. triggers.yaml says which file each CronJob
# reads, and each script says what its variables are.
#
# ONE TRIGGER THAT FAILS IS ONE LINE OF THE LOG. The rest still run, and the
# Job fails at the end, naming every one that failed, so a source that is
# gone does not stop every other image's build.
set -eu

: "${TRIGGERS:?}" "${SCRIPTS:?}"

status=$(mktemp)
trap 'rm -f "$status"' EXIT
failed=
while read -r name script variables; do
  case $name in
    '' | '#'*) continue ;;
  esac
  case $script in
    *[!a-z0-9.-]* | '') echo "triggers: $name names '$script', which is not a script here" >&2; failed="$failed $name"; continue ;;
  esac
  echo "triggers: $name"
  # Its status through a file: a pipeline's is its last command's.
  rm -f "$status"
  # shellcheck disable=SC2086
  { env $variables sh "$SCRIPTS/$script" 2>&1 || echo "$?" > "$status"; } < /dev/null | sed "s|^|$name: |"
  [ ! -e "$status" ] || failed="$failed $name"
done < "$TRIGGERS"

if [ -n "$failed" ]; then
  echo "triggers: failed:$failed" >&2
  exit 1
fi

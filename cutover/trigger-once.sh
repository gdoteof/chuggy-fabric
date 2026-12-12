#!/usr/bin/env bash
# Run one line of one of AKS's suspended build-system triggers, once, while
# gtr's triggers still run (cutover/README.md, "Before").
#
#     trigger-once.sh <aks-context> build|publish <line> [--apply]
#
# `build` is the CronJob `build-trigger`, which reads runs/build-triggers;
# `publish` is `publish-trigger`, which reads runs/publish-triggers. <line> is
# a line's first word, e.g. `release`. A Job is made from the CronJob's own
# template, in `chuggy-triggers`, as its service account and with its
# admission, changed only so triggers.sh is handed that one line: one pass of
# one trigger, as the CronJob would run it in a minute where it ran.
#
# THE PUBLISH LINES `contract`, `chuggy-linux` AND `chuggy-darwin` ARE
# REFUSED. Each makes a GitHub release (of the worker contract on
# kasofsk/chuggy, and of the runners on kasofsk/chuggy-linux and
# kasofsk/chuggy-darwin), and gtr's triggers make the same ones while they
# run: run here too, each would be made twice. They first run on AKS when its
# triggers are resumed at the switch, and gtr's stopped in the same change.
#
# Without --apply it prints the Job it would create and creates nothing.
set -o errexit -o nounset -o pipefail

usage() { sed -n 's/^#     //p' "$0" >&2; exit 2; }
[ $# -ge 3 ] && [ $# -le 4 ] || usage
context=$1 kind=$2 line=$3 apply=
case ${4-} in --apply) apply=1 ;; '') ;; *) usage ;; esac
case $kind in build | publish) ;; *) usage ;; esac
[[ $line =~ ^[a-z0-9-]+$ ]] || usage
if [ "$kind" = publish ]; then
  case $line in
    contract | chuggy-linux | chuggy-darwin)
      echo "trigger-once.sh: publish $line makes a GitHub release, which gtr's trigger makes too; it waits for the switch" >&2
      exit 1 ;;
  esac
fi

cronjob=$kind-trigger
k=(kubectl --context "$context" -n chuggy-triggers)
template=$("${k[@]}" get cronjob "$cronjob" -o json)

job=$(CRONJOB_JSON=$template LINE=$line python3 - "$cronjob" <<'PY'
import json, os, sys, time
cronjob = json.loads(os.environ["CRONJOB_JSON"])
line = os.environ["LINE"]
spec = cronjob["spec"]["jobTemplate"]["spec"]
containers = spec["template"]["spec"]["containers"]
if len(containers) != 1 or containers[0].get("command") != ["/bin/sh", "/scripts/triggers.sh"]:
    sys.exit(f"trigger-once.sh: {sys.argv[1]} no longer runs triggers.sh as its one container")
container = containers[0]
if not any(e["name"] == "TRIGGERS" for e in container.get("env", [])):
    sys.exit(f"trigger-once.sh: {sys.argv[1]} names no TRIGGERS file")
container["env"].append({"name": "TRIGGER_LINE", "value": line})
container["command"] = ["/bin/sh", "-c",
    'grep "^$TRIGGER_LINE " "$TRIGGERS" >/tmp/one || { echo "no line $TRIGGER_LINE in $TRIGGERS" >&2; exit 1; }\n'
    'TRIGGERS=/tmp/one exec /bin/sh /scripts/triggers.sh']
labels = dict((spec["template"].get("metadata") or {}).get("labels") or {})
name = f"{sys.argv[1]}-once-{line}"[:52] + f"-{int(time.time()) % 100000000}"
print(json.dumps({
    "apiVersion": "batch/v1", "kind": "Job",
    "metadata": {"name": name, "namespace": cronjob["metadata"]["namespace"],
                 "labels": {**labels, "chuggy.dev/trigger-once": line}},
    "spec": spec,
}, indent=2))
PY
)

suspended=$(printf '%s' "$template" | python3 -c 'import json,sys; print(json.load(sys.stdin)["spec"].get("suspend", False))')
[ "$suspended" = True ] || echo "# $cronjob is not suspended: it runs this line every minute already"
printf '%s\n' "$job"
if [ -z "$apply" ]; then
  echo "# dry run: --apply creates this Job"
  exit 0
fi
name=$(printf '%s' "$job" | python3 -c 'import json,sys; print(json.load(sys.stdin)["metadata"]["name"])')
printf '%s' "$job" | "${k[@]}" create -f -
echo "# follow it: kubectl --context $context -n chuggy-triggers logs -f job/$name"

#!/usr/bin/env bash
# Move every principal in AKS's restored `chuggy` database from gtr's issuer
# to AKS's (cutover/README.md, "Data: principals").
#
#     principals.sh <aks-context> [--check | --apply]
#
# With neither, it prints what it would run and runs nothing. --check starts
# a pod in `postgres-setup`, runs principals.sql with commit=0, which does
# everything and rolls it back, and prints its report. --apply runs it with
# commit=1. The pod reads the administrator's password from its Secret, which
# is not printed, and is deleted at the end.
#
# principals.sql reads every table and moves each principal it finds;
# its header says what it moves, what it leaves and what it refuses.
set -o errexit -o nounset -o pipefail

OLD_ISSUER=https://auth.vteng.io
NEW_ISSUER=https://auth.chug.gy
# postgres.sh's image: cluster/aks/postgres-setup's psql, Azure's major.
IMAGE=postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e
POD=cutover-principals
HERE=$(cd "$(dirname "$0")" && pwd)

usage() {
  sed -n 's/^#     //p' "$0" >&2
  exit 2
}
refuse() { echo "principals.sh: $*" >&2; exit 1; }

[ $# -ge 1 ] && [ $# -le 2 ] || usage
context=$1
run= commit=0
case ${2-} in
  '') ;;
  --check) run=1 ;;
  --apply) run=1 commit=1 ;;
  *) usage ;;
esac

step() {
  printf '+ %s\n' "$1"
  [ -z "$run" ] || eval "$1"
}
note() { printf '# %s\n' "$*"; }
q() { printf '%q' "$1"; }

ns="kubectl --context $(q "$context") -n postgres-setup"
if [ -n "$run" ]; then
  host=$(kubectl --context "$context" -n flux-system get configmap azure-settings -o jsonpath='{.data.POSTGRES_HOST}')
  [ -n "$host" ] || refuse "the azure-settings ConfigMap names no POSTGRES_HOST"
else
  host='<azure-settings POSTGRES_HOST>'
fi

overrides=$(cat <<JSON
{"spec":{"automountServiceAccountToken":false,"restartPolicy":"Never",
 "securityContext":{"runAsNonRoot":true,"runAsUser":70,"runAsGroup":70,"fsGroup":70,
   "seccompProfile":{"type":"RuntimeDefault"}},
 "containers":[{"name":"$POD","image":"$IMAGE","command":["sleep","3600"],
   "env":[{"name":"PGHOST","value":"$host"},{"name":"PGDATABASE","value":"chuggy"},
     {"name":"PGUSER","value":"chuggyadmin"},{"name":"PGSSLMODE","value":"require"},
     {"name":"PGPASSWORD","valueFrom":{"secretKeyRef":{"name":"postgres-admin","key":"password"}}}],
   "resources":{"requests":{"cpu":"100m","memory":"64Mi"},"limits":{"memory":"256Mi"}},
   "securityContext":{"allowPrivilegeEscalation":false,"readOnlyRootFilesystem":true,
     "capabilities":{"drop":["ALL"]}},
   "volumeMounts":[{"name":"work","mountPath":"/work"}]}],
 "volumes":[{"name":"work","emptyDir":{}}]}}
JSON
)

case $commit in
  1) note "--apply: principals move from $OLD_ISSUER to $NEW_ISSUER, committed" ;;
  *) [ -n "$run" ] && note "--check: everything runs, then rolls back" || note "dry run: --check reports, --apply commits" ;;
esac
step "$ns run $POD --restart=Never --image=$IMAGE --overrides=$(q "$overrides")"
[ -z "$run" ] || trap "$ns delete pod $POD --wait=false >/dev/null 2>&1 || true" EXIT
step "$ns wait --for=condition=Ready pod/$POD --timeout=5m"
step "$ns exec -i $POD -- sh -c 'cat >/work/principals.sql' <$(q "$HERE/principals.sql")"
step "$ns exec $POD -- psql -X -v ON_ERROR_STOP=1 -v old_issuer=$OLD_ISSUER -v new_issuer=$NEW_ISSUER -v commit=$commit -f /work/principals.sql 2>&1 | sed 's/^psql:[^ ]* //'"

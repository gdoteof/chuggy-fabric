#!/usr/bin/env bash
# Move every principal in AKS's restored `chuggy` database from gtr's issuer
# to AKS's, and the artifact directories named for them (cutover/README.md,
# "Data: principals").
#
#     principals.sh <aks-context> [--check | --apply]
#
# With neither, it prints what it would run and runs nothing. --check starts
# a pod in `postgres-setup`, runs principals.sql with commit=0, which does
# everything and rolls it back, and prints its report; then mounts
# `chuggy-artifacts` read-only and reports the directories it would rename.
# --apply runs principals.sql with commit=1, then renames them. The pods read
# the administrator's password from its Secret, which is not printed, and are
# deleted at the end.
#
# principals.sql reads every table and moves each principal it finds; its
# header says what it moves, what it leaves and what it refuses.
#
# THE DIRECTORIES. A member's own sessions keep their transcripts on
# `chuggy-artifacts` under a directory named for the member's partition,
# itself named for their principal (principals-directories.sql's header).
# For each member, the directory under the old issuer's name is renamed to
# the new's, in a pod mounting the claim as the servers' user, 1000. A name
# held on both sides is refused. Then every batch the database says a
# member's session stored must be a file where chuggy now reads it. The plan
# is read from the database as it stands, before or after the move, so a run
# that stopped between the two renames what is left. The claim must be
# mounted by nothing else, as claims.sh requires.
set -o errexit -o nounset -o pipefail

OLD_ISSUER=https://auth.vteng.io
NEW_ISSUER=https://auth.chug.gy
# postgres.sh's image: cluster/aks/postgres-setup's psql, Azure's major.
IMAGE=postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e
# claims.sh's image.
CLAIM_IMAGE=busybox:1.37
POD=cutover-principals
CLAIM_POD=cutover-principals-artifacts
CLAIM=chuggy-artifacts
CLAIM_UID=1000
HERE=$(cd "$(dirname "$0")" && pwd)

usage() {
  sed -n 's/^#     //p' "$0" >&2
  exit 2
}
refuse() { echo "principals.sh: $*" >&2; exit 1; }

[ $# -ge 1 ] && [ $# -le 2 ] || usage
context=$1
run='' commit=0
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

k="kubectl --context $(q "$context")"
ns="$k -n postgres-setup"
cns="$k -n chuggy"
if [ -n "$run" ]; then
  host=$(kubectl --context "$context" -n flux-system get configmap azure-settings -o jsonpath='{.data.POSTGRES_HOST}')
  [ -n "$host" ] || refuse "the azure-settings ConfigMap names no POSTGRES_HOST"
  users=$(kubectl --context "$context" -n chuggy get pods -o jsonpath='{range .items[*]}{.metadata.name}{" "}{range .spec.volumes[*]}{.persistentVolumeClaim.claimName}{" "}{end}{"\n"}{end}' |
    awk -v claim="$CLAIM" -v pod="$CLAIM_POD" '$1 != pod { for (i = 2; i <= NF; i++) if ($i == claim) print $1 }')
  [ -z "$users" ] || refuse "chuggy/$CLAIM is mounted by ${users//$'\n'/ }: the servers are to be stopped (Freeze)"
else
  host='<azure-settings POSTGRES_HOST>'
fi

overrides=$(cat <<JSON
{"spec":{"automountServiceAccountToken":false,"enableServiceLinks":false,"restartPolicy":"Never",
 "terminationGracePeriodSeconds":0,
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
read_only=true
[ "$commit" = 0 ] || read_only=false
claim_overrides=$(cat <<JSON
{"spec":{"automountServiceAccountToken":false,"enableServiceLinks":false,"restartPolicy":"Never",
 "terminationGracePeriodSeconds":0,
 "securityContext":{"runAsNonRoot":true,"runAsUser":$CLAIM_UID,"runAsGroup":$CLAIM_UID,
   "seccompProfile":{"type":"RuntimeDefault"}},
 "containers":[{"name":"$CLAIM_POD","image":"$CLAIM_IMAGE","command":["sleep","3600"],
   "securityContext":{"allowPrivilegeEscalation":false,"readOnlyRootFilesystem":true,
     "capabilities":{"drop":["ALL"]}},
   "volumeMounts":[{"name":"claim","mountPath":"/claim","readOnly":$read_only}]}],
 "volumes":[{"name":"claim","persistentVolumeClaim":{"claimName":"$CLAIM","readOnly":$read_only}}]}}
JSON
)

# In the claim's pod, from the plan on stdin: each rename, then each file.
# $1 is 1 to rename, 0 to report what would be renamed.
# shellcheck disable=SC2016
directories='set -eu
cd /claim
plan=$(cat)
echo "$plan" | grep "^rename " | while read -r _ tenant old new; do
  if [ -e "$tenant/$old" ] && [ -e "$tenant/$new" ]; then
    echo "principals.sh: $tenant/$old and $tenant/$new are both there" >&2; exit 1
  elif [ -e "$tenant/$old" ]; then
    if [ "$1" = 1 ]; then mv "$tenant/$old" "$tenant/$new"; echo "# renamed $tenant/$old -> $new"
    else echo "# would rename $tenant/$old -> $new"; fi
  elif [ -e "$tenant/$new" ]; then echo "# already renamed: $tenant/$new"
  else echo "# no artifacts under $tenant/$old"; fi
done
files=0 missing=0
for path in $(echo "$plan" | sed -n "s/^file //p"); do
  files=$((files + 1))
  [ -f "$path" ] || { missing=$((missing + 1)); echo "principals.sh: no file at $path" >&2; }
done
[ "$1" = 1 ] || [ "$missing" = 0 ] || echo "# (before a rename, its files are looked for under the name the database holds now)"
[ "$missing" = 0 ] || exit 1
echo "# every batch a member stored is where chuggy reads it: $files files"'

pods=() plan=''
cleanup() {
  [ -z "$plan" ] || rm -f "$plan"
  for pod in "${pods[@]}"; do
    eval "$pod --wait=true --timeout=2m" >/dev/null 2>&1 || true
  done
}
[ -z "$run" ] || trap cleanup EXIT

case $commit in
  1) note "--apply: principals move from $OLD_ISSUER to $NEW_ISSUER, committed; then the directories" ;;
  *) if [ -n "$run" ]; then note "--check: everything runs, then rolls back; the directories are only read"
     else note "dry run: --check reports, --apply commits"; fi ;;
esac
[ -z "$run" ] || plan=$(mktemp)
pods+=("$ns delete pod $POD")
step "$ns run $POD --restart=Never --image=$IMAGE --overrides=$(q "$overrides")"
step "$ns wait --for=condition=Ready pod/$POD --timeout=5m"
step "tar -C $(q "$HERE") -cf - principals.sql principals-directories.sql | $ns exec -i $POD -- tar -C /work -xf -"
step "$ns exec $POD -- psql -X -v ON_ERROR_STOP=1 -v old_issuer=$OLD_ISSUER -v new_issuer=$NEW_ISSUER -v commit=$commit -f /work/principals.sql 2>&1 | sed 's/^psql:[^ ]* //'"
step "$ns exec $POD -- psql -X -At -v old_issuer=$OLD_ISSUER -v new_issuer=$NEW_ISSUER -f /work/principals-directories.sql >\$plan"
pods+=("$cns delete pod $CLAIM_POD")
step "$cns run $CLAIM_POD --restart=Never --image=$CLAIM_IMAGE --overrides=$(q "$claim_overrides")"
step "$cns wait --for=condition=Ready pod/$CLAIM_POD --timeout=10m"
step "$cns exec -i $CLAIM_POD -- sh -c $(q "$directories") sh $commit <\$plan"

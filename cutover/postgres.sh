#!/usr/bin/env bash
# Move gtr's six databases to the Azure Postgres server (cutover/README.md,
# "Data: Postgres").
#
#     postgres.sh dump    <gtr-context> <directory> [--apply]
#     postgres.sh empty   <aks-context>             [--apply]
#     postgres.sh restore <aks-context> <directory> [--apply]
#
# Without --apply each prints what it would run and runs nothing that reads a
# database or changes anything; with it, it prints each step and runs it.
#
# DUMP, on gtr, with writes stopped: for each database, counts.sql's answer,
# `pg_dump -Fc`, counts.sql's answer again, which must be the same (else
# something wrote during the dump and the freeze is not whole), and a read of
# the whole archive back by gtr's own pg_restore. They are run in gtr's Postgres pod
# as `postgres` over its local socket, so no password is read. <directory> is
# made and must be empty; it ends with `<db>.dump`, `<db>.counts` and
# SHA256SUMS. It holds every row of production: keep it on an encrypted disk,
# and delete it once the next daily copy has run on AKS.
#
# EMPTY, on AKS: drops the six (azure-postgres.sh empty) and deletes the
# postgres-setup layer's three Jobs, so the layer makes them again and they
# make the five databases again, empty. Everything that connects to them is
# stopped first (README.md here, "Rehearsal").
#
# RESTORE, on AKS: once the three Jobs have completed again, starts a pod in
# `postgres-setup`, copies the dumps and azure-postgres.sh into it, runs
# `azure-postgres.sh restore`, which refuses anything not empty and compares
# every count with gtr's, copies the AKS counts back beside gtr's, and deletes
# the pod. The pod reads the administrator's and `postgres_backup`'s
# passwords from their Secrets; neither is printed.
set -o errexit -o nounset -o pipefail

DATABASES=(chuggy hydra kratos keto sirdocalot chuggy_suite_fixtures)
SETUP_JOBS=(chuggy-database ory-database sirdocalot-database)
# cluster/aks/postgres-setup's psql image, which is Azure's major.
IMAGE=postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e
POD=cutover-postgres
HERE=$(cd "$(dirname "$0")" && pwd)

usage() {
  sed -n 's/^#     //p' "$0" >&2
  exit 2
}
refuse() { echo "postgres.sh: $*" >&2; exit 1; }

[ $# -ge 2 ] || usage
mode=$1 context=$2
shift 2
dir= apply=
for arg in "$@"; do
  case $arg in
    --apply) apply=1 ;;
    -*) usage ;;
    *) [ -z "$dir" ] || usage; dir=$arg ;;
  esac
done
case $mode in
  dump | restore) [ -n "$dir" ] || usage ;;
  empty) [ -z "$dir" ] || usage ;;
  *) usage ;;
esac

# Print a step, and run it under --apply. The step is a shell string so its
# pipes and redirections print as they run.
step() {
  printf '+ %s\n' "$1"
  [ -z "$apply" ] || eval "$1"
}
note() { printf '# %s\n' "$*"; }
q() { printf '%q' "$1"; }

k="kubectl --context $(q "$context")"

# ------------------------------------------------------------------ dump ----
if [ "$mode" = dump ]; then
  gtr="$k -n chuggy exec -i postgres-0 -c postgres --"
  d=$(q "$dir")
  if [ -n "$apply" ]; then
    if [ -e "$dir" ] && [ -n "$(ls -A "$dir")" ]; then refuse "$dir is not empty"; fi
    mkdir -p "$dir"
    chmod 700 "$dir"
    on_gtr=$(eval "$gtr psql -X -At -U postgres -d postgres -c \"SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1\"")
    for db in "${DATABASES[@]}"; do
      grep -qx "$db" <<<"$on_gtr" || refuse "gtr has no database $db"
    done
    left=$(grep -vx -e postgres "${DATABASES[@]/#/-e}" <<<"$on_gtr" || true)
    note "gtr's databases moved: ${DATABASES[*]}"
    note "left behind: postgres (empty)${left:+, and }$(echo $left)"
  else
    note "dry run: the six databases ${DATABASES[*]} from gtr into $dir; --apply runs it"
  fi
  for db in "${DATABASES[@]}"; do
    step "$gtr psql -X -At -U postgres -d $db -v ON_ERROR_STOP=1 -f - <$(q "$HERE/counts.sql") >$d/$db.counts"
    step "$gtr pg_dump -U postgres --format=custom --dbname=$db >$d/$db.dump"
    step "$gtr psql -X -At -U postgres -d $db -v ON_ERROR_STOP=1 -f - <$(q "$HERE/counts.sql") >$d/$db.counts.after"
    step "cmp $d/$db.counts $d/$db.counts.after || { echo '$db changed during its dump: writes are not stopped' >&2; exit 1; }"
    # Every block, not only the table of contents: --list stops reading at its
    # end, and the rest of the archive, still being sent, breaks the exec.
    step "$gtr pg_restore --file=/dev/null <$d/$db.dump"
    step "rm $d/$db.counts.after"
    if [ -n "$apply" ]; then
      note "$db: $(stat -c %s "$dir/$db.dump") bytes, $(grep -c '^table ' "$dir/$db.counts") tables, $(grep -c '^sequence ' "$dir/$db.counts") sequences"
    fi
  done
  step "(cd $d && sha256sum ${DATABASES[*]/%/.dump} ${DATABASES[*]/%/.counts} >SHA256SUMS)"
  exit 0
fi

# ---------------------------------------------------------- empty, restore --
ns="$k -n postgres-setup"
if [ -n "$apply" ]; then
  host=$(eval "$k -n flux-system get configmap azure-settings -o jsonpath='{.data.POSTGRES_HOST}'")
  [ -n "$host" ] || refuse "the azure-settings ConfigMap names no POSTGRES_HOST"
else
  host='<azure-settings POSTGRES_HOST>'
fi

if [ "$mode" = restore ]; then
  for db in "${DATABASES[@]}"; do
    [ -s "$dir/$db.dump" ] && [ -s "$dir/$db.counts" ] || refuse "$dir has no $db.dump and $db.counts"
  done
  (cd "$dir" && sha256sum --check --quiet SHA256SUMS) || refuse "$dir does not match its SHA256SUMS"
  if [ -n "$apply" ]; then
    done_jobs=$(eval "$ns get jobs -o jsonpath='{range .items[?(@.status.succeeded==1)]}{.metadata.name}{\" \"}{end}'")
    for job in "${SETUP_JOBS[@]}"; do
      grep -qw -- "$job" <<<"$done_jobs" ||
        refuse "postgres-setup's Job $job has not completed; after \`empty\` the layer makes it again within its interval"
    done
  fi
fi

overrides=$(cat <<JSON
{"spec":{"automountServiceAccountToken":false,"restartPolicy":"Never",
 "securityContext":{"runAsNonRoot":true,"runAsUser":70,"runAsGroup":70,"fsGroup":70,
   "seccompProfile":{"type":"RuntimeDefault"}},
 "containers":[{"name":"$POD","image":"$IMAGE","command":["sleep","14400"],
   "env":[{"name":"PGHOST","value":"$host"},{"name":"PGDATABASE","value":"postgres"},
     {"name":"PGUSER","value":"chuggyadmin"},{"name":"PGSSLMODE","value":"require"},
     {"name":"PGPASSWORD","valueFrom":{"secretKeyRef":{"name":"postgres-admin","key":"password"}}},
     {"name":"BACKUP_PASSWORD","valueFrom":{"secretKeyRef":{"name":"postgres-backup","key":"password"}}}],
   "resources":{"requests":{"cpu":"250m","memory":"256Mi"},"limits":{"memory":"2Gi"}},
   "securityContext":{"allowPrivilegeEscalation":false,"readOnlyRootFilesystem":true,
     "capabilities":{"drop":["ALL"]}},
   "volumeMounts":[{"name":"work","mountPath":"/work"},{"name":"tmp","mountPath":"/tmp"}]}],
 "volumes":[{"name":"work","emptyDir":{}},{"name":"tmp","emptyDir":{}}]}}
JSON
)

[ -n "$apply" ] || note "dry run: --apply runs it"
step "$ns run $POD --restart=Never --image=$IMAGE --overrides=$(q "$overrides")"
[ -z "$apply" ] || trap "$ns delete pod $POD --wait=false >/dev/null 2>&1 || true" EXIT
step "$ns wait --for=condition=Ready pod/$POD --timeout=5m"
step "tar -C $(q "$HERE") -cf - azure-postgres.sh counts.sql | $ns exec -i $POD -- tar -C /work -xf -"

if [ "$mode" = empty ]; then
  step "$ns exec $POD -- sh /work/azure-postgres.sh empty"
  step "$ns delete job ${SETUP_JOBS[*]}"
  note "the postgres-setup layer makes the three Jobs again, and they the five databases, empty;"
  note "\`postgres.sh restore\` waits for none of it, and refuses until they have completed"
  exit 0
fi

d=$(q "$dir")
files="SHA256SUMS ${DATABASES[*]/%/.dump} ${DATABASES[*]/%/.counts}"
step "tar -C $d -cf - $files | $ns exec -i $POD -- sh -c 'mkdir -p /work/dumps && tar -C /work/dumps -xf - && cd /work/dumps && sha256sum -c SHA256SUMS >/dev/null'"
step "$ns exec $POD -- sh /work/azure-postgres.sh restore /work/dumps"
for db in "${DATABASES[@]}"; do
  step "$ns exec $POD -- cat /work/dumps/$db.aks-counts >$d/$db.aks-counts"
done

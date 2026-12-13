#!/usr/bin/env bash
# Run SQL against AKS's Azure Database for PostgreSQL as its administrator,
# from a pod in `postgres-setup` (cutover/README.md, "Verify" and "After").
#
#     aks-psql.sh <aks-context> [--database <name>] <file.sql
#
# The SQL is read from stdin and run by `psql -XA -v ON_ERROR_STOP=1`, its
# answer printed. The pod reads the administrator's password from its Secret,
# which is not printed, and is deleted at the end. It reads and writes
# whatever the SQL says: a query that only reads starts with
# `SET default_transaction_read_only = on;`, as the runbook's do.
set -o errexit -o nounset -o pipefail

# postgres.sh's image: cluster/aks/postgres-setup's psql, Azure's major.
IMAGE=postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e
POD=cutover-psql

usage() {
  sed -n 's/^#     //p' "$0" >&2
  exit 2
}
[ $# -ge 1 ] || usage
context=$1
shift
database=chuggy
while [ $# -gt 0 ]; do
  case $1 in
    --database) [ $# -ge 2 ] || usage; database=$2; shift 2 ;;
    *) usage ;;
  esac
done

k=(kubectl --context "$context" -n postgres-setup)
host=$(kubectl --context "$context" -n flux-system get configmap azure-settings -o jsonpath='{.data.POSTGRES_HOST}')
[ -n "$host" ] || { echo "aks-psql.sh: the azure-settings ConfigMap names no POSTGRES_HOST" >&2; exit 1; }
sql=$(cat)

overrides=$(cat <<JSON
{"spec":{"automountServiceAccountToken":false,"enableServiceLinks":false,"restartPolicy":"Never",
 "terminationGracePeriodSeconds":0,
 "securityContext":{"runAsNonRoot":true,"runAsUser":70,"runAsGroup":70,
   "seccompProfile":{"type":"RuntimeDefault"}},
 "containers":[{"name":"$POD","image":"$IMAGE","command":["sleep","600"],
   "env":[{"name":"PGHOST","value":"$host"},{"name":"PGDATABASE","value":"$database"},
     {"name":"PGUSER","value":"chuggyadmin"},{"name":"PGSSLMODE","value":"require"},
     {"name":"PGPASSWORD","valueFrom":{"secretKeyRef":{"name":"postgres-admin","key":"password"}}}],
   "resources":{"requests":{"cpu":"50m","memory":"32Mi"},"limits":{"memory":"128Mi"}},
   "securityContext":{"allowPrivilegeEscalation":false,"readOnlyRootFilesystem":true,
     "capabilities":{"drop":["ALL"]}}}]}}
JSON
)

trap '"${k[@]}" delete pod "$POD" --wait=true --timeout=2m >/dev/null 2>&1 || true' EXIT
"${k[@]}" run "$POD" --restart=Never --image="$IMAGE" --overrides="$overrides" >/dev/null
"${k[@]}" wait --for=condition=Ready "pod/$POD" --timeout=5m >/dev/null
printf '%s\n' "$sql" | "${k[@]}" exec -i "$POD" -- psql -XA -v ON_ERROR_STOP=1 -f -

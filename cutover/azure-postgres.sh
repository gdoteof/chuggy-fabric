#!/bin/sh
# Empty the Azure Postgres server's six cutover databases, or restore gtr's
# into them and hold each to gtr's counts. postgres.sh runs this in a pod in
# `postgres-setup`, the one namespace that reaches the server, with the dumps
# it took on gtr copied in; tests/cutover-postgres.py runs it against a local
# server made to answer as Azure's does.
#
#     azure-postgres.sh empty
#     azure-postgres.sh restore <directory>
#
# EMPTY drops each of the six that exists, as its owner role, which the
# administrator may SET ROLE to (it owns none itself, and DROP DATABASE is the
# owner's). Nothing may be connected to them: the workloads that use them are
# scaled to nothing first (cutover/README.md). The postgres-setup layer's Jobs
# then make the five it makes again, empty; postgres.sh deletes them so the
# layer does.
#
# RESTORE: <directory> holds, for each database below, `<db>.dump` (pg_dump -Fc) and
# `<db>.counts` (counts.sql's answer on gtr, taken with the dump). This writes
# `<db>.aks-counts` beside them and exits non-zero unless every pair agrees.
#
# THE COUNTS ARE READ AS EACH DATABASE'S OWNER, after the check that every
# relation is its owner's (in `chuggy`, `chuggy_owner`'s or
# `chuggy_boundary_owner`'s, whose privileges `chuggy_owner` holds). gtr's are
# read as its superuser, which sees every row. An owner does too, of a table
# under row-level security that does not FORCE it, as chuggy's
# `service_lease` does not; `postgres_backup` sees none of that table's rows,
# so its counts would differ from gtr's after a whole restore. A table that
# FORCEs it would show the owner only what a policy allows, and fail the
# comparison rather than pass it. `postgres_backup` is held instead to
# CONNECT on each of the six, so the daily copy takes them all.
#
# Environment: PGHOST (and PGPORT, PGSSLMODE), PGUSER, the server's
# administrator, and PGPASSWORD its password.
#
# THE TARGET IS WHAT postgres-setup MADE AND NOTHING MORE. Every database but
# `chuggy_suite_fixtures` must exist and hold no relation and no schema beyond
# `public`, which is what cluster/aks/postgres-setup leaves after
# `postgres.sh empty`. A database that holds anything is refused before any is
# touched, so a run never lands on top of the release's migration, Ory's, or
# an earlier restore.
#
# OWNERS. The administrator is no superuser; it restores each database as the
# owner role postgres-setup makes, which it may SET ROLE to:
#
#   chuggy                   as chuggy_owner, keeping gtr's owners and grants:
#                            chuggy_boundary_owner owns the boundary functions
#                            and every login's grant is the migrations', and
#                            the roles are the same names on both servers.
#   hydra, kratos, keto      as <db>_owner, keeping owners and grants (<db>_app).
#   sirdocalot               as sirdocalot_owner, with no owners or grants: on
#                            gtr its one role is `sirdocalot`, which AKS does
#                            not make; it owns everything, as there.
#   chuggy_suite_fixtures    as chuggy_owner, with no owners or grants: kept,
#                            not served, and made here, as chuggy's is made.
#
# A kept database's dump is first read for every role it names as an owner or
# grantee, and a role the server lacks is refused before any restore. `public`
# itself, its owner and its grants, is postgres-setup's and is not restored.
#
# Each database is one transaction (`--single-transaction --exit-on-error`):
# it is restored whole or left empty.
set -eu

usage="usage: azure-postgres.sh empty | azure-postgres.sh restore <directory>"
mode=${1:?$usage}
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}"
here=$(cd "$(dirname "$0")" && pwd)

DATABASES="chuggy hydra kratos keto sirdocalot chuggy_suite_fixtures"

refuse() { echo "$mode: $*" >&2; exit 1; }
say() { echo "$mode: $*"; }
q() { psql -X -q -At -v ON_ERROR_STOP=1 "$@"; }

owner_of() {
  case $1 in
    chuggy | chuggy_suite_fixtures) echo chuggy_owner ;;
    sirdocalot) echo sirdocalot_owner ;;
    *) echo "$1_owner" ;;
  esac
}
keeps_owners() {
  case $1 in sirdocalot | chuggy_suite_fixtures) return 1 ;; *) return 0 ;; esac
}

# What a database holds beyond what postgres-setup leaves in it: each schema,
# relation and function outside the system's and not an extension's (Ory's
# Job creates the extensions Ory needs), one a line.
holds() {
  q --dbname="$1" --command="
    SELECT 'schema ' || nspname FROM pg_namespace
     WHERE nspname NOT IN ('public', 'information_schema') AND nspname NOT LIKE 'pg\\_%'
    UNION ALL
    SELECT 'relation ' || n.nspname || '.' || c.relname
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%'
       AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
                          AND d.objid = c.oid AND d.deptype = 'e')
    UNION ALL
    SELECT 'function ' || n.nspname || '.' || p.proname
      FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
       AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass
                          AND d.objid = p.oid AND d.deptype = 'e')"
}

# Every role a dump names as an owner, a grantee, a grantor or in a default
# privilege, one a line.
roles_named() {
  {
    # The TOC's last field is the entry's owner.
    pg_restore --list "$1" | sed -n 's/^[0-9][0-9]*; [0-9][0-9]* [0-9][0-9]* .* \([^ ][^ ]*\)$/\1/p'
    pg_restore --file=- "$1" --schema-only |
      sed -n -e 's/^GRANT .* TO \([^ ;]*\).*;$/\1/p' \
             -e 's/^REVOKE .* FROM \([^ ;]*\).*;$/\1/p' \
             -e 's/^ALTER DEFAULT PRIVILEGES FOR ROLE \([^ ]*\) .*$/\1/p' \
             -e 's/^SET SESSION AUTHORIZATION \([^ ;]*\);$/\1/p' \
             -e 's/.* OWNER TO \([^ ;]*\);$/\1/p'
  } | tr -d '"' | grep -v -x -e PUBLIC -e '-' | sort -u
}

if [ "$mode" = empty ]; then
  [ $# = 1 ] || refuse "$usage"
  existing=$(q --dbname=postgres --command="SELECT datname FROM pg_database ORDER BY 1")
  for db in $DATABASES; do
    if printf '%s\n' "$existing" | grep -qx "$db"; then
      owner=$(owner_of "$db")
      say "dropping $db as $owner"
      q --dbname=postgres --command="SET ROLE $owner" --command="DROP DATABASE $db"
    else
      say "$db does not exist"
    fi
  done
  exit 0
fi
[ "$mode" = restore ] && [ $# = 2 ] || refuse "$usage"
dir=$2
counts_sql=$here/counts.sql

[ -d "$dir" ] || refuse "no directory $dir"
for db in $DATABASES; do
  [ -s "$dir/$db.dump" ] || refuse "$dir/$db.dump is missing"
  [ -s "$dir/$db.counts" ] || refuse "$dir/$db.counts is missing"
  pg_restore --list "$dir/$db.dump" >/dev/null || refuse "$db.dump does not read"
done

# ------------------------------------------------------------- preflight ----
server_roles=$(q --dbname=postgres --command="SELECT rolname FROM pg_roles ORDER BY 1")
existing=$(q --dbname=postgres --command="SELECT datname FROM pg_database ORDER BY 1")
for db in $DATABASES; do
  if printf '%s\n' "$existing" | grep -qx "$db"; then
    held=$(holds "$db") || refuse "cannot read $db as $PGUSER"
    [ -z "$held" ] ||
      refuse "$db is not empty, it holds $(printf '%s\n' "$held" | head -n 5 | paste -s -d ';' -): empty it first (postgres.sh empty)"
  elif [ "$db" != chuggy_suite_fixtures ]; then
    refuse "$db does not exist: postgres-setup has not made it"
  fi
  if keeps_owners "$db"; then
    missing=$(roles_named "$dir/$db.dump" | while read -r role; do
      printf '%s\n' "$server_roles" | grep -qx "$role" || echo "$role"
    done)
    [ -z "$missing" ] || refuse "$db.dump names roles this server lacks: $(echo $missing)"
  fi
done
say "preflight held: every target empty, every role named"

# ----------------------------------------------------------- the fixtures ---
if ! printf '%s\n' "$existing" | grep -qx chuggy_suite_fixtures; then
  say "creating chuggy_suite_fixtures, owned by chuggy_owner"
  q --dbname=postgres --command="CREATE DATABASE chuggy_suite_fixtures OWNER chuggy_owner"
  q --dbname=chuggy_suite_fixtures <<'SQL'
BEGIN;
SET ROLE chuggy_owner;
GRANT CREATE ON DATABASE chuggy_suite_fixtures TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO chuggy_owner;
SET ROLE chuggy_owner;
REVOKE CREATE ON DATABASE chuggy_suite_fixtures FROM SESSION_USER;
REVOKE CONNECT ON DATABASE chuggy_suite_fixtures FROM PUBLIC;
GRANT CONNECT ON DATABASE chuggy_suite_fixtures TO chuggy_owner, postgres_backup, SESSION_USER;
GRANT USAGE, CREATE ON SCHEMA public TO chuggy_owner;
COMMIT;
SQL
fi

# --------------------------------------------------------------- restore ----
for db in $DATABASES; do
  owner=$(owner_of "$db")
  list=$dir/$db.list
  # `public` is postgres-setup's: its owner, comment and grants are not gtr's
  # to restore.
  pg_restore --list "$dir/$db.dump" |
    grep -v -e ' SCHEMA - public ' -e ' ACL - SCHEMA public ' -e ' COMMENT - SCHEMA public ' >"$list"
  if keeps_owners "$db"; then
    set -- --role="$owner"
  else
    set -- --role="$owner" --no-owner --no-privileges
  fi
  say "$db: restoring as $owner $(keeps_owners "$db" && echo 'keeping owners and grants' || echo 'owning everything')"
  pg_restore --dbname="$db" --single-transaction --exit-on-error --use-list="$list" "$@" "$dir/$db.dump" ||
    refuse "$db did not restore; its transaction rolled back and it is empty"
done

# ------------------------------------------------------- what is now held ---
for db in $DATABASES; do
  owner=$(owner_of "$db")
  case $db in
    chuggy) owners="'chuggy_owner', 'chuggy_boundary_owner'" ;;
    *) owners="'$owner'" ;;
  esac
  stray=$(q --dbname="$db" --command="
    SELECT n.nspname || '.' || c.relname || ' ' || c.relowner::regrole
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%'
       AND c.relowner::regrole::text NOT IN ($owners)
    UNION ALL
    SELECT n.nspname || ' ' || n.nspowner::regrole FROM pg_namespace n
     WHERE n.nspname NOT IN ('information_schema') AND n.nspname NOT LIKE 'pg\\_%'
       AND n.nspowner::regrole::text NOT IN ($owners)")
  [ -z "$stray" ] || refuse "$db holds objects not owned by $owners: $stray"
  case $db in
    hydra | kratos | keto)
      ungranted=$(q --dbname="$db" --command="
        SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind IN ('r', 'p') AND n.nspname = 'public'
           AND NOT has_table_privilege('${db}_app', c.oid, 'SELECT, INSERT, UPDATE, DELETE')")
      [ -z "$ungranted" ] || refuse "${db}_app cannot read and write: $ungranted"
      ;;
  esac
  [ "$(q --dbname=postgres --command="SELECT has_database_privilege('postgres_backup', '$db', 'CONNECT')")" = t ] ||
    refuse "postgres_backup cannot connect to $db, so the daily copy would not take it"
  q --dbname="$db" --command="SET ROLE $owner" --file="$counts_sql" |
    LC_ALL=C sort >"$dir/$db.aks-counts"
done

failed=
for db in $DATABASES; do
  LC_ALL=C sort "$dir/$db.counts" >"$dir/$db.counts.sorted"
  if cmp -s "$dir/$db.counts.sorted" "$dir/$db.aks-counts"; then
    say "$db: $(grep -c '^table ' "$dir/$db.aks-counts") tables, $(grep -c '^sequence ' "$dir/$db.aks-counts") sequences, every count as on gtr"
  else
    echo "restore: $db differs from gtr (< gtr, > AKS):" >&2
    diff "$dir/$db.counts.sorted" "$dir/$db.aks-counts" >&2 || true
    failed=1
  fi
done
[ -z "$failed" ] || refuse "counts differ"
say "every database restored whole"

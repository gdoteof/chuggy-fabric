#!/usr/bin/env bash
# Restore the sealed copy download.sh left in $SEALED_DIR into a scratch
# PostgreSQL this container starts in $SCRATCH_DIR, and check it. Exit 0 only
# when every check below held.
#
# THE IDENTITY IS NOT IN THE CLUSTER UNTIL AN OPERATOR SENDS IT. This waits up
# to $IDENTITY_WAIT_SECONDS for $AGE_IDENTITY, which an operator writes with
# `kubectl exec` from the key held offline (README.md, "Postgres backup"),
# into a volume held in memory; it is removed as soon as the copy is
# decrypted.
#
# The checks: the copy is named for a second no later than $CLOCK_SKEW_SECONDS
# from now and no older than $MAX_AGE_HOURS; it decrypts with the identity
# given, and age refuses a byte changed after encryption; it holds a finished
# dump; every role and every membership it creates is restored, each
# membership with its options and under its grantor where the copy gives that
# grantor standing (below), and each database restores with its owners and
# grants, in one transaction, stopping at the first error, less
# Azure's own extensions and their comments (below); every table the archive
# carries data for is there; and the copy holds at least one row.
#
# NONE OF THIS SAYS WHO WROTE THE COPY. age does not authenticate its sender,
# the recipients are public, and the R2 credential can upload: a copy planted
# under the right name restores and holds here. download.sh refuses a newest
# copy whose name disagrees with when R2 received it, which is what keeps a
# planted copy from hiding a stopped backup.
set -o errexit -o nounset -o pipefail

: "${AGE:?}" "${AGE_IDENTITY:?}" "${SEALED_DIR:?}" "${SCRATCH_DIR:?}"
: "${MAX_AGE_HOURS:?}" "${CLOCK_SKEW_SECONDS:?}" "${IDENTITY_WAIT_SECONDS:?}"
umask 077

refuse() { echo "restore: $*" >&2; exit 1; }

shopt -s nullglob
copies=("$SEALED_DIR"/*.tar.age)
[ ${#copies[@]} -eq 1 ] || refuse "$SEALED_DIR does not hold exactly one sealed copy"
copy=${copies[0]}
stamp=$(basename "$copy" .tar.age)
[[ $stamp =~ ^([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z$ ]] ||
  refuse "$(basename "$copy") is not named for a UTC second"
taken=$(date -u -d "${BASH_REMATCH[1]}-${BASH_REMATCH[2]}-${BASH_REMATCH[3]} ${BASH_REMATCH[4]}:${BASH_REMATCH[5]}:${BASH_REMATCH[6]}" +%s)
now=$(date -u +%s)
[ "$taken" -le $((now + CLOCK_SKEW_SECONDS)) ] ||
  refuse "the newest copy, $stamp, is named for a time to come: no backup run wrote it"
age_hours=$(( (now - taken) / 3600 ))
[ "$age_hours" -le "$MAX_AGE_HOURS" ] ||
  refuse "the newest copy, $stamp, is $age_hours hours old: the daily backup is not running"

echo "restore: waiting for the identity at $AGE_IDENTITY"
deadline=$(( $(date +%s) + IDENTITY_WAIT_SECONDS ))
until [ -s "$AGE_IDENTITY" ]; do
  [ "$(date +%s)" -lt "$deadline" ] || refuse "no identity arrived in $IDENTITY_WAIT_SECONDS seconds"
  sleep 2
done

plain="$SCRATCH_DIR/copy"
mkdir "$plain"
decrypted=0
"$AGE" --decrypt --identity "$AGE_IDENTITY" "$copy" | tar -C "$plain" -xf - && decrypted=1
rm -f "$AGE_IDENTITY"
[ "$decrypted" -eq 1 ] || refuse "$stamp does not decrypt with the identity given"

[ -s "$plain/databases" ] || refuse "$stamp holds no finished dump"
[ "$(tail -n 3 "$plain/globals.sql" | head -n 1)" = "-- PostgreSQL database cluster dump complete" ] ||
  refuse "$stamp's globals.sql does not end as a whole dump does"
mapfile -t databases <"$plain/databases"
for database in "${databases[@]}"; do
  [[ $database =~ ^[A-Za-z0-9_-]+$ ]] && [ -f "$plain/$database.dump" ] ||
    refuse "$stamp lists '$database' and holds no archive of it"
done

# The scratch server: a socket in a directory only this user can reach, and
# no TCP listener, so trust is trust of this container alone.
mkdir -m 700 "$SCRATCH_DIR/run"
export PGHOST="$SCRATCH_DIR/run" PGUSER=rehearsal PGPORT=5432
initdb --pgdata="$SCRATCH_DIR/data" --username=rehearsal --auth=trust \
  --no-locale --encoding=UTF8 >"$SCRATCH_DIR/initdb.log"
pg_ctl --pgdata="$SCRATCH_DIR/data" --log="$SCRATCH_DIR/server.log" --wait \
  -o "-c listen_addresses= -c unix_socket_directories=$SCRATCH_DIR/run -c port=$PGPORT" \
  start >/dev/null
trap 'pg_ctl --pgdata="$SCRATCH_DIR/data" --mode=immediate stop >/dev/null 2>&1 || true' EXIT

sql() { psql -X --no-align --tuples-only -v ON_ERROR_STOP=1 "$@"; }

# A role's name as pg_dumpall writes it, and its lines that grant a role to a
# role. fmtId quotes a name it does not leave lowercase, so an unquoted role
# here is lowercase and no keyword of a GRANT on an object is.
name='("([^"]|"")+"|[a-z_][a-z0-9_$]*)'
memberships() { sed -nE "/^GRANT $name TO /p"; }

# The roles as the scratch server is to load them. A grant whose grantor the
# copy grants no ADMIN OPTION on its role is made by the scratch superuser:
# its grantor was a superuser at the source, with no standing here. Every
# other keeps its grantor, because a grant by another grantor is another
# grant, and one GRANT made over another changes only the options it names.
# pg_dumpall writes a grantor's ADMIN grant before the grants it makes, so
# each loads once the lines before it have.
declare -A admin=()
while IFS= read -r line; do
  [[ $line =~ ^GRANT\ $name\ TO\ $name\ WITH\ ADMIN\ OPTION ]] && admin["${BASH_REMATCH[1]} ${BASH_REMATCH[3]}"]=1
done <"$plain/globals.sql"
while IFS= read -r line; do
  if [[ $line =~ ^GRANT\ $name\ TO\ .*\ GRANTED\ BY\ $name\;$ ]] && [ -z "${admin["${BASH_REMATCH[1]} ${BASH_REMATCH[3]}"]-}" ]; then
    line="${line% GRANTED BY *};"
  fi
  printf '%s\n' "$line"
done <"$plain/globals.sql" >"$SCRATCH_DIR/globals.sql"

# Each error is printed and the load goes on past it; the one left is the
# tablespace at a directory only Azure's server has. Every role the copy
# creates has to exist after it. Every role grant the rewrite holds has to be
# on the server, under the same grantor, as pg_dumpall writes it of this
# server as dump.sh does of the source; the scratch superuser is the grantor
# a line without one is made by.
psql -X --quiet --dbname=postgres --file="$SCRATCH_DIR/globals.sql" >/dev/null
while read -r role; do
  present=$(sql --dbname=postgres --set=r="$role" <<<"SELECT count(*) FROM pg_roles WHERE rolname = :'r'")
  [ "$present" = 1 ] || refuse "$stamp's role $role is not restored"
done < <(sed -n 's/^CREATE ROLE \([A-Za-z0-9_]*\);$/\1/p' "$plain/globals.sql")
restored=$(pg_dumpall --globals-only --no-role-passwords | memberships | sed "s/ GRANTED BY $PGUSER;\$/;/") ||
  refuse "the scratch server's roles do not dump"
while IFS= read -r line; do
  grep -qxF -- "$line" <<<"$restored" || refuse "$stamp's membership $line is not restored"
done < <(memberships <"$SCRATCH_DIR/globals.sql")

# Azure's own extensions, which Azure installs in `postgres` and a server
# elsewhere does not have. Nothing of chuggy's or Ory's uses them, so either,
# in any database, is left out of the restore with its comment, and named.
# Any other extension the scratch server lacks fails the run.
azure_extensions="azure pgaadauth"

rows=0
for database in "${databases[@]}"; do
  scratch="scratch_$database"
  createdb -- "$scratch"
  toc=$(pg_restore --list "$plain/$database.dump")
  list="$SCRATCH_DIR/$database.list"
  left_out=$(awk -v azure="$azure_extensions" -v list="$list" '
    BEGIN { n = split(azure, names, " "); for (i = 1; i <= n; i++) own[names[i]] = 1 }
    $4 == "EXTENSION" && $5 == "-" && ($6 in own) { print $6; next }
    $4 == "COMMENT" && $5 == "-" && $6 == "EXTENSION" && ($7 in own) { next }
    { print > list }' <<<"$toc" | paste -s -d , - | sed 's/,/, /g')
  [ -z "$left_out" ] || echo "restore: $database: left out Azure's extensions $left_out"
  pg_restore --exit-on-error --single-transaction --use-list="$list" --dbname="$scratch" "$plain/$database.dump"
  tables=0
  database_rows=0
  while read -r schema table; do
    present=$(sql --dbname="$scratch" --set=s="$schema" --set=t="$table" \
      <<<"SELECT to_regclass(format('%I.%I', :'s', :'t')) IS NOT NULL")
    [ "$present" = t ] || refuse "$database: $schema.$table has data in the copy and is not restored"
    count=$(sql --dbname="$scratch" --set=s="$schema" --set=t="$table" \
      <<<'SELECT count(*) FROM :"s".:"t"')
    tables=$((tables + 1))
    database_rows=$((database_rows + count))
  done < <(awk '$4 == "TABLE" && $5 == "DATA" { print $6, $7 }' <<<"$toc")
  echo "restore: $database: $tables tables, $database_rows rows"
  rows=$((rows + database_rows))
done
[ "$rows" -gt 0 ] || refuse "$stamp restores no row"
echo "restore: $stamp restored ${#databases[@]} databases, $rows rows, and held"

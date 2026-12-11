#!/usr/bin/env bash
# Dump every database on the Azure Postgres server into $DUMP_DIR: one
# custom-format archive per database, `<name>.dump`, the roles in
# `globals.sql`, the UTC second the run began in `stamp`, and last, `databases`,
# the names dumped, one a line. A directory without `databases` is a run that
# did not finish, and encrypt.sh refuses it.
#
# Every database $PGUSER can connect to is dumped, chuggy's and Ory's alike,
# but Azure's own two, which it cannot. It is `postgres_backup`, which reads
# every table through `pg_read_all_data` and is no superuser: the roles are
# dumped without their passwords, which are the Key Vault's, and a table it
# cannot read fails the run naming the table.
#
# Each archive is read back whole before the next is taken, so a dump that
# exits 0 over an archive that does not restore fails here, not at a restore.
set -o errexit -o nounset -o pipefail

: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${DUMP_DIR:?}"
umask 077

refuse() { echo "dump: $*" >&2; exit 1; }

cd "$DUMP_DIR"
[ -z "$(ls -A .)" ] || refuse "$DUMP_DIR is not empty"

date -u +%Y%m%dT%H%M%SZ >stamp

list=$(psql -X --no-align --tuples-only -v ON_ERROR_STOP=1 --dbname=postgres --command="
  SELECT datname FROM pg_database
  WHERE datallowconn AND NOT datistemplate
    AND datname NOT IN ('azure_maintenance', 'azure_sys')
  ORDER BY datname")
[ -n "$list" ] || refuse "the server lists no database"
mapfile -t databases <<<"$list"
for database in "${databases[@]}"; do
  # The name is a file name here and a line in `databases`.
  [[ $database =~ ^[A-Za-z0-9_-]+$ ]] || refuse "cannot name a file for the database '$database'"
done

pg_dumpall --globals-only --no-role-passwords --file=globals.sql
[ "$(tail -n 3 globals.sql | head -n 1)" = "-- PostgreSQL database cluster dump complete" ] ||
  refuse "globals.sql does not end as a whole dump does"

for database in "${databases[@]}"; do
  pg_dump --format=custom --file="$database.dump" --dbname="$database"
  pg_restore --file=/dev/null "$database.dump" ||
    refuse "$database.dump does not read back"
  echo "dump: $database, $(stat -c %s "$database.dump") bytes"
done

printf '%s\n' "${databases[@]}" >databases.part
mv databases.part databases

-- sirdocalot's database and role on the Azure Postgres server, run by the Job
-- in ./sirdocalot.yaml as the server's administrator, after ./ory.sql has
-- made `postgres_backup`. Every statement can run again, as there.
--
-- ONE ROLE, `sirdocalot_owner`, which owns the database and is what the
-- server signs in as: sirdocalot makes its own schema, `sirdocalot`, at start
-- (`create schema if not exists`), and its tables in it, so the login it
-- serves with is the one that runs its DDL, as on gtr, where that role is
-- `sirdocalot`.
--
-- `public` is given to the owner, and the administrator's CREATE taken back,
-- for the reasons ./ory.sql gives. `postgres_backup` gets CONNECT, and reads
-- the schema the server makes through `pg_read_all_data`.
\set ON_ERROR_STOP on
\getenv sirdocalot_password SIRDOCALOT_PASSWORD

BEGIN;
SELECT 'CREATE ROLE sirdocalot_owner LOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'sirdocalot_owner')
\gexec
ALTER ROLE sirdocalot_owner WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE sirdocalot_owner PASSWORD :'sirdocalot_password';
GRANT sirdocalot_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT 'CREATE DATABASE sirdocalot OWNER sirdocalot_owner'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'sirdocalot')
\gexec

\c sirdocalot
BEGIN;
SET ROLE sirdocalot_owner;
GRANT CREATE ON DATABASE sirdocalot TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO sirdocalot_owner;
SET ROLE sirdocalot_owner;
REVOKE CREATE ON DATABASE sirdocalot FROM SESSION_USER;
GRANT CONNECT ON DATABASE sirdocalot TO sirdocalot_owner, postgres_backup;
GRANT USAGE, CREATE ON SCHEMA public TO sirdocalot_owner;
DO $check$
BEGIN
  IF NOT (
    (SELECT nspowner FROM pg_namespace WHERE nspname = 'public') = 'sirdocalot_owner'::regrole
    AND has_schema_privilege('sirdocalot_owner', 'public', 'USAGE')
    AND has_schema_privilege('sirdocalot_owner', 'public', 'CREATE')
    AND has_database_privilege('sirdocalot_owner', 'sirdocalot', 'CREATE')
    AND has_database_privilege('postgres_backup', 'sirdocalot', 'CONNECT')
  ) THEN
    RAISE EXCEPTION 'sirdocalot: schema public is not as its ownership and grants should have left it';
  END IF;
END
$check$;
COMMIT;

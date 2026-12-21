-- The orchestrator's database and role on the Azure Postgres server
-- (chuggy-ai/chuggy, served at chug.chug.gy), run by the Job in ./chug.yaml
-- as the server's administrator, after ./ory.sql has made `postgres_backup`.
-- Every statement can run again, as there.
--
-- ONE ROLE, `chug_owner`, which owns the database and is what the server
-- signs in as: its `migrate` runs at each start and makes its tables in
-- `public`, so the login it serves with is the one that runs its DDL, as
-- sirdocalot's is (./sirdocalot.sql).
--
-- `public` is given to the owner, and the administrator's CREATE taken back,
-- for the reasons ./ory.sql gives. `postgres_backup` gets CONNECT, and reads
-- what the server makes through `pg_read_all_data`.
\set ON_ERROR_STOP on
\getenv chug_password CHUG_PASSWORD

BEGIN;
SELECT 'CREATE ROLE chug_owner LOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'chug_owner')
\gexec
ALTER ROLE chug_owner WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE chug_owner PASSWORD :'chug_password';
GRANT chug_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT 'CREATE DATABASE chug OWNER chug_owner'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'chug')
\gexec

\c chug
BEGIN;
SET ROLE chug_owner;
GRANT CREATE ON DATABASE chug TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO chug_owner;
SET ROLE chug_owner;
REVOKE CREATE ON DATABASE chug FROM SESSION_USER;
GRANT CONNECT ON DATABASE chug TO chug_owner, postgres_backup;
GRANT USAGE, CREATE ON SCHEMA public TO chug_owner;
DO $check$
BEGIN
  IF NOT (
    (SELECT nspowner FROM pg_namespace WHERE nspname = 'public') = 'chug_owner'::regrole
    AND has_schema_privilege('chug_owner', 'public', 'USAGE')
    AND has_schema_privilege('chug_owner', 'public', 'CREATE')
    AND has_database_privilege('chug_owner', 'chug', 'CREATE')
    AND has_database_privilege('postgres_backup', 'chug', 'CONNECT')
  ) THEN
    RAISE EXCEPTION 'chug: schema public is not as its ownership and grants should have left it';
  END IF;
END
$check$;
COMMIT;

-- The Hosting API's database and role on the Azure Postgres server
-- (chuggy-ai/chuggy-hosting's services/api, ../chuggy-hosting/api.yaml), run
-- by the Job in ./chuggy-hosting.yaml as the server's administrator, after
-- ./ory.sql has made `postgres_backup`. Every statement can run again, as
-- there.
--
-- ONE ROLE, `chuggy_hosting_owner`, which owns the database and is what the
-- API signs in as: before it listens it migrates `public`, under an advisory
-- lock, so the login it serves with is the one that runs its DDL, as
-- sirdocalot's is (./sirdocalot.sql).
--
-- `public` is given to the owner, and the administrator's CREATE taken back,
-- for the reasons ./ory.sql gives. `postgres_backup` gets CONNECT, and reads
-- what the API makes through `pg_read_all_data`.
\set ON_ERROR_STOP on
\getenv chuggy_hosting_password CHUGGY_HOSTING_PASSWORD

BEGIN;
SELECT 'CREATE ROLE chuggy_hosting_owner LOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'chuggy_hosting_owner')
\gexec
ALTER ROLE chuggy_hosting_owner WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE chuggy_hosting_owner PASSWORD :'chuggy_hosting_password';
GRANT chuggy_hosting_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT 'CREATE DATABASE chuggy_hosting OWNER chuggy_hosting_owner'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'chuggy_hosting')
\gexec

\c chuggy_hosting
BEGIN;
SET ROLE chuggy_hosting_owner;
GRANT CREATE ON DATABASE chuggy_hosting TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO chuggy_hosting_owner;
SET ROLE chuggy_hosting_owner;
REVOKE CREATE ON DATABASE chuggy_hosting FROM SESSION_USER;
GRANT CONNECT ON DATABASE chuggy_hosting TO chuggy_hosting_owner, postgres_backup;
GRANT USAGE, CREATE ON SCHEMA public TO chuggy_hosting_owner;
DO $check$
BEGIN
  IF NOT (
    (SELECT nspowner FROM pg_namespace WHERE nspname = 'public') = 'chuggy_hosting_owner'::regrole
    AND has_schema_privilege('chuggy_hosting_owner', 'public', 'USAGE')
    AND has_schema_privilege('chuggy_hosting_owner', 'public', 'CREATE')
    AND has_database_privilege('chuggy_hosting_owner', 'chuggy_hosting', 'CREATE')
    AND has_database_privilege('postgres_backup', 'chuggy_hosting', 'CONNECT')
  ) THEN
    RAISE EXCEPTION 'chuggy_hosting: schema public is not as its ownership and grants should have left it';
  END IF;
END
$check$;
COMMIT;

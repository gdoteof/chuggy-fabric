-- SpiceDB's database and roles on the Azure Postgres server, run by the Job in
-- ./spicedb.yaml as the server's administrator, after ./ory.sql has made
-- `postgres_backup`. Every statement can run again, as there.
--
-- THREE ROLES THAT SIGN IN, DDL apart from writes apart from reads:
--   - `spicedb_owner` owns the database and runs SpiceDB's migrations;
--   - `spicedb_app_login` is what the read-write deployment serves as, through
--     the group `spicedb_app`: SELECT, INSERT, UPDATE and DELETE on the tables
--     and USAGE and SELECT on their sequences, and nothing else;
--   - `spicedb_read_login` is what the read-only deployment serves as, through
--     the group `spicedb_read`: SELECT on the tables alone. Its transactions
--     are read-only by default too, so a write that reached it by some path
--     the grants did not foresee is refused by the server either way.
-- ALTER DEFAULT PRIVILEGES, made as the owner, carries both groups' grants to
-- every table a later migration makes.
--
-- `public` is given to the owner, and the administrator's CREATE taken back,
-- for the reasons ./ory.sql gives, and the block ends in its check of what
-- the grants left. `postgres_backup` gets CONNECT, and reads the tables
-- through `pg_read_all_data`.
\set ON_ERROR_STOP on
\getenv spicedb_owner_password SPICEDB_OWNER_PASSWORD
\getenv spicedb_app_password SPICEDB_APP_PASSWORD
\getenv spicedb_read_password SPICEDB_READ_PASSWORD

BEGIN;
SELECT format('CREATE ROLE %I NOLOGIN', r)
  FROM unnest(ARRAY['spicedb_app','spicedb_read']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec
SELECT format('CREATE ROLE %I LOGIN', r)
  FROM unnest(ARRAY['spicedb_owner','spicedb_app_login','spicedb_read_login']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec

ALTER ROLE spicedb_app        WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL 'infinity';
ALTER ROLE spicedb_read       WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL 'infinity';
ALTER ROLE spicedb_owner      WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE spicedb_app_login  WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE spicedb_read_login WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';

ALTER ROLE spicedb_owner      PASSWORD :'spicedb_owner_password';
ALTER ROLE spicedb_app_login  PASSWORD :'spicedb_app_password';
ALTER ROLE spicedb_read_login PASSWORD :'spicedb_read_password';
ALTER ROLE spicedb_read_login SET default_transaction_read_only = on;

GRANT spicedb_app  TO spicedb_app_login;
GRANT spicedb_read TO spicedb_read_login;
GRANT spicedb_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT 'CREATE DATABASE spicedb OWNER spicedb_owner'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'spicedb')
\gexec

\c spicedb
BEGIN;
SET ROLE spicedb_owner;
GRANT CREATE ON DATABASE spicedb TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO spicedb_owner;
SET ROLE spicedb_owner;
REVOKE CREATE ON DATABASE spicedb FROM SESSION_USER;
GRANT CONNECT ON DATABASE spicedb TO spicedb_owner, spicedb_app_login, spicedb_read_login, postgres_backup;
GRANT USAGE, CREATE ON SCHEMA public TO spicedb_owner;
GRANT USAGE ON SCHEMA public TO spicedb_app, spicedb_read;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO spicedb_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO spicedb_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO spicedb_read;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO spicedb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO spicedb_app;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO spicedb_read;
DO $check$
BEGIN
  IF NOT (
    (SELECT nspowner FROM pg_namespace WHERE nspname = 'public') = 'spicedb_owner'::regrole
    AND has_schema_privilege('spicedb_owner', 'public', 'USAGE')
    AND has_schema_privilege('spicedb_owner', 'public', 'CREATE')
    AND has_schema_privilege('spicedb_app', 'public', 'USAGE')
    AND has_schema_privilege('spicedb_read', 'public', 'USAGE')
    AND has_database_privilege('postgres_backup', 'spicedb', 'CONNECT')
    AND EXISTS (
      SELECT FROM pg_default_acl
       WHERE defaclrole = 'spicedb_owner'::regrole
         AND defaclnamespace = 'public'::regnamespace
         AND defaclobjtype = 'r'
         AND 'spicedb_app=arwd/spicedb_owner'::aclitem = ANY (defaclacl)
         AND 'spicedb_read=r/spicedb_owner'::aclitem = ANY (defaclacl))
    AND EXISTS (
      SELECT FROM pg_db_role_setting
       WHERE setrole = 'spicedb_read_login'::regrole
         AND setdatabase = 0
         AND 'default_transaction_read_only=on' = ANY (setconfig))
  ) THEN
    RAISE EXCEPTION 'spicedb: schema public is not as its ownership and grants should have left it';
  END IF;
END
$check$;
COMMIT;

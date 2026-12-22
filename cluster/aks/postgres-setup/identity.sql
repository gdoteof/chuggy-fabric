-- The identity service's database and roles on the Azure Postgres server
-- (chuggy-ai/identity, ../identity/identity.yaml), run by the Job in
-- ./identity.yaml as the server's administrator, after ./ory.sql has made
-- `postgres_backup`. Every statement can run again, as there.
--
-- TWO ROLES THAT SIGN IN, DDL apart from writes, as SpiceDB's first two are
-- (./spicedb.sql):
--   - `identity_owner` owns the database and is what `migrate` signs in as:
--     it makes the service's tables in `public` and records them in
--     `schema_migration`;
--   - `identity_app_login` is what `serve` signs in as, through the group
--     `identity_app`: SELECT, INSERT, UPDATE and DELETE on the tables and
--     USAGE and SELECT on their sequences, and nothing else.
-- ALTER DEFAULT PRIVILEGES, made as the owner, carries the group's grants to
-- every table a later migration makes.
--
-- `public` is given to the owner, and the administrator's CREATE taken back,
-- for the reasons ./ory.sql gives, and the block ends in its check of what
-- the grants left. `postgres_backup` gets CONNECT, and reads the tables
-- through `pg_read_all_data`.
\set ON_ERROR_STOP on
\getenv identity_owner_password IDENTITY_OWNER_PASSWORD
\getenv identity_app_password IDENTITY_APP_PASSWORD

BEGIN;
SELECT 'CREATE ROLE identity_app NOLOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'identity_app')
\gexec
SELECT format('CREATE ROLE %I LOGIN', r)
  FROM unnest(ARRAY['identity_owner','identity_app_login']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec

ALTER ROLE identity_app       WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL 'infinity';
ALTER ROLE identity_owner     WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE identity_app_login WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';

ALTER ROLE identity_owner     PASSWORD :'identity_owner_password';
ALTER ROLE identity_app_login PASSWORD :'identity_app_password';

GRANT identity_app TO identity_app_login;
GRANT identity_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT 'CREATE DATABASE identity OWNER identity_owner'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'identity')
\gexec

\c identity
BEGIN;
SET ROLE identity_owner;
GRANT CREATE ON DATABASE identity TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO identity_owner;
SET ROLE identity_owner;
REVOKE CREATE ON DATABASE identity FROM SESSION_USER;
GRANT CONNECT ON DATABASE identity TO identity_owner, identity_app_login, postgres_backup;
GRANT USAGE, CREATE ON SCHEMA public TO identity_owner;
GRANT USAGE ON SCHEMA public TO identity_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO identity_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO identity_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO identity_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO identity_app;
DO $check$
BEGIN
  IF NOT (
    (SELECT nspowner FROM pg_namespace WHERE nspname = 'public') = 'identity_owner'::regrole
    AND has_schema_privilege('identity_owner', 'public', 'USAGE')
    AND has_schema_privilege('identity_owner', 'public', 'CREATE')
    AND has_schema_privilege('identity_app', 'public', 'USAGE')
    AND NOT has_schema_privilege('identity_app', 'public', 'CREATE')
    AND has_database_privilege('postgres_backup', 'identity', 'CONNECT')
    AND EXISTS (
      SELECT FROM pg_default_acl
       WHERE defaclrole = 'identity_owner'::regrole
         AND defaclnamespace = 'public'::regnamespace
         AND defaclobjtype = 'r'
         AND 'identity_app=arwd/identity_owner'::aclitem = ANY (defaclacl))
  ) THEN
    RAISE EXCEPTION 'identity: schema public is not as its ownership and grants should have left it';
  END IF;
END
$check$;
COMMIT;

-- Hydra's, Kratos's and Keto's databases and roles on the Azure Postgres
-- server: the setup cluster/apps/ory-namespace.yaml describes for gtr, run by
-- the Job in ./database.yaml as the server's administrator, which on Azure is
-- not a superuser. Every statement can run again: a role or database that
-- exists is kept, and each password is set to the Secret's.
--
-- Two roles a database, DDL apart from DML: `<name>_owner` owns the database
-- and runs the migrations, `<name>_app_login` serves, through the group
-- `<name>_app`, which holds SELECT, INSERT, UPDATE and DELETE and nothing else.
-- ALTER DEFAULT PRIVILEGES carries that to every table a later migration makes.
--
-- WHAT AZURE CHANGES. The administrator may not name SUPERUSER, REPLICATION
-- or BYPASSRLS in a role's attributes, even to deny them, and a role it makes
-- has none of them. It may make a database owned by another role only as a
-- member of that role, so it takes each owner role, without inheriting its
-- privileges, and does the owner's grants as the owner. The owner creates the
-- extensions too: they are trusted, so the database's owner may, and the
-- administrator, holding no CREATE on the database, may not.
\set ON_ERROR_STOP on
\getenv hydra_owner_password HYDRA_OWNER_PASSWORD
\getenv hydra_app_password HYDRA_APP_PASSWORD
\getenv kratos_owner_password KRATOS_OWNER_PASSWORD
\getenv kratos_app_password KRATOS_APP_PASSWORD
\getenv keto_owner_password KETO_OWNER_PASSWORD
\getenv keto_app_password KETO_APP_PASSWORD

BEGIN;
SELECT format('CREATE ROLE %I NOLOGIN', r)
  FROM unnest(ARRAY['hydra_app','kratos_app','keto_app']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec
SELECT format('CREATE ROLE %I LOGIN', r)
  FROM unnest(ARRAY['hydra_owner','hydra_app_login','kratos_owner','kratos_app_login','keto_owner','keto_app_login']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec

ALTER ROLE hydra_app        WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL 'infinity';
ALTER ROLE kratos_app       WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL 'infinity';
ALTER ROLE keto_app         WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL 'infinity';
ALTER ROLE hydra_owner      WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE hydra_app_login  WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE kratos_owner     WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE kratos_app_login WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE keto_owner       WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';
ALTER ROLE keto_app_login   WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';

ALTER ROLE hydra_owner      PASSWORD :'hydra_owner_password';
ALTER ROLE hydra_app_login  PASSWORD :'hydra_app_password';
ALTER ROLE kratos_owner     PASSWORD :'kratos_owner_password';
ALTER ROLE kratos_app_login PASSWORD :'kratos_app_password';
ALTER ROLE keto_owner       PASSWORD :'keto_owner_password';
ALTER ROLE keto_app_login   PASSWORD :'keto_app_password';

GRANT hydra_app  TO hydra_app_login,  hydra_owner;
GRANT kratos_app TO kratos_app_login, kratos_owner;
GRANT keto_app   TO keto_app_login,   keto_owner;
GRANT hydra_owner, kratos_owner, keto_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT format('CREATE DATABASE %I OWNER %I', d.name, d.owner)
  FROM (VALUES ('hydra','hydra_owner'), ('kratos','kratos_owner'), ('keto','keto_owner')) AS d(name, owner)
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = d.name)
\gexec

\c hydra
BEGIN;
SET ROLE hydra_owner;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
GRANT CONNECT ON DATABASE hydra TO hydra_owner, hydra_app_login;
GRANT USAGE, CREATE ON SCHEMA public TO hydra_owner;
GRANT USAGE ON SCHEMA public TO hydra_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO hydra_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO hydra_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO hydra_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO hydra_app;
COMMIT;

\c kratos
BEGIN;
SET ROLE kratos_owner;
CREATE EXTENSION IF NOT EXISTS btree_gin;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
GRANT CONNECT ON DATABASE kratos TO kratos_owner, kratos_app_login;
GRANT USAGE, CREATE ON SCHEMA public TO kratos_owner;
GRANT USAGE ON SCHEMA public TO kratos_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO kratos_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO kratos_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO kratos_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO kratos_app;
COMMIT;

\c keto
BEGIN;
SET ROLE keto_owner;
GRANT CONNECT ON DATABASE keto TO keto_owner, keto_app_login;
GRANT USAGE, CREATE ON SCHEMA public TO keto_owner;
GRANT USAGE ON SCHEMA public TO keto_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO keto_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO keto_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO keto_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO keto_app;
COMMIT;

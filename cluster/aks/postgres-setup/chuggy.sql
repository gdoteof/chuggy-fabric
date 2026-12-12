-- chuggy's database and roles on the Azure Postgres server, run by the Job in
-- ./chuggy.yaml as the server's administrator. They are kasofsk/chuggy's
-- deploy/rig/postgres/postgres-roles.sql, which gtr's operator runs against
-- its PostgreSQL pod, made to run where the administrator is not a superuser,
-- in the way ./ory.sql is for Ory's. That file argues each role, attribute and
-- grant; what is said here is what Azure changes. Every statement can run
-- again: a role or database that exists is kept, every attribute is
-- restated, and each password is set to the Secret's.
--
-- THE DATABASE IS EMPTY. Nothing here makes a table: the release's migration
-- Job (cluster/aks/flux/chuggy-migrate.yaml) signs in as `chuggy_owner` and
-- makes them all.
--
-- WHAT AZURE CHANGES. The administrator makes `chuggy` owned by
-- `chuggy_owner` only as a member of that role, so it takes it, without
-- inheriting its privileges, as ./ory.sql takes Ory's owners. A role it makes
-- may hold CREATEROLE, which `chuggy_owner` needs, because the administrator
-- holds it.
--
-- AND `public` IS azure_pg_admin's, as ./ory.sql says: it is given to
-- `chuggy_owner` first, by the administrator, holding CREATE on the database
-- for that statement alone, and then the owner grants on it. The block ends in
-- a check of what the grants should have left, which fails the Job rather
-- than leave a warning in a log.
--
-- CONNECT IS TAKEN FROM PUBLIC AND GIVEN BY NAME, as gtr's file does, to each
-- login, to `postgres_backup`, which cluster/aks/postgres-backup/ dumps as,
-- and to the administrator, which is no superuser and could not otherwise
-- connect to run this again.
-- ./ory.sql makes that role and sets its password; it is made here too,
-- bare, should this Job run first, so the grant does not wait on the other.
\set ON_ERROR_STOP on
\getenv owner_password CHUG_PG_OWNER_PASSWORD
\getenv ticket_service_password CHUG_PG_TICKET_SERVICE_PASSWORD
\getenv api_password CHUG_PG_API_PASSWORD
\getenv scheduler_password CHUG_PG_SCHEDULER_PASSWORD
\getenv finalizer_password CHUG_PG_FINALIZER_PASSWORD
\getenv worker_plane_password CHUG_PG_WORKER_PLANE_PASSWORD
\getenv configuration_importer_password CHUG_PG_CONFIGURATION_IMPORTER_PASSWORD
\getenv pool_plane_password CHUG_PG_POOL_PLANE_PASSWORD
\getenv access_plane_password CHUG_PG_ACCESS_PLANE_PASSWORD
\getenv metrics_plane_password CHUG_PG_METRICS_PLANE_PASSWORD
\getenv agreement_plane_password CHUG_PG_AGREEMENT_PLANE_PASSWORD

BEGIN;
SELECT format('CREATE ROLE %I NOLOGIN', r)
  FROM unnest(ARRAY['chuggy_boundary_owner', 'chuggy_ticket_service', 'chuggy_api',
                    'chuggy_selector_service', 'chuggy_selector_control',
                    'chuggy_selector_review', 'chuggy_scheduler',
                    'chuggy_finalizer', 'chuggy_worker_plane', 'chuggy_pool_plane',
                    'chuggy_access_plane', 'chuggy_configuration_importer',
                    'chuggy_metrics_plane', 'chuggy_agreement_plane']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec
SELECT format('CREATE ROLE %I LOGIN', r)
  FROM unnest(ARRAY['chuggy_owner', 'chuggy_ticket_service_login', 'chuggy_api_login',
                    'chuggy_scheduler_login', 'chuggy_finalizer_login',
                    'chuggy_worker_plane_login', 'chuggy_pool_plane_login',
                    'chuggy_access_plane_login', 'chuggy_configuration_importer_login',
                    'chuggy_metrics_plane_login', 'chuggy_agreement_plane_login',
                    'postgres_backup']) AS r
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r)
\gexec

SELECT format('ALTER ROLE %I WITH NOLOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 PASSWORD NULL VALID UNTIL %L', r, 'infinity')
  FROM unnest(ARRAY['chuggy_boundary_owner', 'chuggy_ticket_service', 'chuggy_api',
                    'chuggy_selector_service', 'chuggy_selector_control',
                    'chuggy_selector_review', 'chuggy_scheduler',
                    'chuggy_finalizer', 'chuggy_worker_plane', 'chuggy_pool_plane',
                    'chuggy_access_plane', 'chuggy_configuration_importer',
                    'chuggy_metrics_plane', 'chuggy_agreement_plane']) AS r
\gexec
SELECT format('ALTER ROLE %I WITH LOGIN INHERIT NOCREATEDB NOCREATEROLE CONNECTION LIMIT -1 VALID UNTIL %L', r, 'infinity')
  FROM unnest(ARRAY['chuggy_ticket_service_login', 'chuggy_api_login',
                    'chuggy_scheduler_login', 'chuggy_finalizer_login',
                    'chuggy_worker_plane_login', 'chuggy_pool_plane_login',
                    'chuggy_access_plane_login', 'chuggy_configuration_importer_login',
                    'chuggy_metrics_plane_login', 'chuggy_agreement_plane_login']) AS r
\gexec
ALTER ROLE chuggy_owner WITH LOGIN INHERIT NOCREATEDB CREATEROLE CONNECTION LIMIT -1 VALID UNTIL 'infinity';

ALTER ROLE chuggy_owner PASSWORD :'owner_password';
ALTER ROLE chuggy_ticket_service_login PASSWORD :'ticket_service_password';
ALTER ROLE chuggy_api_login PASSWORD :'api_password';
ALTER ROLE chuggy_scheduler_login PASSWORD :'scheduler_password';
ALTER ROLE chuggy_finalizer_login PASSWORD :'finalizer_password';
ALTER ROLE chuggy_worker_plane_login PASSWORD :'worker_plane_password';
ALTER ROLE chuggy_pool_plane_login PASSWORD :'pool_plane_password';
ALTER ROLE chuggy_access_plane_login PASSWORD :'access_plane_password';
ALTER ROLE chuggy_configuration_importer_login PASSWORD :'configuration_importer_password';
ALTER ROLE chuggy_metrics_plane_login PASSWORD :'metrics_plane_password';
ALTER ROLE chuggy_agreement_plane_login PASSWORD :'agreement_plane_password';

GRANT chuggy_ticket_service TO chuggy_ticket_service_login;
GRANT chuggy_api TO chuggy_api_login;
GRANT chuggy_scheduler TO chuggy_scheduler_login;
GRANT chuggy_finalizer TO chuggy_finalizer_login;
GRANT chuggy_worker_plane TO chuggy_worker_plane_login;
GRANT chuggy_pool_plane TO chuggy_pool_plane_login;
GRANT chuggy_access_plane TO chuggy_access_plane_login;
GRANT chuggy_configuration_importer TO chuggy_configuration_importer_login;
GRANT chuggy_metrics_plane TO chuggy_metrics_plane_login;
GRANT chuggy_agreement_plane TO chuggy_agreement_plane_login;
GRANT chuggy_boundary_owner, chuggy_ticket_service, chuggy_api, chuggy_selector_service,
      chuggy_selector_control, chuggy_selector_review, chuggy_scheduler,
      chuggy_finalizer, chuggy_worker_plane, chuggy_pool_plane,
      chuggy_access_plane, chuggy_configuration_importer, chuggy_metrics_plane,
      chuggy_agreement_plane TO chuggy_owner;
GRANT chuggy_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
COMMIT;

SELECT 'CREATE DATABASE chuggy OWNER chuggy_owner'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'chuggy')
\gexec

\c chuggy
BEGIN;
SET ROLE chuggy_owner;
GRANT CREATE ON DATABASE chuggy TO SESSION_USER;
RESET ROLE;
ALTER SCHEMA public OWNER TO chuggy_owner;
SET ROLE chuggy_owner;
REVOKE CREATE ON DATABASE chuggy FROM SESSION_USER;
REVOKE CONNECT ON DATABASE chuggy FROM PUBLIC;
GRANT CONNECT ON DATABASE chuggy TO chuggy_owner, chuggy_ticket_service_login, chuggy_api_login,
      chuggy_scheduler_login, chuggy_finalizer_login, chuggy_worker_plane_login,
      chuggy_pool_plane_login, chuggy_access_plane_login,
      chuggy_configuration_importer_login, chuggy_metrics_plane_login,
      chuggy_agreement_plane_login, postgres_backup, SESSION_USER;
GRANT USAGE, CREATE ON SCHEMA public TO chuggy_owner;
GRANT CREATE ON SCHEMA public TO chuggy_boundary_owner;
GRANT USAGE ON SCHEMA public TO chuggy_boundary_owner, chuggy_ticket_service, chuggy_api,
                                chuggy_selector_service, chuggy_selector_control,
                                chuggy_selector_review, chuggy_scheduler, chuggy_finalizer,
                                chuggy_worker_plane, chuggy_pool_plane,
                                chuggy_access_plane, chuggy_configuration_importer,
                                chuggy_metrics_plane, chuggy_agreement_plane;
DO $check$
BEGIN
  IF NOT (
    (SELECT nspowner FROM pg_namespace WHERE nspname = 'public') = 'chuggy_owner'::regrole
    AND has_schema_privilege('chuggy_owner', 'public', 'USAGE')
    AND has_schema_privilege('chuggy_owner', 'public', 'CREATE')
    AND has_schema_privilege('chuggy_boundary_owner', 'public', 'CREATE')
    AND has_schema_privilege('chuggy_api', 'public', 'USAGE')
    AND has_database_privilege('postgres_backup', 'chuggy', 'CONNECT')
    AND has_database_privilege(SESSION_USER, 'chuggy', 'CONNECT')
    AND NOT has_database_privilege('public', 'chuggy', 'CONNECT')
  ) THEN
    RAISE EXCEPTION 'chuggy: schema public is not as its ownership and grants should have left it';
  END IF;
END
$check$;
COMMIT;

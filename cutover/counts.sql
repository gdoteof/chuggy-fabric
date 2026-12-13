-- What a database holds, one line a table or sequence, sorted, so two
-- servers' answers compare with `diff`:
--
--     table <schema>.<name> <rows>
--     sequence <schema>.<name> <last_value> <is_called>
--
-- Every relation outside the system schemas is counted: tables, partitioned
-- tables and materialized views. postgres.sh runs it on gtr as `postgres`,
-- before and after each dump, and azure-postgres.sh runs it on Azure as each
-- database's owner, which sees every row of a table under row-level security
-- that does not FORCE it, as `postgres` does.
-- Run with `psql -XAt -v ON_ERROR_STOP=1`.
\set ON_ERROR_STOP on
SELECT format('SELECT %L || '' '' || count(*) FROM %I.%I',
              'table ' || n.nspname || '.' || c.relname, n.nspname, c.relname)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p', 'm')
   AND n.nspname NOT IN ('pg_catalog', 'information_schema')
   AND n.nspname NOT LIKE 'pg\_toast%' AND n.nspname NOT LIKE 'pg\_temp%'
 ORDER BY n.nspname COLLATE "C", c.relname COLLATE "C"
\gexec
SELECT format('SELECT %L || '' '' || last_value || '' '' || is_called FROM %I.%I',
              'sequence ' || n.nspname || '.' || c.relname, n.nspname, c.relname)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind = 'S'
   AND n.nspname NOT IN ('pg_catalog', 'information_schema')
   AND n.nspname NOT LIKE 'pg\_toast%' AND n.nspname NOT LIKE 'pg\_temp%'
 ORDER BY n.nspname COLLATE "C", c.relname COLLATE "C"
\gexec

-- Move every principal chuggy's database stores from one OIDC issuer to another
-- (cutover/README.md, "Data: principals"). Run by principals.sh, in a pod in
-- `postgres-setup`, as the administrator, against the restored `chuggy`:
--
--     psql -v old_issuer=https://auth.vteng.io -v new_issuer=https://auth.chug.gy \
--          -v commit=0|1 --dbname=chuggy -f principals.sql
--
-- chuggy names a person or client as `<length of issuer>:<issuer><subject>`
-- (kasofsk/chuggy, src/interpreter/principal.ts, `oidcPrincipal`), so a
-- member signing in under the new issuer is a stranger to every row written
-- under the old one. Every principal becomes the same subject's under the
-- new issuer, in one transaction, as the tables' owner `chuggy_owner`:
--
--   WHOLE    A text column whose every value that names the old issuer is one
--            principal, beginning with it: owners, authorities, actors, pools.
--            Found by reading every column, not from a list, so a column this
--            file never heard of moves too.
--   INSIDE   Text that names principals among other words and is read again:
--            a thread's system prompt ("You are <principal>'s thread"). Every
--            occurrence is replaced.
--   MEMBER   A member's own sessions are kept in the partition
--            `@member-<hex sha256 of the principal>` (agentSession.ts,
--            `memberScopePartition`), which the schema computes again to hold
--            each row to its owner. Every value that is the partition of a
--            principal that moves becomes the partition of its new principal.
--   LEAVE    History written as it was, which names a principal among other
--            words: briefs, reports, transcripts, an attempt's invocation
--            (its briefing's prose), and ticket definitions, whose fields
--            are digested (ticketDefinition.ts, `materialDigest`). Left, and
--            counted.
--
-- A member's directory on `chuggy-artifacts` is named for their partition
-- too; principals-directories.sql names the renames, which principals.sh
-- makes.
--
-- It refuses, before changing anything:
--   - a column naming the old issuer's principal that is none of the above;
--   - binary data naming it, which no rule can rewrite;
--   - principals of both issuers at once (someone wrote under the new one first);
--   - a member partition no principal in the database hashes to;
--   - a member partition named inside a value outside LEAVE;
--   - a member partition in a table that digests over it: chained by
--     `prev_digest` (adapters/postgres/digest.ts), or keyed by `key_digest`,
--     an operation's idempotency (adapters/postgres/keying.ts);
--   - a ticket definition or draft revision naming the old issuer's principal
--     for a ticket that is neither Done nor Revoked, since its approvers could
--     no longer approve.
-- Then for every table it changes, it disables the table's own enabled
-- triggers (which refuse updates to rows written once, or append history),
-- drops each foreign key a changed column takes part in, updates, adds each
-- key again (which checks every row), and restores each trigger as it was.
-- Last it reads everything again: no value outside LEAVE names the old
-- issuer's principal or partition, and each column holds as many rows and as
-- many distinct values of the new issuer's as it held of the old.
--
-- commit=0 does all of it and rolls back: the report of what would change.
\set ON_ERROR_STOP on
\set VERBOSITY terse
BEGIN;
SET LOCAL ROLE chuggy_owner;
SET LOCAL lock_timeout = '1min';
SET LOCAL client_min_messages = notice;
SELECT set_config('cutover.old_issuer', :'old_issuer', true) AS old_issuer,
       set_config('cutover.new_issuer', :'new_issuer', true) AS new_issuer \gset given_

DO $principals$
DECLARE
  old_issuer constant text := current_setting('cutover.old_issuer');
  new_issuer constant text := current_setting('cutover.new_issuer');
  old_p text;
  new_p text;
  leave constant text[] := array[
    'public.draft_brief.intent',
    'public.draft_revision.overrides',
    'public.execution_attempt.invocation',
    'public.execution_result_report.report',
    'public.finalization_change_proposal.body',
    'public.finalization_change_proposal.creation_evidence',
    'public.session_turn.result',
    'public.ticket_definition.brief',
    'public.ticket_definition.definition',
    'public.ticket_definition.overrides'];
  inside constant text[] := array['public.agent_session.system_prompt'];
  terminal constant text[] := array['Done', 'Revoked'];

  r record;
  n bigint;
  m bigint;
  k bigint;
  d bigint;
  key text;
  -- the columns that change: parallel arrays, one entry each
  c_rel regclass[] := '{}';
  c_col text[] := '{}';
  c_kind text[] := '{}';
  c_rows bigint[] := '{}';
  c_distinct bigint[] := '{}';
  -- the tables whose rows name either issuer's principal or a member
  -- partition, and their columns that can hold text
  hit regclass[] := '{}';
  s_rel regclass[] := '{}';
  s_col text[] := '{}';
  s_key text[] := '{}';
  principals text[] := '{}';
  old_m text[] := '{}';
  new_m text[] := '{}';
  unknown text[];
  total_new bigint := 0;
  rel regclass;
  fk_rel regclass[] := '{}';
  fk_name text[] := '{}';
  fk_def text[] := '{}';
  tg_rel regclass[] := '{}';
  tg_name text[] := '{}';
  tg_state "char"[] := '{}';
  touched regclass[];
  found boolean;
  sets text[];
  conds text[];
  cond text;
  i int;
BEGIN
  IF old_issuer = '' OR new_issuer = '' OR old_issuer = new_issuer THEN
    RAISE EXCEPTION 'principals: two different issuers are needed, given % and %', old_issuer, new_issuer;
  END IF;
  IF old_issuer !~ '^[\x21-\x7e]+$' OR new_issuer !~ '^[\x21-\x7e]+$' THEN
    -- chuggy counts an issuer's length in UTF-16 units; for ASCII that is characters
    RAISE EXCEPTION 'principals: an issuer that is not printable ASCII is refused';
  END IF;
  old_p := char_length(old_issuer)::text || ':' || old_issuer;
  new_p := char_length(new_issuer)::text || ':' || new_issuer;
  RAISE NOTICE 'principals: % -> %', old_p, new_p;

  IF EXISTS (SELECT 1 FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
             WHERE c.relnamespace NOT IN ('pg_catalog'::regnamespace, 'information_schema'::regnamespace)) THEN
    RAISE EXCEPTION 'principals: a table inherits or is a partition, which this file does not handle';
  END IF;

  -- 1. Read every table once, as text, for either issuer's principal and for
  -- a member partition; then each column of the tables that hold any.
  FOR r IN
    SELECT c.oid::regclass AS rel FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_'
    ORDER BY 1
  LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s t WHERE strpos(t::text, %L) > 0 OR strpos(t::text, %L) > 0 OR strpos(t::text, ''@member-'') > 0)',
                   r.rel, old_p, new_p) INTO found;
    IF found THEN hit := hit || r.rel; END IF;
  END LOOP;
  FOR r IN
    SELECT c.oid::regclass AS rel, n.nspname || '.' || c.relname || '.' || a.attname AS key, a.attname AS col
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
    WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_'
      AND a.atttypid = 'bytea'::regtype
  LOOP
    EXECUTE format('SELECT count(*) FROM %s WHERE position(convert_to(%L, ''UTF8'') IN %I) > 0', r.rel, old_p, r.col) INTO n;
    IF n > 0 THEN
      RAISE EXCEPTION 'principals: % holds the old issuer''s principal in % binary values, which no rule rewrites', r.key, n;
    END IF;
  END LOOP;
  FOR r IN
    SELECT c.oid::regclass AS rel, n.nspname || '.' || c.relname || '.' || a.attname AS key,
           a.attname AS col, t.typname, t.typcategory
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
    JOIN pg_type t ON t.oid = a.atttypid
    WHERE c.oid = ANY (hit) AND t.typcategory IN ('S', 'U', 'A') AND t.typname <> 'bytea'
    ORDER BY 2
  LOOP
    s_rel := s_rel || r.rel; s_col := s_col || r.col::text; s_key := s_key || r.key;
    EXECUTE format('SELECT count(*) FILTER (WHERE strpos(%1$I::text, %2$L) > 0),
                           count(*) FILTER (WHERE strpos(%1$I::text, %3$L) > 0)
                    FROM %4$s', r.col, old_p, new_p, r.rel) INTO n, m;
    IF r.key = ANY (leave) THEN
      IF n > 0 THEN
        RAISE NOTICE 'principals: % left as written: % rows name a principal among other words', r.key, n;
      END IF;
      CONTINUE;
    END IF;
    total_new := total_new + m;
    CONTINUE WHEN n = 0;
    IF r.key = ANY (inside) THEN
      IF r.typcategory <> 'S' THEN
        RAISE EXCEPTION 'principals: % is declared INSIDE but is %, not text', r.key, r.typname;
      END IF;
      c_rel := c_rel || r.rel; c_col := c_col || r.col::text; c_kind := c_kind || 'inside'::text;
      c_rows := c_rows || n; c_distinct := c_distinct || NULL::bigint;
      CONTINUE;
    END IF;
    EXECUTE format('SELECT count(*), count(DISTINCT %1$I) FROM %4$s
                    WHERE starts_with(%1$I::text, %2$L) AND char_length(%1$I::text) > %3$s
                      AND strpos(substr(%1$I::text, %3$s + 1), %2$L) = 0',
                   r.col, old_p, char_length(old_p), r.rel) INTO k, d;
    IF r.typcategory <> 'S' OR k <> n THEN
      RAISE EXCEPTION 'principals: % (%) names the old issuer''s principal in % rows, % of them a whole principal: declare it INSIDE or LEAVE',
        r.key, r.typname, n, k;
    END IF;
    c_rel := c_rel || r.rel; c_col := c_col || r.col::text; c_kind := c_kind || 'whole'::text;
    c_rows := c_rows || n; c_distinct := c_distinct || d;
    EXECUTE format('SELECT coalesce(array_agg(DISTINCT %1$I::text), ''{}'') FROM %2$s WHERE starts_with(%1$I::text, %3$L)',
                   r.col, r.rel, old_p) INTO unknown;
    SELECT coalesce(array_agg(DISTINCT p), '{}') INTO principals FROM unnest(principals || unknown) p;
  END LOOP;

  IF coalesce(array_length(c_rel, 1), 0) = 0 THEN
    IF total_new > 0 THEN
      RAISE NOTICE 'principals: nothing names the old issuer''s principal, and % values the new''s: already moved', total_new;
      RETURN;
    END IF;
    RAISE EXCEPTION 'principals: no principal of either issuer is stored: is this chuggy''s restored database?';
  END IF;
  IF total_new > 0 THEN
    RAISE EXCEPTION 'principals: % values already name the new issuer''s principal, beside the old''s: something wrote under the new issuer first', total_new;
  END IF;

  -- History that names a principal for work still open would leave it stranded.
  IF to_regclass('public.ticket_projection') IS NOT NULL THEN
    FOR r IN
      SELECT 'ticket_definition' AS tbl, d.ticket, p.phase FROM public.ticket_definition d
        LEFT JOIN public.ticket_projection p USING (tenant, project, ticket)
        WHERE strpos(coalesce(d.definition::text, '') || coalesce(d.overrides::text, ''), old_p) > 0
      UNION
      SELECT 'draft_revision', d.ticket, p.phase FROM public.draft_revision d
        LEFT JOIN public.ticket_projection p USING (tenant, project, ticket)
        WHERE strpos(d.overrides::text, old_p) > 0
    LOOP
      IF r.phase IS NULL OR NOT (r.phase = ANY (terminal)) THEN
        RAISE EXCEPTION 'principals: ticket %''s % names a principal and the ticket is %, not Done or Revoked', r.ticket, r.tbl, coalesce(r.phase, 'unknown');
      END IF;
      RAISE NOTICE 'principals: ticket %''s % names a principal and is left: the ticket is %', r.ticket, r.tbl, r.phase;
    END LOOP;
  END IF;

  -- 2. Member partitions: each principal's, old and new.
  SELECT array_agg('@member-' || encode(sha256(convert_to(p, 'UTF8')), 'hex') ORDER BY p),
         array_agg('@member-' || encode(sha256(convert_to(new_p || substr(p, char_length(old_p) + 1), 'UTF8')), 'hex') ORDER BY p)
    INTO old_m, new_m FROM unnest(principals) p;
  FOR i IN 1 .. array_length(s_rel, 1) LOOP
    CONTINUE WHEN s_key[i] = ANY (leave);
    EXECUTE format('SELECT count(*) FILTER (WHERE %1$I::text = ANY (%2$L)), count(*) FILTER (WHERE %1$I::text LIKE ''@member-%%''),
                           coalesce(array_agg(DISTINCT %1$I::text) FILTER (WHERE %1$I::text LIKE ''@member-%%'' AND NOT %1$I::text = ANY (%2$L)), ''{}''),
                           count(*) FILTER (WHERE EXISTS (SELECT 1 FROM unnest(%2$L::text[]) x WHERE strpos(%1$I::text, x) > 0))
                    FROM %3$s', s_col[i], old_m, s_rel[i]) INTO n, m, unknown, k;
    IF m > n THEN
      RAISE EXCEPTION 'principals: % holds % member partitions no principal here hashes to, e.g. %', s_key[i], m - n, unknown[1];
    END IF;
    IF k > n THEN
      RAISE EXCEPTION 'principals: % names a member partition that moves inside % values, which no rule rewrites: declare it LEAVE', s_key[i], k - n;
    END IF;
    CONTINUE WHEN n = 0;
    -- Digests over the partition: a journal's chain (digest.ts), and an
    -- operation's idempotency keys (keying.ts), which a retry would no longer find.
    IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = s_rel[i] AND attname IN ('prev_digest', 'key_digest') AND NOT attisdropped) THEN
      RAISE EXCEPTION 'principals: % holds % rows in a member partition that would move, and digests over the partition (prev_digest or key_digest)', s_key[i], n;
    END IF;
    EXECUTE format('SELECT count(DISTINCT %1$I) FROM %3$s WHERE %1$I::text = ANY (%2$L)', s_col[i], old_m, s_rel[i]) INTO d;
    c_rel := c_rel || s_rel[i]; c_col := c_col || s_col[i]; c_kind := c_kind || 'member'::text;
    c_rows := c_rows || n; c_distinct := c_distinct || d;
  END LOOP;

  FOR i IN 1 .. array_length(c_rel, 1) LOOP
    RAISE NOTICE 'principals: %.%: % rows, %', c_rel[i], c_col[i], c_rows[i], c_kind[i];
  END LOOP;
  RAISE NOTICE 'principals: % distinct principals move', array_length(principals, 1);

  -- 3. Hold the triggers and keys aside.
  SELECT array_agg(DISTINCT x) INTO touched FROM unnest(c_rel) x;
  FOR r IN
    SELECT t.tgrelid::regclass AS rel, t.tgname, t.tgenabled FROM pg_trigger t
    WHERE t.tgrelid = ANY (touched) AND NOT t.tgisinternal AND t.tgenabled <> 'D'
    ORDER BY 1, 2
  LOOP
    tg_rel := tg_rel || r.rel; tg_name := tg_name || r.tgname::text; tg_state := tg_state || r.tgenabled;
    EXECUTE format('ALTER TABLE %s DISABLE TRIGGER %I', r.rel, r.tgname);
  END LOOP;
  FOR r IN
    SELECT DISTINCT con.conrelid::regclass AS rel, con.conname, pg_get_constraintdef(con.oid) AS def
    FROM pg_constraint con
    WHERE con.contype = 'f' AND EXISTS (
      SELECT 1 FROM unnest(c_rel, c_col) AS ch(rel, col)
      WHERE (ch.rel = con.conrelid AND ch.col IN (SELECT attname FROM pg_attribute WHERE attrelid = con.conrelid AND attnum = ANY (con.conkey)))
         OR (ch.rel = con.confrelid AND ch.col IN (SELECT attname FROM pg_attribute WHERE attrelid = con.confrelid AND attnum = ANY (con.confkey))))
    ORDER BY 1, 2
  LOOP
    fk_rel := fk_rel || r.rel; fk_name := fk_name || r.conname::text; fk_def := fk_def || r.def;
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.rel, r.conname);
  END LOOP;
  RAISE NOTICE 'principals: % triggers held, % foreign keys dropped to be added again', coalesce(array_length(tg_rel, 1), 0), coalesce(array_length(fk_rel, 1), 0);

  -- 4. Move them: one UPDATE a table, since a row's columns are checked
  -- against each other (agent_session's partition against its principal).
  FOREACH rel IN ARRAY touched LOOP
    sets := '{}'; conds := '{}';
    FOR i IN 1 .. array_length(c_rel, 1) LOOP
      CONTINUE WHEN c_rel[i] <> rel;
      IF c_kind[i] = 'whole' THEN
        cond := format('starts_with(%I, %L)', c_col[i], old_p);
        sets := sets || format('%1$I = CASE WHEN %2$s THEN %3$L || substr(%1$I, %4$s + 1) ELSE %1$I END',
                               c_col[i], cond, new_p, char_length(old_p));
      ELSIF c_kind[i] = 'inside' THEN
        cond := format('strpos(%I, %L) > 0', c_col[i], old_p);
        sets := sets || format('%1$I = CASE WHEN %2$s THEN replace(%1$I, %3$L, %4$L) ELSE %1$I END',
                               c_col[i], cond, old_p, new_p);
      ELSE
        cond := format('%I::text = ANY (%L::text[])', c_col[i], old_m);
        sets := sets || format('%1$I = CASE WHEN %2$s THEN (%3$L::text[])[array_position(%4$L::text[], %1$I::text)] ELSE %1$I END',
                               c_col[i], cond, new_m, old_m);
      END IF;
      conds := conds || cond;
    END LOOP;
    EXECUTE format('SELECT count(*) FROM %s WHERE %s', rel, array_to_string(conds, ' OR ')) INTO k;
    EXECUTE format('UPDATE %s SET %s WHERE %s', rel, array_to_string(sets, ', '), array_to_string(conds, ' OR '));
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n <> k THEN
      RAISE EXCEPTION 'principals: % changed % rows, not %', rel, n, k;
    END IF;
  END LOOP;

  -- 5. Put the keys and triggers back.
  FOR i IN 1 .. coalesce(array_length(fk_rel, 1), 0) LOOP
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', fk_rel[i], fk_name[i], fk_def[i]);
  END LOOP;
  FOR i IN 1 .. coalesce(array_length(tg_rel, 1), 0) LOOP
    EXECUTE format('ALTER TABLE %s ENABLE %s TRIGGER %I', tg_rel[i],
                   CASE tg_state[i] WHEN 'A' THEN 'ALWAYS' WHEN 'R' THEN 'REPLICA' ELSE '' END, tg_name[i]);
  END LOOP;
  IF EXISTS (
    SELECT 1 FROM unnest(tg_rel, tg_name, tg_state) AS h(rel, name, state)
    LEFT JOIN pg_trigger t ON t.tgrelid = h.rel AND t.tgname = h.name
    WHERE t.tgenabled IS DISTINCT FROM h.state)
  THEN
    RAISE EXCEPTION 'principals: a trigger is not as it was';
  END IF;

  -- 6. Read it all again: no table that held none holds any now, and in
  -- those that did, only LEAVE's columns name the old issuer.
  FOR r IN
    SELECT c.oid::regclass AS rel FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_'
      AND NOT c.oid = ANY (hit)
  LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s t WHERE strpos(t::text, %L) > 0)', r.rel, old_p) INTO found;
    IF found THEN
      RAISE EXCEPTION 'principals: % names the old issuer now and did not before', r.rel;
    END IF;
  END LOOP;
  FOR i IN 1 .. array_length(s_rel, 1) LOOP
    CONTINUE WHEN s_key[i] = ANY (leave);
    EXECUTE format('SELECT count(*) FILTER (WHERE strpos(%1$I::text, %2$L) > 0),
                           count(*) FILTER (WHERE EXISTS (SELECT 1 FROM unnest(%3$L::text[]) x WHERE strpos(%1$I::text, x) > 0))
                    FROM %4$s', s_col[i], old_p, old_m, s_rel[i]) INTO n, m;
    IF n > 0 OR m > 0 THEN
      RAISE EXCEPTION 'principals: % still names the old issuer: % principals, % partitions', s_key[i], n, m;
    END IF;
  END LOOP;
  FOR i IN 1 .. array_length(c_rel, 1) LOOP
    IF c_kind[i] = 'whole' THEN
      EXECUTE format('SELECT count(*), count(DISTINCT %1$I) FROM %3$s WHERE starts_with(%1$I::text, %2$L)', c_col[i], new_p, c_rel[i]) INTO n, d;
    ELSIF c_kind[i] = 'inside' THEN
      EXECUTE format('SELECT count(*), NULL FROM %3$s WHERE strpos(%1$I::text, %2$L) > 0', c_col[i], new_p, c_rel[i]) INTO n, d;
    ELSE
      EXECUTE format('SELECT count(*), count(DISTINCT %1$I) FROM %3$s WHERE %1$I::text = ANY (%2$L)', c_col[i], new_m, c_rel[i]) INTO n, d;
    END IF;
    IF n <> c_rows[i] OR d IS DISTINCT FROM c_distinct[i] THEN
      RAISE EXCEPTION 'principals: %.% holds % rows (% distinct) of the new issuer''s, not % (%)', c_rel[i], c_col[i], n, d, c_rows[i], c_distinct[i];
    END IF;
  END LOOP;
  RAISE NOTICE 'principals: every principal moved whole';
END
$principals$;

\if :commit
COMMIT;
\echo principals: committed
\else
ROLLBACK;
\echo principals: rolled back (commit=0): nothing changed
\endif

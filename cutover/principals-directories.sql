-- The artifact directories the move of principals renames, and the files it
-- must leave findable (cutover/README.md, "Data: principals"). Run by
-- principals.sh after principals.sql, as the administrator:
--
--     psql -At -v old_issuer=... -v new_issuer=... --dbname=chuggy -f principals-directories.sql
--
-- chuggy keeps a project's artifacts under
-- `<sha256 of tenant>/<sha256 of project>/` on `chuggy-artifacts`
-- (kasofsk/chuggy, src/adapters/artifacts/artifactKey.ts), and a member's own
-- sessions under the project `@member-<sha256 of the principal>`, so a
-- member's directory is named for their principal twice over. For each member
-- with a session of their own it answers
--
--     rename <sha256 of tenant> <directory under the old issuer> <under the new>
--
-- read from either side of the move, so a run after principals.sql has
-- committed answers the same as one before; and for every batch a member's
-- session has stored, the file chuggy reads it from now,
--
--     file <tenant>/<project>/session/<session>/<stream>/<batch>.jsonl
--
-- each part the sha256 hex chuggy names it by (`artifactSessionFile`).
\set ON_ERROR_STOP on
\set QUIET on
SET ROLE chuggy_owner;
WITH k AS (
  SELECT char_length(:'old_issuer') || ':' || :'old_issuer' AS old_p,
         char_length(:'new_issuer') || ':' || :'new_issuer' AS new_p
), member AS (
  SELECT DISTINCT a.tenant,
    CASE WHEN starts_with(a.principal, k.new_p) THEN k.old_p || substr(a.principal, char_length(k.new_p) + 1)
         ELSE a.principal END AS old_principal,
    CASE WHEN starts_with(a.principal, k.old_p) THEN k.new_p || substr(a.principal, char_length(k.old_p) + 1)
         ELSE a.principal END AS new_principal
  FROM public.agent_session a, k
  WHERE a.scope = 'Member' AND (starts_with(a.principal, k.old_p) OR starts_with(a.principal, k.new_p))
)
SELECT line FROM (
  SELECT 1 AS o, 'rename ' || encode(sha256(convert_to(tenant, 'UTF8')), 'hex')
    || ' ' || encode(sha256(convert_to('@member-' || encode(sha256(convert_to(old_principal, 'UTF8')), 'hex'), 'UTF8')), 'hex')
    || ' ' || encode(sha256(convert_to('@member-' || encode(sha256(convert_to(new_principal, 'UTF8')), 'hex'), 'UTF8')), 'hex') AS line
  FROM member
  UNION ALL
  SELECT 2, 'file ' || encode(sha256(convert_to(b.tenant, 'UTF8')), 'hex')
    || '/' || encode(sha256(convert_to(b.project, 'UTF8')), 'hex')
    || '/session/' || encode(sha256(convert_to(b.session, 'UTF8')), 'hex')
    || '/' || encode(sha256(convert_to(b.stream, 'UTF8')), 'hex')
    || '/' || b.batch || '.jsonl'
  FROM public.session_store_batch b
  WHERE b.project LIKE '@member-%'
) lines
ORDER BY o, line;

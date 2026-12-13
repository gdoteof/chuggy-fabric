#!/usr/bin/env python3
"""Run the cutover's move of principals from gtr's issuer to AKS's:
cutover/principals.sql against a PostgreSQL server made to answer as Azure's
does, cutover/keto-principals.py against a stand-in for Keto's APIs, and
cutover/principals.sh's dry run.

    cutover-principals.py <repository root> <work directory>

THE SERVER is tests/cutover-postgres.py's Azure server: the administrator
`chuggyadmin` is no superuser, and cluster/aks/postgres-setup's chuggy.sql
makes chuggy's roles, so `chuggyadmin` may SET ROLE `chuggy_owner` and
inherits nothing from it. Each case makes `chuggy` again with a small schema
of chuggy's shapes:
- a table whose trigger refuses every update, as rows written once do;
- a trigger that appends history on update, one enabled ALWAYS and one
  disabled;
- `agent_session`, whose CHECK holds a Member session's partition to
  `member_scope_project(principal)`, a function only `chuggy_boundary_owner`
  may run, with `session_turn` keyed to it;
- `journal_entry`, chained by `prev_digest`;
- ticket definitions and drafts that name an approver;
- a lease table under row-level security with no policy for the owner;
- a principal of another issuer, which stays.

THE CASES:
- commit=0 reports every column and changes nothing;
- commit=1 moves every whole principal, the one inside a system prompt and
  the member partition, and leaves history, the other issuer and every
  trigger and key as they were; a row written once still refuses an update;
  no history was appended;
- a second run says `already moved`;
- refused before any change: a principal inside a column it has no rule
  for, both issuers at once, an approver on a ticket still Pending, a member
  partition no principal hashes to, a member partition in a chained table,
  under idempotency keys or inside an undeclared value, and a principal in
  binary data;
- keto-principals.py: a dry run changes nothing; --apply moves the tuples in
  one PATCH; a second run says `already moved`; a principal inside an object
  and both issuers at once are refused before any change;
- principals.sh, with kubectl stood in for by the test server and a folder
  for `chuggy-artifacts`: without --check or --apply it calls kubectl for
  nothing; a claim a server mounts is refused; --check changes nothing and
  finds every batch's file; --apply moves the principals, renames the
  member's directory whole and finds every file; a second --apply finds
  both done; a directory held under both names, and a batch with no file,
  fail the run;
- aks-psql.sh answers as the administrator, fails with its SQL, and deletes
  its pod either way.
"""
import hashlib
import http.server
import json
import os
import pathlib
import subprocess
import sys
import threading
import urllib.parse

ROOT = pathlib.Path(sys.argv[1]).resolve()
WORK = pathlib.Path(sys.argv[2]).resolve()
SETUP = ROOT / "cluster/aks/postgres-setup"
CUTOVER = ROOT / "cutover"
ADMIN, ADMIN_PASSWORD = "chuggyadmin", "admin-password"
PORT = "55433"
OLD, NEW = "21:https://auth.vteng.io", "20:https://auth.chug.gy"
P1 = OLD + "0b7a3c52-1d4e-4f6a-9b8c-0d1e2f3a4b5c"
P2 = OLD + "chuggy-selector"
OTHER = "20:https://other.example1"
FAILURES = []


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print(f"FAIL: {message}", file=sys.stderr)


def stop(message):
    print(f"cutover-principals: {message}", file=sys.stderr)
    subprocess.run(["pg_ctl", "--pgdata", str(WORK / "data"), "--mode", "immediate", "stop"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(1)


def member(principal):
    return "@member-" + hashlib.sha256(principal.encode()).hexdigest()


def env(user, password):
    return {**os.environ, "PGHOST": str(WORK / "run"), "PGPORT": PORT, "PGUSER": user,
            "PGPASSWORD": password, "PGSSLMODE": "disable"}


def sql(text, database="postgres", user=ADMIN, password=ADMIN_PASSWORD):
    done = subprocess.run(["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", database], input=text,
                          env=env(user, password), capture_output=True, text=True)
    if done.returncode:
        stop(f"psql on {database} as {user}: {done.stderr}")
    return done.stdout.strip()


def server():
    (WORK / "run").mkdir(parents=True)
    (WORK / "pw").write_text("bootstrap\n")
    subprocess.run(["initdb", "--pgdata", str(WORK / "data"), "--username", "bootstrap_superuser",
                    "--pwfile", str(WORK / "pw"), "--auth", "scram-sha-256", "--no-locale", "--encoding", "UTF8"],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["pg_ctl", "--pgdata", str(WORK / "data"), "--log", str(WORK / "server.log"), "--wait",
                    "-o", f"-c listen_addresses= -c unix_socket_directories={WORK / 'run'} -c port={PORT}",
                    "start"], check=True, stdout=subprocess.DEVNULL)
    boot = dict(user="bootstrap_superuser", password="bootstrap")
    sql(f"""
        CREATE ROLE azure_pg_admin NOLOGIN;
        GRANT pg_read_all_data TO azure_pg_admin WITH ADMIN OPTION;
        CREATE ROLE {ADMIN} LOGIN CREATEDB CREATEROLE PASSWORD '{ADMIN_PASSWORD}';
        GRANT azure_pg_admin TO {ADMIN};
        ALTER DATABASE postgres OWNER TO azure_pg_admin;""", **boot)
    sql("ALTER SCHEMA public OWNER TO azure_pg_admin;", database="template1", **boot)
    sql("ALTER SCHEMA public OWNER TO azure_pg_admin;", **boot)
    names = [l.split()[2] for l in (SETUP / "chuggy.sql").read_text().splitlines() if l.startswith("\\getenv")]
    done = subprocess.run(["psql", "--no-psqlrc", "-d", "postgres", f"--file={SETUP / 'chuggy.sql'}"],
                          env={**env(ADMIN, ADMIN_PASSWORD), **{n: f"{n}-value" for n in names}},
                          capture_output=True, text=True)
    if done.returncode:
        stop(f"chuggy.sql: {done.stderr}")


SCHEMA = f"""
SET ROLE chuggy_boundary_owner;
CREATE FUNCTION member_scope_project(in_principal text) RETURNS text LANGUAGE sql IMMUTABLE
  AS $$ SELECT '@member-' || encode(sha256(convert_to(in_principal, 'UTF8')), 'hex') $$;
REVOKE ALL ON FUNCTION member_scope_project(text) FROM PUBLIC;
SET ROLE chuggy_owner;
CREATE FUNCTION refuse_update() RETURNS trigger LANGUAGE plpgsql
  AS $$ BEGIN RAISE EXCEPTION '% is written once', TG_TABLE_NAME; END $$;
CREATE TABLE history (tbl text, at timestamptz DEFAULT now());
CREATE FUNCTION append_history() RETURNS trigger LANGUAGE plpgsql
  AS $$ BEGIN INSERT INTO history (tbl) VALUES (TG_TABLE_NAME); RETURN NEW; END $$;

CREATE TABLE execution (id int PRIMARY KEY, owner text NOT NULL, note text);
CREATE TRIGGER execution_appends AFTER UPDATE ON execution FOR EACH ROW EXECUTE FUNCTION append_history();
CREATE TRIGGER execution_always AFTER UPDATE ON execution FOR EACH ROW EXECUTE FUNCTION append_history();
ALTER TABLE execution ENABLE ALWAYS TRIGGER execution_always;
CREATE TRIGGER execution_off AFTER UPDATE ON execution FOR EACH ROW EXECUTE FUNCTION refuse_update();
ALTER TABLE execution DISABLE TRIGGER execution_off;
CREATE TABLE operation (id int PRIMARY KEY, authority_subject text NOT NULL);
CREATE TRIGGER operation_is_written_once BEFORE UPDATE ON operation FOR EACH ROW EXECUTE FUNCTION refuse_update();
CREATE TABLE agent_session (tenant text, project text, session text, scope text NOT NULL, principal text NOT NULL,
  system_prompt text, PRIMARY KEY (tenant, project, session),
  CONSTRAINT agent_session_member_scope_is_its_owners CHECK ((scope = 'Member') = (project = member_scope_project(principal))));
CREATE TRIGGER agent_session_is_written_once BEFORE UPDATE ON agent_session FOR EACH ROW EXECUTE FUNCTION refuse_update();
CREATE TABLE session_turn (tenant text, project text, session text, turn text, result text,
  PRIMARY KEY (tenant, project, session, turn),
  FOREIGN KEY (tenant, project, session) REFERENCES agent_session (tenant, project, session));
CREATE TABLE session_store_batch (tenant text, project text, session text, stream text, batch bigint);
CREATE TABLE journal_entry (tenant text, project text, prev_digest text, entry text);
CREATE TABLE ticket_projection (tenant text, project text, ticket int, phase text);
CREATE TABLE ticket_definition (tenant text, project text, ticket int, definition jsonb, overrides jsonb, brief jsonb);
CREATE TABLE draft_revision (tenant text, project text, ticket int, authority_subject text, overrides jsonb);
CREATE TABLE execution_result_report (id int, report text);
CREATE TABLE service_lease (name text PRIMARY KEY, holder text);
ALTER TABLE service_lease ENABLE ROW LEVEL SECURITY;
CREATE POLICY lease_scheduler ON service_lease TO chuggy_scheduler USING (true);
CREATE TABLE blob (id int, data bytea);

INSERT INTO execution VALUES (1, '{P1}', 'plain'), (2, '{P2}', NULL), (3, '{OTHER}', NULL);
INSERT INTO operation VALUES (1, '{P1}'), (2, '{P2}');
INSERT INTO agent_session VALUES
  ('vteng', 'chuggy', 's1', 'Project', '{P1}', 'You are {P1}''s thread on vteng/chuggy.'),
  ('vteng', '{member(P1)}', 's2', 'Member', '{P1}', 'You are {P1}''s thread, your own.');
INSERT INTO session_turn VALUES ('vteng', '{member(P1)}', 's2', 't1', 'the creator is {P1}');
INSERT INTO session_store_batch VALUES ('vteng', '{member(P1)}', 's2', 'st', 1), ('vteng', '{member(P1)}', 's2', 'st', 2);
INSERT INTO journal_entry VALUES ('vteng', 'chuggy', 'd0', 'e1');
INSERT INTO ticket_projection VALUES ('vteng', 'chuggy', 634, 'Done'), ('vteng', 'chuggy', 700, 'Pending');
INSERT INTO ticket_definition VALUES ('vteng', 'chuggy', 634,
  '{{"approvers": {{"value": ["{P1}"], "digest": "d"}}}}', '{{"workloads": {{"approval": {{"approvers": ["{P1}"]}}}}}}', NULL),
  ('vteng', 'chuggy', 700, '{{"approvers": {{"value": [], "digest": "e"}}}}', NULL, NULL);
INSERT INTO draft_revision VALUES ('vteng', 'chuggy', 634, '{P1}', '{{"workloads": {{"approval": {{"approvers": ["{P1}"]}}}}}}'),
  ('vteng', 'chuggy', 700, '{P2}', NULL);
INSERT INTO execution_result_report VALUES (1, 'reported by {P1} in passing');
INSERT INTO service_lease VALUES ('scheduler', '{P2}');
INSERT INTO blob VALUES (1, '\\x00ff'::bytea);
"""

SNAPSHOT = """
SET ROLE chuggy_owner;
SELECT string_agg(x, E'\\n' ORDER BY x) FROM (
  SELECT 'execution ' || id || ' ' || owner || ' ' || coalesce(note, '') FROM execution
  UNION ALL SELECT 'operation ' || id || ' ' || authority_subject FROM operation
  UNION ALL SELECT 'agent_session ' || project || ' ' || session || ' ' || principal || ' ' || system_prompt FROM agent_session
  UNION ALL SELECT 'session_turn ' || project || ' ' || result FROM session_turn
  UNION ALL SELECT 'session_store_batch ' || project FROM session_store_batch
  UNION ALL SELECT 'journal_entry ' || project FROM journal_entry
  UNION ALL SELECT 'ticket_definition ' || ticket || ' ' || definition::text || ' ' || coalesce(overrides::text, '') FROM ticket_definition
  UNION ALL SELECT 'draft_revision ' || ticket || ' ' || authority_subject || ' ' || coalesce(overrides::text, '') FROM draft_revision
  UNION ALL SELECT 'execution_result_report ' || report FROM execution_result_report
  UNION ALL SELECT 'service_lease ' || holder FROM service_lease
  UNION ALL SELECT 'history ' || count(*) FROM history
  UNION ALL SELECT 'trigger ' || tgrelid::regclass || ' ' || tgname || ' ' || tgenabled::text FROM pg_trigger WHERE NOT tgisinternal
  UNION ALL SELECT 'constraint ' || conrelid::regclass || ' ' || conname || ' ' || pg_get_constraintdef(oid) || ' ' || convalidated
    FROM pg_constraint WHERE connamespace = 'public'::regnamespace
) s(x);
"""


def fresh(extra=""):
    sql("SET ROLE chuggy_owner;\nDROP DATABASE IF EXISTS chuggy;")
    subprocess.run(["psql", "--no-psqlrc", "-d", "postgres", f"--file={SETUP / 'chuggy.sql'}"],
                   env={**env(ADMIN, ADMIN_PASSWORD),
                        **{l.split()[2]: "v" for l in (SETUP / "chuggy.sql").read_text().splitlines()
                           if l.startswith("\\getenv")}},
                   check=True, capture_output=True)
    sql(SCHEMA + extra, database="chuggy")


def principals(commit):
    done = subprocess.run(["psql", "-X", "-d", "chuggy", "-v", "ON_ERROR_STOP=1",
                           "-v", "old_issuer=https://auth.vteng.io", "-v", "new_issuer=https://auth.chug.gy",
                           "-v", f"commit={commit}", "-f", str(CUTOVER / "principals.sql")],
                          env=env(ADMIN, ADMIN_PASSWORD), capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def sql_cases():
    fresh()
    before = sql(SNAPSHOT, database="chuggy")
    code, out = principals(0)
    check(code == 0 and "every principal moved whole" in out and "rolled back" in out, f"commit=0 runs whole: {out}")
    for line in ("execution.owner: 2 rows, whole", "operation.authority_subject: 2 rows, whole",
                 "agent_session.system_prompt: 2 rows, inside", "agent_session.project: 1 rows, member",
                 "session_turn.project: 1 rows, member", "session_store_batch.project: 2 rows, member",
                 "service_lease.holder: 1 rows, whole", "public.session_turn.result left as written",
                 "ticket 634's ticket_definition names a principal and is left: the ticket is Done"):
        check(line in out, f"commit=0 reports {line!r}")
    check(sql(SNAPSHOT, database="chuggy") == before, "commit=0 changes nothing")

    code, out = principals(1)
    check(code == 0 and "every principal moved whole" in out and "committed" in out, f"commit=1 runs whole: {out}")
    after = sql(SNAPSHOT, database="chuggy")
    n1, n2 = NEW + P1[len(OLD):], NEW + P2[len(OLD):]
    for line in (f"execution 1 {n1} plain", f"execution 2 {n2} ", f"execution 3 {OTHER} ",
                 f"operation 1 {n1}", f"operation 2 {n2}",
                 f"agent_session chuggy s1 {n1} You are {n1}'s thread on vteng/chuggy.",
                 f"agent_session {member(n1)} s2 {n1} You are {n1}'s thread, your own.",
                 f"session_turn {member(n1)} the creator is {P1}",
                 f"session_store_batch {member(n1)}",
                 f"draft_revision 700 {n2} ", f"service_lease {n2}",
                 f"execution_result_report reported by {P1} in passing", "history 0",
                 "trigger execution execution_always A", "trigger execution execution_off D",
                 "trigger operation operation_is_written_once O"):
        check(line in after.splitlines(), f"after commit=1, {line!r}")
    for line in before.splitlines():
        if line.startswith(("ticket_definition", "trigger", "constraint", "journal_entry")):
            check(line in after.splitlines(), f"left as it was: {line!r}")
        if line.startswith("draft_revision 634"):
            check(line.replace(f"634 {P1}", f"634 {n1}", 1) in after.splitlines(), f"the history in {line!r} is left")
    check(OLD not in "\n".join(l for l in after.splitlines()
                               if not l.startswith(("session_turn", "execution_result_report", "ticket_definition",
                                                    "draft_revision 634"))),
          "outside history, nothing names the old issuer")
    refused = subprocess.run(["psql", "-XqAt", "-d", "chuggy", "-c",
                              "SET ROLE chuggy_owner; UPDATE operation SET authority_subject = 'x' WHERE id = 1"],
                             env=env(ADMIN, ADMIN_PASSWORD), capture_output=True, text=True)
    check(refused.returncode != 0 and "written once" in refused.stderr, "a row written once still refuses an update")

    code, out = principals(1)
    check(code == 0 and "already moved" in out, f"a second run says already moved: {out}")

    for name, extra, says in (
        ("a principal inside an undeclared column", f"UPDATE execution SET note = 'by {P1}' WHERE id = 1;",
         "public.execution.note (text) names the old issuer's principal in 1 rows, 0 of them a whole principal"),
        ("both issuers at once", f"INSERT INTO operation VALUES (3, '{NEW}someone');", "already name the new issuer's"),
        ("an approver on an open ticket",
         f"UPDATE ticket_definition SET overrides = '[\"{P1}\"]' WHERE ticket = 700;", "ticket 700's ticket_definition"),
        ("an unknown member partition",
         f"INSERT INTO session_store_batch VALUES ('vteng', '{member('nobody')}', 's9', 'st', 1);",
         "member partitions no principal here hashes to"),
        ("a member partition in a chained table",
         f"INSERT INTO journal_entry VALUES ('vteng', '{member(P1)}', 'd1', 'e2');", "digests over the partition"),
        ("a principal in binary data", f"INSERT INTO blob VALUES (2, convert_to('x {P1}', 'UTF8'));", "binary values"),
        ("a member partition inside an undeclared value",
         f"UPDATE execution SET note = 'see {member(P1)} too' WHERE id = 1;", "names a member partition that moves inside"),
        ("a member partition under idempotency keys",
         f"CREATE TABLE idempotent (tenant text, project text, key_digest text); "
         f"INSERT INTO idempotent VALUES ('vteng', '{member(P1)}', 'k');", "digests over the partition"),
    ):
        fresh(extra)
        before = sql(SNAPSHOT, database="chuggy")
        code, out = principals(1)
        check(code != 0 and says in out, f"refused, {name}: {out[-400:]}")
        check(sql(SNAPSHOT, database="chuggy") == before, f"refused, {name}: nothing changed")


class Keto(http.server.BaseHTTPRequestHandler):
    tuples = []
    patches = 0

    def log_message(self, *_):
        pass

    def answer(self, code, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/relation-tuples":
            return self.answer(404)
        query = urllib.parse.parse_qs(url.query)
        size, start = int(query["page_size"][0]), int(query.get("page_token", ["0"])[0])
        page = Keto.tuples[start:start + 2]  # small pages, whatever is asked
        token = str(start + 2) if start + 2 < len(Keto.tuples) else ""
        self.answer(200, {"relation_tuples": page, "next_page_token": token, "asked": size})

    def do_PATCH(self):
        if self.path != "/admin/relation-tuples":
            return self.answer(404)
        actions = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        held = list(Keto.tuples)
        for action in actions:
            t = action["relation_tuple"]
            if action["action"] == "delete":
                if t not in held:
                    return self.answer(400, {"error": "no such tuple"})
                held.remove(t)
            elif action["action"] == "insert":
                held.append(t)
            else:
                return self.answer(400, {"error": "unknown action"})
        Keto.tuples = held
        Keto.patches += 1
        self.answer(204)


def keto_cases():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Keto)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    start = [
        {"namespace": "Project", "object": "5:vtengchuggy", "relation": "admins", "subject_id": P1},
        {"namespace": "Tenant", "object": "6:mimage", "relation": "personal_runners", "subject_id": P2},
        {"namespace": "Site", "object": "chug.gy", "relation": "admins", "subject_id": P1},
        {"namespace": "Project", "object": "5:vtengchuggy", "relation": "viewers",
         "subject_set": {"namespace": "Tenant", "object": "5:vteng", "relation": "members"}},
        {"namespace": "Tenant", "object": "5:vteng", "relation": "members", "subject_id": OTHER},
    ]

    def run(*extra):
        done = subprocess.run([sys.executable, str(CUTOVER / "keto-principals.py"), "--read", url, "--write", url, *extra],
                              capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    Keto.tuples, Keto.patches = json.loads(json.dumps(start)), 0
    code, out = run()
    check(code == 0 and "3 name the old issuer's principal" in out and Keto.patches == 0 and Keto.tuples == start,
          f"keto: a dry run changes nothing: {out}")
    code, out = run("--apply")
    check(code == 0 and "every principal moved: 3 tuples, 5 in all" in out and Keto.patches == 1,
          f"keto: --apply moves them in one patch: {out}")
    subjects = sorted(t.get("subject_id") or "" for t in Keto.tuples)
    check(subjects == sorted(["", NEW + P1[len(OLD):], NEW + P1[len(OLD):], NEW + P2[len(OLD):], OTHER]),
          f"keto: the subjects moved and the other issuer's stayed: {subjects}")
    code, out = run("--apply")
    check(code == 0 and "already moved" in out and Keto.patches == 1, f"keto: a second run says already moved: {out}")

    for name, tuples, says in (
        ("a principal inside an object", start + [{"namespace": "Project", "object": f"x{P1}", "relation": "r",
                                                    "subject_id": "s"}], "other than as itself"),
        ("both issuers at once", start + [{"namespace": "Site", "object": "chug.gy", "relation": "admins",
                                            "subject_id": NEW + "someone"}], "already name the new issuer's"),
    ):
        Keto.tuples, Keto.patches = json.loads(json.dumps(tuples)), 0
        code, out = run("--apply")
        check(code != 0 and says in out and Keto.patches == 0, f"keto: refused, {name}: {out}")
    httpd.shutdown()


FAKE_KUBECTL = r"""#!PYTHON
import json, os, pathlib, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(" ".join(args) + "\n")
ns = args[args.index("-n") + 1] if "-n" in args else None
if "configmap" in args:
    print("azure.postgres.example", end=""); sys.exit(0)
if "get" in args and "pods" in args:
    print(pathlib.Path(os.environ["FAKE_PODS"]).read_text() if os.path.exists(os.environ["FAKE_PODS"]) else "", end="")
    sys.exit(0)
if "exec" in args:
    command = args[args.index("--") + 1:]
    if ns == "postgres-setup":
        command = [c.replace("/work", os.environ["FAKE_WORK"]) for c in command]
        env = {**os.environ, "PGHOST": os.environ["FAKE_PGHOST"], "PGPORT": os.environ["FAKE_PGPORT"],
               "PGUSER": "chuggyadmin", "PGPASSWORD": "admin-password", "PGDATABASE": "chuggy", "PGSSLMODE": "disable"}
    else:
        command = [c.replace("/claim", os.environ["FAKE_CLAIM"]) for c in command]
        env = os.environ
    sys.exit(subprocess.run(command, env=env).returncode)
sys.exit(0)
"""


def wrapper_cases():
    bin_dir = WORK / "bin"
    bin_dir.mkdir()
    log = WORK / "kubectl.log"
    (bin_dir / "kubectl").write_text(FAKE_KUBECTL.replace("#!PYTHON", f"#!{sys.executable}", 1))
    (bin_dir / "kubectl").chmod(0o755)
    claim, work, pods_file = WORK / "claim", WORK / "pod-work", WORK / "pods"
    work.mkdir()
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_LOG": str(log), "FAKE_WORK": str(work),
           "FAKE_CLAIM": str(claim), "FAKE_PODS": str(pods_file), "FAKE_PGHOST": str(WORK / "run"), "FAKE_PGPORT": PORT}

    def h(text):
        return hashlib.sha256(text.encode()).hexdigest()

    n1 = NEW + P1[len(OLD):]
    old_dir = claim / h("vteng") / h(member(P1))
    new_dir = claim / h("vteng") / h(member(n1))

    def run(*argv):
        log.write_text("")
        done = subprocess.run([str(CUTOVER / "principals.sh"), "aks", *argv], capture_output=True, text=True, env=env)
        return done, done.stdout + done.stderr, log.read_text()

    done, out, calls = run()
    check(done.returncode == 0 and "+ kubectl --context aks -n postgres-setup run cutover-principals" in out
          and "commit=0" in out and calls == "", f"principals.sh's dry run prints its steps and calls nothing: {out}")
    done, _, _ = run("--force")
    check(done.returncode == 2, "principals.sh refuses an unknown flag")

    fresh()
    batches = old_dir / "session" / h("s2") / h("st")
    batches.mkdir(parents=True)
    for n in (1, 2):
        (batches / f"{n}.jsonl").write_text(f"batch {n}\n")
    before = sql(SNAPSHOT, database="chuggy")

    pods_file.write_text("chuggy-api-7d4 chuggy-artifacts \n")
    done, out, calls = run("--check")
    check(done.returncode != 0 and "mounted by chuggy-api-7d4" in out and " run " not in calls,
          f"a claim a server mounts is refused before any pod: {out}")
    pods_file.write_text("")

    done, out, calls = run("--check")
    check(done.returncode == 0 and "rolled back" in out and "# would rename" in out
          and "where chuggy reads it: 2 files" in out, f"--check reports and finds every file: {out}")
    check(sql(SNAPSHOT, database="chuggy") == before and old_dir.is_dir() and not new_dir.exists(),
          "--check changes neither the database nor the claim")
    check('"readOnly":true' in calls.replace(" ", ""), "--check mounts the claim read-only")

    done, out, calls = run("--apply")
    check(done.returncode == 0 and "every principal moved whole" in out and "committed" in out
          and "# renamed" in out and "where chuggy reads it: 2 files" in out, f"--apply moves both: {out}")
    check(not old_dir.exists() and (new_dir / "session" / h("s2") / h("st") / "2.jsonl").read_text() == "batch 2\n",
          "the member's directory is renamed whole")
    check('"terminationGracePeriodSeconds":0' in calls.replace(" ", ""), "the pods go at once when deleted")

    done, out, _ = run("--apply")
    check(done.returncode == 0 and "already moved" in out and "already renamed" in out,
          f"a second --apply finds both done: {out}")

    old_dir.mkdir(parents=True)
    done, out, _ = run("--apply")
    check(done.returncode != 0 and "are both there" in out, f"a name held on both sides is refused: {out}")
    old_dir.rmdir()

    (new_dir / "session" / h("s2") / h("st") / "1.jsonl").unlink()
    done, out, _ = run("--check")
    check(done.returncode != 0 and "no file at" in out, f"a batch with no file fails the run: {out}")

    # aks-psql.sh, the runbook's way to ask AKS's server a question.
    log.write_text("")
    done = subprocess.run([str(CUTOVER / "aks-psql.sh"), "aks"], capture_output=True, text=True, env=env,
                          input="SET default_transaction_read_only = on;\nSELECT 'asked as ' || current_user;\n")
    calls = log.read_text()
    check(done.returncode == 0 and "asked as chuggyadmin" in done.stdout
          and "run cutover-psql" in calls and "delete pod cutover-psql" in calls,
          f"aks-psql.sh answers as the administrator and deletes its pod: {done.stdout} {done.stderr} {calls}")
    done = subprocess.run([str(CUTOVER / "aks-psql.sh"), "aks"], capture_output=True, text=True, env=env,
                          input="SELECT no_such_column FROM no_such_table;\n")
    check(done.returncode != 0 and "delete pod cutover-psql" in log.read_text(),
          f"aks-psql.sh fails with the SQL, and still deletes its pod: {done.stderr}")


server()
try:
    sql_cases()
    keto_cases()
    wrapper_cases()
finally:
    subprocess.run(["pg_ctl", "--pgdata", str(WORK / "data"), "--mode", "fast", "stop"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if FAILURES:
    print(f"cutover-principals: {len(FAILURES)} failed", file=sys.stderr)
    sys.exit(1)
print("cutover-principals: every case passed")

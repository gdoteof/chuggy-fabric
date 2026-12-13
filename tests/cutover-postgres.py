#!/usr/bin/env python3
"""Run cutover/postgres.sh and cutover/azure-postgres.sh, the cutover's moving
of gtr's databases to the Azure Postgres server, against two PostgreSQL
servers started for the purpose: one as gtr's is, one as Azure's is.

    cutover-postgres.py <repository root> <work directory>

GTR'S SERVER has the superuser `postgres` and the roles of chuggy and Ory under
the names AKS gives them, made here by running cluster/aks/postgres-setup's
scripts as that superuser; `public` in each database is then given back to
`pg_database_owner`, as gtr's is. sirdocalot's database is the role
`sirdocalot`'s, and the fixtures database the superuser's, as on gtr. Each
holds rows, a sequence that has moved, a grant to an app role and, in
chuggy's, a SECURITY DEFINER function and a table with its sequence owned by
`chuggy_boundary_owner`, and `service_lease` shaped as kasofsk/chuggy makes
it: its three columns, under row-level security with policies for the
scheduler and the finalizer, and rows.

AZURE'S SERVER is tests/postgres-setup.py's: the administrator `chuggyadmin`
is no superuser, may create roles and databases, and `public` in a new
database is `azure_pg_admin`'s. cluster/aks/postgres-setup's three scripts are
run against it as that administrator, as its Jobs run them.

kubectl is a stand-in that runs what postgres.sh would run in gtr's Postgres
pod against gtr's server, and what it would run in its pod in
`postgres-setup` against Azure's, with the pod's /work a local directory. It
records every call, so a dry run is held to having called nothing that acts.

THE CASES:

- `postgres.sh dump` without --apply prints its plan and calls kubectl for
  nothing; with it, it writes each of the six dumps and gtr's counts, taken
  before and after the dump and equal;
- a restore onto databases the release's migration has written to is refused
  before any database is touched;
- `postgres.sh empty --apply` drops the six, and the setup scripts make the
  five again, empty;
- a dump naming a role Azure lacks is refused before any database is
  touched;
- `postgres.sh restore --apply` restores all six: every table's rows and
  every sequence as on gtr, counted as each database's owner, the boundary
  owner's table among them and `service_lease`'s counted whole though
  `postgres_backup` sees none of them; chuggy's owners kept, the boundary
  function and table still `chuggy_boundary_owner`'s; `service_lease` still
  under row-level security; every login reads what it read on gtr; Ory's app
  roles read and write every table; sirdocalot and the fixtures owned by
  their AKS owners; `postgres_backup` connects to and reads all six;
- a second restore over the first is refused; a database `postgres_backup`
  cannot connect to, so the daily copy would not take, fails the run; and a
  count that differs from gtr's fails it.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import textwrap

ROOT = pathlib.Path(sys.argv[1]).resolve()
WORK = pathlib.Path(sys.argv[2]).resolve()
SETUP = ROOT / "cluster/aks/postgres-setup"
CUTOVER = ROOT / "cutover"
ADMIN, ADMIN_PASSWORD = "chuggyadmin", "admin-password"
DATABASES = ["chuggy", "hydra", "kratos", "keto", "sirdocalot", "chuggy_suite_fixtures"]
PORTS = {"gtr": "55431", "azure": "55432"}
SERVERS = {}
FAILURES = []


def stop(message):
    print(f"cutover-postgres: {message}", file=sys.stderr)
    for label in SERVERS:
        subprocess.run(["pg_ctl", "--pgdata", str(WORK / label / "data"), "--mode", "immediate", "stop"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(1)


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print(f"FAIL: {message}", file=sys.stderr)


def secret(name):
    return f"{name}-value"


def setup_env():
    """The variables cluster/aks/postgres-setup's scripts \\getenv."""
    names = [l.split()[2] for f in ("chuggy.sql", "ory.sql", "sirdocalot.sql")
             for l in (SETUP / f).read_text().splitlines() if l.startswith("\\getenv")]
    return {n: secret(n) for n in names}


def env_for(label, user, password):
    return {**os.environ, "PGHOST": str(WORK / label / "run"), "PGPORT": PORTS[label],
            "PGUSER": user, "PGPASSWORD": password, "PGSSLMODE": "disable"}


def sql(label, text, database="postgres", user=None, password=None, check_=True):
    user = user or ("postgres" if label == "gtr" else ADMIN)
    password = password or ("bootstrap" if label == "gtr" else ADMIN_PASSWORD)
    done = subprocess.run(["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-d", database],
                          input=text, env=env_for(label, user, password), capture_output=True, text=True)
    if check_ and done.returncode:
        stop(f"psql on {label}/{database} as {user}: {done.stderr}")
    return done


def server(label, superuser):
    base = WORK / label
    (base / "run").mkdir(parents=True)
    (base / "pw").write_text("bootstrap\n")
    subprocess.run(["initdb", "--pgdata", str(base / "data"), "--username", superuser,
                    "--pwfile", str(base / "pw"), "--auth", "scram-sha-256", "--no-locale",
                    "--encoding", "UTF8"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["pg_ctl", "--pgdata", str(base / "data"), "--log", str(base / "server.log"), "--wait",
                    "-o", f"-c listen_addresses= -c unix_socket_directories={base / 'run'} -c port={PORTS[label]}",
                    "start"], check=True, stdout=subprocess.DEVNULL)
    SERVERS[label] = base


def run_setup(label, user, password):
    for script in ("chuggy.sql", "ory.sql", "sirdocalot.sql"):
        done = subprocess.run(["psql", "--no-psqlrc", "-d", "postgres", f"--file={SETUP / script}"],
                              env={**env_for(label, user, password), **setup_env()},
                              capture_output=True, text=True)
        if done.returncode:
            stop(f"{script} on {label}: {done.stderr}")


def azure():
    server("azure", "bootstrap_superuser")
    boot = dict(user="bootstrap_superuser", password="bootstrap")
    sql("azure", f"""
        CREATE ROLE azure_pg_admin NOLOGIN;
        GRANT pg_read_all_data TO azure_pg_admin WITH ADMIN OPTION;
        CREATE ROLE {ADMIN} LOGIN CREATEDB CREATEROLE PASSWORD '{ADMIN_PASSWORD}';
        GRANT azure_pg_admin TO {ADMIN};
        ALTER DATABASE postgres OWNER TO azure_pg_admin;""", **boot)
    sql("azure", "ALTER SCHEMA public OWNER TO azure_pg_admin;", database="template1", **boot)
    sql("azure", "ALTER SCHEMA public OWNER TO azure_pg_admin;", **boot)
    run_setup("azure", ADMIN, ADMIN_PASSWORD)


def gtr():
    server("gtr", "postgres")
    run_setup("gtr", "postgres", "bootstrap")
    for db in ("chuggy", "hydra", "kratos", "keto"):
        sql("gtr", "ALTER SCHEMA public OWNER TO pg_database_owner;", database=db)
    sql("gtr", """
        CREATE ROLE sirdocalot LOGIN PASSWORD 'sirdocalot';
        CREATE DATABASE sirdocalot_gtr OWNER sirdocalot;
        CREATE DATABASE chuggy_suite_fixtures;""")
    # gtr's sirdocalot database is `sirdocalot`; the setup script made one for
    # sirdocalot_owner, which gtr does not have.
    sql("gtr", "DROP DATABASE sirdocalot; ALTER DATABASE sirdocalot_gtr RENAME TO sirdocalot;"
               "DROP ROLE sirdocalot_owner;")
    sql("gtr", """
        SET ROLE chuggy_owner;
        CREATE TABLE ticket (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, title text NOT NULL);
        CREATE TABLE recovery_epoch (epoch text PRIMARY KEY);
        CREATE TABLE ledger (version int PRIMARY KEY);
        INSERT INTO ticket (title) SELECT 'ticket ' || g FROM generate_series(1, 250) g;
        DELETE FROM ticket WHERE id > 240;
        INSERT INTO recovery_epoch VALUES ('epoch-gtr');
        INSERT INTO ledger SELECT generate_series(1, 42);
        GRANT SELECT, INSERT ON ticket TO chuggy_api;
        GRANT SELECT ON recovery_epoch TO chuggy_scheduler;
        CREATE FUNCTION boundary_count() RETURNS bigint LANGUAGE sql SECURITY DEFINER
          AS 'SELECT count(*) FROM public.ticket';
        ALTER FUNCTION boundary_count() OWNER TO chuggy_boundary_owner;
        REVOKE ALL ON FUNCTION boundary_count() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION boundary_count() TO chuggy_api;
        CREATE TABLE service_lease (service text PRIMARY KEY, holder text NOT NULL,
                                    expires_at timestamptz NOT NULL);
        ALTER TABLE service_lease ENABLE ROW LEVEL SECURITY;
        CREATE POLICY service_lease_scheduler_holds_its_own ON service_lease TO chuggy_scheduler
          USING (service = 'Scheduler') WITH CHECK (service = 'Scheduler');
        CREATE POLICY service_lease_finalizer_holds_its_own ON service_lease TO chuggy_finalizer
          USING (service = 'Finalizer') WITH CHECK (service = 'Finalizer');
        GRANT SELECT, INSERT ON service_lease TO chuggy_scheduler, chuggy_finalizer;
        INSERT INTO service_lease VALUES ('Scheduler', 'scheduler-holder', now()),
                                         ('Finalizer', 'finalizer-holder', now());
        CREATE TABLE boundary_note (id serial PRIMARY KEY, body text);
        INSERT INTO boundary_note (body) SELECT 'note ' || g FROM generate_series(1, 7) g;
        ALTER TABLE boundary_note OWNER TO chuggy_boundary_owner;""", database="chuggy")
    sql("gtr", "GRANT SELECT ON ticket TO chuggy_boundary_owner;", database="chuggy")
    for db in ("hydra", "kratos", "keto"):
        sql("gtr", f"""
            SET ROLE {db}_owner;
            CREATE TABLE schema_migration (version text PRIMARY KEY);
            CREATE TABLE {db}_record (id serial PRIMARY KEY, body text);
            INSERT INTO schema_migration VALUES ('20260101000000');
            INSERT INTO {db}_record (body) SELECT md5(g::text) FROM generate_series(1, 37) g;""",
            database=db)
    sql("gtr", """
        SET ROLE sirdocalot;
        CREATE SCHEMA sirdocalot;
        CREATE TABLE sirdocalot.document (id bigserial PRIMARY KEY, body text);
        INSERT INTO sirdocalot.document (body) SELECT 'doc ' || g FROM generate_series(1, 12) g;""",
        database="sirdocalot")
    sql("gtr", """
        CREATE TABLE journal_entry (id serial PRIMARY KEY, tenant text);
        INSERT INTO journal_entry (tenant) SELECT 'tenant-case-' || g FROM generate_series(1, 5) g;""",
        database="chuggy_suite_fixtures")


FAKE_KUBECTL = r'''#!PYTHON
"""kubectl as postgres.sh uses it, standing in for two clusters."""
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(" ".join(args) + "\n")
context = args[args.index("--context") + 1] if "--context" in args else None
work = os.environ["FAKE_WORK"]
if "exec" in args:
    command = args[args.index("--") + 1:]
    if context == "gtr":
        env = {**os.environ, "PGHOST": os.environ["GTR_HOST"], "PGPORT": os.environ["GTR_PORT"],
               "PGPASSWORD": "bootstrap"}
    else:
        env = {**os.environ, "PGHOST": os.environ["AZURE_HOST"], "PGPORT": os.environ["AZURE_PORT"],
               "PGUSER": "chuggyadmin", "PGPASSWORD": "admin-password", "PGSSLMODE": "disable",
               "PGDATABASE": "postgres"}
        command = [c.replace("/work", work) for c in command]
    if context == "gtr" and command[:1] == ["pg_dump"]:
        # pg_dump writes into the exec's stream, a pipe, as in the cluster, so
        # its archive has no data offsets; FAKE_CUT_DUMP loses the stream's
        # tail, as an exec can
        done = subprocess.run(command, env=env, stdout=subprocess.PIPE)
        data = done.stdout[:-int(os.environ["FAKE_CUT_DUMP"])] if os.environ.get("FAKE_CUT_DUMP") else done.stdout
        sys.stdout.buffer.write(data)
        sys.exit(done.returncode)
    sys.exit(subprocess.run(command, env=env).returncode)
if args[:1] == ["--context"] and "get" in args and "configmap" in args:
    print("azure.postgres.example", end="")
    sys.exit(0)
if "delete" in args and "pod" in args:
    for entry in os.listdir(work):
        subprocess.run(["rm", "-rf", os.path.join(work, entry)])
    sys.exit(0)
if "get" in args and "jobs" in args:
    print("chuggy-database ory-database sirdocalot-database", end="")
    sys.exit(0)
sys.exit(0)
'''


def tools():
    bin_ = WORK / "bin"
    bin_.mkdir()
    (bin_ / "kubectl").write_text(FAKE_KUBECTL.replace("#!PYTHON", f"#!{sys.executable}", 1))
    (bin_ / "kubectl").chmod(0o755)
    (WORK / "pod").mkdir()
    return {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE_LOG": str(WORK / "kubectl.log"),
            "FAKE_WORK": str(WORK / "pod"),
            "GTR_HOST": str(WORK / "gtr" / "run"), "GTR_PORT": PORTS["gtr"],
            "AZURE_HOST": str(WORK / "azure" / "run"), "AZURE_PORT": PORTS["azure"]}


def postgres_sh(env, *args):
    (WORK / "kubectl.log").write_text("")
    done = subprocess.run([str(CUTOVER / "postgres.sh"), *args], env=env, capture_output=True, text=True)
    return done, (WORK / "kubectl.log").read_text()


def acts(log):
    """kubectl calls that change something, from the stand-in's log."""
    verbs = (" exec ", " run ", " delete ", " apply ", " create ", " scale ", " patch ")
    return [l for l in log.splitlines() if any(v in f" {l} " for v in verbs)]


def one(label, text, database, **who):
    return sql(label, text, database=database, **who).stdout.strip()


def cases():
    env = tools()
    dumps = WORK / "dumps"

    done, log = postgres_sh(env, "dump", "gtr", str(dumps))
    check(done.returncode == 0, f"dump dry run exits 0: {done.stderr}")
    check(not acts(log) and not dumps.exists(), f"dump dry run acts: {acts(log)}")
    check("pg_dump" in done.stdout and "--apply" in done.stdout, "dump dry run prints its plan")

    done, log = postgres_sh(env, "dump", "gtr", str(dumps), "--apply")
    check(done.returncode == 0, f"dump --apply: {done.stdout} {done.stderr}")
    for db in DATABASES:
        check((dumps / f"{db}.dump").stat().st_size > 0, f"{db}.dump written")
        counts = (dumps / f"{db}.counts").read_text()
        check(counts.strip() != "", f"{db}.counts written")
    check("table public.ticket 240" in (dumps / "chuggy.counts").read_text(), "chuggy's counts")
    check("sequence public.ticket_id_seq 250 true" in (dumps / "chuggy.counts").read_text(),
          "chuggy's sequence")
    check("table public.service_lease 2" in (dumps / "chuggy.counts").read_text(),
          "gtr's superuser counts every row of service_lease")
    check((dumps / "SHA256SUMS").exists(), "dump writes SHA256SUMS")
    done, _ = postgres_sh(env, "dump", "gtr", str(dumps), "--apply")
    check(done.returncode != 0, "dump refuses a directory that holds a dump")
    done, _ = postgres_sh({**env, "FAKE_CUT_DUMP": "64"}, "dump", "gtr", str(WORK / "cut"), "--apply")
    check(done.returncode != 0 and not (WORK / "cut" / "SHA256SUMS").exists(),
          f"a dump whose stream lost its tail fails, unsummed: {done.stdout[-300:]} {done.stderr[-300:]}")

    # The release has migrated and Ory has migrated: the databases are not empty.
    sql("azure", "CREATE TABLE migrated (n int);", database="chuggy",
        user="chuggy_owner", password=secret("CHUG_PG_OWNER_PASSWORD"))
    done, log = postgres_sh(env, "restore", "aks", str(dumps), "--apply")
    check(done.returncode != 0 and "chuggy is not empty" in done.stderr,
          f"restore over a migrated database is refused: {done.stderr}")
    check(one("azure", "SELECT count(*) FROM pg_database WHERE datname = 'chuggy_suite_fixtures'",
              "postgres") == "0", "a refused restore touches nothing")
    check(" delete pod cutover-postgres" in log, "restore deletes its pod when it fails")

    done, log = postgres_sh(env, "empty", "aks")
    check(done.returncode == 0 and not acts(log), f"empty dry run acts: {acts(log)}")
    done, log = postgres_sh(env, "empty", "aks", "--apply")
    check(done.returncode == 0, f"empty --apply: {done.stderr}")
    left = one("azure", "SELECT string_agg(datname, ' ') FROM pg_database WHERE datname = ANY("
                        "ARRAY['chuggy','hydra','kratos','keto','sirdocalot','chuggy_suite_fixtures'])", "postgres")
    check(left == "", f"empty drops the six: {left}")
    check("delete job chuggy-database ory-database sirdocalot-database" in log,
          f"empty deletes the setup Jobs so the layer makes the databases again: {log}")
    run_setup("azure", ADMIN, ADMIN_PASSWORD)

    # A dump naming a role Azure lacks.
    sql("gtr", "CREATE ROLE gtr_only; GRANT SELECT ON ticket TO gtr_only;", database="chuggy")
    stray = WORK / "stray"
    done, _ = postgres_sh(env, "dump", "gtr", str(stray), "--apply")
    check(done.returncode == 0, f"dump of the stray: {done.stderr}")
    sql("gtr", "REVOKE SELECT ON ticket FROM gtr_only; DROP ROLE gtr_only;", database="chuggy")
    done, _ = postgres_sh(env, "restore", "aks", str(stray), "--apply")
    check(done.returncode != 0 and "gtr_only" in done.stderr, f"a missing role is refused: {done.stderr}")
    check(one("azure", "SELECT count(*) FROM pg_class WHERE relname = 'ticket'", "chuggy") == "0",
          "a refused restore restores nothing")

    done, log = postgres_sh(env, "restore", "aks", str(dumps))
    check(done.returncode == 0 and not acts(log), f"restore dry run acts: {acts(log)}")
    done, log = postgres_sh(env, "restore", "aks", str(dumps), "--apply")
    check(done.returncode == 0, f"restore --apply: {done.stdout} {done.stderr}")
    check("every database restored whole" in done.stdout, "restore says it held")
    for db in DATABASES:
        check((dumps / f"{db}.aks-counts").read_text() == "".join(
            sorted((dumps / f"{db}.counts").read_text().splitlines(keepends=True))),
            f"{db}'s counts on Azure are gtr's")

    login = lambda name, var: dict(user=name, password=secret(var))
    check(one("azure", "SELECT count(*) FROM ticket", "chuggy",
              **login("chuggy_api_login", "CHUG_PG_API_PASSWORD")) == "240", "the api login reads tickets")
    check(one("azure", "SELECT boundary_count()", "chuggy",
              **login("chuggy_api_login", "CHUG_PG_API_PASSWORD")) == "240",
          "the api login runs the boundary function")
    check(one("azure", "SELECT proowner::regrole FROM pg_proc WHERE proname = 'boundary_count'", "chuggy")
          == "chuggy_boundary_owner", "the boundary function keeps its owner")
    check(one("azure", "SELECT string_agg(relowner::regrole::text, ' ') FROM pg_class "
                       "WHERE relname IN ('boundary_note', 'boundary_note_id_seq')", "chuggy")
          == "chuggy_boundary_owner chuggy_boundary_owner",
          "the boundary owner's table and sequence keep their owner, so the counts read them as chuggy_owner")
    check(one("azure", "SELECT epoch FROM recovery_epoch", "chuggy",
              **login("chuggy_scheduler_login", "CHUG_PG_SCHEDULER_PASSWORD")) == "epoch-gtr",
          "the scheduler reads gtr's recovery epoch")
    check(sql("azure", "SELECT count(*) FROM ledger", "chuggy", check_=False,
              **login("chuggy_api_login", "CHUG_PG_API_PASSWORD")).returncode != 0,
          "a login reads nothing gtr did not grant it")
    nxt = one("azure", "INSERT INTO ticket (title) VALUES ('new') RETURNING id", "chuggy",
              **login("chuggy_api_login", "CHUG_PG_API_PASSWORD"))
    check(nxt == "251", f"the identity continues from gtr's: {nxt}")
    for db in ("hydra", "kratos", "keto"):
        who = login(f"{db}_app_login", f"{db.upper()}_APP_PASSWORD")
        check(one("azure", f"INSERT INTO {db}_record (body) VALUES ('x') RETURNING id", db, **who) == "38",
              f"{db}'s app login writes, its sequence moved on")
        check(one("azure", f"SELECT tableowner FROM pg_tables WHERE tablename = '{db}_record'", db)
              == f"{db}_owner", f"{db}'s tables are {db}_owner's")
    who = login("sirdocalot_owner", "SIRDOCALOT_PASSWORD")
    check(one("azure", "SELECT count(*) FROM sirdocalot.document", "sirdocalot", **who) == "12",
          "sirdocalot_owner reads its documents")
    check(one("azure", "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'sirdocalot'",
              "sirdocalot") == "sirdocalot_owner", "sirdocalot's schema is sirdocalot_owner's")
    backup = login("postgres_backup", "POSTGRES_BACKUP_PASSWORD")
    check(one("azure", "SELECT count(*) FROM journal_entry", "chuggy_suite_fixtures", **backup) == "5",
          "postgres_backup reads the fixtures, so the daily copy takes them")
    check(one("azure", "SELECT relrowsecurity FROM pg_class WHERE relname = 'service_lease'", "chuggy") == "t",
          "service_lease keeps its row-level security")
    check(one("azure", "SELECT count(*) FROM service_lease", "chuggy", **backup) == "0",
          "postgres_backup sees no row of service_lease, so its counts would not be gtr's")
    check(one("azure", "SELECT tableowner FROM pg_tables WHERE tablename = 'journal_entry'",
              "chuggy_suite_fixtures") == "chuggy_owner", "the fixtures are chuggy_owner's")
    check(sql("azure", "SELECT 1", "chuggy_suite_fixtures", check_=False,
              **login("chuggy_api_login", "CHUG_PG_API_PASSWORD")).returncode != 0,
          "no login but the owner's and the backup's connects to the fixtures")

    done, _ = postgres_sh(env, "restore", "aks", str(dumps), "--apply")
    check(done.returncode != 0 and "not empty" in done.stderr, "a second restore is refused")

    # A database postgres_backup cannot connect to fails the run. chuggy's
    # setup takes CONNECT from PUBLIC, so the grant is the only way in.
    postgres_sh(env, "empty", "aks", "--apply")
    run_setup("azure", ADMIN, ADMIN_PASSWORD)
    sql("azure", "SET ROLE chuggy_owner; REVOKE CONNECT ON DATABASE chuggy FROM postgres_backup;")
    done, _ = postgres_sh(env, "restore", "aks", str(dumps), "--apply")
    check(done.returncode != 0 and "postgres_backup cannot connect to chuggy" in done.stderr,
          f"a database the daily copy cannot connect to fails: {done.returncode} {done.stderr}")

    # A count that is not gtr's fails the comparison.
    postgres_sh(env, "empty", "aks", "--apply")
    run_setup("azure", ADMIN, ADMIN_PASSWORD)
    counts = (dumps / "keto.counts")
    counts.write_text(counts.read_text().replace("table public.keto_record 37", "table public.keto_record 38"))
    sums = subprocess.run(["sha256sum", *[f"{d}.dump" for d in DATABASES], *[f"{d}.counts" for d in DATABASES]],
                          cwd=dumps, capture_output=True, text=True, check=True).stdout
    (dumps / "SHA256SUMS").write_text(sums)
    done, _ = postgres_sh(env, "restore", "aks", str(dumps), "--apply")
    check(done.returncode != 0 and "keto differs" in done.stderr, f"a differing count fails: {done.stderr}")


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    gtr()
    azure()
    try:
        cases()
    finally:
        for label in SERVERS:
            subprocess.run(["pg_ctl", "--pgdata", str(WORK / label / "data"), "--mode", "immediate", "stop"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if FAILURES:
        sys.exit(f"cutover-postgres: {len(FAILURES)} failed")
    print("cutover-postgres: the six databases move whole, held")


main()

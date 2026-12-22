#!/usr/bin/env python3
"""Hold the AKS `postgres-setup` layer to what it renders, and run its Ory,
chuggy, sirdocalot, SpiceDB, orchestrator, Hosting API and identity service Jobs' scripts as the rendered pods give them,
against a PostgreSQL made to answer as Azure's does.

    postgres-setup.py <repository root> <tofu output -json sample> <work directory>

THE NAMESPACE HOLDS THE SERVER'S ADMINISTRATOR, so what runs there is held of
the render of cluster/aks/postgres-setup, substituted from the sample as Flux
substitutes it: every object is in `postgres-setup`; every workload is a Job,
whose pod mounts no token and runs as `default`, whose own token is off; its
NetworkPolicies admit no ingress, and egress to the cluster's DNS on 53 and
to 5432 outside the pod and service ranges infra/azure/aks.tf gives the
cluster, and nothing else. Each Job's script is a ConfigMap named for its
content and the layer forces, so an edit to it makes the Job again and it runs.

EACH DATABASE'S `public` IS ITS OWNER'S BEFORE ANYTHING IS GRANTED ON IT, in
every script the layer mounts: a `\\c` block that grants on `public` first
gives it to the database's `<name>_owner`, and then checks with RAISE what the
grants left. On Azure `public` is azure_pg_admin's, and a grant on it made as
the owner grants nothing and only warns.

THE SERVER IS AS AZURE'S IS TO THE JOB: the administrator, named as the Job
names it, is no superuser, may create roles and databases, and is a member of
`azure_pg_admin`, which owns the database `postgres` and, through template1,
`public` in every database made after. It may grant `pg_read_all_data`.

THE CASES:

- the Job's run makes Hydra's, Kratos's and Keto's databases, each `public`
  its owner's; each owner creates a table there, as a migration does, and its
  app login reads and writes it and may not create one;
- `postgres_backup` signs in with its password, is a member of
  `pg_read_all_data` and of nothing else, holds no attribute beyond LOGIN,
  and reads every table in every database;
- chuggy's Job, run before Ory's so the backup role is its to make first,
  makes the empty database `chuggy`, `public` `chuggy_owner`'s; the owner
  creates a table there, as the release's migration does; every login the
  release signs in with connects with its password and may not create one;
  a role given nothing may not connect; `postgres_backup` reads the table;
- the administrator holds no CREATE on any of the databases afterwards;
- sirdocalot's Job, run after Ory's, whose Job makes the backup role it
  grants to, makes `sirdocalot`, `public` its owner's; the owner signs in and
  makes its schema and a table in it, as the server does at start, which
  `postgres_backup` reads, and the administrator holds no CREATE on it
  afterwards;
- SpiceDB's Job, run after Ory's for the same reason, makes `spicedb`,
  `public` its owner's; the owner makes a table with a BIGSERIAL key, as its
  migrations do; the app login inserts, updates, deletes and reads it and may
  not create one; the read login reads it, may not write it, and its
  transactions are read-only by default; the backup reads it, and the
  administrator holds no CREATE on it afterwards;
- the orchestrator's Job, run after Ory's for the same reason, makes `chug`,
  `public` `chug_owner`'s; the owner signs in and creates a table there, as
  the server's migrations do at start, which `postgres_backup` reads, and
  the administrator holds no CREATE on it afterwards;
- the Hosting API's Job, run after Ory's for the same reason, makes
  `chuggy_hosting`, `public` `chuggy_hosting_owner`'s; the owner signs in and
  creates its migrations' table there, as the API does before it listens,
  which `postgres_backup` reads, and the administrator holds no CREATE on it
  afterwards;
- the identity service's Job, run after Ory's for the same reason, makes
  `identity`, `public` `identity_owner`'s; the owner migrates, making a table
  with a BIGSERIAL key and its `schema_migration`, as `migrate` does; the app
  login inserts, updates, deletes and reads it and may create neither a
  table nor a schema; the backup reads it, and the administrator holds no
  CREATE on it afterwards;
- a second run of each succeeds and changes none of it;
- each script without its ALTER SCHEMA, on a new server's databases, fails
  its Job, at the check, rather than completing.

WHAT THIS CANNOT SEE: Azure's server, its TLS (PGSSLMODE is the manifest's
`require` on Azure and off on this socket) and what its administrator may do
beyond what is made here; the image's psql, 18 where this runs nixpkgs'; and
that the Ory servers' migrations succeed, which only the cluster shows.
"""

import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
SAMPLE = Path(sys.argv[2]).resolve()
WORK = Path(sys.argv[3]).resolve()
LAYER = ROOT / "cluster" / "aks" / "postgres-setup"
NAMESPACE = "postgres-setup"
JOB = "ory-database"
DATABASES = ("hydra", "kratos", "keto")
CHUGGY_JOB = "chuggy-database"
# The logins the release's services sign in with, each with the variable its
# password comes in, as kasofsk/chuggy's postgres-roles.sql reads them.
CHUGGY_LOGINS = {
    "chuggy_owner": "CHUG_PG_OWNER_PASSWORD",
    "chuggy_ticket_service_login": "CHUG_PG_TICKET_SERVICE_PASSWORD",
    "chuggy_api_login": "CHUG_PG_API_PASSWORD",
    "chuggy_scheduler_login": "CHUG_PG_SCHEDULER_PASSWORD",
    "chuggy_finalizer_login": "CHUG_PG_FINALIZER_PASSWORD",
    "chuggy_worker_plane_login": "CHUG_PG_WORKER_PLANE_PASSWORD",
    "chuggy_pool_plane_login": "CHUG_PG_POOL_PLANE_PASSWORD",
    "chuggy_access_plane_login": "CHUG_PG_ACCESS_PLANE_PASSWORD",
    "chuggy_configuration_importer_login": "CHUG_PG_CONFIGURATION_IMPORTER_PASSWORD",
    "chuggy_metrics_plane_login": "CHUG_PG_METRICS_PLANE_PASSWORD",
    "chuggy_agreement_plane_login": "CHUG_PG_AGREEMENT_PLANE_PASSWORD",
}
# sirdocalot's, after Ory's, whose Job makes the backup role it grants to. One
# role, its owner, which the server signs in as and which makes its own schema.
SIRDOCALOT = "sirdocalot-database"
# SpiceDB's, after Ory's as well. Its owner migrates; the read-write servers
# sign in as the app login, the read-only servers as the read login.
SPICEDB = "spicedb-database"
# The orchestrator's, after Ory's as well. One role, its owner, which the
# server signs in as and which runs its migrations in `public`.
CHUG = "chug-database"
# The Hosting API's, after Ory's as well. One role, its owner, which the API
# signs in as and which migrates `public` before it listens.
HOSTING = "chuggy-hosting-database"
# The identity service's, after Ory's as well. Its owner migrates; the server
# signs in as the app login.
IDENTITY = "identity-database"
IDENTITY_LOGINS = {
    "identity_owner": "IDENTITY_OWNER_PASSWORD",
    "identity_app_login": "IDENTITY_APP_PASSWORD",
}
SPICEDB_LOGINS = {
    "spicedb_owner": "SPICEDB_OWNER_PASSWORD",
    "spicedb_app_login": "SPICEDB_APP_PASSWORD",
    "spicedb_read_login": "SPICEDB_READ_PASSWORD",
}
BACKUP = "postgres_backup"
WORKLOADS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob"}

BOOTSTRAP = "bootstrap"
ADMIN_PASSWORD = "admin-password"

failures = []


def refuse(message):
    failures.append(message)
    print(f"FAIL {message}", file=sys.stderr)


def stop(message):
    raise SystemExit(f"postgres-setup: {message}")


# ------------------------------------------------------------- the render ----


def render():
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(LAYER)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        stop(f"{LAYER} does not render: {result.stderr.strip()}")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "cluster" / "aks"))
    import settings  # noqa: E402

    sample = json.loads(SAMPLE.read_text())
    values = {variable: sample[output]["value"] for variable, output in settings.SETTINGS.items()}
    text = json.dumps([d for d in yaml.safe_load_all(result.stdout) if d])
    for variable, value in values.items():
        text = text.replace("${" + variable + "}", value)
    return json.loads(text)


DOCUMENTS = render()


def where(document):
    metadata = document.get("metadata") or {}
    return f"{document.get('kind')} {metadata.get('namespace', '')}/{metadata.get('name')}"


def of_kind(kind):
    return [d for d in DOCUMENTS if d.get("kind") == kind]


for document in DOCUMENTS:
    metadata = document.get("metadata") or {}
    if document.get("kind") == "Namespace":
        if metadata.get("name") != NAMESPACE:
            refuse(f"the layer makes the namespace {metadata.get('name')}, not {NAMESPACE}")
    elif metadata.get("namespace") != NAMESPACE:
        refuse(f"{where(document)} is not in {NAMESPACE}")

accounts = {d["metadata"]["name"]: d for d in of_kind("ServiceAccount")}
if set(accounts) != {"default"} or accounts["default"].get("automountServiceAccountToken") is not False:
    refuse(f"the layer's service accounts are {sorted(accounts)}, not `default` alone without a token")

CONFIGMAPS = {d["metadata"]["name"]: d for d in of_kind("ConfigMap")}
jobs = {}
for document in DOCUMENTS:
    if document.get("kind") not in WORKLOADS:
        continue
    if document["kind"] != "Job":
        refuse(f"{where(document)} runs in {NAMESPACE}, where nothing but a Job may")
        continue
    jobs[document["metadata"]["name"]] = document
    pod = document["spec"]["template"]["spec"]
    if pod.get("automountServiceAccountToken") is not False:
        refuse(f"{where(document)}'s pod does not refuse a token")
    if pod.get("serviceAccountName", "default") != "default":
        refuse(f"{where(document)} runs as {pod['serviceAccountName']}, not `default`")
    for volume in pod.get("volumes") or []:
        name = (volume.get("configMap") or {}).get("name")
        if name is None:
            continue
        # kustomize's generator appends the content's hash: an edit to the
        # script is a new name, so a new pod template.
        if name not in CONFIGMAPS or not re.fullmatch(r".+-[a-z0-9]{10}", name):
            refuse(f"{where(document)} mounts ConfigMap {name}, which is not one generated from its content")
for name in (JOB, CHUGGY_JOB, SIRDOCALOT, SPICEDB, HOSTING, IDENTITY):
    if name not in jobs:
        stop(f"the layer renders no Job {name}")

flux = [
    d
    for d in yaml.safe_load_all((ROOT / "cluster" / "aks" / "flux" / "postgres-setup.yaml").read_text())
    if d
]
if not any(
    d.get("kind") == "Kustomization"
    and d["spec"].get("path") == "./cluster/aks/postgres-setup"
    and d["spec"].get("force") is True
    for d in flux
):
    refuse("no layer applies ./cluster/aks/postgres-setup with `force`, so an edited script is refused, not run")

# The cluster's own ranges, which 5432 outside of is the server's.
aks = (ROOT / "infra" / "azure" / "aks.tf").read_text()
CLUSTER = {
    ipaddress.ip_network(re.search(rf'{name}\s*=\s*"([^"]+)"', aks).group(1))
    for name in ("pod_cidr", "service_cidr")
}
DNS = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
}

policies = of_kind("NetworkPolicy")
covering = [p for p in policies if p["spec"].get("podSelector") == {}]
if not any({"Ingress", "Egress"} <= set(p["spec"].get("policyTypes") or []) for p in covering):
    refuse("no NetworkPolicy selects every pod in the namespace for both ingress and egress")
for policy in policies:
    spec = policy["spec"]
    if spec.get("ingress"):
        refuse(f"{where(policy)} admits ingress")
    for rule in spec.get("egress") or []:
        ports = {(p.get("protocol", "TCP"), p.get("port")) for p in rule.get("ports") or []}
        peers = rule.get("to") or []
        if not ports or not peers:
            refuse(f"{where(policy)} admits egress to every port or every peer: {rule}")
            continue
        if ports <= {("UDP", 53), ("TCP", 53)} and all(peer == DNS for peer in peers):
            continue
        if ports == {("TCP", 5432)} and all(set(peer) == {"ipBlock"} for peer in peers):
            for peer in peers:
                block = peer["ipBlock"]
                excepted = {ipaddress.ip_network(e) for e in block.get("except") or []}
                inside = ipaddress.ip_network(block["cidr"])
                for network in CLUSTER:
                    if network.overlaps(inside) and not any(network.subnet_of(e) for e in excepted):
                        refuse(f"{where(policy)} admits 5432 inside the cluster's {network}")
            continue
        refuse(f"{where(policy)} admits egress that is neither DNS nor Postgres: {rule}")

# ------------------------------------------------------------- the scripts ---


def held_in_order(name, script):
    """Each `\\c` block that grants on public gives public to the database's
    owner first, and checks the grants after them."""
    blocks = re.split(r"^\\c\s+(\S+)\s*$", script, flags=re.M)
    granting = 0
    for database, block in zip(blocks[1::2], blocks[2::2]):
        lines = block.splitlines()
        grants = [i for i, line in enumerate(lines) if re.match(r"\s*GRANT\b.*\bON SCHEMA public\b", line)]
        if not grants:
            continue
        granting += 1
        alters = [
            i
            for i, line in enumerate(lines)
            if re.fullmatch(rf"\s*ALTER SCHEMA public OWNER TO {re.escape(database)}_owner;\s*", line)
        ]
        if not alters or alters[0] > grants[0]:
            refuse(f"{name}: \\c {database} grants on public before giving it to {database}_owner")
        if not any("RAISE EXCEPTION" in line for line in lines[grants[-1]:]):
            refuse(f"{name}: \\c {database} does not check what its grants on public left")
    return granting


for name, configmap in CONFIGMAPS.items():
    for key, script in (configmap.get("data") or {}).items():
        if key.endswith(".sql") and "ON SCHEMA public" in script and not held_in_order(f"{name}/{key}", script):
            refuse(f"{name}/{key} grants on public outside a \\c block")

# ------------------------------------------------------------- the server ----

def pod_of(job):
    pod = jobs[job]["spec"]["template"]["spec"]
    container = pod["containers"][0]
    return pod, container, {e["name"]: e for e in container.get("env") or []}


POD, CONTAINER, ENV = pod_of(JOB)
ADMIN = ENV["PGUSER"]["value"]
if pod_of(CHUGGY_JOB)[2]["PGUSER"].get("value") != ADMIN:
    refuse(f"{CHUGGY_JOB} does not sign in as {ADMIN}, the administrator {JOB} signs in as")
PORT = "5432"


def secret_value(secret, key):
    return f"{secret}-{key}-value"


def server(label):
    data = WORK / label / "data"
    sockets = WORK / label / "run"
    sockets.mkdir(parents=True)
    pwfile = WORK / label / "pwfile"
    pwfile.write_text("bootstrap-password\n")
    subprocess.run(
        ["initdb", "--pgdata", str(data), "--username", BOOTSTRAP, "--pwfile", str(pwfile),
         "--auth", "scram-sha-256", "--no-locale", "--encoding", "UTF8"],
        check=True, stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        ["pg_ctl", "--pgdata", str(data), "--log", str(WORK / label / "server.log"), "--wait",
         "-o", f"-c listen_addresses= -c unix_socket_directories={sockets} -c port={PORT}", "start"],
        check=True, stdout=subprocess.DEVNULL,
    )
    sql(sockets, f"""
        CREATE ROLE azure_pg_admin NOLOGIN;
        GRANT pg_read_all_data TO azure_pg_admin WITH ADMIN OPTION;
        CREATE ROLE {ADMIN} LOGIN CREATEDB CREATEROLE PASSWORD '{ADMIN_PASSWORD}';
        GRANT azure_pg_admin TO {ADMIN};
        ALTER DATABASE postgres OWNER TO azure_pg_admin;
    """)
    sql(sockets, "ALTER SCHEMA public OWNER TO azure_pg_admin;", database="template1")
    sql(sockets, "ALTER SCHEMA public OWNER TO azure_pg_admin;")
    return data, sockets


def stop_server(data):
    subprocess.run(
        ["pg_ctl", "--pgdata", str(data), "--mode", "immediate", "stop"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def sql(sockets, text, database="postgres", user=BOOTSTRAP, password="bootstrap-password", check=True):
    completed = subprocess.run(
        ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", database],
        input=text,
        env={**os.environ, "PGHOST": str(sockets), "PGPORT": PORT, "PGPASSWORD": password},
        capture_output=True,
        text=True,
    )
    if check and completed.returncode != 0:
        stop(f"psql as {user} on {database} failed: {completed.stderr}")
    return completed


def run_job(label, sockets, script=None, job=JOB):
    """The Job's container as the manifest gives it: its command, its script as
    the ConfigMap's bytes, and every environment value it writes."""
    pod, container, env = pod_of(job)
    mounts = WORK / label / "mounts"
    if mounts.exists():
        shutil.rmtree(mounts)
    paths = {}
    for volume in pod.get("volumes") or []:
        directory = mounts / volume["name"]
        directory.mkdir(parents=True)
        for key, value in (CONFIGMAPS[volume["configMap"]["name"]].get("data") or {}).items():
            (directory / key).write_text(value if script is None else script)
        paths[volume["name"]] = directory
    local = {
        m["mountPath"].rstrip("/"): paths[m["name"]] for m in container.get("volumeMounts") or []
    }

    def localise(value):
        for path, directory in local.items():
            if path in value:
                return value.replace(path, str(directory))
        return value

    environment = {"PATH": os.environ["PATH"]}
    for name, entry in env.items():
        if "value" in entry:
            environment[name] = entry["value"]
        else:
            ref = entry["valueFrom"]["secretKeyRef"]
            environment[name] = (
                ADMIN_PASSWORD if ref["name"] == "postgres-admin" else secret_value(ref["name"], ref["key"])
            )
    environment.update({"PGHOST": str(sockets), "PGPORT": PORT, "PGSSLMODE": "disable"})
    argv = [localise(a) for a in (container.get("command") or []) + (container.get("args") or [])]
    return subprocess.run(argv, env=environment, capture_output=True, text=True)


def password_of(role):
    """The Secret value the Job gives `role`, read off the env it maps."""
    variable = {
        f"{d}_owner": f"{d.upper()}_OWNER_PASSWORD" for d in DATABASES
    } | {f"{d}_app_login": f"{d.upper()}_APP_PASSWORD" for d in DATABASES} | {BACKUP: "POSTGRES_BACKUP_PASSWORD"}
    if role in SPICEDB_LOGINS:
        ref = pod_of(SPICEDB)[2][SPICEDB_LOGINS[role]]["valueFrom"]["secretKeyRef"]
        return secret_value(ref["name"], ref["key"])
    if role == "sirdocalot_owner":
        ref = pod_of(SIRDOCALOT)[2]["SIRDOCALOT_PASSWORD"]["valueFrom"]["secretKeyRef"]
        return secret_value(ref["name"], ref["key"])
    if role == "chug_owner":
        ref = pod_of(CHUG)[2]["CHUG_PASSWORD"]["valueFrom"]["secretKeyRef"]
        return secret_value(ref["name"], ref["key"])
    if role in IDENTITY_LOGINS:
        ref = pod_of(IDENTITY)[2][IDENTITY_LOGINS[role]]["valueFrom"]["secretKeyRef"]
        return secret_value(ref["name"], ref["key"])
    if role == "chuggy_hosting_owner":
        ref = pod_of(HOSTING)[2]["CHUGGY_HOSTING_PASSWORD"]["valueFrom"]["secretKeyRef"]
        return secret_value(ref["name"], ref["key"])
    ref = ENV[variable[role]]["valueFrom"]["secretKeyRef"]
    return secret_value(ref["name"], ref["key"])


def chuggy_password_of(login):
    ref = pod_of(CHUGGY_JOB)[2][CHUGGY_LOGINS[login]]["valueFrom"]["secretKeyRef"]
    return secret_value(ref["name"], ref["key"])


def chuggy_cases(sockets):
    owner = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                database="chuggy").stdout.strip()
    if owner != "chuggy_owner":
        refuse(f"chuggy: public is {owner}'s, not chuggy_owner's")
    tables = sql(sockets, "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                          "WHERE n.nspname = 'public'", database="chuggy").stdout.strip()
    if tables != "0":
        refuse(f"chuggy: the Job left {tables} relations in public, not an empty database")
    migrated = sql(
        sockets,
        "CREATE TABLE public.migrated (id int PRIMARY KEY); INSERT INTO public.migrated VALUES (1);",
        database="chuggy", user="chuggy_owner", password=chuggy_password_of("chuggy_owner"), check=False,
    )
    if migrated.returncode != 0:
        refuse(f"chuggy: its owner cannot migrate: {migrated.stderr.strip()}")
    for login in CHUGGY_LOGINS:
        if login == "chuggy_owner":
            continue
        signed = sql(sockets, "SELECT current_user", database="chuggy", user=login,
                     password=chuggy_password_of(login), check=False)
        if signed.returncode != 0 or signed.stdout.strip() != login:
            refuse(f"chuggy: {login} cannot sign in with its Secret's password: {signed.stderr.strip()}")
            continue
        created = sql(sockets, "CREATE TABLE public.not_mine (id int);", database="chuggy", user=login,
                      password=chuggy_password_of(login), check=False)
        if created.returncode == 0:
            refuse(f"chuggy: {login} may create a table")
    sql(sockets, "CREATE ROLE stranger LOGIN PASSWORD 'stranger';")
    stranger = sql(sockets, "SELECT 1", database="chuggy", user="stranger", password="stranger", check=False)
    if stranger.returncode == 0:
        refuse("chuggy: a role given nothing may connect")
    sql(sockets, "DROP ROLE stranger;")
    read = sql(sockets, "SELECT count(*) FROM public.migrated;",
               database="chuggy", user=BACKUP, password=password_of(BACKUP), check=False)
    if read.returncode != 0 or read.stdout.strip() != "1":
        refuse(f"chuggy: {BACKUP} cannot read it: {read.stderr.strip()}")
    create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', 'chuggy', 'CREATE')",
                 database="chuggy").stdout.strip()
    if create != "f":
        refuse("chuggy: the administrator keeps CREATE on it")


def state(sockets):
    """What a second run must leave as the first did."""
    return sql(sockets, """
        SELECT string_agg(format('%s %s %s %s %s', r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
                 (SELECT string_agg(m.roleid::regrole::text, ',' ORDER BY m.roleid::regrole::text)
                    FROM pg_auth_members m WHERE m.member = r.oid)), '; ' ORDER BY r.rolname)
          FROM pg_roles r WHERE r.rolname !~ '^pg_';
        SELECT string_agg(format('%s %s %s', datname, datdba::regrole, datacl), '; ' ORDER BY datname)
          FROM pg_database;
    """).stdout


def sirdocalot_cases(sockets):
    """sirdocalot's owner signs in, makes its schema and a table in it, as the
    server does at start; the backup reads it; the administrator keeps no
    CREATE on the database."""
    owner, database = "sirdocalot_owner", "sirdocalot"
    public = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                 database=database).stdout.strip()
    if public != owner:
        refuse(f"{database}: public is {public}'s, not {owner}'s")
    served = sql(
        sockets,
        "CREATE SCHEMA IF NOT EXISTS sirdocalot; CREATE TABLE sirdocalot.served (id int PRIMARY KEY);"
        " INSERT INTO sirdocalot.served VALUES (1);",
        database=database, user=owner, password=password_of(owner), check=False,
    )
    if served.returncode != 0:
        refuse(f"{database}: its owner cannot make its schema: {served.stderr.strip()}")
        return
    read = sql(sockets, "SELECT count(*) FROM sirdocalot.served;",
               database=database, user=BACKUP, password=password_of(BACKUP), check=False)
    if read.returncode != 0 or read.stdout.strip() != "1":
        refuse(f"{database}: {BACKUP} cannot read it: {read.stderr.strip()}")
    create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', '{database}', 'CREATE')",
                 database=database).stdout.strip()
    if create != "f":
        refuse(f"{database}: the administrator keeps CREATE on it")


def chug_cases(sockets):
    """The orchestrator's owner signs in and makes a table in `public`, as the
    server's migrations do at start; the backup reads it; the administrator
    keeps no CREATE on the database."""
    owner, database = "chug_owner", "chug"
    public = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                 database=database).stdout.strip()
    if public != owner:
        refuse(f"{database}: public is {public}'s, not {owner}'s")
    migrated = sql(
        sockets,
        "CREATE TABLE public.migrated (id int PRIMARY KEY); INSERT INTO public.migrated VALUES (1);",
        database=database, user=owner, password=password_of(owner), check=False,
    )
    if migrated.returncode != 0:
        refuse(f"{database}: its owner cannot migrate: {migrated.stderr.strip()}")
        return
    read = sql(sockets, "SELECT count(*) FROM public.migrated;",
               database=database, user=BACKUP, password=password_of(BACKUP), check=False)
    if read.returncode != 0 or read.stdout.strip() != "1":
        refuse(f"{database}: {BACKUP} cannot read it: {read.stderr.strip()}")
    create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', '{database}', 'CREATE')",
                 database=database).stdout.strip()
    if create != "f":
        refuse(f"{database}: the administrator keeps CREATE on it")


def hosting_cases(sockets):
    """The Hosting API's owner signs in and makes its migrations' table in
    `public`, as the API does before it listens; the backup reads it; the
    administrator keeps no CREATE on the database."""
    owner, database = "chuggy_hosting_owner", "chuggy_hosting"
    public = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                 database=database).stdout.strip()
    if public != owner:
        refuse(f"{database}: public is {public}'s, not {owner}'s")
    migrated = sql(
        sockets,
        "CREATE TABLE schema_migrations (name text PRIMARY KEY);"
        " INSERT INTO schema_migrations VALUES ('0001-apps.sql');",
        database=database, user=owner, password=password_of(owner), check=False,
    )
    if migrated.returncode != 0:
        refuse(f"{database}: its owner cannot migrate: {migrated.stderr.strip()}")
        return
    read = sql(sockets, "SELECT count(*) FROM public.schema_migrations;",
               database=database, user=BACKUP, password=password_of(BACKUP), check=False)
    if read.returncode != 0 or read.stdout.strip() != "1":
        refuse(f"{database}: {BACKUP} cannot read it: {read.stderr.strip()}")
    create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', '{database}', 'CREATE')",
                 database=database).stdout.strip()
    if create != "f":
        refuse(f"{database}: the administrator keeps CREATE on it")


def identity_cases(sockets):
    """The identity service's owner migrates; the app login reads and writes
    and makes nothing; the backup reads; the administrator keeps no
    CREATE."""
    database = "identity"

    def as_(role, statement):
        return sql(sockets, statement, database=database, user=role, password=password_of(role), check=False)

    public = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                 database=database).stdout.strip()
    if public != "identity_owner":
        refuse(f"{database}: public is {public}'s, not identity_owner's")
    migrated = as_("identity_owner",
                   "CREATE TABLE schema_migration (name text PRIMARY KEY);"
                   " CREATE TABLE tenant (id BIGSERIAL PRIMARY KEY, name text);"
                   " INSERT INTO schema_migration VALUES ('0001');"
                   " INSERT INTO tenant (name) VALUES ('first');")
    if migrated.returncode != 0:
        refuse(f"{database}: its owner cannot migrate: {migrated.stderr.strip()}")
        return
    served = as_("identity_app_login",
                 "INSERT INTO tenant (name) VALUES ('second'), ('third');"
                 " UPDATE tenant SET name = 'updated' WHERE name = 'second';"
                 " DELETE FROM tenant WHERE name = 'third';"
                 " SELECT count(*) FROM tenant;")
    if served.returncode != 0 or served.stdout.strip() != "2":
        refuse(f"{database}: its app login cannot serve: {served.stderr.strip()}")
    for statement in ("CREATE TABLE public.not_mine (id int);", "CREATE SCHEMA not_mine;"):
        if as_("identity_app_login", statement).returncode == 0:
            refuse(f"{database}: identity_app_login may run {statement}")
    backup = as_(BACKUP, "SELECT count(*) FROM public.tenant;")
    if backup.returncode != 0 or backup.stdout.strip() != "2":
        refuse(f"{database}: {BACKUP} cannot read it: {backup.stderr.strip()}")
    create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', '{database}', 'CREATE')",
                 database=database).stdout.strip()
    if create != "f":
        refuse(f"{database}: the administrator keeps CREATE on it")


def spicedb_cases(sockets):
    """SpiceDB's owner migrates; the app login reads and writes and makes
    nothing; the read login reads and writes nothing, by grant and by its
    default; the backup reads; the administrator keeps no CREATE."""
    database = "spicedb"

    def as_(role, statement):
        return sql(sockets, statement, database=database, user=role, password=password_of(role), check=False)

    public = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                 database=database).stdout.strip()
    if public != "spicedb_owner":
        refuse(f"{database}: public is {public}'s, not spicedb_owner's")
    migrated = as_("spicedb_owner",
                   "CREATE TABLE public.relation_tuple (id BIGSERIAL PRIMARY KEY, name text);"
                   " INSERT INTO public.relation_tuple (name) VALUES ('first');")
    if migrated.returncode != 0:
        refuse(f"{database}: its owner cannot migrate: {migrated.stderr.strip()}")
        return
    served = as_("spicedb_app_login",
                 "INSERT INTO public.relation_tuple (name) VALUES ('second'), ('third');"
                 " UPDATE public.relation_tuple SET name = 'updated' WHERE name = 'second';"
                 " DELETE FROM public.relation_tuple WHERE name = 'third';"
                 " SELECT count(*) FROM public.relation_tuple;")
    if served.returncode != 0 or served.stdout.strip() != "2":
        refuse(f"{database}: its app login cannot serve: {served.stderr.strip()}")
    for login in ("spicedb_app_login", "spicedb_read_login"):
        if as_(login, "CREATE TABLE public.not_mine (id int);").returncode == 0:
            refuse(f"{database}: {login} may create a table")
    read = as_("spicedb_read_login", "SELECT count(*) FROM public.relation_tuple;")
    if read.returncode != 0 or read.stdout.strip() != "2":
        refuse(f"{database}: its read login cannot read: {read.stderr.strip()}")
    # A read-only transaction refuses the write before the grants are asked,
    # so each is tried alone: by default, and with the default set aside.
    write = as_("spicedb_read_login", "INSERT INTO public.relation_tuple (name) VALUES ('read');")
    if write.returncode == 0 or "read-only transaction" not in write.stderr:
        refuse(f"{database}: its read login's write is not refused as read-only: {write.stderr.strip()}")
    write = as_("spicedb_read_login", "SET default_transaction_read_only = off;"
                " INSERT INTO public.relation_tuple (name) VALUES ('read');")
    if write.returncode == 0 or "permission denied" not in write.stderr:
        refuse(f"{database}: its read login's write, its read-only default aside, is not refused by its grants:"
               f" {write.stderr.strip()}")
    default = as_("spicedb_read_login", "SHOW default_transaction_read_only;").stdout.strip()
    if default != "on":
        refuse(f"{database}: its read login's transactions are not read-only by default: {default!r}")
    backup = as_(BACKUP, "SELECT count(*) FROM public.relation_tuple;")
    if backup.returncode != 0 or backup.stdout.strip() != "2":
        refuse(f"{database}: {BACKUP} cannot read it: {backup.stderr.strip()}")
    create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', '{database}', 'CREATE')",
                 database=database).stdout.strip()
    if create != "f":
        refuse(f"{database}: the administrator keeps CREATE on it")


def cases():
    data, sockets = server("azure")
    try:
        chuggy = run_job("chuggy", sockets, job=CHUGGY_JOB)
        if chuggy.returncode != 0:
            refuse(f"{CHUGGY_JOB} failed on a server answering as Azure's:\n{chuggy.stdout}{chuggy.stderr}")
            return
        first = run_job("first", sockets)
        if first.returncode != 0:
            refuse(f"the Job failed on a server answering as Azure's:\n{first.stdout}{first.stderr}")
            return
        sirdocalot = run_job("sirdocalot-first", sockets, job=SIRDOCALOT)
        if sirdocalot.returncode != 0:
            refuse(f"{SIRDOCALOT} failed on a server answering as Azure's:\n{sirdocalot.stdout}{sirdocalot.stderr}")
            return
        spicedb = run_job("spicedb-first", sockets, job=SPICEDB)
        if spicedb.returncode != 0:
            refuse(f"{SPICEDB} failed on a server answering as Azure's:\n{spicedb.stdout}{spicedb.stderr}")
            return
        chug = run_job("chug-first", sockets, job=CHUG)
        if chug.returncode != 0:
            refuse(f"{CHUG} failed on a server answering as Azure's:\n{chug.stdout}{chug.stderr}")
            return
        hosting = run_job("hosting-first", sockets, job=HOSTING)
        if hosting.returncode != 0:
            refuse(f"{HOSTING} failed on a server answering as Azure's:\n{hosting.stdout}{hosting.stderr}")
            return
        identity = run_job("identity-first", sockets, job=IDENTITY)
        if identity.returncode != 0:
            refuse(f"{IDENTITY} failed on a server answering as Azure's:\n{identity.stdout}{identity.stderr}")
            return
        after = state(sockets)
        sirdocalot_cases(sockets)
        spicedb_cases(sockets)
        chug_cases(sockets)
        hosting_cases(sockets)
        identity_cases(sockets)
        for database in DATABASES:
            owner = sql(sockets, "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'public'",
                        database=database).stdout.strip()
            if owner != f"{database}_owner":
                refuse(f"{database}: public is {owner}'s, not {database}_owner's")
            migrated = sql(
                sockets,
                "CREATE TABLE public.migrated (id int PRIMARY KEY); INSERT INTO public.migrated VALUES (1);",
                database=database, user=f"{database}_owner", password=password_of(f"{database}_owner"),
                check=False,
            )
            if migrated.returncode != 0:
                refuse(f"{database}: its owner cannot migrate: {migrated.stderr.strip()}")
                continue
            served = sql(
                sockets, "INSERT INTO public.migrated VALUES (2); SELECT count(*) FROM public.migrated;",
                database=database, user=f"{database}_app_login", password=password_of(f"{database}_app_login"),
                check=False,
            )
            if served.returncode != 0 or served.stdout.strip() != "2":
                refuse(f"{database}: its app login cannot serve: {served.stderr.strip()}")
            created = sql(
                sockets, "CREATE TABLE public.not_mine (id int);",
                database=database, user=f"{database}_app_login", password=password_of(f"{database}_app_login"),
                check=False,
            )
            if created.returncode == 0:
                refuse(f"{database}: its app login may create a table")
            read = sql(sockets, "SELECT count(*) FROM public.migrated;",
                       database=database, user=BACKUP, password=password_of(BACKUP), check=False)
            if read.returncode != 0 or read.stdout.strip() != "2":
                refuse(f"{database}: {BACKUP} cannot read it: {read.stderr.strip()}")
            create = sql(sockets, f"SELECT has_database_privilege('{ADMIN}', '{database}', 'CREATE')",
                         database=database).stdout.strip()
            if create != "f":
                refuse(f"{database}: the administrator keeps CREATE on it")

        backup = sql(sockets, f"""
            SELECT r.rolcanlogin, r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolreplication, r.rolbypassrls,
                   (SELECT string_agg(m.roleid::regrole::text, ',') FROM pg_auth_members m
                     WHERE m.member = r.oid)
              FROM pg_roles r WHERE r.rolname = '{BACKUP}'
        """).stdout.strip()
        if backup != "t|f|f|f|f|f|pg_read_all_data":
            refuse(f"{BACKUP} is {backup!r}: not a login in pg_read_all_data alone, with no other attribute")

        chuggy_cases(sockets)
        after = state(sockets)
        second = run_job("second", sockets)
        again = run_job("chuggy-again", sockets, job=CHUGGY_JOB)
        sirdocalot_again = run_job("sirdocalot-again", sockets, job=SIRDOCALOT)
        spicedb_again = run_job("spicedb-again", sockets, job=SPICEDB)
        chug_again = run_job("chug-again", sockets, job=CHUG)
        hosting_again = run_job("hosting-again", sockets, job=HOSTING)
        identity_again = run_job("identity-again", sockets, job=IDENTITY)
        if second.returncode != 0:
            refuse(f"the Job does not run again:\n{second.stdout}{second.stderr}")
        elif again.returncode != 0:
            refuse(f"{CHUGGY_JOB} does not run again:\n{again.stdout}{again.stderr}")
        elif sirdocalot_again.returncode != 0:
            refuse(f"{SIRDOCALOT} does not run again:\n{sirdocalot_again.stdout}{sirdocalot_again.stderr}")
        elif spicedb_again.returncode != 0:
            refuse(f"{SPICEDB} does not run again:\n{spicedb_again.stdout}{spicedb_again.stderr}")
        elif chug_again.returncode != 0:
            refuse(f"{CHUG} does not run again:\n{chug_again.stdout}{chug_again.stderr}")
        elif hosting_again.returncode != 0:
            refuse(f"{HOSTING} does not run again:\n{hosting_again.stdout}{hosting_again.stderr}")
        elif identity_again.returncode != 0:
            refuse(f"{IDENTITY} does not run again:\n{identity_again.stdout}{identity_again.stderr}")
        elif state(sockets) != after:
            refuse(f"a second run changed the server:\n{after}\n{state(sockets)}")
    finally:
        stop_server(data)

    for job in (JOB, CHUGGY_JOB, SIRDOCALOT, SPICEDB, CHUG, HOSTING, IDENTITY):
        data, sockets = server(f"unowned-{job}")
        try:
            # sirdocalot's, SpiceDB's, the orchestrator's, the Hosting API's
            # and the identity service's grant to the backup role Ory's Job
            # makes.
            if job in (SIRDOCALOT, SPICEDB, CHUG, HOSTING, IDENTITY) and run_job(f"unowned-{job}-ory", sockets).returncode != 0:
                refuse(f"{JOB} does not run on a new server before {job}")
                continue
            script = CONFIGMAPS[pod_of(job)[0]["volumes"][0]["configMap"]["name"]]["data"]
            (text,) = script.values()
            without = re.sub(r"^ALTER SCHEMA public OWNER TO \w+;\n", "", text, flags=re.M)
            if without == text:
                refuse(f"{job}'s script gives public to no owner")
            unowned = run_job(f"unowned-{job}", sockets, script=without, job=job)
            if unowned.returncode == 0 or "schema public is not as" not in unowned.stderr:
                refuse(f"without its ALTER SCHEMA {job} did not fail at its check:\n{unowned.stdout}{unowned.stderr}")
        finally:
            stop_server(data)


WORK.mkdir(parents=True, exist_ok=True)
cases()
for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(f"postgres setup: {len(jobs)} Jobs in {NAMESPACE}, {CHUGGY_JOB}, {JOB}, {SIRDOCALOT}, {SPICEDB}, {CHUG}, {HOSTING} and {IDENTITY} each run twice on an Azure-like server, held")

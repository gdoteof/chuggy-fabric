#!/usr/bin/env python3
"""Run the Postgres backup and its restore as the rendered pods give them,
against a PostgreSQL and an S3 store started for the purpose.

    postgres-backup.py <repository root> <tofu output -json sample> <work directory>

WHAT IS RENDERED AND WHAT IS THIS SUITE'S. cluster/aks/postgres-backup is
rendered with `kubectl kustomize` and substituted from the sample as Flux
substitutes it. Each CronJob's pod is then run here, its init containers in
order and then its container: each container's own `command`, the scripts as
the bytes of the ConfigMap it mounts, every environment value the manifest
writes, and each emptyDir a directory its containers share. What the cluster
supplies is stood in for and nothing else is:

- the server's address, which is a socket here;
- the two Secrets, whose values are this suite's;
- the R2 endpoint, which is `rclone serve s3` on a loopback port;
- Entra's token endpoint and the Logs Ingestion API, which are one HTTP
  server on a loopback port here, and what the workload identity webhook
  gives a container it does not skip: the four `AZURE_*` variables, the
  client ID the service account's annotation names among them, and the
  service account's token as a file;
- `fetch-age`, which downloads age, and which this runs nothing of: age is put
  where it would have put it;
- recipients.txt, whose keys' private halves are held offline, so a key this
  suite makes is added to them, and the restore decrypts with that one.

A variable from a source this does not know is refused rather than skipped.

THE SERVER IS AS AZURE'S IS TO THE BACKUP: the role the dump signs in as,
named as the rendered `dump` container names it, is made as
cluster/aks/postgres-setup/ory.sql makes `postgres_backup`: a login with a
password, a member of `pg_read_all_data` and of nothing else, and no
superuser, so a table it could not read on Azure fails here too. The server
holds two databases owned by other roles, one with a grant to a third, and
`azure_sys`, which the backup must not dump. `chuggy` holds `service_lease`
shaped as kasofsk/chuggy makes it: its three columns, under row-level
security with policies for two other roles, and rows. `postgres` holds
extensions named as Azure's own are, `azure` and `pgaadauth`, from
$SOURCE_POSTGRES, the source server's binaries, which also have a third,
`not_azure`; the scratch server the restore starts is the PostgreSQL on PATH,
which has none of them. `admin`, a CREATEROLE login and no superuser, makes
`chug_owner` and grants it to itself `WITH INHERIT FALSE, SET TRUE`, as
production's administrator does each owner, so the source holds a grant with
two grantors: the bootstrap superuser's, with ADMIN OPTION, made as the role
was, and `admin`'s own. Every rehearsal restores both.

THE IDENTITY, read from the render: the backup's pod is labelled for the
webhook, runs as the service account annotated with the client ID
POSTGRES_BACKUP_CLIENT_ID fills, mounts no Kubernetes API token, and skips
every container but the one that runs report.py, which is the pod's only
container, so it runs after every other has exited 0, and so a run that fails
before it reports nothing. A failed report fails the Job outright, by its
`podFailurePolicy`, rather than running the pod again for a second copy. The
restore's pod is not labelled. The record's keys are the columns infra/azure/postgres-backup.tf
declares, and its stream the rule's: the rule drops a key it does not declare
without a word.

THE CASES:

- every key the committed recipients.txt names is an age X25519 recipient,
  one a line; and a recipients.txt that names no key fails the run before
  anything is uploaded;
- a table under row-level security fails the run, naming it, and uploads
  nothing, unless it is `chuggy`'s `public.service_lease`: the same table in
  another schema of `chuggy`, or in another database, fails it; and so does
  `public.service_lease` with a column beyond the lease's three, which a
  column dropped again does not;
- a run uploads one object under the prefix, which is age's and carries no
  row's plaintext, and leaves the plaintext volume empty; its `chuggy`
  carries `service_lease`'s table, row security and policies and none of its
  rows, and every other table's rows; and it reports it,
  once, by the rule's stream, with a token Entra gave for the Logs Ingestion
  scope in exchange for the service account's: the object's key and its size
  in bytes;
- the rehearsal restores it, waiting for an identity that arrives late,
  restores every database but Azure's with every row, leaving out Azure's
  own two extensions and saying so, removes the identity, and says it held;
- an identity that is not a recipient's, no identity, a newest copy that has
  been tampered with, and a newest copy older than the manifest allows each
  fail the rehearsal;
- the newest copy is the one the store received last: one received earlier
  under a later name is passed over, and the rehearsal holds;
- a whole, decryptable copy planted under a name for a time to come, or
  under a past day's, fails the rehearsal at the download, and one named for
  a time to come fails it at the restore as well, when the download lets it by;
- an extension the scratch server lacks that is not one of Azure's two fails
  the rehearsal, naming it;
- a copy whose every membership is granted by a role it creates that is no
  superuser and holds no ADMIN option, as Azure's superuser is on the scratch
  server, restores with every membership, and the rehearsal holds; one
  granting a role it never creates fails the rehearsal, naming the
  membership. Each is the backup's copy decrypted with the suite's key, its
  globals.sql changed, sealed again to the suite's recipient and put as the
  newest;
- a report the Logs Ingestion API answers 503, and then drops the connection
  on without an answer, is sent a third time and the run holds; one it
  refuses with 403 fails the run.

The download's window is the backup's: it takes no copy received later after
its name than the backup's `activeDeadlineSeconds`, and the two containers
allow the same clock skew.

And the bucket's two rules, r2/lifecycle.json and r2/lock.json, name the
prefix the pods write and read, delete a copy no earlier than the lock
releases it, and keep it 30 days, as README.md says.

THE STORE TAKES AN OBJECT'S TIME FROM ITS UPLOADER. `rclone serve s3` gives
as Last-Modified the mtime the client sends, where R2 gives the second it
received the object. A case sets when a copy was received by uploading it
from a file with that mtime.

WHAT THIS CANNOT SEE: the images, whose shell, tools, PostgreSQL 18 clients and
Python this runs with nixpkgs' (bash and GNU coreutils where the rclone image
has busybox, a PostgreSQL an earlier major); the webhook itself, and Entra and
Azure Monitor; rclone is the release the pods' image
is tagged with, which this holds, but not that image's build; Azure's server,
its TLS and what `pg_read_all_data` reads there; R2, its token and its lock; and the
download of age.
"""

import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
SAMPLE = Path(sys.argv[2]).resolve()
WORK = Path(sys.argv[3]).resolve()
SOURCE_POSTGRES = Path(os.environ["SOURCE_POSTGRES"])
LAYER = ROOT / "cluster" / "aks" / "postgres-backup"
DISABLED = "kustomize.toolkit.fluxcd.io/substitute"
RETENTION_SECONDS = 30 * 24 * 3600

BOOTSTRAP = "bootstrap"
BOOTSTRAP_PASSWORD = "bootstrap-password"
BACKUP_PASSWORD = "backup-password"
ACCESS_KEY = "backupaccesskey0001"
SECRET_KEY = "backupsecretkey00000000000000001"
MARKER = "plaintext-row-marker"

FAILURES = []


def report(case, message):
    FAILURES.append(f"{case}: {message}")
    print(f"FAIL {case}: {message}", file=sys.stderr)


def refuse(message):
    raise SystemExit(f"postgres-backup: {message}")


# ------------------------------------------------------------- the render ----


def render():
    result = subprocess.run(["kubectl", "kustomize", str(LAYER)], capture_output=True, text=True)
    if result.returncode != 0:
        refuse(f"{LAYER} does not render: {result.stderr.strip()}")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "cluster" / "aks"))
    import settings  # noqa: E402

    sample = json.loads(SAMPLE.read_text())
    values = {variable: sample[output]["value"] for variable, output in settings.SETTINGS.items()}
    documents = []
    for document in yaml.safe_load_all(result.stdout):
        if not document:
            continue
        annotations = (document.get("metadata") or {}).get("annotations") or {}
        if annotations.get(DISABLED) != "disabled":
            text = json.dumps(document)
            for variable, value in values.items():
                text = text.replace("${" + variable + "}", value)
            if "${" in text:
                refuse(f"{document['kind']} {document['metadata']['name']} carries a `${{` no setting fills")
            document = json.loads(text)
        documents.append(document)
    return documents, values


DOCUMENTS, SETTINGS = render()
CONFIGMAPS = {d["metadata"]["name"]: d for d in DOCUMENTS if d.get("kind") == "ConfigMap"}
CRONJOBS = {d["metadata"]["name"]: d for d in DOCUMENTS if d.get("kind") == "CronJob"}
for name in ("postgres-backup", "postgres-restore"):
    if name not in CRONJOBS:
        refuse(f"the layer renders no CronJob {name}")


def pod_of(cronjob):
    return CRONJOBS[cronjob]["spec"]["jobTemplate"]["spec"]["template"]["spec"]


def env_value(container, name):
    for entry in container.get("env") or []:
        if entry["name"] == name and "value" in entry:
            return entry["value"]
    return None


def containers_of(cronjob):
    pod = pod_of(cronjob)
    return list(pod.get("initContainers") or []) + list(pod.get("containers") or [])


# ----------------------------------------------------------- the identity --
# The webhook gives the identity's token to every container of a labelled pod
# that `skip-containers` does not name, init containers included.

USE = "azure.workload.identity/use"
SKIP = "azure.workload.identity/skip-containers"
CLIENT_ID = "azure.workload.identity/client-id"
MONITOR_SCOPE = "https://monitor.azure.com//.default"


def template_of(cronjob):
    return CRONJOBS[cronjob]["spec"]["jobTemplate"]["spec"]["template"]


def signs_in(cronjob, name):
    """Whether the webhook gives `name`, a container of the CronJob's pod, the
    identity's token."""
    metadata = template_of(cronjob).get("metadata") or {}
    if (metadata.get("labels") or {}).get(USE) != "true":
        return False
    skipped = set(filter(None, (metadata.get("annotations") or {}).get(SKIP, "").split(";")))
    return name not in skipped


def client_id_of(cronjob):
    pod = pod_of(cronjob)
    namespace = CRONJOBS[cronjob]["metadata"]["namespace"]
    accounts = [
        d for d in DOCUMENTS
        if d.get("kind") == "ServiceAccount"
        and d["metadata"]["name"] == pod.get("serviceAccountName")
        and d["metadata"].get("namespace") == namespace
    ]
    if len(accounts) != 1:
        refuse(f"{cronjob} runs as {pod.get('serviceAccountName')!r}, which the layer does not render once")
    return (accounts[0]["metadata"].get("annotations") or {}).get(CLIENT_ID)


backup_pod = pod_of("postgres-backup")
reporters = [c for c in containers_of("postgres-backup") if "/scripts/report.py" in (c.get("command") or [])]
if len(reporters) != 1:
    refuse(f"{len(reporters)} containers of the backup run report.py")
REPORTER = reporters[0]["name"]
if [c["name"] for c in backup_pod.get("containers") or []] != [REPORTER]:
    report("identity", f"{REPORTER} is not the backup pod's only container, so it may run before the upload ends")
for container in containers_of("postgres-backup"):
    if signs_in("postgres-backup", container["name"]) != (container["name"] == REPORTER):
        report("identity", f"the webhook {'gives' if container['name'] != REPORTER else 'does not give'} "
               f"{container['name']} the backup identity's token")
if client_id_of("postgres-backup") != SETTINGS["POSTGRES_BACKUP_CLIENT_ID"]:
    report("identity", "the backup's service account is not annotated with POSTGRES_BACKUP_CLIENT_ID")
if backup_pod.get("automountServiceAccountToken") is not False:
    report("identity", "the backup's pod mounts a Kubernetes API token")
fails_job = {"action": "FailJob", "onExitCodes": {"containerName": REPORTER, "operator": "NotIn", "values": [0]}}
policy = CRONJOBS["postgres-backup"]["spec"]["jobTemplate"]["spec"].get("podFailurePolicy") or {}
if (policy.get("rules") or [None])[0] != fails_job:
    report("identity", f"a failed {REPORTER} does not fail the Job first thing, so the Job runs the pod again "
           f"for a second copy: {policy}")
if any(signs_in("postgres-restore", c["name"]) for c in containers_of("postgres-restore")):
    report("identity", "the restore's pod is given the backup identity's token")

TERRAFORM = (ROOT / "infra" / "azure" / "postgres-backup.tf").read_text()
columns = re.search(r"postgres_backup_columns = \{(.*?)\n  \}", TERRAFORM, re.S)
if not columns:
    refuse("infra/azure/postgres-backup.tf declares no postgres_backup_columns")
COLUMNS = dict(re.findall(r'^\s*(\w+)\s*=\s*"(\w+)"', columns.group(1), re.M))
STREAMS = re.findall(r'stream_name\s*=\s*"([^"]+)"', TERRAFORM)
if len(STREAMS) != 1:
    refuse(f"infra/azure/postgres-backup.tf declares the streams {STREAMS}, not one")


# --------------------------------------------------------- the bucket rules --

lifecycle = json.loads((LAYER / "r2" / "lifecycle.json").read_text())
lock = json.loads((LAYER / "r2" / "lock.json").read_text())
transfers = [
    container
    for cronjob in CRONJOBS
    for container in containers_of(cronjob)
    if env_value(container, "PREFIX") is not None
]
prefixes = {env_value(container, "PREFIX") for container in transfers}
buckets = {env_value(container, "BUCKET") for container in transfers}
if len(transfers) != 2 or len(prefixes) != 1 or len(buckets) != 1:
    refuse(f"the upload and the download do not share one bucket and prefix: {buckets}, {prefixes}")
PREFIX = prefixes.pop()
BUCKET = buckets.pop()

deletes = [
    rule
    for rule in lifecycle.get("rules") or []
    if rule.get("enabled") and "deleteObjectsTransition" in rule
]
locks = [rule for rule in lock.get("rules") or [] if rule.get("enabled")]
if [rule["conditions"].get("prefix") for rule in deletes] != [PREFIX]:
    report("bucket", f"r2/lifecycle.json does not delete under {PREFIX!r} alone")
elif deletes[0]["deleteObjectsTransition"]["condition"] != {"type": "Age", "maxAge": RETENTION_SECONDS}:
    report("bucket", "r2/lifecycle.json does not delete a copy at 30 days")
if [rule.get("prefix") for rule in locks] != [PREFIX]:
    report("bucket", f"r2/lock.json does not lock {PREFIX!r} alone")
elif locks[0].get("condition") != {"type": "Age", "maxAgeSeconds": RETENTION_SECONDS}:
    report("bucket", "r2/lock.json does not hold a copy for 30 days")


# ------------------------------------------------------------- the rclone --
# The rclone on PATH is the release every rendered rclone container is tagged
# with: download.sh's `--time-format unix` is a keyword to 1.76 and a literal
# layout to 1.68. Each such image also carries a digest, which is what the
# kubelet pulls.

IMAGE = re.compile(r"^(?:(?P<registry>[^/]+[.:][^/]+|localhost)/)?(?P<repository>[^:@]+)"
                   r"(?::(?P<tag>[^@]+))?(?:@(?P<digest>sha256:[0-9a-f]{64}))?$")
listed = subprocess.run(["rclone", "version"], capture_output=True, text=True, check=True).stdout.split()
RCLONE = listed[1].removeprefix("v") if len(listed) > 1 and listed[0] == "rclone" else None
rclone_containers = 0
for cronjob in CRONJOBS:
    for container in containers_of(cronjob):
        image = IMAGE.match(container.get("image", ""))
        if not image:
            refuse(f"{cronjob}/{container['name']}'s image {container.get('image')!r} does not parse")
        if image["repository"].split("/")[-1] != "rclone":
            continue
        rclone_containers += 1
        if image["tag"] != RCLONE:
            report("rclone", f"{cronjob}/{container['name']} runs rclone {image['tag']}, and this test {RCLONE}")
        if not image["digest"]:
            report("rclone", f"{cronjob}/{container['name']}'s rclone image carries no digest")
if rclone_containers == 0:
    refuse("no rendered container runs rclone, so the test's rclone is held to nothing")


# ------------------------------------------------------ the download window --

download = next(c for c in containers_of("postgres-restore") if c["name"] == "download")
restore = next(c for c in containers_of("postgres-restore") if c["name"] == "restore")
deadline = CRONJOBS["postgres-backup"]["spec"]["jobTemplate"]["spec"].get("activeDeadlineSeconds")
if env_value(download, "MAX_UPLOAD_SECONDS") != str(deadline):
    report("window", f"the download takes a copy up to {env_value(download, 'MAX_UPLOAD_SECONDS')} seconds "
           f"after its name, and a backup run lasts up to {deadline}")
if env_value(download, "CLOCK_SKEW_SECONDS") != env_value(restore, "CLOCK_SKEW_SECONDS"):
    report("window", "the download and the restore allow different clock skews")


# ------------------------------------------------------------- the server ----

SOCKET = WORK / "socket"
PORT = "5432"
for container in containers_of("postgres-backup"):
    if env_value(container, "PGPORT"):
        PORT = env_value(container, "PGPORT")
BACKUP = next(
    (env_value(c, "PGUSER") for c in containers_of("postgres-backup") if c["name"] == "dump"), None
)
if not BACKUP or not re.fullmatch(r"[a-z_][a-z0-9_]*", BACKUP):
    refuse(f"the dump signs in as {BACKUP!r}, not a role named in the manifest")


# `service_lease` shaped as kasofsk/chuggy's migration 223 makes it in
# `chuggy`: its three columns, under row-level security, with a policy for the
# scheduler and one for the finalizer and none for the role the dump signs in
# as, and a row for each. The migration's CHECKs and column grants are left
# out: nothing here reads them.
SERVICE_LEASE = """
    SET ROLE {owner};
    CREATE TABLE {schema}.service_lease (
      service text PRIMARY KEY, holder text NOT NULL, expires_at timestamptz NOT NULL);
    ALTER TABLE {schema}.service_lease ENABLE ROW LEVEL SECURITY;
    CREATE POLICY scheduler_holds_its_own ON {schema}.service_lease TO chuggy_scheduler
      USING (service = 'Scheduler') WITH CHECK (service = 'Scheduler');
    CREATE POLICY finalizer_holds_its_own ON {schema}.service_lease TO chuggy_finalizer
      USING (service = 'Finalizer') WITH CHECK (service = 'Finalizer');
    GRANT SELECT, INSERT ON {schema}.service_lease TO chuggy_scheduler, chuggy_finalizer;
    INSERT INTO {schema}.service_lease VALUES
      ('Scheduler', 'scheduler-holder', now() + interval '12 seconds'),
      ('Finalizer', 'finalizer-holder', now() + interval '12 seconds');
"""


def postgres(sql, database="postgres", user=BOOTSTRAP, password=BOOTSTRAP_PASSWORD):
    completed = subprocess.run(
        ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", database],
        input=sql,
        env={**os.environ, "PGHOST": str(SOCKET), "PGPORT": PORT, "PGPASSWORD": password},
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        refuse(f"psql failed: {completed.stderr}")
    return completed.stdout.strip()


def start_server():
    data = WORK / "server"
    SOCKET.mkdir(parents=True)
    pwfile = WORK / "pwfile"
    pwfile.write_text(BOOTSTRAP_PASSWORD + "\n")
    subprocess.run(
        [str(SOURCE_POSTGRES / "initdb"), "--pgdata", str(data), "--username", BOOTSTRAP, "--pwfile", str(pwfile),
         "--auth", "scram-sha-256", "--no-locale", "--encoding", "UTF8"],
        check=True, stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [str(SOURCE_POSTGRES / "pg_ctl"), "--pgdata", str(data), "--log", str(WORK / "server.log"), "--wait",
         "-o", f"-c listen_addresses= -c unix_socket_directories={SOCKET} -c port={PORT}", "start"],
        check=True, stdout=subprocess.DEVNULL,
    )
    postgres(f"""
        CREATE ROLE {BACKUP} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{BACKUP_PASSWORD}';
        GRANT pg_read_all_data TO {BACKUP};
        CREATE ROLE chuggy_owner;
        CREATE ROLE chuggy_api;
        CREATE ROLE chuggy_api_login LOGIN;
        GRANT chuggy_api TO chuggy_api_login;
        CREATE ROLE chuggy_scheduler;
        CREATE ROLE chuggy_finalizer;
        CREATE ROLE kratos;
        CREATE ROLE admin LOGIN CREATEROLE NOSUPERUSER;
        SET ROLE admin;
        CREATE ROLE chug_owner;
        GRANT chug_owner TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
        RESET ROLE;
        CREATE DATABASE chuggy OWNER chuggy_owner;
        CREATE DATABASE kratos OWNER kratos;
        CREATE DATABASE azure_sys;
        CREATE EXTENSION azure;
        CREATE EXTENSION pgaadauth;
    """)
    postgres("""
        SET ROLE chuggy_owner;
        CREATE SCHEMA ledger;
        CREATE TABLE public.tickets (id int PRIMARY KEY, body text);
        INSERT INTO public.tickets SELECT n, 'ticket ' || n FROM generate_series(1, 1000) n;
        CREATE TABLE ledger.entries (id int PRIMARY KEY, note text);
        INSERT INTO ledger.entries VALUES (1, 'plaintext-row-marker');
        GRANT SELECT ON public.tickets TO chuggy_api;
    """, database="chuggy")
    postgres(SERVICE_LEASE.format(schema="public", owner="chuggy_owner"), database="chuggy")
    postgres("""
        SET ROLE kratos;
        CREATE TABLE identities (id int PRIMARY KEY);
        INSERT INTO identities SELECT generate_series(1, 10);
    """, database="kratos")
    postgres("CREATE TABLE azure_only (id int); INSERT INTO azure_only VALUES (1);", database="azure_sys")


def stop_server():
    subprocess.run(
        [str(SOURCE_POSTGRES / "pg_ctl"), "--pgdata", str(WORK / "server"), "--mode", "immediate", "stop"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


# --------------------------------------------------------------- the store ---

STORE = WORK / "store"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_store():
    (STORE / BUCKET).mkdir(parents=True)
    port = free_port()
    log = open(WORK / "store.log", "w")
    process = subprocess.Popen(
        ["rclone", "serve", "s3", "--addr", f"127.0.0.1:{port}",
         "--auth-key", f"{ACCESS_KEY},{SECRET_KEY}", str(STORE)],
        stdout=log, stderr=subprocess.STDOUT,
        env={**os.environ, "RCLONE_CONFIG": str(WORK / "rclone.conf")},
    )
    deadline = time.time() + 30
    while time.time() < deadline:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return process, f"http://127.0.0.1:{port}"
        time.sleep(0.2)
    refuse("rclone serve s3 did not listen")


def bucket(*argv, data=None):
    """rclone against the store through its S3 API, as the pods reach R2:
    behind `rclone serve` a file changed on disk is not one it serves."""
    environment = {
        **os.environ,
        "RCLONE_CONFIG": str(WORK / "rclone.conf"),
        "RCLONE_CONFIG_STORE_TYPE": "s3",
        "RCLONE_CONFIG_STORE_PROVIDER": "Other",
        "RCLONE_CONFIG_STORE_ENDPOINT": SECRETS[("postgres-backup-r2", "endpoint")],
        "RCLONE_CONFIG_STORE_ACCESS_KEY_ID": ACCESS_KEY,
        "RCLONE_CONFIG_STORE_SECRET_ACCESS_KEY": SECRET_KEY,
    }
    completed = subprocess.run(["rclone", "--quiet", *argv], env=environment, capture_output=True, input=data)
    if completed.returncode != 0:
        refuse(f"rclone {' '.join(argv)} failed: {completed.stderr.decode()}")
    return completed.stdout


def at(name):
    return f"store:{BUCKET}/{PREFIX}{name}"


def received(name):
    """When the store received an object, in unix seconds."""
    listed = bucket("lsf", "--use-server-modtime", "--format", "t", "--time-format", "unix", at(name))
    return int(listed.split()[0])


def put(name, data, when):
    """Upload `data` as `name`, received at `when`: the stand-in takes the
    time from the uploader's mtime."""
    source = WORK / "upload" / name
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(data)
    os.utime(source, (when, when))
    bucket("copyto", str(source), at(name))
    source.unlink()


def stamped(when):
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(when)) + ".tar.age"


def objects():
    return sorted(bucket("lsf", "--files-only", f"store:{BUCKET}/{PREFIX}").decode().split())


def table_of_contents(sealed, identity, database):
    """`pg_restore --list` of `database`'s archive in a sealed copy."""
    tar = subprocess.run(["age", "--decrypt", "--identity", str(identity)],
                         input=sealed, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as members:
        archive = members.extractfile(f"./{database}.dump").read()
    path = WORK / "listed.dump"
    path.write_bytes(archive)
    try:
        return subprocess.run(["pg_restore", "--list", str(path)],
                              capture_output=True, text=True, check=True).stdout
    finally:
        path.unlink()


def resealed(sealed, identity, recipient, change):
    """The sealed copy with its globals.sql passed through `change`, sealed
    again to `recipient`."""
    tar = subprocess.run(["age", "--decrypt", "--identity", str(identity)],
                         input=sealed, capture_output=True, check=True).stdout
    changed = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(tar)) as source, tarfile.open(fileobj=changed, mode="w") as target:
        for member in source.getmembers():
            data = source.extractfile(member).read() if member.isfile() else None
            if member.name == "./globals.sql":
                data = change(data.decode()).encode()
                member.size = len(data)
            target.addfile(member, None if data is None else io.BytesIO(data))
    return subprocess.run(["age", "--encrypt", "--recipient", recipient],
                          input=changed.getvalue(), capture_output=True, check=True).stdout


def replaced(text, pattern, replacement, at_least=1):
    changed, count = re.subn(pattern, replacement, text, flags=re.M)
    if count < at_least:
        refuse(f"globals.sql has {count} lines matching {pattern!r}, not at least {at_least}:\n{text}")
    return changed


# --------------------------------------------------------------- Azure -----
# Entra's token endpoint and the Logs Ingestion API, on one loopback port.

TENANT = "00000000-0000-0000-0000-00000000aaaa"
FEDERATED = "the-service-account-token"


class Azure(BaseHTTPRequestHandler):
    tokens = []
    sends = []
    answers = []

    def log_message(self, *_):
        pass

    def answer(self, status, body=b"", headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        url = urllib.parse.urlsplit(self.path)
        if url.path == f"/{TENANT}/oauth2/v2.0/token":
            form = dict(urllib.parse.parse_qsl(body.decode()))
            Azure.tokens.append(form)
            issued = json.dumps({"access_token": f"token-{len(Azure.tokens)}"}).encode()
            self.answer(200, issued, [("Content-Type", "application/json")])
        elif url.path.startswith("/dataCollectionRules/"):
            Azure.sends.append({
                "path": url.path, "query": dict(urllib.parse.parse_qsl(url.query)),
                "authorization": self.headers.get("Authorization"), "body": body,
            })
            status = Azure.answers.pop(0) if Azure.answers else 204
            if status == "drop":
                # Closed with no answer, as a connection reset on the way is.
                self.close_connection = True
                return
            self.answer(status, b"" if status == 204 else b'{"error": "a stand-in answer"}',
                        [("Retry-After", "0")] if status == 503 else [])
        else:
            self.answer(404)


def start_azure():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Azure)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (WORK / "federated-token").write_text(FEDERATED)
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def reset_azure(answers=()):
    Azure.tokens.clear()
    Azure.sends.clear()
    Azure.answers[:] = list(answers)


def held_report(case, copy, size):
    """One send, by the rule's stream, of one record of exactly the table's
    columns: the copy's key and its size, with the token Entra issued for the
    Logs Ingestion scope in exchange for the service account's."""
    if len(Azure.sends) != 1:
        report(case, f"{len(Azure.sends)} reports were sent, not one")
        return
    sent = Azure.sends[0]
    wanted = f"/dataCollectionRules/{SETTINGS['POSTGRES_BACKUP_RULE_ID']}/streams/{STREAMS[0]}"
    if sent["path"] != wanted or sent["query"] != {"api-version": "2023-01-01"}:
        report(case, f"the report went to {sent['path']}?{sent['query']}, not {wanted}")
    issued = {f"Bearer token-{n}": form for n, form in enumerate(Azure.tokens, 1)}
    form = issued.get(sent["authorization"])
    if form is None:
        report(case, "the report carries no token Entra issued")
    elif form != {
        "grant_type": "client_credentials",
        "client_id": SETTINGS["POSTGRES_BACKUP_CLIENT_ID"],
        "scope": MONITOR_SCOPE,
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
        "client_assertion": FEDERATED,
    }:
        report(case, f"the report's token was asked for as {form}")
    try:
        records = json.loads(sent["body"])
    except json.JSONDecodeError:
        report(case, f"the report is not JSON: {sent['body'][:200]!r}")
        return
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        report(case, f"the report is not one record: {records}")
        return
    record = records[0]
    if set(record) != set(COLUMNS):
        report(case, f"the record's keys {sorted(record)} are not the table's columns {sorted(COLUMNS)}")
    if record.get("Object") != f"{PREFIX}{copy}" or record.get("Bytes") != size:
        report(case, f"the record says {record.get('Object')!r}, {record.get('Bytes')!r} bytes, "
               f"where the bucket holds {PREFIX}{copy}, {size} bytes")


# -------------------------------------------------------------- the pods ----


def keypair(name):
    path = WORK / f"{name}.key"
    subprocess.run(["age-keygen", "-o", str(path)], check=True, capture_output=True)
    public = next(
        line.split(": ", 1)[1]
        for line in path.read_text().splitlines()
        if line.startswith("# public key: ")
    )
    return path, public


def run_pod(case, cronjob, recipients=None, identity=None, identity_delay=0.0, env_overrides=None):
    """Run the CronJob's pod as the manifest gives it. Returns whether every
    container exited 0, the output, and the volumes by name."""
    pod = pod_of(cronjob)
    # The scratch server's socket is under it, and a path in `pg_ctl -o` is
    # split on spaces.
    root = WORK / "pods" / case.replace(" ", "-")
    if root.exists():
        shutil.rmtree(root)
    volumes = {}
    for volume in pod.get("volumes") or []:
        directory = root / volume["name"]
        directory.mkdir(parents=True)
        source = (volume.get("configMap") or {}).get("name")
        if source is not None:
            if source not in CONFIGMAPS:
                refuse(f"{cronjob} mounts ConfigMap {source}, which the render does not carry")
            for key, value in (CONFIGMAPS[source].get("data") or {}).items():
                (directory / key).write_text(value)
                (directory / key).chmod(0o444)
            if recipients is not None:
                (directory / "recipients.txt").chmod(0o644)
                (directory / "recipients.txt").write_text(recipients)
        elif "emptyDir" not in volume:
            refuse(f"{cronjob} mounts {volume['name']}, which is neither a ConfigMap nor an emptyDir")
        volumes[volume["name"]] = directory

    output = []
    for container in list(pod.get("initContainers") or []) + list(pod.get("containers") or []):
        mounts = {
            mount["mountPath"].rstrip("/"): volumes[mount["name"]]
            for mount in container.get("volumeMounts") or []
        }

        def local(value):
            for path, directory in mounts.items():
                if value == path or value.startswith(path + "/"):
                    return str(directory) + value[len(path):]
            return value

        if container["name"] == "fetch-age":
            # What it would have left: age, at the path its script names.
            tools = Path(local("/tools"))
            (tools / "age").mkdir()
            (tools / "age" / "age").symlink_to(shutil.which("age"))
            continue

        if identity is not None and "/run/age" in mounts:
            target = Path(local(env_value(container, "AGE_IDENTITY")))

            def send(source=identity, target=target):
                part = target.with_name(target.name + ".part")
                shutil.copy(source, part)
                part.rename(target)

            threading.Timer(identity_delay, send).start()

        environment = {"PATH": os.environ["PATH"], "TZ": "ELSEWHERE7"}
        for entry in container.get("env") or []:
            name, source = entry["name"], entry.get("valueFrom") or {}
            if "value" in entry:
                environment[name] = local(entry["value"])
            elif "secretKeyRef" in source:
                ref = source["secretKeyRef"]
                key = (ref["name"], ref["key"])
                if key not in SECRETS:
                    refuse(f"{container['name']} reads the Secret {key}, which this suite has no stand-in for")
                environment[name] = SECRETS[key]
            else:
                refuse(f"{container['name']} takes {name} from {source}, which this suite has no stand-in for")
        if "PGHOST" in environment:
            environment["PGHOST"] = str(SOCKET)
        if "LOGS_INGESTION_ENDPOINT" in environment:
            environment["LOGS_INGESTION_ENDPOINT"] = AZURE
        if signs_in(cronjob, container["name"]):
            environment.update({
                "AZURE_CLIENT_ID": client_id_of(cronjob),
                "AZURE_TENANT_ID": TENANT,
                "AZURE_FEDERATED_TOKEN_FILE": str(WORK / "federated-token"),
                "AZURE_AUTHORITY_HOST": AZURE + "/",
            })
        environment.update((env_overrides or {}).get(container["name"], {}))

        argv = [local(argument) for argument in (container.get("command") or []) + (container.get("args") or [])]
        if not argv:
            refuse(f"{container['name']} has no command, so what it runs is the image's")
        completed = subprocess.run(argv, env=environment, capture_output=True, text=True, cwd=root)
        output.append(f"--- {container['name']} exited {completed.returncode}\n{completed.stdout}{completed.stderr}")
        if completed.returncode != 0:
            (root / "output.log").write_text("\n".join(output))
            return False, "\n".join(output), volumes
    (root / "output.log").write_text("\n".join(output))
    return True, "\n".join(output), volumes


# --------------------------------------------------------------- the cases ---


def main():
    global SECRETS, AZURE
    WORK.mkdir(parents=True, exist_ok=True)
    start_server()
    store, endpoint = start_store()
    azure, AZURE = start_azure()
    SECRETS = {
        ("postgres-backup", "password"): BACKUP_PASSWORD,
        ("postgres-backup-r2", "endpoint"): endpoint,
        ("postgres-backup-r2", "access-key-id"): ACCESS_KEY,
        ("postgres-backup-r2", "secret-access-key"): SECRET_KEY,
    }
    try:
        cases(endpoint)
    finally:
        azure.shutdown()
        store.terminate()
        stop_server()


def cases(endpoint):
    identity, recipient = keypair("operator")
    stranger, _ = keypair("stranger")
    committed = (LAYER / "recipients.txt").read_text()
    recipients = committed + recipient + "\n"

    case = "committed recipients"
    # As age reads a recipients file: a line starting `#` is a comment, a blank
    # one is skipped, and every other line is a recipient.
    keys = [line for line in committed.splitlines() if line.strip() and not line.startswith("#")]
    if not keys:
        report(case, "recipients.txt names no key, so every backup fails at encrypt")
    for key in keys:
        if not re.fullmatch(r"age1[02-9ac-hj-np-z]{58}", key):
            report(case, f"recipients.txt has {key!r}, which is not one age X25519 recipient alone on its line")

    case = "no recipient"
    unkeyed = "".join(line + "\n" for line in committed.splitlines() if not line.startswith("age1"))
    ok, output, _ = run_pod(case, "postgres-backup", recipients=unkeyed)
    if ok or "names no age recipient" not in output:
        report(case, f"a run with recipients.txt naming no key did not fail at encrypt:\n{output}")
    if objects():
        report(case, f"it uploaded {objects()}")

    # A table under row-level security that the dump has not been told of
    # fails the run, naming it, and uploads nothing: `service_lease` in
    # another schema of `chuggy`, and in another database.
    for case, database, schema, owner in (
        ("row-level security in another schema", "chuggy", "ledger", "chuggy_owner"),
        ("row-level security in another database", "kratos", "public", "kratos"),
    ):
        postgres(SERVICE_LEASE.format(schema=schema, owner=owner), database=database)
        ok, output, _ = run_pod(case, "postgres-backup", recipients=recipients)
        if ok or "row-level security" not in output or f"COPY {schema}.service_lease " not in output \
                or f"dump: {database} did not dump" not in output:
            report(case, f"{database}'s {schema}.service_lease did not fail the run, naming it:\n{output}")
        if objects():
            report(case, f"it uploaded {objects()}")
        postgres(f"DROP TABLE {schema}.service_lease;", database=database)

    case = "service_lease with another column"
    postgres("ALTER TABLE public.service_lease ADD COLUMN epoch bigint;", database="chuggy")
    ok, output, _ = run_pod(case, "postgres-backup", recipients=recipients)
    if ok or "public.service_lease has the columns 'service holder expires_at epoch'" not in output:
        report(case, f"a service_lease with a column beyond the lease's did not fail the run:\n{output}")
    if objects():
        report(case, f"it uploaded {objects()}")
    postgres("ALTER TABLE public.service_lease DROP COLUMN epoch;", database="chuggy")

    case = "backup"
    reset_azure()
    ok, output, volumes = run_pod(case, "postgres-backup", recipients=recipients)
    if not ok:
        report(case, f"the run failed:\n{output}")
        return
    uploaded = objects()
    if len(uploaded) != 1 or not re.fullmatch(r"\d{8}T\d{6}Z\.tar\.age", uploaded[0]):
        report(case, f"the bucket holds {uploaded}, not one copy named for a UTC second")
        return
    copy = uploaded[0]
    sealed = bucket("cat", at(copy))
    if not sealed.startswith(b"age-encryption.org/v1\n"):
        report(case, "the copy is not an age file")
    stanzas = sealed.split(b"\n--- ", 1)[0].count(b"\n-> X25519 ")
    if stanzas != len(keys) + 1:
        report(case, f"the copy is sealed to {stanzas} keys, not recipients.txt's {len(keys)} and this suite's")
    if MARKER.encode() in sealed or b"tickets" in sealed:
        report(case, "the copy carries plaintext")
    listed = table_of_contents(sealed, identity, "chuggy")
    for entry, wanted in (
        ("TABLE public service_lease", True),
        ("ROW SECURITY public service_lease", True),
        ("POLICY public service_lease scheduler_holds_its_own", True),
        ("POLICY public service_lease finalizer_holds_its_own", True),
        ("TABLE DATA public service_lease", False),
        ("TABLE DATA public tickets", True),
        ("TABLE DATA ledger entries", True),
    ):
        if (f" {entry} " in listed) != wanted:
            report(case, f"chuggy's archive {'lacks' if wanted else 'carries'} `{entry}`:\n{listed}")
    if any(volumes["plain"].iterdir()):
        report(case, f"the plaintext volume still holds {sorted(p.name for p in volumes['plain'].iterdir())}")
    held_report(case, copy, len(sealed))

    case = "rehearsal"
    ok, output, volumes = run_pod(case, "postgres-restore", identity=identity, identity_delay=3)
    if not ok or not re.search(r"^restore: \d{8}T\d{6}Z restored 3 databases, 1011 rows, and held$", output, re.M):
        report(case, f"the rehearsal did not hold:\n{output}")
    for line in ("chuggy: 2 tables, 1001 rows", "kratos: 1 tables, 10 rows", "postgres: 0 tables, 0 rows",
                 "postgres: left out Azure's extensions azure, pgaadauth"):
        if f"restore: {line}" not in output:
            report(case, f"it does not report `{line}`:\n{output}")
    if "azure_sys" in output:
        report(case, f"it restored azure_sys, which the backup must not dump:\n{output}")
    if any(volumes["identity"].iterdir()):
        report(case, "the identity is still in its volume after the run")

    case = "wrong identity"
    ok, output, _ = run_pod(case, "postgres-restore", identity=stranger)
    if ok or "does not decrypt" not in output:
        report(case, f"a stranger's identity was not refused:\n{output}")

    case = "no identity"
    ok, output, _ = run_pod(case, "postgres-restore", env_overrides={"restore": {"IDENTITY_WAIT_SECONDS": "3"}})
    if ok or "no identity arrived" not in output:
        report(case, f"a rehearsal no identity reached did not fail:\n{output}")

    damaged = bytearray(sealed)
    damaged[-100] ^= 0xFF
    damaged = bytes(damaged)
    now = time.time()
    taken = received(copy)

    case = "tampered"
    tampered = stamped(now + 60)
    bucket("rcat", at(tampered), data=damaged)
    ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
    if ok or "does not decrypt" not in output:
        report(case, f"a tampered newest copy was not refused:\n{output}")
    bucket("deletefile", at(tampered))

    case = "newest by receipt"
    later = stamped(now + 86400)
    put(later, damaged, taken - 3600)
    ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
    if not ok or f"download: {PREFIX}{copy}\n" not in output or "and held" not in output:
        report(case, f"a copy received earlier under a later name was taken as the newest:\n{output}")
    bucket("deletefile", at(later))

    case = "planted for a time to come"
    put(later, sealed, time.time())
    ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
    if ok or "named for a time after R2 received it" not in output:
        report(case, f"a whole copy named for tomorrow was not refused:\n{output}")

    case = "planted past the download"
    ok, output, _ = run_pod(
        case, "postgres-restore", identity=identity,
        env_overrides={"download": {"CLOCK_SKEW_SECONDS": str(2 * 86400)}},
    )
    if ok or "named for a time to come" not in output:
        report(case, f"the restore took a copy named for tomorrow:\n{output}")
    bucket("deletefile", at(later))

    case = "planted for a past day"
    old = stamped(now - 3 * 86400)
    put(old, sealed, time.time())
    ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
    if ok or "seconds after its name" not in output:
        report(case, f"a copy received today under a name three days old was not refused:\n{output}")
    bucket("deletefile", at(old))

    case = "stale"
    bucket("deletefile", at(copy))
    put(old, sealed, now - 3 * 86400)
    ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
    if ok or "hours old" not in output:
        report(case, f"a newest copy three days old was not refused:\n{output}")
    bucket("deletefile", at(old))
    put(copy, sealed, taken)

    # As production's copy does: every membership granted by a role the copy
    # creates that is no superuser and holds no ADMIN option on what it
    # grants, as Azure's superuser is on the scratch server.
    def without_standing(text):
        text = replaced(text, r"^(--\n-- Roles\n--\n)$",
                        "\\1\nCREATE ROLE azure_superuser;\nALTER ROLE azure_superuser WITH NOSUPERUSER INHERIT "
                        "NOCREATEROLE NOCREATEDB NOLOGIN NOREPLICATION NOBYPASSRLS;")
        return replaced(text, rf"^(GRANT .* GRANTED BY ){BOOTSTRAP};$", r"\1azure_superuser;", at_least=2)

    def granting_no_role(text):
        return replaced(text, r"^(--\n-- PostgreSQL database cluster dump complete)$",
                        "GRANT not_a_role TO chuggy_api;\n\n\\1")

    for case, change in (
        ("memberships granted without standing", without_standing),
        ("a membership in no role", granting_no_role),
    ):
        when = time.time()
        planted = stamped(when)
        put(planted, resealed(sealed, identity, recipient, change), when)
        ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
        if change is without_standing and (not ok or "and held" not in output):
            report(case, f"memberships granted by a role without standing here were not restored:\n{output}")
        if change is granting_no_role and (
                ok or "membership GRANT not_a_role TO chuggy_api; is not restored" not in output):
            report(case, f"a membership of a role the copy never creates did not fail the rehearsal:\n{output}")
        bucket("deletefile", at(planted))

    # Each a run of its own, a second later than the last, so its copy is
    # named for a second of its own.
    case = "report retried"
    time.sleep(1.1)
    before = set(objects())
    reset_azure([503, "drop"])
    ok, output, _ = run_pod(case, "postgres-backup", recipients=recipients)
    added = sorted(set(objects()) - before)
    if not ok or len(Azure.sends) != 3 or len(added) != 1:
        report(case, f"a report answered 503 and then dropped was not sent again and held "
               f"({len(Azure.sends)} sends):\n{output}")
    else:
        del Azure.sends[:2]
        held_report(case, added[0], len(bucket("cat", at(added[0]))))

    case = "report refused"
    time.sleep(1.1)
    reset_azure([403])
    ok, output, _ = run_pod(case, "postgres-backup", recipients=recipients)
    if ok or "cannot report the copy" not in output or len(Azure.sends) != 1:
        report(case, f"a report refused with 403 did not fail the run once ({len(Azure.sends)} sends):\n{output}")

    case = "another missing extension"
    time.sleep(1.1)
    reset_azure()
    postgres("CREATE EXTENSION not_azure;", database="kratos")
    ok, output, _ = run_pod(case, "postgres-backup", recipients=recipients)
    if not ok:
        report(case, f"the backup failed:\n{output}")
    else:
        ok, output, _ = run_pod(case, "postgres-restore", identity=identity)
        if ok or 'extension "not_azure" is not available' not in output:
            report(case, f"an extension the scratch server lacks, not Azure's, did not fail the rehearsal:\n{output}")
    postgres("DROP EXTENSION not_azure;", database="kratos")


main()
for failure in FAILURES:
    print(failure, file=sys.stderr)
if FAILURES:
    sys.exit(1)
print("postgres backup: dump, encrypt, upload, report and restore held")

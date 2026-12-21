#!/usr/bin/env python3
"""Run the cutover's scripts but its Postgres one (cutover-postgres.py runs
that) against stand-ins for what they drive.

    cutover-tools.py <repository root> <work directory>

THE STAND-INS. `kubectl`, `az` and `crane` are programs on PATH keeping their
state in files: Secrets on two clusters, the Key Vault, registries, claims as
directories and the pods mounting them, and the build system's CronJobs as
`kubectl kustomize` renders cluster/aks/build-system. Hydra's admin API and
Cloudflare's are HTTP servers on loopback ports, which apply what they are
sent. Each records every call, so a dry run is held to having changed
nothing.

THE CASES:

- secrets.sh: a dry run reports each value absent, differing or gtr's and
  writes none; --apply makes every one gtr's byte for byte, a trailing
  newline and a multi-line value included, and a second run writes none;
  a missing Secret stops it before any write; no value is printed or passed
  as an argument;
- hydra-clients.py: every client on every page naming one of gtr's hosts is
  moved, path, query and port kept, the secret untouched, each client read
  again before its patch, which carries no `test` (Hydra refuses one); a dry
  run patches nothing; a vteng.io host hosts.py does not
  map is refused before any client is patched; a client changed since it was
  read refuses its patch; a machine's audience (`grant_types` exactly
  `client_credentials`) keeps its former value after the new one, and
  no other field or client does; the read-back refuses a client left naming
  gtr's hosts, a machine with its former audience alone among them; and
  --drop-former-audiences removes each former audience, likewise read again
  before its patch, and the move after it puts none back;
- images.py: each image once, by digest, from both clusters' workloads, a
  release and the database, a worker only AKS's scheduler offers included
  and AKS's own Container Registry images left out; the placeholder skipped;
  a tag alone reported; and over cluster/chuggy, `chuggy/worker-generic`
  among them;
- copy-images.sh: a present image is left, a missing one copied from the
  source that has it and read back, one no source has reported and failed
  after the rest; a dry run copies nothing;
- claims.sh: a copy carries every file and directory and proves it by
  sha256; it refuses a target not empty and a claim a server still mounts,
  and fails a copy that differs from its source; `empty` leaves only
  `lost+found`; a dry run runs nothing;
- cloudflare.py: infra/cloudflare's production.tfvars gives the cutover
  token vteng.io alone; without a token it refuses; `rehearse` and
  `rollback` are refused and write nothing; a dry run writes nothing and asks
  for no zone but vteng.io; the switch points every hosts.SERVED and
  hosts.SERVED_PATHS name at AKS's tunnel, leaves every other redirected name
  and whoami on gtr's, writes under vteng.io's zone alone, keeps a rule that
  is not the cutover's, and writes each redirect as a 308 keeping path and
  query, auth.vteng.io's excepting its served path; a second switch writes
  nothing; a lost served name is created alone; with hosts.SERVED_PATHS
  emptied in a copy, the switch rewrites the rules alone, auth.vteng.io's
  without its exception, and leaves its record on AKS's tunnel; the rules are
  written before any name, so a refused rule changes none; a name holding an
  A record is refused before anything changes; no zone vteng.io stops it
  before any write; every call carries the token, which is never printed;
- trigger-once.sh: the Job is the CronJob's own but for its one line, which
  is the only one triggers.sh is handed; the three publish lines that make a
  GitHub release are refused; a dry run creates nothing;
- the runbook: each CronJob its Freeze suspends is set `suspend: false` again
  on the same cluster by the step that thaws it (Rollback on gtr, Switch on
  AKS), since Flux does not, and Verify reads each AKS one back; every Flux
  Kustomization gtr's render declares, a layer's own loops included, is
  suspended by the Freeze and resumed by the Rollback, but `build-system`,
  which carries the switch commit, and `headlamp`, which stores nothing; and
  images.py is given AKS's workloads and release beside gtr's.
"""
import base64
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse

ROOT = pathlib.Path(sys.argv[1]).resolve()
WORK = pathlib.Path(sys.argv[2]).resolve()
CUTOVER = ROOT / "cutover"
STATE = WORK / "state"
FAILURES = []
TOKEN = "cf-token-not-to-be-printed"
sys.path.insert(0, str(CUTOVER))
import hosts  # noqa: E402


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print(f"FAIL: {message}", file=sys.stderr)


# ------------------------------------------------------------ stand-ins ----
KUBECTL = r'''#!PYTHON
import json, os, pathlib, re, subprocess, sys
S = pathlib.Path(os.environ["FAKE_STATE"])
args = sys.argv[1:]
with open(S / "log", "a") as log:
    log.write("kubectl " + " ".join(a.replace("\n", " ") for a in args) + "\n")
def opt(name):
    return args[args.index(name) + 1] if name in args else None
ctx, ns = opt("--context"), opt("-n")
rest = [a for i, a in enumerate(args) if a not in ("--context", "-n") and (i == 0 or args[i - 1] not in ("--context", "-n"))]
verb = rest[0]
pods = S / "pods" / f"{ctx}.{ns}.json"
def load_pods():
    return json.loads(pods.read_text()) if pods.exists() else []
if verb == "get" and rest[1] == "secret":
    f = S / "secrets" / ctx / ns / f"{rest[2]}.json"
    if not f.exists():
        print(f'Error from server (NotFound): secrets "{rest[2]}" not found', file=sys.stderr); sys.exit(1)
    key = re.search(r'index \.data "([^"]+)"', opt("-o")).group(1)
    print(json.loads(f.read_text()).get(key, "<no value>"), end="")
elif verb == "get" and rest[1] == "pods":
    for p in load_pods():
        print(p["name"] + " " + " ".join(p["claims"]) + " ")
elif verb == "get" and rest[1] == "cronjob":
    print((S / "cronjobs" / f"{rest[2]}.json").read_text())
elif verb == "create":
    (S / "created.json").write_text(sys.stdin.read())
elif verb == "run":
    spec = json.loads(next(a.split("=", 1)[1] for a in args if a.startswith("--overrides=")))
    claim = spec["spec"]["volumes"][0]["persistentVolumeClaim"]["claimName"]
    pods.parent.mkdir(parents=True, exist_ok=True)
    pods.write_text(json.dumps(load_pods() + [{"name": rest[1], "claims": [claim], "spec": spec}]))
elif verb == "wait":
    pass
elif verb == "delete":
    pods.write_text(json.dumps([p for p in load_pods() if p["name"] != rest[2]]))
elif verb == "exec":
    pod = next(p for p in load_pods() if p["name"] == rest[2] or p["name"] == rest[1] or p["name"] in rest[1:3])
    directory = str(S / "claims" / ctx / ns / pod["claims"][0])
    # the sender's hold after tar is the transport's concern, not the fake's
    command = [c.replace("/claim", directory).replace(" && sleep 5", "") for c in args[args.index("--") + 1:]]
    if os.environ.get("FAKE_CUT_LAST") and "-cf" in " ".join(command):
        # the stream loses its last member whole, cut at a member's boundary
        import io, tarfile
        done = subprocess.run(command, stdout=subprocess.PIPE)
        data = done.stdout
        data = data[:tarfile.open(fileobj=io.BytesIO(data)).getmembers()[-1].offset]
        sys.stdout.buffer.write(data)
        sys.exit(done.returncode)
    code = subprocess.run(command).returncode
    corrupt = os.environ.get("FAKE_CORRUPT")
    if code == 0 and corrupt and "-xf" in command:
        (pathlib.Path(directory) / corrupt).write_text("not what was sent\n")
    sys.exit(code)
else:
    sys.exit(f"fake kubectl: {args}")
'''

AZ = r'''#!PYTHON
import json, os, pathlib, sys
S = pathlib.Path(os.environ["FAKE_STATE"])
args = sys.argv[1:]
with open(S / "log", "a") as log:
    log.write("az " + " ".join(args) + "\n")
if "--value" in args:
    sys.exit("fake az: a value passed as an argument")
name = args[args.index("--name") + 1]
f = S / "vault" / name
if args[:3] == ["keyvault", "secret", "show"]:
    if not f.exists():
        print(f"SecretNotFound: {name}", file=sys.stderr); sys.exit(3)
    print(json.dumps({"name": name, "value": f.read_bytes().decode()}))
elif args[:3] == ["keyvault", "secret", "set"]:
    assert args[args.index("--file") + 1] == "/dev/stdin"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(sys.stdin.buffer.read())
else:
    sys.exit(f"fake az: {args}")
'''

CRANE = r'''#!PYTHON
import os, pathlib, sys
S = pathlib.Path(os.environ["FAKE_STATE"])
args = sys.argv[1:]
with open(S / "log", "a") as log:
    log.write("crane " + " ".join(args) + "\n")
def path(ref):
    host, rest = ref.split("/", 1)
    return S / "registry" / host / rest.replace("/", "%")
if args[0] == "digest":
    if not path(args[1]).exists():
        print("MANIFEST_UNKNOWN", file=sys.stderr); sys.exit(1)
    print(args[1].split("@", 1)[1])
elif args[0] == "copy":
    if not path(args[1]).exists():
        sys.exit(1)
    path(args[2]).parent.mkdir(parents=True, exist_ok=True)
    path(args[2]).write_text("")
else:
    sys.exit(f"fake crane: {args}")
'''


def tools():
    bin_ = WORK / "bin"
    bin_.mkdir(parents=True)
    for name, text in (("kubectl", KUBECTL), ("az", AZ), ("crane", CRANE)):
        (bin_ / name).write_text(text.replace("#!PYTHON", f"#!{sys.executable}", 1))
        (bin_ / name).chmod(0o755)
    return {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE_STATE": str(STATE)}


def run(env, *argv, stdin=None):
    (STATE / "log").write_text("")
    done = subprocess.run([str(a) for a in argv], env=env, input=stdin, capture_output=True, text=True)
    return done, (STATE / "log").read_text()


def writes(log, words):
    return [l for l in log.splitlines() if any(w in l.split() for w in words)]


# --------------------------------------------------------------- secrets ----
def secrets_entries():
    text = (CUTOVER / "secrets.sh").read_text()
    block = text.split("ENTRIES=$(cat <<'EOF'\n", 1)[1].split("\nEOF\n", 1)[0]
    return [line.split()[:4] for line in block.splitlines()]


def secrets_cases(env):
    entries = secrets_entries()
    check(len(entries) >= 22, "secrets.sh lists every value that guards moved data")
    names = {e[0] for e in entries}
    for required in ("hydra-secrets-system", "hydra-secrets-cookie", "hydra-secrets-pagination",
                     "kratos-secrets-default", "kratos-secrets-cookie", "kratos-secrets-cipher",
                     "chuggy-recovery-epoch-epoch", "grafana-oauth-client-secret",
                     "headlamp-oidc-oidc-client-secret", "chug-gy-oidc-client-secret"):
        check(required in names, f"secrets.sh moves {required}")
    # Each vault name is the AKS mapping's for that Secret and key (README.md).
    readme = (ROOT / "README.md").read_text()
    for name, ns, secret, key in entries:
        check(f"| `{name}` |" in readme and f"| `{secret}` | `{key}` |" in readme,
              f"{name} is README.md's mapping of {secret}/{key}")

    values = {}
    for i, (name, ns, secret, key) in enumerate(entries):
        value = f"gtr-{name}-{i}" + ("\n" if i == 0 else "") + ("\nsecond line" if i == 1 else "")
        values[name] = value
        f = STATE / "secrets" / "gtr" / ns / f"{secret}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(f.read_text()) if f.exists() else {}
        data[key] = base64.b64encode(value.encode()).decode()
        f.write_text(json.dumps(data))
    (STATE / "vault").mkdir(parents=True, exist_ok=True)
    (STATE / "vault" / entries[2][0]).write_text(values[entries[2][0]])
    (STATE / "vault" / entries[3][0]).write_text("aks's own")

    done, log = run(env, CUTOVER / "secrets.sh", "gtr", "vault")
    check(done.returncode == 0, f"secrets dry run: {done.stderr}")
    check(not writes(log, ["set"]), "a secrets dry run writes nothing")
    lines = {l.split()[0]: l for l in done.stdout.splitlines() if not l.startswith("#")}
    check(" same " in lines.get(entries[2][0], ""), "a value already gtr's is reported the same")
    check(" differs " in lines.get(entries[3][0], ""), "a value not gtr's is reported differing")
    check(" absent " in lines.get(entries[4][0], ""), "a value the vault lacks is reported absent")

    done, log = run(env, CUTOVER / "secrets.sh", "gtr", "vault", "--apply")
    check(done.returncode == 0, f"secrets --apply: {done.stderr}")
    for name, value in values.items():
        check((STATE / "vault" / name).read_bytes() == value.encode(), f"{name} is gtr's, byte for byte")
    check(len(writes(log, ["set"])) == len(entries) - 1, "every value not already gtr's is written, once")
    for value in values.values():
        check(value.strip() not in done.stdout + done.stderr + log, "no value is printed or passed as an argument")
    done, log = run(env, CUTOVER / "secrets.sh", "gtr", "vault", "--apply")
    check(done.returncode == 0 and not writes(log, ["set"]), "a second run writes nothing")

    (STATE / "vault" / entries[0][0]).write_text("changed")
    f = STATE / "secrets" / "gtr" / entries[-1][1] / f"{entries[-1][2]}.json"
    f.rename(f.with_suffix(".gone"))
    done, log = run(env, CUTOVER / "secrets.sh", "gtr", "vault", "--apply")
    check(done.returncode != 0 and not writes(log, ["set"]),
          f"a missing Secret stops the run before any write: {done.stderr}")
    f.with_suffix(".gone").rename(f)


# ------------------------------------------------------------ the APIs -----
class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True


def serve(handler):
    server = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class Hydra(http.server.BaseHTTPRequestHandler):
    clients = []
    patches = []
    reads = []
    events = []
    # Clients whose patch is answered as applied and applied to nothing.
    ignored = set()
    before_read = staticmethod(lambda: None)

    def log_message(self, *_):
        pass

    def reply(self, code, body, headers=()):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path.startswith("/admin/clients/"):
            Hydra.reads.append(urllib.parse.unquote(url.path.rsplit("/", 1)[1]))
            Hydra.events.append(("read", Hydra.reads[-1]))
            Hydra.before_read()
            client = next((c for c in self.clients if c["client_id"] == Hydra.reads[-1]), None)
            if client is None:
                return self.reply(404, {"error": "Unable to locate the resource"})
            return self.reply(200, client)
        token = int(dict(urllib.parse.parse_qsl(url.query)).get("page_token", "0"))
        page = self.clients[token:token + 2]
        headers = []
        if token + 2 < len(self.clients):
            headers.append(("Link", f'</admin/clients?page_size=2&page_token={token + 2}>; rel="next"'))
        self.reply(200, page, headers)

    def do_PATCH(self):
        client_id = urllib.parse.unquote(self.path.rsplit("/", 1)[1])
        ops = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Hydra.patches.append((client_id, ops))
        Hydra.events.append(("patch", client_id))
        client = next(c for c in self.clients if c["client_id"] == client_id)
        new = json.loads(json.dumps(client))
        for op in ops:
            field = op["path"].lstrip("/")
            if op["op"] not in ("add", "remove", "replace"):
                # Hydra's own answer to a `test`.
                return self.reply(500, {"error": "error", "error_description": "The error is unrecognizable"})
            if op["op"] == "replace":
                new[field] = op["value"]
        if client_id not in Hydra.ignored:
            client.clear()
            client.update(new)
        self.reply(200, client)


OLD_AUDIENCE, NEW_AUDIENCE = "https://chuggy.vteng.io/api", "https://app.chug.gy/api"


def machine_client(client_id, audience=(OLD_AUDIENCE,)):
    return {"client_id": client_id, "client_name": client_id, "grant_types": ["client_credentials"],
            "response_types": [], "audience": list(audience), "token_endpoint_auth_method": "client_secret_basic",
            "scope": ""}


def hydra_cases():
    server, url = serve(Hydra)
    Hydra.clients[:] = [
        {"client_id": "chuggy-console", "client_secret": "", "redirect_uris": [
            "https://chuggy.vteng.io/auth/callback?x=1", "http://127.0.0.1:7777/callback"],
         "post_logout_redirect_uris": ["https://chuggy.vteng.io/"],
         "audience": ["https://chuggy.vteng.io/api", "https://mcp.vteng.io/mcp"],
         "allowed_cors_origins": ["https://chuggy.vteng.io"], "client_uri": "https://chuggy.vteng.io",
         "metadata": {}},
        {"client_id": "chuggy-grafana", "redirect_uris": ["https://grafana.vteng.io:443/login/generic_oauth"],
         "post_logout_redirect_uris": [], "audience": [], "client_secret_hash_marker": "kept"},
        {"client_id": "already", "redirect_uris": ["https://headlamp.chug.gy/oidc-callback"], "audience": []},
        {"client_id": "mcp-member-client", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
         "audience": ["https://mcp.vteng.io/mcp"]},
        {"client_id": "chug-gy-site", "redirect_uris": ["https://chug.gy/auth/callback"],
         "post_logout_redirect_uris": ["https://chug.gy/"], "audience": []},
        # As chuggy mints a runner's, a chat host's and a pool's.
        machine_client("runner-0001"),
        machine_client("chat-host-0001"),
        {**machine_client("machine-with-uri"), "client_uri": "https://chuggy.vteng.io"},
        {"client_id": "mixed-grants", "grant_types": ["client_credentials", "authorization_code"],
         "redirect_uris": ["https://chuggy.vteng.io/cb"], "audience": ["https://chuggy.vteng.io/api"]},
    ]
    original = json.loads(json.dumps(Hydra.clients))
    script = CUTOVER / "hydra-clients.py"

    done = subprocess.run([sys.executable, script, "--admin", url], capture_output=True, text=True)
    check(done.returncode == 0, f"hydra dry run: {done.stderr}")
    check(not Hydra.patches and Hydra.clients == original, "a hydra dry run patches nothing")
    check("https://app.chug.gy/auth/callback?x=1" in done.stdout, "the dry run prints each change")

    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    check(done.returncode == 0, f"hydra --apply: {done.stdout} {done.stderr}")
    console = Hydra.clients[0]
    check(console["redirect_uris"] == ["https://app.chug.gy/auth/callback?x=1", "http://127.0.0.1:7777/callback"],
          f"redirect URIs move, query kept, others kept: {console['redirect_uris']}")
    check(console["post_logout_redirect_uris"] == ["https://app.chug.gy/"], "post-logout URIs move")
    check(console["audience"] == ["https://app.chug.gy/api", "https://mcp.chug.gy/mcp"], "audiences move")
    check(console["allowed_cors_origins"] == ["https://app.chug.gy"] and console["client_uri"] == "https://app.chug.gy",
          "CORS origins and the client URI move")
    check(Hydra.clients[1]["redirect_uris"] == ["https://grafana.chug.gy:443/login/generic_oauth"]
          and Hydra.clients[1]["client_secret_hash_marker"] == "kept", "the port is kept, and the rest of the client")
    check(Hydra.clients[3]["audience"] == ["https://mcp.chug.gy/mcp"], "a member's MCP client's audience moves")
    by_id = {c["client_id"]: c for c in Hydra.clients}
    for machine in ("runner-0001", "chat-host-0001", "machine-with-uri"):
        check(by_id[machine]["audience"] == [NEW_AUDIENCE, OLD_AUDIENCE],
              f"a machine's audience keeps its former value after the new: {by_id[machine]['audience']}")
    check(by_id["machine-with-uri"]["client_uri"] == "https://app.chug.gy",
          "a machine's other fields move whole")
    check(by_id["mixed-grants"]["audience"] == [NEW_AUDIENCE]
          and by_id["mixed-grants"]["redirect_uris"] == ["https://app.chug.gy/cb"],
          f"a client with more grants than client_credentials moves whole: {by_id['mixed-grants']}")
    check("3 machines keep their former audience" in done.stdout,
          f"the read-back names the machines keeping their former audience: {done.stdout}")
    check(Hydra.clients[2] == original[2] and Hydra.clients[4] == original[4], "a client naming none is untouched")
    check(all(op["op"] == "replace" for _, ops in Hydra.patches for op in ops), "every patch is replaces alone")
    check([c for c, _ in Hydra.patches] == Hydra.reads, "each client is read again before its patch")
    check(Hydra.events == [e for c, _ in Hydra.patches for e in (("read", c), ("patch", c))],
          f"each client's read comes just before its own patch: {Hydra.events}")
    check(all(not op["path"].startswith("/client_secret") for _, ops in Hydra.patches for op in ops),
          "no patch touches a secret")
    count = len(Hydra.patches)
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    check(done.returncode == 0 and len(Hydra.patches) == count, "a second run patches nothing")

    Hydra.clients.append({"client_id": "odd", "redirect_uris": ["https://whoami.vteng.io/cb", "https://chuggy.vteng.io/x"]})
    Hydra.clients.append({"client_id": "late", "redirect_uris": ["https://id.vteng.io/x"]})
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    check(done.returncode != 0 and "whoami.vteng.io" in done.stderr and len(Hydra.patches) == count,
          f"an unmapped vteng.io host is refused before any patch: {done.stderr}")
    Hydra.clients.pop(-2)

    # A client changed between the first read and the patch.
    def racing():
        Hydra.clients[-1]["redirect_uris"] = ["https://id.vteng.io/changed"]
    Hydra.before_read = staticmethod(racing)
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    Hydra.before_read = staticmethod(lambda: None)
    check(done.returncode != 0 and "late refused" in done.stderr and len(Hydra.patches) == count,
          f"a client changed since is refused, unpatched: {done.stderr}")

    # A client deleted between the first read and the patch.
    Hydra.before_read = staticmethod(lambda: Hydra.clients.pop())
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    Hydra.before_read = staticmethod(lambda: None)
    check(done.returncode != 0 and "late could not be read again" in done.stderr and "Traceback" not in done.stderr
          and len(Hydra.patches) == count, f"a client gone since is refused, with no traceback: {done.stderr}")

    # A patch Hydra answers and does not apply leaves the client naming gtr's
    # hosts, and the read-back refuses it: a machine with its former audience
    # alone, without the new one beside it, as much as any other.
    Hydra.clients.append({"client_id": "unpatched-browser", "redirect_uris": ["https://chuggy.vteng.io/cb"]})
    Hydra.clients.append(machine_client("unpatched-runner"))
    Hydra.ignored = {"unpatched-browser", "unpatched-runner"}
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    Hydra.ignored = set()
    check(done.returncode != 0 and "still naming gtr's hosts" in done.stderr
          and "unpatched-browser" in done.stderr and "unpatched-runner" in done.stderr,
          f"the read-back refuses each client left naming gtr's hosts: {done.stderr}")
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    check(done.returncode == 0, f"a run after it moves them: {done.stderr}")
    count = len(Hydra.patches)
    before = json.loads(json.dumps(Hydra.clients))
    machines = [c["client_id"] for c in Hydra.clients if c.get("grant_types") == ["client_credentials"]]

    # After the bridge: --drop-former-audiences.
    drop = [sys.executable, script, "--admin", url, "--drop-former-audiences"]
    done = subprocess.run(drop, capture_output=True, text=True)
    check(done.returncode == 0 and len(Hydra.patches) == count and Hydra.clients == before
          and f'runner-0001 audience: {json.dumps([NEW_AUDIENCE, OLD_AUDIENCE])} -> {json.dumps([NEW_AUDIENCE])}'
          in done.stdout, f"a drop's dry run prints each change and patches nothing: {done.stdout} {done.stderr}")

    # A machine changed between the first read and its patch.
    def racing_drop():
        next(c for c in Hydra.clients if c["client_id"] == "runner-0001")["audience"] = [NEW_AUDIENCE, "https://x.chug.gy"]
    Hydra.before_read = staticmethod(racing_drop)
    done = subprocess.run(drop + ["--apply"], capture_output=True, text=True)
    Hydra.before_read = staticmethod(lambda: None)
    check(done.returncode != 0 and "refused: audience changed since it was read" in done.stderr,
          f"a drop refuses a machine changed since it was read: {done.stderr}")
    Hydra.clients[:] = json.loads(json.dumps(before))
    Hydra.reads.clear()
    Hydra.events.clear()
    count = len(Hydra.patches)

    done = subprocess.run(drop + ["--apply"], capture_output=True, text=True)
    check(done.returncode == 0 and "and no machine its former audience" in done.stdout,
          f"drop --apply: {done.stdout} {done.stderr}")
    dropped = Hydra.patches[count:]
    check(sorted(c for c, _ in dropped) == sorted(machines)
          and all(ops == [{"op": "replace", "path": "/audience", "value": [NEW_AUDIENCE]}] for _, ops in dropped),
          f"the drop patches each machine's audience alone, to its chug.gy value: {dropped}")
    check(Hydra.events == [e for c, _ in dropped for e in (("read", c), ("patch", c))],
          f"the drop reads each machine again just before its patch: {Hydra.events}")
    check([c for c in Hydra.clients if c["client_id"] not in machines]
          == [c for c in before if c["client_id"] not in machines], "the drop changes no other client")
    count = len(Hydra.patches)
    done = subprocess.run(drop + ["--apply"], capture_output=True, text=True)
    check(done.returncode == 0 and len(Hydra.patches) == count, "a second drop patches nothing")
    done = subprocess.run([sys.executable, script, "--admin", url, "--apply"], capture_output=True, text=True)
    check(done.returncode == 0 and len(Hydra.patches) == count,
          f"the move after the drop puts no former audience back: {Hydra.patches[count:]}")
    server.shutdown()


class Cloudflare(http.server.BaseHTTPRequestHandler):
    zones = {"vteng.io": "zone-vteng"}
    asked = []
    records = []
    rules = {}
    writes = []
    auth = []
    # Answer a ruleset's write 400, as Cloudflare answers an expression it cannot parse.
    refuse_rules = False

    def log_message(self, *_):
        pass

    def reply(self, code, result):
        data = json.dumps({"success": code < 400, "result": result}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")

    def handle_any(self, method):
        Cloudflare.auth.append(self.headers.get("Authorization"))
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        parts = url.path.strip("/").split("/")
        if method != "GET":
            Cloudflare.writes.append((method, url.path))
        if parts == ["zones"]:
            # Cloudflare answers a zone the token does not reach, or one
            # deleted, with an empty list.
            Cloudflare.asked.append(query["name"])
            found = self.zones.get(query["name"])
            return self.reply(200, [{"id": found, "name": query["name"]}] if found else [])
        zone = parts[1]
        if parts[2] == "dns_records":
            if method == "GET":
                return self.reply(200, [r for r in self.records if r["zone"] == zone and r["name"] == query["name"]])
            if method == "POST":
                record = {**self.body(), "zone": zone, "id": f"r{len(self.records) + 100}"}
                self.records.append(record)
                return self.reply(200, record)
            record = next(r for r in self.records if r["id"] == parts[3])
            if method == "PUT":
                record.update(self.body())
                return self.reply(200, record)
            self.records.remove(record)
            return self.reply(200, {"id": parts[3]})
        if parts[2] == "rulesets":
            if method == "GET":
                if zone not in self.rules:
                    return self.reply(404, None)
                return self.reply(200, {"rules": self.rules[zone]})
            if Cloudflare.refuse_rules:
                return self.reply(400, {"errors": [{"message": "filter parsing error"}]})
            self.rules[zone] = self.body()["rules"]
            return self.reply(200, {"rules": self.rules[zone]})

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PUT(self):
        self.handle_any("PUT")

    def do_DELETE(self):
        self.handle_any("DELETE")


def cloudflare_cases():
    tfvars = (ROOT / "infra/cloudflare/environments/production.tfvars").read_text()
    block = re.search(r"^cutover_zones\s*=\s*\{([^}]*)\}", tfvars, re.M)
    check(block is not None and re.findall(r'"([^"]+)"\s*=', block.group(1)) == ["vteng.io"],
          f"production.tfvars' cutover_zones names vteng.io alone: {block and block.group(1)}")

    server, url = serve(Cloudflare)
    aks, gtr = "aaaa-aks", "bbbb-gtr"
    A, G = f"{aks}.cfargotunnel.com", f"{gtr}.cfargotunnel.com"
    RULES = "/zones/zone-vteng/rulesets/phases/http_request_dynamic_redirect/entrypoint"

    def record(name, content, kind="CNAME"):
        Cloudflare.records.append({"zone": "zone-vteng", "id": f"r{len(Cloudflare.records)}", "type": kind,
                                   "name": name, "content": content, "proxied": True})
    for name in list(hosts.MOVED) + ["whoami.vteng.io"]:
        record(name, G)
    record("gtr-ip.vteng.io", "203.0.113.7", "A")
    other_rule = {"ref": "someone-else", "expression": '(http.host eq "old.vteng.io")', "action": "redirect"}
    Cloudflare.rules["zone-vteng"] = [other_rule]
    env = {**os.environ, "CLOUDFLARE_API_TOKEN": TOKEN}
    printed = []

    def cf(mode, *extra, cutover=CUTOVER):
        Cloudflare.writes.clear()
        Cloudflare.asked.clear()
        done = subprocess.run([sys.executable, str(cutover / "cloudflare.py"), mode, "--aks-tunnel", aks,
                               "--gtr-tunnel", gtr, "--api", url, *extra],
                              env=env, capture_output=True, text=True)
        printed.append(done.stdout + done.stderr)
        return done

    def cname(name):
        found = [r["content"] for r in Cloudflare.records if r["name"] == name and r["type"] == "CNAME"]
        return found[0] if len(found) == 1 else (None if not found else found)

    done = subprocess.run([sys.executable, str(CUTOVER / "cloudflare.py"), "switch", "--aks-tunnel", aks,
                           "--gtr-tunnel", gtr, "--api", url],
                          env={k: v for k, v in env.items() if k != "CLOUDFLARE_API_TOKEN"}, capture_output=True, text=True)
    check(done.returncode != 0, "cloudflare.py without a token refuses")

    # chug.gy left the second account: no mode writes it.
    for mode in ("rehearse", "rollback"):
        before = json.dumps(Cloudflare.records)
        done = cf(mode, "--apply")
        check(done.returncode != 0 and not Cloudflare.writes and json.dumps(Cloudflare.records) == before,
              f"cloudflare.py has no {mode}: {done.returncode} {Cloudflare.writes}")

    done = cf("switch")
    check(done.returncode == 0 and not Cloudflare.writes, f"a switch dry run writes nothing: {done.stderr}")
    check(Cloudflare.asked == ["vteng.io"], f"the switch asks for vteng.io alone: {Cloudflare.asked}")

    done = cf("switch", "--apply")
    check(done.returncode == 0, f"switch: {done.stderr}")
    for name in hosts.SERVED + list(hosts.SERVED_PATHS):
        check(cname(name) == A, f"switch: {name} served by AKS")
    for name in [n for n in hosts.REDIRECTED if n not in hosts.SERVED_PATHS] + ["whoami.vteng.io"]:
        check(cname(name) == G, f"switch: {name} left on gtr's tunnel")
    check(all(path.startswith("/zones/zone-vteng/") for _, path in Cloudflare.writes),
          f"the switch writes under vteng.io's zone alone: {Cloudflare.writes}")
    rules = Cloudflare.rules["zone-vteng"]
    check(rules[0] == other_rule, "switch keeps a rule that is not the cutover's")
    ours = {r["expression"]: r for r in rules[1:]}
    check(len(ours) == len(hosts.REDIRECTED), "a redirect for each redirected name")
    # The token endpoint, which a runner or chat host registered on gtr POSTs
    # its secret to, is excepted, in Cloudflare's Rules language: `not`
    # before the comparison it negates, a set's strings quoted and separated
    # by spaces.
    if hosts.SERVED_PATHS.get("auth.vteng.io") == ["/oauth2/token"]:
        check('(http.host eq "auth.vteng.io" and not http.request.uri.path in {"/oauth2/token"})' in ours,
              f"auth.vteng.io's redirect excepts its token endpoint: {sorted(ours)}")
    for old in hosts.REDIRECTED:
        paths = hosts.SERVED_PATHS.get(old)
        expression = (f'(http.host eq "{old}" and not http.request.uri.path in {{{" ".join(map(json.dumps, paths))}}})'
                      if paths else f'(http.host eq "{old}")')
        rule = ours.get(expression, {})
        value = rule.get("action_parameters", {}).get("from_value", {})
        check(value.get("status_code") == 308 and value.get("preserve_query_string") is True
              and value.get("target_url", {}).get("expression")
              == f'concat("https://{hosts.MOVED[old]}", http.request.uri.path)',
              f"{old} redirects 308 to {hosts.MOVED[old]}, path and query kept")
    done = cf("switch", "--apply")
    check(done.returncode == 0 and not Cloudflare.writes, f"a second switch writes nothing: {Cloudflare.writes}")

    # A served name lost since is made by running the switch again, which
    # creates that name and writes nothing else.
    lost = hosts.SERVED[0]
    Cloudflare.records[:] = [r for r in Cloudflare.records if r["name"] != lost]
    done = cf("switch", "--apply")
    check(done.returncode == 0 and Cloudflare.writes == [("POST", "/zones/zone-vteng/dns_records")]
          and cname(lost) == A,
          f"a switch after the switch creates {lost} alone: {Cloudflare.writes} {done.stderr}")

    # The bridge's end (cutover/README.md, "After", step 3): with
    # hosts.SERVED_PATHS emptied, the switch rewrites the rules alone, and
    # auth.vteng.io's record stays on AKS's tunnel.
    bridge = WORK / "bridge-end" / "cutover"
    shutil.copytree(CUTOVER, bridge, ignore=shutil.ignore_patterns("__pycache__"))
    text = (bridge / "hosts.py").read_text()
    emptied = re.sub(r"^SERVED_PATHS = \{[^}]*\}", "SERVED_PATHS = {}", text, flags=re.M)
    check(emptied != text, "the bridge's end empties SERVED_PATHS in the copy's hosts.py")
    (bridge / "hosts.py").write_text(emptied)
    done = cf("switch", "--apply", cutover=bridge)
    ours = {r["ref"]: r for r in Cloudflare.rules["zone-vteng"] if str(r.get("ref", "")).startswith("chuggy-cutover-")}
    check(done.returncode == 0 and Cloudflare.writes == [("PUT", RULES)],
          f"the bridge's end writes the rules alone: {Cloudflare.writes} {done.stderr}")
    check(ours.get("chuggy-cutover-auth", {}).get("expression") == '(http.host eq "auth.vteng.io")',
          f"the bridge's end leaves auth.vteng.io's rule no exception: {ours.get('chuggy-cutover-auth')}")
    check(cname("auth.vteng.io") == A, "the bridge's end leaves auth.vteng.io's record on AKS's tunnel")

    # The rules are written first: Cloudflare refusing them leaves every name
    # as it was, a name change pending included.
    Cloudflare.rules["zone-vteng"] = [other_rule]
    next(r for r in Cloudflare.records if r["name"] == hosts.SERVED[-1])["content"] = G
    before = json.dumps(Cloudflare.records)
    Cloudflare.refuse_rules = True
    done = cf("switch", "--apply")
    Cloudflare.refuse_rules = False
    check(done.returncode != 0 and Cloudflare.writes == [("PUT", RULES)]
          and json.dumps(Cloudflare.records) == before,
          f"a refused rule write changes no name: {Cloudflare.writes} {done.stderr}")

    served = next(r for r in Cloudflare.records if r["name"] == hosts.SERVED[0])
    served.update(type="A", content="192.0.2.9")
    before = json.dumps(Cloudflare.records)
    done = cf("switch", "--apply")
    check(done.returncode != 0 and hosts.SERVED[0] in done.stderr and not Cloudflare.writes
          and json.dumps(Cloudflare.records) == before,
          f"a name holding an A record is refused before anything changes: {done.stderr}")
    served.update(type="CNAME", content=A)

    # Once Cloudflare deletes a zone, or the token no longer reaches it, the
    # script stops before any write.
    Cloudflare.zones = {}
    done = cf("switch", "--apply")
    Cloudflare.zones = {"vteng.io": "zone-vteng"}
    check(done.returncode != 0 and "reaches no zone vteng.io" in done.stderr and not Cloudflare.writes,
          f"no zone vteng.io stops the switch before any write: {done.stderr}")

    check(all(a == f"Bearer {TOKEN}" for a in Cloudflare.auth), "every call carries the token")
    check(all(TOKEN not in out for out in printed), "the token is never printed")
    server.shutdown()


# ---------------------------------------------------------------- images ---
def images_cases(env):
    d = WORK / "images"
    (d / "release").mkdir(parents=True)
    w1, w2, w3, g1, r1, a1, z = "1" * 64, "2" * 64, "5" * 64, "3" * 64, "4" * 64, "6" * 64, "0" * 64
    (d / "workloads.json").write_text(json.dumps({"items": [{"spec": {"containers": [
        {"image": f"registry.chuggy.internal/chuggy/api@sha256:{z}"},
        {"env": [{"name": "CHUG_SCHEDULER_OFFERED_IMAGES", "value": json.dumps(
            [{"image": f"registry.chuggy.internal/chuggy/worker-generic@sha256:{g1}"},
             {"image": f"registry.chuggy.internal/chuggy/worker@sha256:{w1}"}])}]}]}}]}))
    (d / "release" / "scheduler.yaml").write_text(
        f"value: registry.chuggy.internal/chuggy/worker-runtime:v3@sha256:{r1}\n"
        f"image: registry.chuggy.internal/chuggy/chat:latest\n")
    (d / "chuggy.sql").write_text(
        f"COPY public.assignment (id, image) FROM stdin;\n1\tregistry.chuggy.internal/chuggy/worker@sha256:{w2}\n"
        f"2\tregistry.chuggy.internal/chuggy/worker@sha256:{w1}\n\\.\n")
    # AKS's newer release offers a worker gtr's does not, and names its own
    # api where its publish put it, in the Container Registry.
    (d / "aks-workloads.json").write_text(json.dumps({"items": [{"spec": {"containers": [
        {"image": f"chuggyprod.azurecr.io/chuggy/api@sha256:{a1}"},
        {"env": [{"name": "CHUG_SCHEDULER_OFFERED_IMAGES", "value": json.dumps(
            [{"image": f"registry.chuggy.internal/chuggy/worker@sha256:{w1}"},
             {"image": f"registry.chuggy.internal/chuggy/worker@sha256:{w3}"}])}]}]}},
        # A workload by tag alone, beside a publish pod's expected one in the
        # same file: each is reported with its own object and field.
        {"kind": "Pod", "metadata": {"namespace": "chuggy-publish", "name": "publish-chuggy-release-x-publish-pod"},
         "spec": {"containers": [{"env": [{"name": "API_IMAGE", "value": "registry.chuggy.internal/chuggy/api"}]}]}},
        {"kind": "Deployment", "metadata": {"namespace": "chuggy", "name": "chuggy-api"},
         "spec": {"template": {"spec": {"containers": [{"image": "registry.chuggy.internal/chuggy/api"}]}}}}]}))
    done = subprocess.run([sys.executable, CUTOVER / "images.py", d / "workloads.json", d / "aks-workloads.json",
                           d / "release", d / "chuggy.sql"], capture_output=True, text=True)
    want = sorted([f"chuggy/worker@sha256:{w1}", f"chuggy/worker@sha256:{w2}", f"chuggy/worker@sha256:{w3}",
                   f"chuggy/worker-generic@sha256:{g1}", f"chuggy/worker-runtime@sha256:{r1}"])
    check(done.returncode == 0 and done.stdout.split() == want, f"images.py lists each image once: {done.stdout}")
    check("chuggy/chat:latest" in done.stderr, "a reference by tag alone is reported")
    check("scheduler.yaml:2\n" in done.stderr, f"a tag-alone reference in a text file names its line: {done.stderr}")
    check("Pod chuggy-publish/publish-chuggy-release-x-publish-pod .spec.containers.0.env.0.value" in done.stderr
          and "Deployment chuggy/chuggy-api .spec.template.spec.containers.0.image" in done.stderr,
          f"each tag-alone reference in a workloads list names its own object and field: {done.stderr}")
    done = subprocess.run([sys.executable, CUTOVER / "images.py", ROOT / "cluster/chuggy"], capture_output=True, text=True)
    check(any(l.startswith("chuggy/worker-generic@sha256:") for l in done.stdout.split()),
          "over cluster/chuggy, worker-generic is listed")
    check(not any(z in l for l in done.stdout.split()), "the placeholder digest is skipped")
    return want


def copy_images_cases(env, images):
    def put(host, image):
        f = STATE / "registry" / host / image.replace("/", "%")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("")

    def has(host, image):
        return (STATE / "registry" / host / image.replace("/", "%")).exists()
    put("acr.example", images[0])
    put("127.0.0.1:5001", images[1])
    put("127.0.0.1:5002", images[2])
    listing = "\n".join(images) + "\n"
    argv = [CUTOVER / "copy-images.sh", "--to", "acr.example", "--from", "127.0.0.1:5001", "--from", "127.0.0.1:5002"]
    done, log = run(env, *argv, stdin=listing)
    check(done.returncode != 0 and not writes(log, ["copy"]), "a copy dry run copies nothing")
    done, log = run(env, *argv, "--apply", stdin=listing)
    check(has("acr.example", images[1]) and has("acr.example", images[2]), "missing images are copied from their source")
    check(f"crane copy 127.0.0.1:5002/{images[2]} acr.example/{images[2]}" in log, "each from the source that has it")
    check(not any(images[0] in l for l in writes(log, ["copy"])), "a present image is left")
    check(done.returncode != 0 and f"missing: {images[3]}" in done.stderr, "an image no source has fails the run")
    put("127.0.0.1:5001", images[3])
    done, _ = run(env, *argv, "--apply", stdin=listing)
    check(done.returncode == 0 and "3 already present, 1 copied" in done.stdout,
          f"a second run copies what is left: {done.stdout}")


# ---------------------------------------------------------------- claims ---
def claims_cases(env):
    src = STATE / "claims" / "gtr" / "chug-gy" / "chug-gy-data"
    dst = STATE / "claims" / "aks" / "chug-gy" / "chug-gy-data"
    (src / "sites" / "a").mkdir(parents=True)
    (src / "empty-dir").mkdir()
    (src / "lost+found").mkdir()
    (src / "sites" / "a" / "index.html").write_text("<p>hello</p>\n")
    (src / "db.sqlite").write_bytes(os.urandom(4096))
    (dst / "lost+found").mkdir(parents=True)
    claims = CUTOVER / "claims.sh"
    stage = WORK / "stage"
    stage.mkdir()
    staged = stage / "chug-gy.chug-gy-data.tar"

    done, log = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--apply")
    check(done.returncode == 2 and not writes(log, ["run", "exec"]), f"a copy without --stage is refused: {done.stderr}")
    done, log = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--stage", stage)
    check(done.returncode == 0 and not writes(log, ["run", "exec"]), f"a claims dry run runs nothing: {done.stderr}")
    pods = STATE / "pods" / "aks.chug-gy.json"
    pods.parent.mkdir(parents=True, exist_ok=True)
    pods.write_text(json.dumps([{"name": "chug-gy-6d9", "claims": ["chug-gy-data"]}]))
    done, log = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--stage", stage, "--apply")
    check(done.returncode != 0 and "chug-gy-6d9" in done.stderr and not writes(log, ["run"]),
          f"a claim a server mounts is refused: {done.stderr}")
    pods.write_text("[]")

    done, log = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--stage", stage, "--apply")
    check(done.returncode == 0, f"claims copy: {done.stdout} {done.stderr}")
    check(not staged.exists(), "the staged tar is deleted once the copy is proven")
    check('"enableServiceLinks":false' in log.replace(" ", ""), "the pods carry no service links")
    check((dst / "sites" / "a" / "index.html").read_text() == "<p>hello</p>\n"
          and (dst / "db.sqlite").read_bytes() == (src / "db.sqlite").read_bytes() and (dst / "empty-dir").is_dir(),
          "every file and directory is copied")
    check("files by sha256, the same on both" in done.stdout, "the copy is proven by sha256")
    check(json.loads((STATE / "pods" / "gtr.chug-gy.json").read_text()) == [] and json.loads(pods.read_text()) == [],
          "both pods are deleted")
    spec = [l for l in log.splitlines() if l.startswith("kubectl --context gtr") and " run " in l]
    check(spec and '"readOnly":true' in spec[0].replace(" ", ""), "the side copied from is mounted read-only")

    done, _ = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--stage", stage, "--apply")
    check(done.returncode != 0 and "not empty" in done.stderr, "a target not empty is refused")
    done, log = run(env, claims, "empty", "aks", "chug-gy", "chug-gy-data", "--apply")
    check(done.returncode == 0 and sorted(p.name for p in dst.iterdir()) == ["lost+found"],
          f"empty leaves lost+found alone: {done.stderr}")
    check(sorted(p.name for p in src.iterdir()) == ["db.sqlite", "empty-dir", "lost+found", "sites"],
          "the source is untouched")

    done, _ = run({**env, "FAKE_CORRUPT": "db.sqlite"}, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data",
                  "--stage", stage, "--apply")
    check(done.returncode != 0 and "differs" in done.stderr, f"a copy that differs fails: {done.stderr}")
    check(staged.exists(), "a copy that failed leaves its staged tar")
    done, _ = run(env, claims, "empty", "aks", "chug-gy", "chug-gy-data", "--apply")
    done, _ = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--stage", stage, "--apply")
    check(done.returncode != 0 and "already there" in done.stderr, f"an earlier copy's staged tar is refused: {done.stderr}")
    staged.unlink()
    def log_after_upload():
        return (STATE / "log").read_text()
    done, _ = run({**env, "FAKE_CUT_LAST": "1"}, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data",
                  "--stage", stage, "--apply")
    check(done.returncode != 0 and "cut short" in done.stderr and not writes(log_after_upload(), ["-xf"]),
          f"a stream that lost its last member, which tar extracts without error, is caught before the upload: {done.stderr}")
    staged.unlink()
    done, log = run(env, claims, "copy", "gtr", "aks", "chug-gy", "chug-gy-data", "--stage", WORK / "no-such", "--apply")
    check(done.returncode != 0 and "not a directory" in done.stderr and not writes(log, ["run"]),
          f"a stage that is no directory is refused before any pod: {done.stderr}")


# ---------------------------------------------------------- trigger-once ---
def trigger_cases(env, kubectl):
    rendered = subprocess.run([kubectl, "kustomize", "--load-restrictor", "LoadRestrictionsNone",
                               ROOT / "cluster/aks/build-system"],
                              capture_output=True, text=True)
    if rendered.returncode:
        check(False, f"render cluster/aks/build-system: {rendered.stderr}")
        return
    import yaml
    docs = [d for d in yaml.safe_load_all(rendered.stdout) if d]
    (STATE / "cronjobs").mkdir(parents=True)
    for doc in docs:
        if doc["kind"] == "CronJob" and doc["metadata"]["namespace"] == "chuggy-triggers":
            (STATE / "cronjobs" / f"{doc['metadata']['name']}.json").write_text(json.dumps(doc))
    script = CUTOVER / "trigger-once.sh"
    for line in ("contract", "chuggy-linux", "chuggy-darwin"):
        done, log = run(env, script, "aks", "publish", line, "--apply")
        check(done.returncode != 0 and "GitHub release" in done.stderr and not writes(log, ["create"]),
              f"publish {line} is refused")
    done, log = run(env, script, "aks", "publish", "release")
    check(done.returncode == 0 and not writes(log, ["create"]), f"a trigger dry run creates nothing: {done.stderr}")
    for kind, line in (("build", "release"), ("publish", "release"), ("publish", "worker")):
        (STATE / "created.json").unlink(missing_ok=True)
        done, log = run(env, script, "aks", kind, line, "--apply")
        check(done.returncode == 0 and (STATE / "created.json").exists(), f"{kind} {line}: {done.stderr}")
        job = json.loads((STATE / "created.json").read_text())
        cronjob = json.loads((STATE / "cronjobs" / f"{kind}-trigger.json").read_text())
        want = json.loads(json.dumps(cronjob["spec"]["jobTemplate"]["spec"]))
        got = json.loads(json.dumps(job["spec"]))
        got_container = got["template"]["spec"]["containers"][0]
        want_container = want["template"]["spec"]["containers"][0]
        env_got = got_container.pop("env")
        command = got_container.pop("command")
        want_container.pop("command")
        check(env_got == want_container.pop("env") + [{"name": "TRIGGER_LINE", "value": line}],
              "the Job's environment is the CronJob's and its line")
        check(got == want, f"{kind} {line}: the Job is the CronJob's own but for its command")
        check(job["metadata"]["namespace"] == "chuggy-triggers", "the Job is in chuggy-triggers")
        # The command, run: triggers.sh is handed that one line.
        stub = WORK / "scripts"
        stub.mkdir(exist_ok=True)
        (stub / "triggers.sh").write_text('cat "$TRIGGERS"\n')
        trig = [e["value"] for e in env_got if e["name"] == "TRIGGERS"][0]
        runs = ROOT / "cluster/aks/build-system/runs" / pathlib.Path(trig).name
        tmp = WORK / "tmp"
        tmp.mkdir(exist_ok=True)
        body = command[2].replace("/tmp/", f"{tmp}/").replace("/scripts/", f"{stub}/")
        out = subprocess.run(["/bin/sh", "-c", body], env={**os.environ, "TRIGGER_LINE": line, "TRIGGERS": str(runs)},
                             capture_output=True, text=True)
        lines = out.stdout.splitlines()
        check(out.returncode == 0 and len(lines) == 1 and lines[0].split()[0] == line,
              f"{kind} {line}: triggers.sh is handed that line alone: {out.stdout} {out.stderr}")
    out = subprocess.run(["/bin/sh", "-c", body], env={**os.environ, "TRIGGER_LINE": "nothing", "TRIGGERS": str(runs)},
                         capture_output=True, text=True)
    check(out.returncode != 0, "a line the file lacks fails the Job")


def flux_kustomizations(kubectl, path):
    import yaml
    rendered = subprocess.run([kubectl, "kustomize", str(ROOT / path)], capture_output=True, text=True)
    check(rendered.returncode == 0, f"kubectl kustomize {path}: {rendered.stderr}")
    return [d for d in yaml.safe_load_all(rendered.stdout) if d and d.get("kind") == "Kustomization"
            and d.get("apiVersion", "").startswith("kustomize.toolkit.fluxcd.io/")]


def gtr_loops(kubectl):
    """Every Flux Kustomization gtr's render declares: cluster/flux's layers,
    and the ones a layer read from this tree declares in turn."""
    names, paths = set(), ["cluster/flux"]
    while paths:
        for k in flux_kustomizations(kubectl, paths.pop()):
            names.add(k["metadata"]["name"])
            ref = k["spec"]["sourceRef"]
            if ref.get("kind") == "GitRepository" and ref.get("name") == "fabric":
                paths.append(k["spec"]["path"].removeprefix("./"))
    return names


def runbook_cases(kubectl):
    # A CronJob suspended by `kubectl patch` stays suspended through a Flux
    # resume, as its manifest does not name spec.suspend.
    text = (CUTOVER / "README.md").read_text()
    sections = dict(re.findall(r"^## (\w+)\n(.*?)(?=^## |\Z)", text, re.M | re.S))
    patch = re.compile(r"kubectl --context (\w+) -n (\S+)\s+patch cronjob (\S+)\s+"
                       r"-p '\{\"spec\":\{\"suspend\":(true|false)\}\}'")
    suspended = {m[:3] for m in patch.findall(sections.get("Freeze", "")) if m[3] == "true"}
    check({c for c, _, _ in suspended} == {"gtr", "aks"},
          "the runbook's Freeze suspends CronJobs on both clusters")
    thaws = {"gtr": "Rollback", "aks": "Switch"}
    for ctx, ns, cronjob in sorted(suspended):
        resumed = {m[:3] for m in patch.findall(sections.get(thaws[ctx], "")) if m[3] == "false"}
        check((ctx, ns, cronjob) in resumed,
              f"the runbook's {thaws[ctx]} unsuspends {ns}/{cronjob} on {ctx}")
        if ctx == "aks":
            verify = sections.get("Verify", "")
            check(f"get cronjob {cronjob}" in verify and "SUSPEND False" in verify,
                  f"the runbook's Verify reads {ns}/{cronjob} back unsuspended on aks")

    # Flux puts back every replica the freeze scales away within its
    # interval, so each loop gtr runs is stopped for the freeze and started
    # again by the thaw. build-system carries the switch commit to gtr and
    # headlamp stores nothing.
    loops = re.compile(r"(?:for layer in ([^;\n]+); do\s+)?flux --context (\w+) (suspend|resume) kustomization"
                       r"(?: (\S+))?")

    def flux(section, ctx, verb):
        named = set()
        for each, c, v, one in loops.findall(sections.get(section, "")):
            if c == ctx and v == verb:
                named |= set(each.split()) if each else {one}
        return named
    declared = gtr_loops(kubectl) - {"build-system", "headlamp"}
    check("sirdocalot" in declared, f"gtr's render declares the sirdocalot loop: {sorted(declared)}")
    frozen, thawed = flux("Freeze", "gtr", "suspend"), flux("Rollback", "gtr", "resume")
    check(declared <= frozen, f"the runbook's Freeze suspends every gtr loop: missing {sorted(declared - frozen)}")
    check(frozen == thawed, f"the runbook's Rollback resumes what its Freeze suspends on gtr: "
          f"{sorted(frozen ^ thawed)}")

    data = sections.get("Data", "")
    lists = re.search(r"^\s*cutover/images\.py (.*)$", data, re.M)
    check(lists and "aks-workloads" in lists.group(1) and "aks-release" in lists.group(1)
          and "gtr-workloads" in lists.group(1),
          "the runbook's images.py reads AKS's workloads and release beside gtr's")


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    STATE.mkdir(parents=True)
    kubectl = shutil.which("kubectl")
    env = tools()
    secrets_cases(env)
    hydra_cases()
    cloudflare_cases()
    images = images_cases(env)
    copy_images_cases(env, images[:4])
    claims_cases(env)
    trigger_cases(env, kubectl)
    runbook_cases(kubectl)
    if FAILURES:
        sys.exit(f"cutover-tools: {len(FAILURES)} failed")
    print("cutover-tools: secrets, clients, images, claims, DNS, triggers and the runbook, held")


main()

#!/usr/bin/env python3
"""Run infra/cloudflare/backup-bucket.sh against a fake Cloudflare, Key Vault
and docker.

    backup-bucket.py <repository root> <bash> <work directory>

The script is run from the tree under the given bash, with stand-ins for
`curl`, `az`, `docker`, `sleep` and the container's `rclone`, written with
this Python as their interpreter and first on PATH. They share one state: two accounts,
Chuggy (whose administrator sees a third account as well, so it is found by
`account_name`) and the company's, each with its tokens, permission groups,
buckets and objects.

THE FAKE API answers as Cloudflare's v4 API does, for the calls the script
makes, and honours a token only from the trace's IPv4 address, which a curl
without `-4` does not send from, before it expires and where its one policy
reaches: an administrator its own accounts' tokens, a Workers R2 Storage
Write token its account's buckets and their lock and lifecycle, which read
back with a key added to each rule. THE FAKE DOCKER runs the image's `sh -c`
with only its `-e` settings in the environment and its standard input, and
refuses an image other than backup.yaml's rclone or a network other than
the host's. THE FAKE RCLONE refuses to run without `--bind 0.0.0.0`, signs
each remote in with its access key ID and secret key, which must be a
token's ID and the SHA-256 of its value with Item Read or Write on that
bucket, refusing each token with 401 Unauthorized for its first sign-ins
(two unless a case says otherwise), and lists, copies with `--immutable` and
checks the objects, keeping the source's MD5 as metadata as rclone does for a
multipart upload, so that only `check --download` compares bytes. THE FAKE
SLEEP is logged and returns at once.

THE CASES, each from a fresh state:

- `make`: the bucket made in `enam`, both rules equal to the files; one
  token, Workers R2 Storage Write on the company account, from this
  address's /32, expiring in an hour, deleted after; R2 called with that
  token alone. A bucket already there is not made again.
- `make` refused, its token deleted: a lock read back with the prefix
  `postgres/older/`; a lifecycle read back one rule short; a location `WNAM`.
- `copy`: Item Read on the Chuggy account's bucket and Item Write on the
  company's, both deleted; the fake R2 refusing each token for its first two
  sign-ins, as R2 does a new one, and `copy` waiting, with a `sleep`, until
  both buckets list before it copies; `check --one-way --download`; every
  rclone in backup.yaml's image with `--bind 0.0.0.0`; the new bucket's
  `postgres/` the old one's objects, and nothing else.
- `copy` refused, its tokens deleted: a copy whose bytes differ but whose
  size and MD5 metadata do not; an object added to the old bucket after the
  check; R2 never honouring the tokens, so nothing is copied.
- A DELETE refused once: every token deleted, exit 0. Every DELETE of the
  first token refused: the second deleted, exit 1, the first named with its
  ID and `tidy`.
- A token made whose answer is lost: deleted by its name, for `make` and
  for `copy`.
- `tidy` among sixty other tokens in each account: deletes the two named
  `backup-bucket.sh ...`, past the first page, and no other.
- No argument, `copy` with an argument, an unknown word: exit 2, no call.

In every case no token's value, administrator's value or secret key is in
what the script prints, in a curl, docker or rclone argument or in a file
under $XDG_RUNTIME_DIR while it runs; every curl has `-4` and `--max-time`;
every request body is in the work directory, mode 700, or is a rules file;
and the work directory is gone at the end.

WHAT IT CANNOT SHOW: that Cloudflare's API, R2 and rclone answer as these
stand-ins do (the shapes are the API's documented ones, and nothing here
sends a request); that a real token reaches what its policy names; that the
rclone image's `sh` reads its standard input as bash does here.

Exit 0 clean, 1 on a failure.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
BASH = sys.argv[2]
WORK = Path(sys.argv[3]).resolve()
SCRIPT = ROOT / "infra/cloudflare/backup-bucket.sh"
RULES = ROOT / "cluster/aks/postgres-backup/r2"
BUCKET = "chuggy-postgres-backups"
IP = "203.0.113.7"
CHUGGY = "c" * 31 + "1"
COMPANY = "d" * 31 + "2"
PERSONAL = "e" * 31 + "3"
ADMIN_CHUGGY = "admin-chuggy-value-5b1f0e"
ADMIN_COMPANY = "admin-company-value-9a7c3d"
GROUPS = [
    {"id": "g-storage-write", "name": "Workers R2 Storage Write", "scopes": ["com.cloudflare.api.account"]},
    {"id": "g-storage-read", "name": "Workers R2 Storage Read", "scopes": ["com.cloudflare.api.account"]},
    {"id": "g-item-read", "name": "Workers R2 Storage Bucket Item Read", "scopes": ["com.cloudflare.edge.r2.bucket"]},
    {"id": "g-item-write", "name": "Workers R2 Storage Bucket Item Write", "scopes": ["com.cloudflare.edge.r2.bucket"]},
]
IMAGES = set(re.findall(r"image:\s*(rclone/rclone\S+)", (ROOT / "cluster/aks/postgres-backup/backup.yaml").read_text()))
assert len(IMAGES) == 1, IMAGES
IMAGE = IMAGES.pop()

FAKE = r'''#!PYTHON
import datetime
import fcntl
import hashlib
import ipaddress
import json
import os
import subprocess
import sys
import urllib.parse

PROGRAM = os.path.basename(sys.argv[0])
STATE = os.environ["FAKE_STATE"]


class State:
    def __enter__(self):
        self.lock = open(STATE + ".lock", "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        with open(STATE) as f:
            self.data = json.load(f)
        return self.data

    def __exit__(self, *_):
        with open(STATE, "w") as f:
            json.dump(self.data, f)
        self.lock.close()


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def secrets(state):
    values = list(state["admins"])
    for account in state["accounts"].values():
        for token in account["tokens"] + account["deleted"]:
            values += [token["value"], sha(token["value"])]
    return values


def watch(state):
    """Every file under $XDG_RUNTIME_DIR holding a secret, and every
    directory there not mode 700."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime or not os.path.isdir(runtime):
        return
    known = secrets(state)
    for top, dirs, files in os.walk(runtime):
        for d in dirs:
            mode = os.stat(os.path.join(top, d)).st_mode & 0o777
            if mode != 0o700:
                state["leaks"].append(f"{os.path.join(top, d)} is mode {mode:o}")
        for name in files:
            path = os.path.join(top, name)
            text = open(path, "rb").read().decode(errors="replace")
            if any(value in text for value in known):
                state["leaks"].append(f"{path} holds a secret")


def admitted(token, ip):
    if ip is None:
        return False
    when = datetime.datetime.strptime(token["expires_on"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    if when <= datetime.datetime.now(datetime.timezone.utc):
        return False
    ranges = token.get("condition", {}).get("request_ip", {}).get("in", [])
    address = ipaddress.ip_address(ip)
    return any(address in ipaddress.ip_network(r) for r in ranges)


def reaches(token, group, resource):
    return any(
        policy["effect"] == "allow" and group in [g["id"] for g in policy["permission_groups"]]
        and resource in policy["resources"]
        for policy in token["policies"]
    )


def out(result=None, info=None):
    answer = {"success": True, "errors": [], "messages": [], "result": result}
    if info:
        answer["result_info"] = info
    print(json.dumps(answer))
    sys.exit(0)


def fail(code, message):
    print(json.dumps({"success": False, "errors": [{"code": code, "message": message}], "messages": [], "result": None}))
    sys.exit(0)


def curl(state):
    args = sys.argv[1:]
    state["log"].append({"program": "curl", "argv": args})
    v4 = False
    method = "GET"
    headers = []
    data = None
    get = False
    encoded = []
    url = None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-sS":
            pass
        elif a == "-4":
            v4 = True
        elif a in ("--max-time", "-H", "-X", "--data-binary", "--data-urlencode"):
            value = args[i + 1]
            i += 1
            if a == "-H":
                if value == "@-":
                    headers += sys.stdin.read().splitlines()
                else:
                    headers.append(value)
            elif a == "-X":
                method = value
            elif a == "--data-binary":
                assert value.startswith("@"), value
                state["bodies"].append(value[1:])
                data = json.load(open(value[1:]))
            elif a == "--data-urlencode":
                encoded.append(value)
        elif a == "--get":
            get = True
        elif a.startswith("https://") and url is None:
            url = a
        else:
            print(f"fake curl: unexpected argument {a}", file=sys.stderr)
            sys.exit(2)
        i += 1
    ip = state["ip"] if v4 else "2001:db8::7"
    if url == "https://cloudflare.com/cdn-cgi/trace":
        print(f"fl=1\nh=cloudflare.com\nip={ip}\nts=0\nvisit_scheme=https")
        sys.exit(0)
    base = "https://api.cloudflare.com/client/v4"
    assert url.startswith(base + "/"), url
    parsed = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parsed.query))
    if get:
        for pair in encoded:
            key, _, value = pair.partition("=")
            query[key] = value
    path = parsed.path[len("/client/v4"):].strip("/").split("/")
    bearer = [h.split("Bearer ", 1)[1] for h in headers if h.startswith("Authorization: Bearer ")]
    if len(bearer) != 1:
        fail(10000, "no authorization")
    value = bearer[0]
    knobs = state["knobs"]

    seen = state["admins"].get(value)
    if seen is not None and not v4:
        fail(9109, "the address is not admitted")
    if path == ["accounts"]:
        if seen is None:
            fail(9109, "not an administrator")
        out([{"id": a, "name": state["accounts"][a]["name"]} for a in seen],
            {"page": 1, "per_page": 50, "count": len(seen), "total_count": len(seen), "total_pages": 1})
    assert path[0] == "accounts", path
    account_id = path[1]
    account = state["accounts"].get(account_id)
    if account is None:
        fail(7003, "no such account")
    rest = path[2:]

    if rest == ["tokens", "verify"]:
        for token in account["tokens"]:
            if token["value"] == value and admitted(token, ip):
                out({"id": token["id"], "status": "active"})
        fail(1000, "invalid token")

    if rest[:1] == ["tokens"]:
        if seen is None or account_id not in seen:
            fail(9109, "not this account's administrator")
        if rest == ["tokens", "permission_groups"]:
            out([g for g in state["groups"]
                 if query.get("name", g["name"]) == g["name"] and query.get("scope", g["scopes"][0]) in g["scopes"]])
        if rest == ["tokens"] and method == "POST":
            state["counter"] += 1
            n = state["counter"]
            token = {
                "id": f"{n:032x}", "value": f"token-value-{n}-{os.urandom(6).hex()}",
                "name": data["name"], "expires_on": data["expires_on"],
                "condition": data["condition"], "policies": data["policies"],
                "account": account_id, "status": "active",
            }
            account["tokens"].append(token)
            state["made"].append(token)
            if knobs.get("lose") and knobs["lose"] in data["name"]:
                state["lost"].append(token["id"])
                knobs["lose"] = None
                print("curl: (28) Operation timed out", file=sys.stderr)
                sys.exit(28)
            out(token)
        if rest == ["tokens"] and method == "GET":
            per = min(int(query.get("per_page", 20)), 50)
            page = int(query.get("page", 1))
            tokens = account["tokens"]
            pages = max(1, -(-len(tokens) // per))
            chunk = tokens[(page - 1) * per: page * per]
            out([{k: t[k] for k in ("id", "name", "status", "expires_on")} for t in chunk],
                {"page": page, "per_page": per, "count": len(chunk), "total_count": len(tokens), "total_pages": pages})
        if len(rest) == 2 and method == "DELETE":
            state["deletes"].append(rest[1])
            if knobs.get("refuse_delete_once"):
                knobs["refuse_delete_once"] = False
                fail(1001, "refused once")
            if knobs.get("refuse_first") and state["made"] and rest[1] == state["made"][0]["id"]:
                fail(1001, "refused always")
            for token in account["tokens"]:
                if token["id"] == rest[1]:
                    account["tokens"].remove(token)
                    account["deleted"].append(token)
                    out({"id": rest[1]})
            fail(1003, "no such token")
        fail(7000, f"no route {method} {path}")

    if rest[:2] == ["r2", "buckets"]:
        tokens = [t for t in account["tokens"] if t["value"] == value]
        if not tokens or not admitted(tokens[0], ip) or not reaches(
                tokens[0], "g-storage-write", f"com.cloudflare.api.account.{account_id}"):
            fail(10000, "authentication error")
        state["r2_tokens"].append(tokens[0]["id"])
        buckets = account["buckets"]
        rest = rest[2:]
        if not rest and method == "GET":
            found = [{"name": n, "location": b["location"]} for n, b in buckets.items()
                     if query.get("name_contains", "") in n]
            out({"buckets": found})
        if not rest and method == "POST":
            state["bucket_posts"] += 1
            if data["name"] in buckets:
                fail(10004, "the bucket exists")
            buckets[data["name"]] = {
                "location": knobs.get("location") or data["locationHint"].upper(),
                "lock": None, "lifecycle": None, "objects": {},
            }
            out({"name": data["name"]})
        bucket = buckets.get(rest[0])
        if bucket is None:
            fail(10006, "no such bucket")
        if len(rest) == 1 and method == "GET":
            out({"name": rest[0], "location": bucket["location"], "creation_date": "2026-12-21T00:00:00Z"})
        if len(rest) == 2 and rest[1] in ("lock", "lifecycle"):
            if method == "PUT":
                bucket[rest[1]] = data["rules"]
                out({})
            rules = json.loads(json.dumps(bucket[rest[1]] or []))
            for rule in rules:
                rule["addedByR2"] = True
            if rest[1] == "lock" and knobs.get("lock_prefix"):
                rules[0]["prefix"] = knobs["lock_prefix"]
            if rest[1] == "lifecycle" and knobs.get("lifecycle_short"):
                rules = rules[:-1]
            out({"rules": rules})
    fail(7000, f"no route {method} {path}")


def az(state):
    state["log"].append({"program": "az", "argv": sys.argv[1:]})
    a = sys.argv[1:]
    expected = ["keyvault", "secret", "show", "--vault-name", "chuggy-production-kv", "--name"]
    if a[:6] != expected or a[7:] != ["--query", "value", "--output", "tsv"]:
        print(f"fake az: unexpected {a}", file=sys.stderr)
        sys.exit(2)
    values = {"cloudflare-token-admin": state["admin_chuggy"], "cloudflare-token-admin-company": state["admin_company"]}
    if a[6] not in values:
        print(f"fake az: no secret {a[6]}", file=sys.stderr)
        sys.exit(3)
    print(values[a[6]])


def docker(state):
    a = sys.argv[1:]
    state["log"].append({"program": "docker", "argv": a})
    assert a[0] == "run", a
    i = 1
    env = {}
    flags = set()
    entrypoint = None
    network = None
    while a[i].startswith("-"):
        if a[i] in ("--rm", "-i"):
            flags.add(a[i])
        elif a[i] == "--network":
            network = a[i + 1]
            i += 1
        elif a[i] == "-e":
            key, _, value = a[i + 1].partition("=")
            env[key] = value
            i += 1
        elif a[i] == "--entrypoint":
            entrypoint = a[i + 1]
            i += 1
        else:
            return f"fake docker: unexpected {a[i]}"
        i += 1
    image = a[i]
    command = a[i + 1:]
    if image != state["image"]:
        return f"fake docker: image {image} is not backup.yaml's"
    if network != "host" or flags != {"--rm", "-i"} or entrypoint != "sh":
        return f"fake docker: run with {network}, {flags}, {entrypoint}"
    env.update({"PATH": os.environ["FAKE_BIN"], "FAKE_STATE": STATE, "FAKE_BIN": os.environ["FAKE_BIN"]})
    return [os.environ["FAKE_BASH"], *command], env


class Remote:
    def __init__(self, state, spec, write):
        name, _, path = spec.partition(":")
        self.bucket, _, self.prefix = path.partition("/")
        get = lambda key: os.environ.get(f"RCLONE_CONFIG_{name.upper()}_{key}")
        if get("TYPE") != "s3" or get("PROVIDER") != "Cloudflare" or get("NO_CHECK_BUCKET") != "true":
            raise SystemExit(f"fake rclone: remote {name} is not set as R2 with no bucket check")
        endpoint = get("ENDPOINT") or ""
        account_id = endpoint.removeprefix("https://").removesuffix(".r2.cloudflarestorage.com")
        account = state["accounts"].get(account_id)
        if account is None or endpoint != f"https://{account_id}.r2.cloudflarestorage.com":
            raise SystemExit(f"fake rclone: no account at {endpoint}")
        key_id = get("ACCESS_KEY_ID") or ""
        signins = state.setdefault("signins", {})
        signins[key_id] = signins.get(key_id, 0) + 1
        if signins[key_id] <= state["knobs"].get("r2_lag", 2):
            raise SystemExit(f"fake rclone: {name}: 401 Unauthorized")
        tokens = [t for t in account["tokens"] if t["id"] == key_id]
        resource = f"com.cloudflare.edge.r2.bucket.{account_id}_default_{self.bucket}"
        groups = ["g-item-write"] if write else ["g-item-read", "g-item-write"]
        if (not tokens or sha(tokens[0]["value"]) != get("SECRET_ACCESS_KEY")
                or not admitted(tokens[0], state["ip"])
                or not any(reaches(tokens[0], g, resource) for g in groups)):
            raise SystemExit(f"fake rclone: {name}: 403 Forbidden")
        if self.bucket not in account["buckets"]:
            raise SystemExit(f"fake rclone: {name}: no bucket {self.bucket}")
        self.objects = account["buckets"][self.bucket]["objects"]

    def files(self):
        return {k[len(self.prefix):]: v for k, v in self.objects.items() if k.startswith(self.prefix)}


def rclone(state):
    a = sys.argv[1:]
    state["log"].append({"program": "rclone", "argv": a})
    if a[:2] != ["--bind", "0.0.0.0"]:
        raise SystemExit("fake rclone: no --bind 0.0.0.0, so it went over IPv6, which no token admits")
    a = a[2:]
    flags = [x for x in a if x.startswith("-")]
    words = [x for x in a if not x.startswith("-")]
    command, remotes = words[0], words[1:]
    knobs = state["knobs"]
    if command == "lsf":
        if sorted(flags) != sorted(["-R", "--files-only", "--format"]) or remotes[0] != "ps":
            raise SystemExit(f"fake rclone: lsf {a}")
        source = Remote(state, remotes[1], False)
        for key, obj in sorted(source.files().items()):
            print(f"{key};{len(obj['data'])}")
        return
    if command == "copy":
        if flags != ["--immutable"]:
            raise SystemExit(f"fake rclone: copy {a}")
        source, target = Remote(state, remotes[0], False), Remote(state, remotes[1], True)
        for key, obj in sorted(source.files().items()):
            there = target.objects.get(target.prefix + key)
            if there is not None and there["data"] != obj["data"]:
                raise SystemExit(f"fake rclone: {key} exists and differs: --immutable refuses it")
            data = obj["data"]
            if knobs.get("corrupt"):
                knobs["corrupt"] = False
                data = ("x" if data[0] != "x" else "y") + data[1:]
            target.objects[target.prefix + key] = {"data": data, "md5": obj["md5"]}
        return
    if command == "check":
        if sorted(flags) not in (sorted(["--one-way", "--download"]), ["--one-way"]):
            raise SystemExit(f"fake rclone: check {a}")
        source, target = Remote(state, remotes[0], False), Remote(state, remotes[1], False)
        bad = []
        for key, obj in source.files().items():
            there = target.objects.get(target.prefix + key)
            if there is None:
                bad.append(key)
            elif "--download" in flags:
                bad += [key] if there["data"] != obj["data"] else []
            elif (len(there["data"]), there["md5"]) != (len(obj["data"]), obj["md5"]):
                bad.append(key)
        if bad:
            raise SystemExit(f"fake rclone: {len(bad)} differences found: {bad}")
        if knobs.get("add_after_check"):
            knobs["add_after_check"] = False
            source.objects[source.prefix + "late.tar.age"] = {"data": "late", "md5": hashlib.md5(b"late").hexdigest()}
        return
    raise SystemExit(f"fake rclone: unknown command {command}")


run = None
with State() as state:
    watch(state)
    if PROGRAM == "curl":
        try:
            curl(state)
        except SystemExit as stop:
            code = stop.code
        else:
            code = 0
    elif PROGRAM == "az":
        az(state)
        code = 0
    elif PROGRAM == "docker":
        run = docker(state)
        code = 0
    elif PROGRAM == "sleep":
        state["log"].append({"program": "sleep", "argv": sys.argv[1:]})
        code = 0
    elif PROGRAM == "rclone":
        try:
            rclone(state)
            code = 0
        except SystemExit as stop:
            code = stop.code
    else:
        raise SystemExit(f"fake: unknown program {PROGRAM}")
if isinstance(code, str):
    print(code, file=sys.stderr)
    sys.exit(1)
if isinstance(run, str):
    print(run, file=sys.stderr)
    sys.exit(1)
if run is not None:
    sys.exit(subprocess.run(run[0], env=run[1]).returncode)
sys.exit(code or 0)
'''

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)
    return condition


def obj(data):
    return {"data": data, "md5": hashlib.md5(data.encode()).hexdigest()}


def fresh(name):
    case = WORK / name
    case.mkdir()
    bin_ = case / "bin"
    bin_.mkdir()
    text = FAKE.replace("#!PYTHON", f"#!{sys.executable} -I", 1)
    for program in ("curl", "az", "docker", "rclone", "sleep"):
        (bin_ / program).write_text(text)
        (bin_ / program).chmod(0o755)
    (case / "runtime").mkdir(mode=0o700)
    state = {
        "ip": IP, "image": IMAGE, "counter": 0, "knobs": {},
        "admin_chuggy": ADMIN_CHUGGY, "admin_company": ADMIN_COMPANY,
        "admins": {ADMIN_CHUGGY: [PERSONAL, CHUGGY], ADMIN_COMPANY: [COMPANY]},
        "groups": GROUPS,
        "accounts": {
            CHUGGY: {"name": "Chuggy", "tokens": [], "deleted": [], "buckets": {BUCKET: {
                "location": "ENAM", "lock": None, "lifecycle": None, "objects": {
                    "postgres/chuggy-20261212T030000Z.tar.age": obj("a test copy " * 30),
                    "postgres/chuggy-20261219T030000Z.tar.age": obj("the first real copy " * 50),
                    "postgres/chuggy-20261220T030000Z.tar.age": obj("the second real copy " * 50),
                    "elsewhere/not-a-backup": obj("not under postgres/"),
                }}}},
            COMPANY: {"name": "Company", "tokens": [], "deleted": [], "buckets": {}},
            PERSONAL: {"name": "Personal", "tokens": [], "deleted": [], "buckets": {}},
        },
        "log": [], "bodies": [], "leaks": [], "made": [], "lost": [], "deletes": [],
        "r2_tokens": [], "bucket_posts": 0,
    }
    return case, state


def run(case, state, *args):
    path = case / "state.json"
    path.write_text(json.dumps(state))
    env = {
        "PATH": f"{case / 'bin'}:{os.environ['PATH']}",
        "FAKE_STATE": str(path), "FAKE_BIN": str(case / "bin"), "FAKE_BASH": BASH,
        "XDG_RUNTIME_DIR": str(case / "runtime"), "HOME": str(case),
        "LANG": "C.UTF-8",
    }
    done = subprocess.run([BASH, str(SCRIPT), *args], env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=300)
    after = json.loads(path.read_text())
    printed = done.stdout + done.stderr
    name = case.name
    known = [ADMIN_CHUGGY, ADMIN_COMPANY]
    for account in after["accounts"].values():
        for token in account["tokens"] + account["deleted"]:
            known += [token["value"], hashlib.sha256(token["value"].encode()).hexdigest()]
    for value in known:
        check(value not in printed, f"{name}: a secret is in what the script printed")
        for entry in after["log"]:
            check(all(value not in a for a in entry["argv"]),
                  f"{name}: a secret is in an argument to {entry['program']}")
    for entry in after["log"]:
        if entry["program"] == "curl":
            check("-4" in entry["argv"] and "--max-time" in entry["argv"],
                  f"{name}: a curl without -4 and --max-time: {entry['argv']}")
    check(not after["leaks"], f"{name}: {after['leaks']}")
    runtime = case / "runtime"
    for body in after["bodies"]:
        check(Path(body).parent.parent == runtime or Path(body) in (RULES / "lock.json", RULES / "lifecycle.json"),
              f"{name}: a request body outside the work directory: {body}")
    check(not any(runtime.iterdir()), f"{name}: the work directory is left: {list(runtime.iterdir())}")
    return done, after


def ours(after, account=None):
    """The script's tokens left, in one account or all."""
    return [t for a, v in after["accounts"].items() if account in (None, a)
            for t in v["tokens"] if t["name"].startswith("backup-bucket.sh ")]


def file_rules(name):
    return json.loads((RULES / name).read_text())["rules"]


def a_token(name, token, account, group, resource):
    check(token["account"] == account, f"{name}: token {token['name']} in the wrong account")
    check(re.fullmatch(r"backup-bucket\.sh [a-z]+ \d{8}T\d{6}Z-\d+", token["name"]),
          f"{name}: token named {token['name']}")
    check(token["condition"] == {"request_ip": {"in": [f"{IP}/32"]}},
          f"{name}: token admits {token['condition']}")
    check(token["policies"] == [{"effect": "allow", "permission_groups": [{"id": group}],
                                 "resources": {resource: "*"}}],
          f"{name}: token's policies are {token['policies']}")
    expires = datetime.datetime.strptime(token["expires_on"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.timezone.utc)
    left = expires - datetime.datetime.now(datetime.timezone.utc)
    check(datetime.timedelta(minutes=55) < left <= datetime.timedelta(hours=1),
          f"{name}: token expires {token['expires_on']}")


def expect(name, done, code):
    return check(done.returncode == code,
                 f"{name}: exit {done.returncode}, not {code}\n{done.stdout}{done.stderr}")


# make
case, state = fresh("make")
done, after = run(case, state, "make")
expect("make", done, 0)
made = after["made"]
check(len(made) == 1, f"make: {len(made)} tokens made")
if made:
    a_token("make", made[0], COMPANY, "g-storage-write", f"com.cloudflare.api.account.{COMPANY}")
    check(set(after["r2_tokens"]) == {made[0]["id"]}, "make: R2 called with another token")
check(not ours(after), "make: a token is left")
bucket = after["accounts"][COMPANY]["buckets"].get(BUCKET)
if check(bucket is not None, "make: no bucket made"):
    check(bucket["location"].lower() == "enam", f"make: bucket in {bucket['location']}")
    check(bucket["lock"] == file_rules("lock.json"), "make: the lock is not its file's")
    check(bucket["lifecycle"] == file_rules("lifecycle.json"), "make: the lifecycle is not its file's")
check(after["bucket_posts"] == 1, f"make: {after['bucket_posts']} buckets made")

case, state = fresh("make-existing")
state["accounts"][COMPANY]["buckets"][BUCKET] = {"location": "ENAM", "lock": None, "lifecycle": None, "objects": {}}
done, after = run(case, state, "make")
expect("make-existing", done, 0)
check(after["bucket_posts"] == 0, "make-existing: the bucket was made again")
bucket = after["accounts"][COMPANY]["buckets"][BUCKET]
check(bucket["lock"] == file_rules("lock.json") and bucket["lifecycle"] == file_rules("lifecycle.json"),
      "make-existing: the rules are not their files'")
check(not ours(after), "make-existing: a token is left")

for name, knobs in (
    ("make-lock-prefix", {"lock_prefix": "postgres/older/"}),
    ("make-lifecycle-short", {"lifecycle_short": True}),
    ("make-wnam", {"location": "WNAM"}),
):
    case, state = fresh(name)
    state["knobs"] = knobs
    done, after = run(case, state, "make")
    expect(name, done, 1)
    check(len(after["made"]) == 1 and not ours(after), f"{name}: its token is not deleted")

# copy
case, state = fresh("copy")
state["accounts"][COMPANY]["buckets"][BUCKET] = {"location": "ENAM", "lock": None, "lifecycle": None, "objects": {}}
done, after = run(case, state, "copy")
expect("copy", done, 0)
made = after["made"]
if check(len(made) == 2, f"copy: {len(made)} tokens made"):
    by_account = {t["account"]: t for t in made}
    check(set(by_account) == {CHUGGY, COMPANY}, "copy: the tokens are not one in each account")
    if CHUGGY in by_account and COMPANY in by_account:
        a_token("copy", by_account[CHUGGY], CHUGGY, "g-item-read",
                f"com.cloudflare.edge.r2.bucket.{CHUGGY}_default_{BUCKET}")
        a_token("copy", by_account[COMPANY], COMPANY, "g-item-write",
                f"com.cloudflare.edge.r2.bucket.{COMPANY}_default_{BUCKET}")
check(not ours(after), "copy: a token is left")
rclones = [e["argv"] for e in after["log"] if e["program"] == "rclone"]
dockers = [e["argv"] for e in after["log"] if e["program"] == "docker"]
check(rclones and len(rclones) == len(dockers), "copy: rclone not run once a container")
check(all(d[d.index("--entrypoint") + 2] == IMAGE for d in dockers if "--entrypoint" in d),
      "copy: rclone in another image")
check(all(r[:2] == ["--bind", "0.0.0.0"] for r in rclones), "copy: an rclone without --bind 0.0.0.0")
check(any("check" in r and "--one-way" in r and "--download" in r for r in rclones),
      "copy: no check --one-way --download")


def first(predicate):
    return next((i for i, e in enumerate(after["log"]) if e["program"] == "rclone" and predicate(e["argv"])),
                len(after["log"]))


first_copy = first(lambda r: "copy" in r)
for remote in ("old:", "new:"):
    check(first(lambda r: "lsf" in r and any(x.startswith(remote) for x in r)) < first_copy,
          f"copy: no lsf of {remote} before the first copy")
check(any(e["program"] == "sleep" for e in after["log"]), "copy: it did not wait")
old = after["accounts"][CHUGGY]["buckets"][BUCKET]["objects"]
new = after["accounts"][COMPANY]["buckets"].get(BUCKET, {}).get("objects", {})
check({k: v["data"] for k, v in new.items()} == {k: v["data"] for k, v in old.items() if k.startswith("postgres/")},
      "copy: the new bucket is not the old one's postgres/")

for name, knobs in (("copy-differs", {"corrupt": True}), ("copy-added", {"add_after_check": True})):
    case, state = fresh(name)
    state["accounts"][COMPANY]["buckets"][BUCKET] = {"location": "ENAM", "lock": None, "lifecycle": None, "objects": {}}
    state["knobs"] = knobs
    done, after = run(case, state, "copy")
    expect(name, done, 1)
    check(len(after["made"]) == 2 and not ours(after), f"{name}: its tokens are not deleted")


def copy_case(name, knobs):
    case, state = fresh(name)
    state["accounts"][COMPANY]["buckets"][BUCKET] = {"location": "ENAM", "lock": None, "lifecycle": None, "objects": {}}
    state["knobs"] = knobs
    return run(case, state, "copy")


done, after = copy_case("copy-r2-never", {"r2_lag": 1000})
expect("copy-r2-never", done, 1)
check(len(after["made"]) == 2 and not ours(after), "copy-r2-never: its tokens are not deleted")
check(not any(e["program"] == "rclone" and "copy" in e["argv"] for e in after["log"]),
      "copy-r2-never: it copied")
check("R2 did not honour" in done.stderr, f"copy-r2-never: not refused for R2\n{done.stderr}")

done, after = copy_case("delete-refused-once", {"refuse_delete_once": True})
expect("delete-refused-once", done, 0)
check(len(after["made"]) == 2 and not ours(after), "delete-refused-once: a token is left")

done, after = copy_case("delete-refused-always", {"refuse_first": True})
expect("delete-refused-always", done, 1)
if check(len(after["made"]) == 2, "delete-refused-always: not two tokens made"):
    first, second = after["made"]
    check([t["id"] for t in ours(after)] == [first["id"]], "delete-refused-always: not the first alone left")
    check(first["id"] in done.stderr and "tidy" in done.stderr,
          f"delete-refused-always: the first is not named with tidy\n{done.stderr}")

for name, command, lose in (("lost-make", "make", "make"), ("lost-copy", "copy", "write")):
    case, state = fresh(name)
    state["accounts"][COMPANY]["buckets"][BUCKET] = {"location": "ENAM", "lock": None, "lifecycle": None, "objects": {}}
    state["knobs"] = {"lose": lose}
    done, after = run(case, state, command)
    expect(name, done, 1)
    check(len(after["lost"]) == 1, f"{name}: no answer was lost")
    check(not ours(after), f"{name}: the token whose answer was lost is left")

# tidy
case, state = fresh("tidy")
others = []
for account in (CHUGGY, COMPANY):
    tokens = state["accounts"][account]["tokens"]
    for n in range(60):
        name = ["chuggy-reader", "backup-bucket.shx", "xbackup-bucket.sh make", "other"][n % 4] + f" {n}"
        tokens.append({"id": f"{account[:4]}{n:028x}", "value": f"other-{account[:4]}-{n}", "name": name,
                       "expires_on": "2030-01-01T00:00:00Z", "condition": {}, "policies": [],
                       "account": account, "status": "active"})
    tokens.append({"id": f"{account[:4]}{'f' * 28}", "value": f"left-{account[:4]}",
                   "name": "backup-bucket.sh write 20261220T000000Z-42", "expires_on": "2030-01-01T00:00:00Z",
                   "condition": {}, "policies": [], "account": account, "status": "active"})
    others.append({t["id"] for t in tokens[:-1]})
done, after = run(case, state, "tidy")
expect("tidy", done, 0)
check(not ours(after), "tidy: a backup-bucket.sh token is left")
for account, kept in zip((CHUGGY, COMPANY), others):
    check(kept <= {t["id"] for t in after["accounts"][account]["tokens"]}, "tidy: it deleted another token")

for args in ([], ["copy", "extra"], ["frobnicate"]):
    case, state = fresh("usage-" + ("-".join(args) or "none"))
    done, after = run(case, state, *args)
    expect(case.name, done, 2)
    check(not after["log"], f"{case.name}: a call was made: {after['log']}")

check(not re.search(r"[0-9a-f]{32}", SCRIPT.read_text()), "the script holds an account ID")

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print("backup-bucket.sh: every case as expected")

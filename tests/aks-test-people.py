#!/usr/bin/env python3
"""Refuse a job for the four test people at Kratos that may do more than keep
them, read off what `kubectl kustomize` renders of the AKS layers, and then run
its script against Kratos itself and a stand-in API server.

    aks-test-people.py <repository root> <kratos>

openssl and kubectl are found on PATH, and libcrypt.so.1 by the loader. KRATOS
is the binary of the image the render pins, IMAGE below.

ITS KEEPING. The CronJob `kratos-test-people` is `hydra-client-chug`'s but for
its label, its account and that account's token, its ConfigMap and its container's
name and command, so it has the same schedule and hardening, no variable, and no
volume it can write to. Its script is the file under cluster/aks/ory/, starts
no program and reads no environment.

ITS RIGHTS, over every AKS layer. Its account is bound to one Role, in `chug`,
that gets the Secret `chug-test-people` and creates Secrets, and to nothing
else, itself or by a group it is in, but Tekton's for every account, which
reads its version. The admission policy holds that account's writes of Secrets
to creating that name, there, Opaque, with `people.json` alone;
tests/aks-admission-policies.py runs it. No other pod runs as the account. No
policy isolates its pod for egress, and `ory`'s admit it to Kratos's admin port.

ITS SCRIPT, RUN. Each of CASES has a Kratos of its own, on the configuration the
AKS render mounts and the variables it sets, over SQLite, but that the cost of a
hash is the least Kratos takes in all but the first; and reaches its admin port by a relay that writes down what is asked. The relay and the API server
stop answering together, once a write numbered by the case is done, which is a
run stopped before it learns of that write.
  - From nothing it makes the four accounts, then the Secret. Run again it writes
    nothing, and a session opened between lasts. With the Secret deleted it
    writes another, with each id as it was and no password that was.
  - Stopped after each write of either, or of making a deleted account, the next
    run ends as it would have, and leaves a Secret that was made as it is.
  - A deleted account is made again with the Secret's password; that run and the
    next exit 1, naming the person and the Secret to delete, which is unchanged.
  - A password, a state or an address changed at Kratos is put back, with no
    write to another of the four and with the metadata kept.
  - A Secret another run made meanwhile is followed.
  - An account found by one of the addresses whose trait is not that address, and
    a password under a hash the script cannot check, exit 1 and are not written.
  - Any other answer of the API server, a Secret this would not have written, or a
    certificate `ca.crt` does not sign, exits 1 with Kratos asked nothing. Kratos
    refusing exits 1 with no Secret made.
Wherever it exits 0, the Secret is Opaque and holds the four, each with a
password of its own, by which it signs in at Kratos's public API, and
/sessions/whoami answers with the Secret's id and a verified address. No account
has metadata or another credential, and no mail is queued. Throughout, other
people's accounts are byte for byte as they were, and their session answers. No
password, hash or token is in what the script prints, in a path or a header it
sends Kratos, or in Kratos's log.

EACH CHECK IS SHOWN FAILING: the render and the script must pass, and each
broken copy of either must be refused, the script's by the case named for it.

WHAT THIS CANNOT SEE: the API server itself, Kratos over Postgres, and the
pinned python image, whose libcrypt the job loads.
"""

import ast
import base64
import copy
import importlib.util
import json
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT, KRATOS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
NAMESPACE, NAME, SIBLING = "ory", "kratos-test-people", "hydra-client-chug"
HOME, SECRET, KEY = "chug", "chug-test-people", "people.json"
POLICY = "kratos-test-people-creates-its-secret"
MOUNT, SCRIPT = "/opt/test-people", "test-people.py"
IMAGE = "oryd/kratos:v26.2.0@sha256:2a13bb8d362c7a7ae33bd7c0f5168aee46921f15c916a06346db91c06dc76643"
COMMAND = [
    "python3", "-I", f"{MOUNT}/{SCRIPT}", "http://kratos-admin.ory.svc.cluster.local:4434",
    "https://kubernetes.default.svc", "/var/run/secrets/kubernetes.io/serviceaccount",
]
IMPORTS = {
    "base64", "ctypes", "hmac", "json", "re", "secrets", "ssl", "sys", "pathlib",
    "urllib.error", "urllib.parse", "urllib.request",
}
PEOPLE = ["owner-one@test.invalid", "member-one@test.invalid", "owner-two@test.invalid", "nobody@test.invalid"]
SUBJECT = {"kind": "ServiceAccount", "name": NAME, "namespace": NAMESPACE}
GROUPS = {"system:authenticated", "system:serviceaccounts", f"system:serviceaccounts:{NAMESPACE}"}
# Tekton's release lets every account read its version, one ConfigMap.
EVERYONES = ("RoleBinding", "tekton-pipelines", "Role", "tekton-pipelines-info")
RULES = [
    {"apiGroups": [""], "resources": ["secrets"], "resourceNames": [SECRET], "verbs": ["get"]},
    {"apiGroups": [""], "resources": ["secrets"], "verbs": ["create"]},
]
VALIDATIONS = [
    'request.operation == "CREATE" && has(object.metadata.name) '
    f'&& request.namespace + "/" + object.metadata.name == "{HOME}/{SECRET}"',
    'object.type == "Opaque"',
    f'has(object.data) && object.data.size() == 1 && "{KEY}" in object.data',
]

_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

failures = []


class Refused(Exception):
    pass


def stop():
    if failures:
        print("\n".join(failures), file=sys.stderr)
        raise SystemExit(1)


def one(documents, kind, name, namespace=None):
    found = [
        d for d in documents
        if d["kind"] == kind and d["metadata"]["name"] == name and d["metadata"].get("namespace") == namespace
    ]
    if len(found) != 1:
        raise Refused(f"the layers render {len(found)} {kind} {namespace}/{name}, not one")
    return found[0]


def pod_template(document):
    spec = document.get("spec") or {}
    if document["kind"] == "CronJob":
        spec = spec["jobTemplate"]["spec"]
    if document["kind"] == "Pod":
        return document
    return spec.get("template") if isinstance(spec.get("template"), dict) else None


def template(documents):
    return pod_template(one(documents, "CronJob", NAME, NAMESPACE))


def mounted(documents, template, prefix):
    """The one ConfigMap a pod mounts, named for its content."""
    names = [v.get("configMap", {}).get("name", "") for v in template["spec"]["volumes"]]
    if len(names) != 1 or not re.fullmatch(prefix + r"-[a-z0-9]{10}", names[0]):
        raise Refused(f"it mounts {names}, not one ConfigMap named for its content")
    return one(documents, "ConfigMap", names[0], NAMESPACE)["data"]


def files(documents):
    return mounted(documents, template(documents), NAME)


def selects(selector, labels):
    """Whether a label selector takes `labels`; an empty one takes every pod."""
    for expression in selector.get("matchExpressions") or []:
        if expression["operator"] != "In":
            raise Refused(f"a selector uses {expression['operator']}, which this cannot evaluate")
        if labels.get(expression["key"]) not in expression["values"]:
            return False
    return all(labels.get(k) == v for k, v in (selector.get("matchLabels") or {}).items())


# --- the checks over the render ---------------------------------------------


def check_keeping(documents):
    out = []
    wanted = copy.deepcopy(one(documents, "CronJob", SIBLING, NAMESPACE)["spec"])
    ours = one(documents, "CronJob", NAME, NAMESPACE)["spec"]
    held = files(documents)
    pod = wanted["jobTemplate"]["spec"]["template"]
    pod["metadata"]["labels"] = {"app": NAME}
    pod["spec"].update(serviceAccountName=NAME, automountServiceAccountToken=True)
    pod["spec"]["containers"][0].update(
        name="keep", command=COMMAND, volumeMounts=[{"name": "script", "mountPath": MOUNT, "readOnly": True}]
    )
    pod["spec"]["volumes"] = [{"name": "script", "configMap": template(documents)["spec"]["volumes"][0]["configMap"]}]
    if ours != wanted:
        out.append(f"it is not {SIBLING}'s but for its label, account, token, ConfigMap, name and command")
    if set(held) != {SCRIPT} or held[SCRIPT] != (ROOT / "cluster" / "aks" / "ory" / SCRIPT).read_text():
        out.append("it does not mount its script alone, as the file is")
    imported = set()
    for node in ast.walk(ast.parse(held.get(SCRIPT, ""))):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    if not imported <= IMPORTS:
        out.append(f"its script imports {sorted(imported - IMPORTS)}")
    return out


def check_rights(documents):
    out = []
    bindings = [
        (d["kind"], d["metadata"].get("namespace"), d["roleRef"]["kind"], d["roleRef"]["name"])
        for d in documents
        if d["kind"] in ("RoleBinding", "ClusterRoleBinding")
        and any(
            {k: s.get(k) for k in SUBJECT} == SUBJECT
            or s.get("kind") == "Group" and s["name"] in GROUPS
            or s.get("kind") == "User" and s["name"] == f"system:serviceaccount:{NAMESPACE}:{NAME}"
            for s in d.get("subjects") or []
        )
    ]
    if [b for b in bindings if b != EVERYONES] != [("RoleBinding", HOME, "Role", NAME)]:
        out.append(f"its account is bound by {bindings}, not to the Role {HOME}/{NAME} alone")
    rules = one(documents, "Role", NAME, HOME)["rules"]
    if sorted(rules, key=json.dumps) != sorted(RULES, key=json.dumps):
        out.append(f"its Role grants {rules}")
    return out


def check_policy(documents):
    out = []
    binding = one(documents, "ValidatingAdmissionPolicyBinding", POLICY)["spec"]
    if binding != {"policyName": POLICY, "validationActions": ["Deny"]}:
        out.append(f"its policy's binding is {binding}")
    spec = one(documents, "ValidatingAdmissionPolicy", POLICY)["spec"]
    rule = {"apiGroups": [""], "apiVersions": ["*"], "operations": ["CREATE", "UPDATE"], "resources": ["secrets"]}
    if spec.get("failurePolicy") != "Fail" or spec["matchConstraints"] != {"resourceRules": [rule]} or spec.get("paramKind"):
        out.append("its policy does not fail closed over every write of a Secret")
    conditions = [c["expression"] for c in spec["matchConditions"]]
    if conditions != [f'request.userInfo.username == "system:serviceaccount:{NAMESPACE}:{NAME}"']:
        out.append(f"its policy matches {conditions}")
    held = [" ".join(v["expression"].split()) for v in spec["validations"]]
    if held != VALIDATIONS:
        out.append(f"its policy holds {held}")
    return out


def check_token(documents):
    out = []
    if one(documents, "ServiceAccount", NAME, NAMESPACE).get("automountServiceAccountToken") is not False:
        out.append("its account mounts a token where a pod does not say")
    for d in documents:
        pod = ((pod_template(d) if d["metadata"].get("namespace") == NAMESPACE else None) or {}).get("spec")
        if pod and pod.get("serviceAccountName") == NAME and (d["kind"], d["metadata"]["name"]) != ("CronJob", NAME):
            out.append(f"{d['kind']} {d['metadata']['name']} runs as its account")
    return out


def check_reach(documents):
    labels = template(documents)["metadata"]["labels"]
    kratos = one(documents, "Deployment", "kratos", NAMESPACE)["spec"]["template"]["metadata"]["labels"]
    policies = [d["spec"] for d in documents if d["kind"] == "NetworkPolicy" and d["metadata"]["namespace"] == NAMESPACE]
    out = []
    if any("Egress" in p["policyTypes"] and selects(p["podSelector"], labels) for p in policies):
        out.append("a policy isolates it for egress, and this does not read what it admits")
    if not any(
        set(peer) == {"podSelector"} and selects(peer["podSelector"], labels)
        for p in policies if selects(p["podSelector"], kratos)
        for rule in p.get("ingress") or [] if any(port.get("port") == 4434 for port in rule.get("ports") or [])
        for peer in rule.get("from") or []
    ):
        out.append("ory's policies do not admit it to Kratos's admin port")
    for d in documents:
        if d["kind"] == "Service" and d["metadata"].get("namespace") == NAMESPACE and selects({"matchLabels": d["spec"]["selector"]}, labels):
            out.append(f"Service {d['metadata']['name']} sends its clients to it")
    return out


def pod(**fields):
    return lambda d: template(d)["spec"].update(fields)


def box(**fields):
    return lambda d: template(d)["spec"]["containers"][0].update(fields)


def rule(number, **fields):
    return lambda d: one(d, "Role", NAME, HOME)["rules"][number].update(fields)


def policy(**fields):
    return lambda d: one(d, "ValidatingAdmissionPolicy", POLICY)["spec"].update(fields)


def bind(kind, namespace, subject):
    return lambda d: d.append({
        "kind": kind, "metadata": {"name": "more", "namespace": namespace},
        "roleRef": {"kind": "ClusterRole", "name": "view"}, "subjects": [subject],
    })


def drop_validation(number):
    return lambda d: one(d, "ValidatingAdmissionPolicy", POLICY)["spec"]["validations"].pop(number)


def writable(documents):
    spec = template(documents)["spec"]
    spec["volumes"].append({"name": "tmp", "emptyDir": {}})
    spec["containers"][0]["volumeMounts"].append({"name": "tmp", "mountPath": "/tmp"})


def admit_no_ory(documents):
    for d in documents:
        if d["kind"] == "NetworkPolicy" and d["metadata"]["namespace"] == NAMESPACE:
            d["spec"]["ingress"] = [r for r in d["spec"]["ingress"] if {"podSelector": {}} not in (r.get("from") or [])]


def isolate(documents):
    documents.append({
        "kind": "NetworkPolicy", "metadata": {"name": "egress", "namespace": NAMESPACE},
        "spec": {"podSelector": {}, "policyTypes": ["Egress"]},
    })


CHECKS = [
    ("its keeping", check_keeping, [
        ("once a day", lambda d: one(d, "CronJob", NAME, NAMESPACE)["spec"].update(schedule="0 4 * * *")),
        ("two at once", lambda d: one(d, "CronJob", NAME, NAMESPACE)["spec"].update(concurrencyPolicy="Allow")),
        ("the image by tag alone", box(image="python:3.15.3-slim-trixie")),
        ("a root filesystem it can write", lambda d: template(d)["spec"]["containers"][0]["securityContext"].update(readOnlyRootFilesystem=False)),
        ("a volume it can write", writable),
        ("a variable from its Secret", box(envFrom=[{"secretRef": {"name": SECRET}}])),
        ("an address for an argument", box(command=[*COMMAND, "someone@example.invalid"])),
        ("`default` for its account", pod(serviceAccountName="default")),
        ("no token", pod(automountServiceAccountToken=False)),
        ("another script", lambda d: files(d).update({SCRIPT: "# edited\n"})),
        ("a script that starts a program", lambda d: files(d).update({SCRIPT: "import subprocess\n" + files(d)[SCRIPT]})),
    ]),
    ("its rights", check_rights, [
        ("every Secret in `chug` read", lambda d: one(d, "Role", NAME, HOME)["rules"][0].pop("resourceNames")),
        ("the orchestrator's key read too", rule(0, resourceNames=[SECRET, "chug-events-key"])),
        ("Secrets listed", rule(0, verbs=["get", "list"])),
        ("its Secret changed", rule(0, verbs=["get", "patch"])),
        ("its Secret deleted", rule(0, verbs=["get", "delete"])),
        ("ConfigMaps created", rule(1, resources=["secrets", "configmaps"])),
        ("the Role bound to `default` instead", lambda d: one(d, "RoleBinding", NAME, HOME)["subjects"][0].update(name="default")),
        ("a ClusterRole bound to it", bind("ClusterRoleBinding", None, SUBJECT)),
        ("a role in `ory` too", bind("RoleBinding", NAMESPACE, SUBJECT)),
        ("a role bound to every account in `ory`", bind("RoleBinding", HOME, {"kind": "Group", "name": "system:serviceaccounts:ory"})),
    ]),
    ("its admission policy", check_policy, [
        ("none", lambda d: d.remove(one(d, "ValidatingAdmissionPolicy", POLICY))),
        ("not bound", lambda d: d.remove(one(d, "ValidatingAdmissionPolicyBinding", POLICY))),
        ("bound to audit", lambda d: one(d, "ValidatingAdmissionPolicyBinding", POLICY)["spec"].update(validationActions=["Audit"])),
        ("failing open", policy(failurePolicy="Ignore")),
        ("another account held", policy(matchConditions=[{"name": "x", "expression": 'request.userInfo.username == "x"'}])),
        ("any name", drop_validation(0)),
        ("any type", drop_validation(1)),
        ("any key", drop_validation(2)),
    ]),
    ("its token", check_token, [
        ("its account mounting one anywhere", lambda d: one(d, "ServiceAccount", NAME, NAMESPACE).pop("automountServiceAccountToken")),
        ("Kratos run as it", lambda d: one(d, "Deployment", "kratos", NAMESPACE)["spec"]["template"]["spec"].update(serviceAccountName=NAME)),
    ]),
    ("its reach", check_reach, [
        ("`ory` not admitted to the admin port", admit_no_ory),
        ("egress isolated", isolate),
        ("Kratos's own label", lambda d: template(d)["metadata"].update(labels={"app": "kratos"})),
    ]),
]


def run_check(check, documents):
    try:
        return check(documents)
    except Refused as error:
        return [str(error)]


try:
    LAYERS = [d for layer in release_layer.kustomize(ROOT / "cluster" / "aks" / "flux") for d in release_layer.render(ROOT, layer)]
except release_layer.Unrenderable as error:
    failures.append(str(error))
    stop()
shown = 0
for title, check, breakages in CHECKS:
    failures += [f"{title}: {found}" for found in run_check(check, LAYERS)]
    if failures:
        continue
    for breakage, change in breakages:
        copied = json.loads(json.dumps(LAYERS))
        change(copied)
        if not run_check(check, copied):
            failures.append(f"{title}: the broken copy `{breakage}` is not refused")
        shown += 1
stop()

# --- Kratos, as AKS runs it ---------------------------------------------------

SERVER = one(LAYERS, "Deployment", "kratos", NAMESPACE)["spec"]["template"]
CONFIG = mounted(LAYERS, SERVER, "kratos-config")
(CONTAINER,) = [c for c in SERVER["spec"]["containers"] if c["name"] == "kratos"]
if CONTAINER["image"] != IMAGE:
    failures.append(f"Kratos is {CONTAINER['image']}, and what this runs is the binary of {IMAGE}")
if "Version:\t\t\tv26.2.0\n" not in subprocess.run([KRATOS, "version"], capture_output=True, text=True).stdout:
    failures.append(f"{KRATOS} is not Kratos v26.2.0")
stop()


def asked(method, url, body=None, headers=None):
    request = urllib.request.Request(
        url, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None


def free_ports(count):
    held = [socket.create_server(("127.0.0.1", 0)) for _ in range(count)]
    ports = [s.getsockname()[1] for s in held]
    for s in held:
        s.close()
    return ports


def environment(directory):
    """What the render sets, with a stand-in for each Secret's value, as this
    machine has to have it."""
    env = {e["name"]: e.get("value", "x" * 32) for e in CONTAINER["env"]}
    env = {k: v.replace("file:///etc/config/", f"file://{directory}/") for k, v in env.items()}
    return {**env, "DSN": f"sqlite://{directory}/kratos.sqlite?_fk=true", "HOME": str(directory)}


OTHERS = ("someone@example.invalid", "owner@test.invalid", "owner-one@test.invalid.example")


class Kratos:
    """Kratos over a copy of a database, its own; with `quick`, its hashes
    bcrypt's cheapest, which Kratos allows in development alone."""

    def __init__(self, directory, database, quick=False):
        self.log_path = directory / "kratos.log"
        for name, text in CONFIG.items():
            (directory / name).write_text(text.replace("file:///etc/config/", f"file://{directory}/"))
        shutil.copy(database, directory / "kratos.sqlite")
        # A port another process took meanwhile is tried again.
        for _ in range(3):
            public, admin = free_ports(2)
            self.public, self.admin = f"http://127.0.0.1:{public}", f"http://127.0.0.1:{admin}"
            with open(self.log_path, "w") as log:
                self.process = subprocess.Popen(
                    [KRATOS, "serve", *(["--dev"] if quick else []), "--config", str(directory / "kratos.yaml")], stdout=log, stderr=log,
                    env={**environment(directory), "SERVE_PUBLIC_PORT": str(public), "SERVE_ADMIN_PORT": str(admin),
                         **({"HASHERS_BCRYPT_COST": "4"} if quick else {})},
                )
            if self.ready():
                break
            self.close()
        else:
            raise Refused(f"Kratos did not start: {self.log_path.read_text()[-2000:]}")
    def meet(self, session):
        """Three other people's accounts, and the session of one."""
        self.session = session
        self.others = {a["id"] for a in self.accounts() if a["traits"]["email"] in OTHERS}
        self.theirs = self.of_others()
        if len(self.theirs) != len(OTHERS) or not self.whoami(session):
            raise Refused("the other people are not in the database this Kratos was given")

    def ready(self):
        deadline = time.monotonic() + 60
        while self.process.poll() is None and time.monotonic() < deadline:
            try:
                if all(asked("GET", f"{url}/health/ready")[0] == 200 for url in (self.public, f"{self.admin}/admin")):
                    return True
            except OSError:
                pass
            time.sleep(0.05)
        return False

    def close(self):
        self.process.terminate()
        self.process.wait()

    def make(self, email, password, **config):
        status, account = asked("POST", f"{self.admin}/admin/identities", {
            "schema_id": "default", "traits": {"email": email},
            "credentials": {"password": {"config": config or {"password": password}}},
            "verifiable_addresses": [{"value": email, "via": "email", "verified": True, "status": "completed"}],
        })
        if status != 201:
            raise Refused(f"Kratos answered {status} to making {email}")
        return account

    def accounts(self):
        """Every account, with its credentials."""
        status, listed = asked("GET", f"{self.admin}/admin/identities?page_size=250")
        if status != 200:
            raise Refused(f"Kratos answered {status} to a listing")
        return [asked("GET", f"{self.admin}/admin/identities/{a['id']}?include_credential=password")[1] for a in listed]

    def ours(self):
        return {a["traits"]["email"]: a for a in self.accounts() if a["id"] not in self.others}

    def of_others(self):
        return sorted((a for a in self.accounts() if a["id"] in self.others), key=lambda a: a["id"])

    def sign_in(self, email, password):
        """A session's token, by the flow a program signs in with, or None."""
        _, flow = asked("GET", f"{self.public}/self-service/login/api")
        status, answer = asked("POST", f"{self.public}/self-service/login?flow={flow['id']}", {
            "method": "password", "identifier": email, "password": password,
        })
        return answer["session_token"] if status == 200 else None

    def whoami(self, token):
        return asked("GET", f"{self.public}/sessions/whoami", headers={"X-Session-Token": token})[1]


# --- the stand-ins ------------------------------------------------------------

ACCOUNT_TOKEN = "account-token-of-the-job"
ANSWERED = "words-of-the-api-server"
SECRETS_PATH = f"/api/v1/namespaces/{HOME}/secrets"
WRITES = {"POST", "PUT", "PATCH", "DELETE"}


def secret_of(content):
    text = content if isinstance(content, str) else json.dumps(content)
    return {
        "type": "Opaque", "metadata": {"name": SECRET, "namespace": HOME},
        "data": {KEY: base64.b64encode(text.encode()).decode()},
    }


def people_of(secret):
    return json.loads(base64.b64decode(secret["data"][KEY]))


class World:
    """An API server over TLS and the relay to Kratos's admin port. `refusals`
    gives a status for a method of either's, answered with nothing done;
    `raced` turns the Secret a run would create into the one another creates
    just before; and after `writes_left` writes done, neither answers again."""

    def __init__(self, certificate, kratos, directory):
        self.kratos, self.directory = kratos, directory
        self.secret, self.raced, self.writes_left = None, None, None
        self.refusals = {"api": {}, "kratos": {}}
        self.calls, self.sent, self.private = [], [], {ACCOUNT_TOKEN, ANSWERED}
        world, lock = self, threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                with lock:
                    if world.writes_left == 0:
                        self.close_connection = True
                        return
                    where = self.server.where
                    world.calls.append((where, self.command, urllib.parse.urlsplit(self.path).path))
                    refused = world.refusals[where].get(self.command)
                    if refused:
                        status, data = refused, json.dumps({"message": ANSWERED, "sent": body.decode()}).encode()
                    else:
                        status, data = {"api": world.api, "kratos": world.relay}[where](self.command, self.path, body, self.headers)
                    if self.command in WRITES and world.writes_left:
                        world.writes_left -= 1
                        if world.writes_left == 0:
                            self.close_connection = True
                            return
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_PUT = do_POST = do_PATCH = do_DELETE = answer

        self.servers = []
        for where in ("api", "kratos"):
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.where = where
            if where == "api":
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(*certificate)
                server.socket = context.wrap_socket(server.socket, server_side=True)
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
            self.servers.append(server)

    def close(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def api(self, method, path, body, headers):
        self.sent.append(path)
        refused = json.dumps({"kind": "Status", "message": ANSWERED}).encode()
        if headers["Authorization"] != f"Bearer {ACCOUNT_TOKEN}":
            return 401, refused
        if (method, path) == ("GET", f"{SECRETS_PATH}/{SECRET}"):
            return (200, json.dumps(self.secret).encode()) if self.secret else (404, refused)
        if (method, path) == ("POST", SECRETS_PATH):
            if self.raced:
                self.secret = self.raced(json.loads(body))
            if self.secret:
                return 409, refused
            self.secret = json.loads(body)
            return 201, body
        return 403, refused

    def relay(self, method, path, body, headers):
        if not self.kratos:
            return 500, b"{}"
        self.sent += [path, str(headers)]
        self.private |= set(re.findall(r'"password": "([^"]+)"', body.decode()))
        request = urllib.request.Request(
            f"{self.kratos.admin}{path}", data=body or None, method=method, headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, data = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, data = error.code, error.read()
        self.private |= set(re.findall(r'"hashed_password": ?"([^"]+)"', data.decode()))
        return status, data

    def run(self, status=0, writes=None, stopped_after=None):
        """The script run once: what is wrong with its exit, the writes it
        made and what it let out; and what it printed."""
        self.calls, self.writes_left = [], stopped_after
        result = subprocess.run(
            [sys.executable, "-I", str(self.directory / SCRIPT), f"http://127.0.0.1:{self.servers[1].server_port}",
             f"https://127.0.0.1:{self.servers[0].server_port}", str(self.directory)],
            capture_output=True, text=True, timeout=120,
        )
        self.writes_left = None
        out = []
        printed = result.stdout + result.stderr
        if self.secret:
            try:
                self.private |= {person["password"] for person in people_of(self.secret) if person["password"]}
            except (KeyError, TypeError, ValueError):
                pass
        if any(p in text for p in self.private for text in (printed, self.kratos.log_path.read_text() if self.kratos else "", *self.sent)):
            out.append("it let out a password, a hash, a token or an answer")
        if result.returncode != status:
            out.append(f"it exits {result.returncode}, not {status}: {'' if out else printed}")
        made = [(where, method) for where, method, _ in self.calls if method in WRITES]
        if writes is not None and made != writes:
            out.append(f"it writes {made}, not {writes}")
        if self.kratos and (self.kratos.of_others() != self.kratos.theirs or not self.kratos.whoami(self.kratos.session)):
            out.append("it touched another person's account")
        return out, printed


def judged(world):
    """What is wrong with where a run that exited 0 left the Secret and Kratos."""
    if world.secret.get("type") != "Opaque" or set(world.secret["data"]) != {KEY}:
        return [f"the Secret is not Opaque with {KEY} alone"]
    people = people_of(world.secret)
    if [p.get("email") for p in people] != PEOPLE or any(set(p) != {"email", "password", "id"} for p in people):
        return ["the Secret does not hold the four, each its email, password and id"]
    if len({p["password"] for p in people}) != 4 or any(len(p["password"]) < 32 for p in people):
        return ["the four have not each a password of their own of 32 characters"]
    out = []
    accounts = world.kratos.ours()
    if set(accounts) != set(PEOPLE):
        out.append(f"Kratos holds {sorted(accounts)} beside the others")
    for email, account in accounts.items():
        if set(account["credentials"]) != {"password"} or account.get("metadata_public") or account.get("metadata_admin"):
            out.append(f"{email} is given more than a password")
    for person in people:
        token = world.kratos.sign_in(person["email"], person["password"])
        if not token:
            out.append(f"{person['email']} does not sign in")
            continue
        identity = world.kratos.whoami(token)["identity"]
        if identity["id"] != person["id"]:
            out.append(f"{person['email']}'s id is not the Secret's")
        if [(a["value"], a["verified"]) for a in identity["verifiable_addresses"]] != [(person["email"], True)]:
            out.append(f"{person['email']} is shown no verified address")
    if asked("GET", f"{world.kratos.admin}/admin/courier/messages")[1] != []:
        out.append("mail is queued")
    return out


# --- the cases ----------------------------------------------------------------

MAKES, MAKES_SECRET, SETS, VERIFIES = ("kratos", "POST"), ("api", "POST"), ("kratos", "PUT"), ("kratos", "PATCH")
FROM_NOTHING, ROTATION = [MAKES] * 4 + [MAKES_SECRET], [MAKES_SECRET] + [SETS] * 4


def ready(world):
    """The four and their Secret, made by the script; what is wrong with it."""
    return world.run(writes=FROM_NOTHING)[0]


def id_of(world, email):
    return next(p["id"] for p in people_of(world.secret) if p["email"] == email)


def delete(world, email):
    asked("DELETE", f"{world.kratos.admin}/admin/identities/{id_of(world, email)}")


def life(world):
    out = ready(world) or judged(world)
    if out:
        return out
    first, secret = people_of(world.secret), copy.deepcopy(world.secret)
    session = world.kratos.sign_in(first[0]["email"], first[0]["password"])
    before = world.kratos.accounts()
    out = world.run(writes=[])[0]
    if world.kratos.accounts() != before or world.secret != secret or not world.kratos.whoami(session):
        out.append("a second run changes an account, the Secret or a session")
    if out:
        return out
    world.secret = None
    out = world.run(writes=ROTATION)[0] or judged(world)
    if not out:
        second = people_of(world.secret)
        if [p["id"] for p in first] != [p["id"] for p in second]:
            out.append("deleting the Secret changes an id")
        if {p["password"] for p in first} & {p["password"] for p in second} or any(
            world.kratos.sign_in(p["email"], p["password"]) for p in first
        ):
            out.append("deleting the Secret leaves an old password")
    return out


def stopped(start, number):
    """Stopped after write `number` from `start`, and run again."""
    def case(world):
        if start != "nothing":
            out = ready(world)
            if out:
                return out
            if start == "the Secret deleted":
                world.secret = None
            else:
                delete(world, "owner-two@test.invalid")
        out = world.run(status=1, stopped_after=number)[0]
        left = copy.deepcopy(world.secret)
        gone = start == "an account deleted"
        out += world.run(status=int(gone))[0]
        if left and world.secret != left:
            out.append("the next run changes the Secret")
        if out or not gone:
            return out or judged(world)
        world.secret = None
        return world.run()[0] or judged(world)
    return case


def deleted(world):
    out = ready(world)
    if out:
        return out
    email, secret = "member-one@test.invalid", copy.deepcopy(world.secret)
    old = next(p for p in people_of(secret) if p["email"] == email)
    delete(world, email)
    for writes in ([MAKES], []):
        wrong, printed = world.run(status=1, writes=writes)
        out += wrong
        if email not in printed or f"{HOME}/{SECRET}" not in printed or "Delete the Secret" not in printed:
            out.append("it does not say who, and what to do")
        if any(other in printed.replace(f"{email}: made", "") for other in PEOPLE if other != email):
            out.append("it names another person")
    if world.secret != secret:
        out.append("it writes over the Secret")
    if not world.kratos.sign_in(email, old["password"]):
        out.append("the account is not made with the Secret's password")
    world.secret = None
    return out or world.run(writes=ROTATION)[0] or judged(world)


def drifted(world):
    """Each of three people's accounts moved from what the Secret says."""
    out = ready(world)
    if out:
        return out
    path = lambda email: f"{world.kratos.admin}/admin/identities/{id_of(world, email)}"
    moved = [
        asked("PUT", path(PEOPLE[0]), {
            "schema_id": "default", "state": "active", "traits": {"email": PEOPLE[0]}, "metadata_public": {"kept": 1},
            "metadata_admin": {"kept": 2}, "credentials": {"password": {"config": {"password": "another-" + "a" * 35}}},
        }),
        asked("PATCH", path(PEOPLE[1]), [{"op": "replace", "path": "/state", "value": "inactive"}]),
        asked("PATCH", path(PEOPLE[2]), [
            {"op": "replace", "path": "/verifiable_addresses/0/verified", "value": False},
            {"op": "replace", "path": "/verifiable_addresses/0/status", "value": "pending"},
        ]),
    ]
    if [status for status, _ in moved] != [200] * 3 or moved[2][1]["verifiable_addresses"][0]["verified"]:
        return ["the accounts are not moved, so this case is not one"]
    last = world.kratos.ours()[PEOPLE[3]]
    out = world.run(writes=[SETS, SETS, VERIFIES])[0]
    accounts = world.kratos.ours()
    if accounts[PEOPLE[3]] != last:
        out.append("it changes an account that is as the Secret says")
    if (accounts[PEOPLE[0]]["metadata_public"], accounts[PEOPLE[0]]["metadata_admin"]) != ({"kept": 1}, {"kept": 2}):
        out.append("it drops an account's metadata")
    asked("PATCH", path(PEOPLE[0]), [{"op": "replace", "path": f"/metadata_{m}", "value": None} for m in ("public", "admin")])
    return out or judged(world)


def raced(world):
    """Another run's Secret, with the same ids and its own passwords."""
    def another(body):
        people = [{**p, "password": f"another-runs-{n}-" + "r" * 28} for n, p in enumerate(people_of(body))]
        return secret_of(people)
    world.raced = another
    return world.run(writes=FROM_NOTHING + [SETS] * 4)[0] or judged(world)


def not_theirs(world):
    """An account Kratos finds by the address, and whose trait is another."""
    held = world.kratos.make("Nobody@test.invalid", "held-" + "h" * 38)
    before = asked("GET", f"{world.kratos.admin}/admin/identities/{held['id']}?include_credential=password")
    out, printed = world.run(status=1, writes=[MAKES] * 3)
    if asked("GET", f"{world.kratos.admin}/admin/identities/{held['id']}?include_credential=password") != before:
        out.append("it writes to it")
    if world.secret:
        out.append("it makes a Secret")
    return out if "nobody@test.invalid" in printed else [*out, "it does not say who"]


def another_hash(world):
    out = ready(world)
    if out:
        return out
    delete(world, PEOPLE[0])
    account = world.kratos.make(PEOPLE[0], None, hashed_password="$pbkdf2-sha256$i=1000,l=32$c2FsdHNhbHQ$" + "A" * 43)
    world.secret = secret_of([{**p, "id": account["id"]} if p["email"] == PEOPLE[0] else p for p in people_of(world.secret)])
    out, printed = world.run(status=1, writes=[])
    return out if PEOPLE[0] in printed else [*out, "it does not say who"]


def refusing(where, method, status, writes):
    """An answer that is neither the thing asked for nor its absence."""
    def case(world):
        world.refusals[where][method] = status
        out = world.run(status=1, writes=writes)[0]
        if world.secret:
            out.append("it makes a Secret")
        if method == "GET" and where == "api" and any(call[0] == "kratos" for call in world.calls):
            out.append("it asks Kratos")
        return out
    return case


def holding(secret):
    """A Secret the script would not have written."""
    def case(world):
        world.secret = copy.deepcopy(secret)
        out = world.run(status=1, writes=[])[0]
        if world.secret != secret or any(call[0] == "kratos" for call in world.calls):
            out.append("it changes the Secret or asks Kratos")
        return out
    return case


def untrusted(world):
    world.secret = secret_of(WRITTEN)
    out = world.run(status=1, writes=[])[0]
    return out + (["it asks a server it does not trust, or Kratos"] if world.calls else [])


WRITTEN = [
    {"email": email, "password": f"{n}" + "w" * 42, "id": f"0000000{n}-0000-4000-8000-000000000000"}
    for n, email in enumerate(PEOPLE)
]
# What the script meets, and the case; then those Kratos is not asked in.
CASES = {
    "its life": life,
    **{f"{start}, stopped after write {n}": stopped(start, n)
       for start, count in (("nothing", 5), ("the Secret deleted", 5), ("an account deleted", 1)) for n in range(1, count + 1)},
    "an account deleted": deleted,
    "accounts moved at Kratos": drifted,
    "a Secret another made meanwhile": raced,
    "an account of another trait": not_theirs,
    "a password under another hash": another_hash,
    "a creation refused 403": refusing("api", "POST", 403, FROM_NOTHING),
    "a creation failed 500": refusing("api", "POST", 500, FROM_NOTHING),
    "Kratos refusing to make": refusing("kratos", "POST", 500, [MAKES]),
    "Kratos refusing to find": refusing("kratos", "GET", 500, []),
}
WITHOUT_KRATOS = {
    "a read refused 403": refusing("api", "GET", 403, []),
    "a read failed 500": refusing("api", "GET", 500, []),
    "an API server whose certificate it does not trust": untrusted,
    **{f"a Secret holding {what}": holding(secret) for what, secret in [
        ("no data", {"type": "Opaque", "metadata": {"name": SECRET}}),
        ("another key alone", {**secret_of(WRITTEN), "data": {"other": ""}}),
        ("no JSON", secret_of("people")),
        ("three people", secret_of(WRITTEN[:3])),
        ("a fifth", secret_of([*WRITTEN, {**WRITTEN[0], "email": "someone@example.invalid"}])),
        ("another person's address", secret_of([{**WRITTEN[0], "email": "someone@example.invalid"}, *WRITTEN[1:]])),
        ("no password for one", secret_of([{**WRITTEN[0], "password": ""}, *WRITTEN[1:]])),
        ("no id for one", secret_of([{k: v for k, v in WRITTEN[0].items() if k != "id"}, *WRITTEN[1:]])),
    ]},
}


def tried(what, script):
    """One case, with a copy of the script, in a directory of its own."""
    case = {**CASES, **WITHOUT_KRATOS}[what]
    with tempfile.TemporaryDirectory(dir=WORK) as made:
        directory = Path(made)
        (directory / SCRIPT).write_text(script)
        (directory / "token").write_text(ACCOUNT_TOKEN + "\n")
        shutil.copy(CERTIFICATE[0], directory / "ca.crt")
        kratos = world = None
        try:
            if what in CASES:
                (directory / "kratos").mkdir()
                kratos = Kratos(directory / "kratos", PEOPLED, quick=(what, script) != ("its life", SOURCE))
                kratos.meet(SESSION)
            world = World(STRANGER if case is untrusted else CERTIFICATE, kratos, directory)
            return [f"{what}: {wrong}" for wrong in case(world)]
        except (Refused, KeyError, TypeError) as error:
            return [f"{what}: {type(error).__name__} {error}"]
        finally:
            for running in (world, kratos):
                if running:
                    running.close()


SOURCE = files(LAYERS)[SCRIPT]
# (what is broken, the case that refuses it, before, after)
BROKEN = [
    ("a Secret made on any answer but one", "a read failed 500", "if status == 404:", "if status != 200:"),
    ("a lost race that fails", "a Secret another made meanwhile", "if status != 409:", "if True:"),
    ("a lost race that keeps its own passwords", "a Secret another made meanwhile", "if status == 201:", "if status in (201, 409):"),
    ("a Secret not held to its form", "a Secret holding another person's address", "if not written:", "if False:"),
    ("two keys in the Secret", "its life", '"data": {KEY:', '"data": {"more": "", KEY:'),
    ("one password for the four", "its life", "password = secrets.token_urlsafe(32)", 'password = "A" * 43'),
    ("another person for one of the four", "its life", '"nobody@test.invalid")', '"someone@example.invalid")'),
    ("an address made unverified", "its life", '"verified": True, "status": "completed"', '"verified": False, "status": "pending"'),
    ("a password never checked", "nothing, stopped after write 2", "return hmac.compare_digest(", "return True or hmac.compare_digest("),
    ("a password set on every run", "its life", "return hmac.compare_digest(", "return False and hmac.compare_digest("),
    ("a password set by a patch", "the Secret deleted, stopped after write 1", 'kratos("PUT", path, {',
     'kratos("PATCH", path, [{"op": "replace", "path": "/credentials/password/config/password", "value": password}] or {'),
    ("a hash it cannot check taken for a wrong password", "a password under another hash", 'if not hashed.startswith("$2"):', "if False:"),
    ("an id not held", "an account deleted", 'if account["id"] != person["id"]:', "if False:"),
    ("a failure that exits 0", "an account deleted", "failed = 1", "failed = 0"),
    ("a deleted account made with another password", "an account deleted",
     'made(kratos, email, password)\n    if account["id"]', 'made(kratos, email, "B" * 43)\n    if account["id"]'),
    ("any trait written to", "an account of another trait", ' or accounts[0]["traits"] != {"email": email}', ""),
    ("an account left inactive", "accounts moved at Kratos", 'account["state"] != "active" or ', ""),
    ("an address left unverified", "accounts moved at Kratos", 'if address["value"] == email and not address["verified"]:', "if False:"),
    ("metadata dropped", "accounts moved at Kratos", '"metadata_public", ', ""),
    ("any certificate trusted", "an API server whose certificate it does not trust",
     "context.verify_flags &= ~ssl.VERIFY_X509_STRICT", "context.check_hostname, context.verify_mode = False, ssl.CERT_NONE"),
    ("a password printed", "its life", 'print(f"{email}: made")', 'print(f"{email}: made, {password}")'),
    ("an answer printed", "its life", "    return accounts[0]\n", "    print(accounts[0])\n    return accounts[0]\n"),
    ("a password in a path", "its life", "    path = f\"/admin/identities/{account['id']}\"\n",
     "    path = f\"/admin/identities/{account['id']}\"\n    kratos(\"GET\", f\"{path}?{password}\")\n"),
]

with tempfile.TemporaryDirectory() as work:
    WORK = Path(work)
    CERTIFICATE, STRANGER = ((WORK / f"{name}.crt", WORK / f"{name}.key") for name in ("ca", "stranger"))
    for made, key in (CERTIFICATE, STRANGER):
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "2",
            "-subj", "/CN=stand-in", "-addext", "subjectAltName=IP:127.0.0.1", "-out", str(made), "-keyout", str(key),
        ], capture_output=True, check=True)
    migration = subprocess.run([KRATOS, "migrate", "sql", "up", "-e", "--yes"], env=environment(WORK), capture_output=True, text=True)
    if migration.returncode:
        failures.append(f"Kratos did not migrate: {migration.stderr[-2000:]}")
    for what, _, before, _ in BROKEN:
        if SOURCE.count(before) != 1:
            failures.append(f"{SCRIPT} does not hold `{before}` once, so the copy broken by `{what}` is not one")
    stop()
    # The other people are made once, in the database every case starts from.
    PEOPLED = WORK / "peopled" / "kratos.sqlite"
    PEOPLED.parent.mkdir()
    first = Kratos(PEOPLED.parent, WORK / "kratos.sqlite")
    try:
        for email in OTHERS:
            first.make(email, "theirs-" + "t" * 36)
        SESSION = first.sign_in(OTHERS[0], "theirs-" + "t" * 36)
    finally:
        first.close()
    with ThreadPoolExecutor(max_workers=6) as pool:
        whole = [pool.submit(tried, what, SOURCE) for what in [*CASES, *WITHOUT_KRATOS]]
        broken = [pool.submit(tried, case, SOURCE.replace(before, after)) for _, case, before, after in BROKEN]
        for running in whole:
            failures += [f"the script, {wrong}" for wrong in running.result()]
        for (what, case, *_), running in zip(BROKEN, broken):
            if not running.result():
                failures.append(f"the script: the copy broken by `{what}` is not refused by the case `{case}`")
stop()
print(
    f"AKS test people: {shown} broken copies of the render and {len(BROKEN)} of the script refused; "
    f"the script run in {len(CASES)} cases against Kratos v26.2.0 and {len(WITHOUT_KRATOS)} without it; held"
)

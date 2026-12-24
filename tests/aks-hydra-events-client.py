#!/usr/bin/env python3
"""Refuse an orchestrator's client `chug-events` at Hydra that is not declared
as it has to be, or whose job may do more than keep its key, read off what
`kubectl kustomize` renders of the AKS layers, and then run: the job's script
against a stand-in API server and Hydra.

    aks-hydra-events-client.py <repository root>

openssl and kubectl are found on PATH.

THE CLIENT is CLIENT below, each field and no other, and beside it, as the
script registers it, `jwks`, the public half of the key alone. Its `scope` is a
space: Hydra v26.2.0 gives a client declared with an empty scope, or none, its
default one, `offline_access offline openid`.

ITS KEEPING. The CronJob `hydra-client-chug-events` is `hydra-client-chug`'s
but for its label, its account and that account's token, its ConfigMap and its
command, so it has the same schedule and hardening, and no volume it can write
to. Its two scripts are the files under cluster/aks/ory/.

ITS RIGHTS, over every AKS layer. Its account is bound to one Role, in `chug`,
that gets the Secret `chug-events-key` and creates Secrets, and to nothing
else, itself or by a group it is in, but Tekton's for every account, which
reads its version. The admission policy
holds that account's writes of Secrets to creating that name, there, Opaque,
with `key.json` alone; tests/aks-admission-policies.py runs it. No other pod in
`ory` runs as the account or mounts a token, but the test people's job, which
tests/aks-test-people.py holds to an account of its own. No policy isolates its
pod for egress, and `ory`'s admit it to Hydra's admin port.

ITS SCRIPT, RUN. SCENARIOS below are what the API server holds or answers, and
what has to follow: a key made and created on a 404 alone; the one held, or the
one another run made meanwhile, registered as it is; and any other answer, or a
Secret that is not its key's JWK, exiting 1 with nothing written and Hydra not
asked. An API server whose certificate `ca.crt` does not sign is sent nothing,
the account's token least of all, and the script exits 1. Whenever it exits 0, the Secret is Opaque and holds `key.json` alone, a
P-256 JWK of full-length coordinates whose `kid` is its RFC 7638 thumbprint;
Hydra holds the client as declared; and what the stored private half signs
verifies by the registered public half. Run again it changes neither; it puts
the client back into a Hydra made anew; and once the Secret is deleted it makes
another key, which replaces the first at Hydra. No private member, token or
answer is in what it prints, or in the arguments or environment openssl is
given.

EACH CHECK IS SHOWN FAILING: the render and the script must pass, and each
broken copy of either must be refused.

WHAT THIS CANNOT SEE: Hydra and the API server themselves, and the pinned
image, whose openssl the job runs.
"""

import base64
import copy
import hashlib
import importlib.util
import json
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
ORY = ROOT / "cluster" / "aks" / "ory"
NAMESPACE, NAME, SIBLING = "ory", "hydra-client-chug-events", "hydra-client-chug"
HOME, SECRET, KEY = "chug", "chug-events-key", "key.json"
POLICY = "hydra-client-chug-events-creates-its-key"
MOUNT, ADMIN = "/opt/hydra-client", "http://hydra-admin.ory.svc.cluster.local:4445"
SCRIPT, DECLARE, DEFINITION = "chug-events-key.py", "declare-client.py", "chug-events-client.json"
COMMAND = [
    "python3", "-I", f"{MOUNT}/{SCRIPT}", f"{MOUNT}/{DEFINITION}", ADMIN,
    "https://kubernetes.default.svc", "/var/run/secrets/kubernetes.io/serviceaccount",
]
CLIENT = {
    "client_id": "chug-events",
    "token_endpoint_auth_method": "private_key_jwt",
    "token_endpoint_auth_signing_alg": "ES256",
    "grant_types": ["client_credentials"],
    "response_types": [],
    "redirect_uris": [],
    "scope": " ",
    "audience": ["https://identity.chug.gy/events"],
}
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


def files(documents):
    """The ConfigMap the job mounts, named for its content."""
    names = [v.get("configMap", {}).get("name", "") for v in template(documents)["spec"]["volumes"]]
    if len(names) != 1 or not re.fullmatch(NAME + r"-[a-z0-9]{10}", names[0]):
        raise Refused(f"it mounts {names}, not one ConfigMap named for its content")
    return one(documents, "ConfigMap", names[0], NAMESPACE)["data"]


def selects(selector, labels):
    """Whether a label selector takes `labels`; an empty one takes every pod."""
    for expression in selector.get("matchExpressions") or []:
        if expression["operator"] != "In":
            raise Refused(f"a selector uses {expression['operator']}, which this cannot evaluate")
        if labels.get(expression["key"]) not in expression["values"]:
            return False
    return all(labels.get(k) == v for k, v in (selector.get("matchLabels") or {}).items())


# --- the checks over the render ---------------------------------------------


def check_client(documents):
    declared = json.loads(files(documents)[DEFINITION])
    return [
        f"{field} is {declared.get(field, 'absent')!r}, not {CLIENT.get(field, 'absent')!r}"
        for field in sorted(set(CLIENT) | set(declared))
        if field not in CLIENT or field not in declared or declared[field] != CLIENT[field]
    ]


def check_keeping(documents):
    out = []
    wanted = copy.deepcopy(one(documents, "CronJob", SIBLING, NAMESPACE)["spec"])
    pod = wanted["jobTemplate"]["spec"]["template"]
    pod["metadata"]["labels"] = {"app": NAME}
    pod["spec"].update(serviceAccountName=NAME, automountServiceAccountToken=True)
    pod["spec"]["containers"][0]["command"] = COMMAND
    ours = one(documents, "CronJob", NAME, NAMESPACE)["spec"]
    pod["spec"]["volumes"][0]["configMap"]["name"] = template(documents)["spec"]["volumes"][0].get("configMap", {}).get("name")
    if ours != wanted:
        out.append(f"it is not {SIBLING}'s but for its label, account, token, ConfigMap and command")
    if any(not m.get("readOnly") for c in template(documents)["spec"]["containers"] for m in c["volumeMounts"]):
        out.append("it mounts a volume it can write to")
    held = files(documents)
    if set(held) != {SCRIPT, DECLARE, DEFINITION}:
        out.append(f"it mounts {sorted(held)}")
    out += [f"its {name} is not the file" for name in (SCRIPT, DECLARE) if held.get(name) != (ORY / name).read_text()]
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
    for name in (NAME, "default"):
        if one(documents, "ServiceAccount", name, NAMESPACE).get("automountServiceAccountToken") is not False:
            out.append(f"the ServiceAccount {name} mounts a token where a pod does not say")
    for d in documents:
        pod = ((pod_template(d) if d["metadata"].get("namespace") == NAMESPACE else None) or {}).get("spec")
        if not pod or (d["kind"], d["metadata"]["name"]) == ("CronJob", NAME):
            continue
        # The test people's job is tests/aks-test-people.py's.
        if (d["kind"], d["metadata"]["name"]) == ("CronJob", "kratos-test-people"):
            continue
        if pod.get("serviceAccountName", "default") != "default" or pod.get("automountServiceAccountToken") \
                or "serviceAccountToken" in json.dumps(pod.get("volumes") or []):
            out.append(f"{d['kind']} {d['metadata']['name']} runs as another account or mounts a token")
    return out


def check_reach(documents):
    labels = template(documents)["metadata"]["labels"]
    hydra = one(documents, "Deployment", "hydra", NAMESPACE)["spec"]["template"]["metadata"]["labels"]
    policies = [d["spec"] for d in documents if d["kind"] == "NetworkPolicy" and d["metadata"]["namespace"] == NAMESPACE]
    out = []
    if any("Egress" in p["policyTypes"] and selects(p["podSelector"], labels) for p in policies):
        out.append("a policy isolates it for egress, and this does not read what it admits")
    if not any(
        set(peer) == {"podSelector"} and selects(peer["podSelector"], labels)
        for p in policies if selects(p["podSelector"], hydra)
        for rule in p.get("ingress") or [] if any(port.get("port") == 4445 for port in rule.get("ports") or [])
        for peer in rule.get("from") or []
    ):
        out.append("ory's policies do not admit it to Hydra's admin port")
    for d in documents:
        if d["kind"] == "Service" and d["metadata"].get("namespace") == NAMESPACE and selects({"matchLabels": d["spec"]["selector"]}, labels):
            out.append(f"Service {d['metadata']['name']} sends its clients to it")
    return out


def define(**fields):
    """A broken definition: each field set, or taken out where it is None."""
    def change(documents):
        data = files(documents)
        declared = {**json.loads(data[DEFINITION]), **fields}
        data[DEFINITION] = json.dumps({k: v for k, v in declared.items() if v is not None})
    return change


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
    ("the client", check_client, [(f"no {field}", define(**{field: None})) for field in CLIENT] + [
        ("another id", define(client_id="chug")),
        ("a secret for its method", define(token_endpoint_auth_method="client_secret_basic")),
        ("another algorithm", define(token_endpoint_auth_signing_alg="RS256")),
        ("a refresh token granted", define(grant_types=["client_credentials", "refresh_token"])),
        ("a response type", define(response_types=["code"])),
        ("a redirect", define(redirect_uris=["http://127.0.0.1/"])),
        ("a scope", define(scope="openid")),
        ("Hydra's default scope", define(scope="")),
        ("the door's audience too", define(audience=CLIENT["audience"] + ["https://chug.chug.gy/door"])),
        ("a key in git", define(jwks={"keys": []})),
    ]),
    ("its keeping", check_keeping, [
        ("once a day", lambda d: one(d, "CronJob", NAME, NAMESPACE)["spec"].update(schedule="0 4 * * *")),
        ("two at once", lambda d: one(d, "CronJob", NAME, NAMESPACE)["spec"].update(concurrencyPolicy="Allow")),
        ("the image by tag alone", box(image="python:3.15.3-slim-trixie")),
        ("a root filesystem it can write", lambda d: template(d)["spec"]["containers"][0]["securityContext"].update(readOnlyRootFilesystem=False)),
        ("a volume it can write", writable),
        ("a variable from a Secret", box(envFrom=[{"secretRef": {"name": SECRET}}])),
        ("`default` for its account", pod(serviceAccountName="default")),
        ("no token", pod(automountServiceAccountToken=False)),
        ("Hydra's public port", lambda d: template(d)["spec"]["containers"][0]["command"].__setitem__(4, "http://hydra-public.ory.svc.cluster.local:4444")),
        ("another script", lambda d: files(d).update({SCRIPT: "# edited\n"})),
    ]),
    ("its rights", check_rights, [
        ("every Secret in `chug` read", lambda d: one(d, "Role", NAME, HOME)["rules"][0].pop("resourceNames")),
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
        ("Hydra run as it", lambda d: one(d, "Deployment", "hydra", NAMESPACE)["spec"]["template"]["spec"].update(serviceAccountName=NAME)),
        ("the chug CLI's job mounting one", lambda d: pod_template(one(d, "CronJob", SIBLING, NAMESPACE))["spec"].update(automountServiceAccountToken=True)),
    ]),
    ("its reach", check_reach, [
        ("`ory` not admitted to the admin port", admit_no_ory),
        ("egress isolated", isolate),
        ("Hydra's own label", lambda d: template(d)["metadata"].update(labels={"app": "hydra"})),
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

# --- keys, apart from the script's own ---------------------------------------

# A P-256 private key by its 32 bytes, as RFC 5915 has it, and a public one by
# its point, as RFC 5480 has it.
SEC1 = "30310201010420{}a00a06082a8648ce3d030107"
SPKI = "3059301306072a8648ce3d020106082a8648ce3d03010703420004"
ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def openssl(*arguments, given=None):
    return subprocess.run(["openssl", *arguments], input=given, capture_output=True, check=True).stdout


def thumbprint(jwk):
    return b64(hashlib.sha256(
        f'{{"crv":"{jwk["crv"]}","kty":"{jwk["kty"]}","x":"{jwk["x"]}","y":"{jwk["y"]}"}}'.encode()
    ).digest())


def jwk_of(number):
    d = number.to_bytes(32, "big")
    point = openssl("ec", "-inform", "DER", "-pubout", "-outform", "DER", given=bytes.fromhex(SEC1.format(d.hex())))[-64:]
    jwk = {"kty": "EC", "crv": "P-256", "x": b64(point[:32]), "y": b64(point[32:]), "d": b64(d), "alg": "ES256", "use": "sig"}
    return {**jwk, "kid": thumbprint(jwk)}


def verifies(private, public, directory):
    """Whether what the private half signs verifies by the public half."""
    message, signature = Path(directory, "message"), Path(directory, "signature")
    key, half = Path(directory, "private.der"), Path(directory, "public.der")
    message.write_text("signed")
    key.write_bytes(bytes.fromhex(SEC1.format(unb64(private["d"]).hex())))
    half.write_bytes(bytes.fromhex(SPKI) + unb64(public["x"]) + unb64(public["y"]))
    openssl("dgst", "-sha256", "-keyform", "DER", "-sign", str(key), "-out", str(signature), str(message))
    return subprocess.run(
        ["openssl", "dgst", "-sha256", "-keyform", "DER", "-verify", str(half), "-signature", str(signature), str(message)],
        capture_output=True,
    ).returncode == 0


# --- the stand-ins ------------------------------------------------------------

ACCOUNT_TOKEN = "account-token-of-the-job"
HYDRA_DEFAULTS = {"scope": "offline_access offline openid", "skip_consent": False, "metadata": {}}
# In answers the script has no use for, and must not print.
ANSWERED = ["registration-token-of-hydra", "client-secret-of-hydra", "words-of-the-api-server"]
SECRETS_PATH = f"/api/v1/namespaces/{HOME}/secrets"


def secret_of(content):
    text = content if isinstance(content, str) else json.dumps(content)
    return {
        "type": "Opaque", "metadata": {"name": SECRET, "namespace": HOME},
        "data": {KEY: base64.b64encode(text.encode()).decode()},
    }


class World:
    """An API server over TLS and Hydra v26.2.0's admin API, each answering by
    what it holds, but where `refusals` gives a status for a method, and where
    `raced` is a Secret another run creates just before this one's creation."""

    def __init__(self, certificate, secret=None, refusals=None, raced=None, hydra="honest"):
        self.secret, self.refusals, self.raced, self.hydra = secret, refusals or {}, raced, hydra
        self.clients, self.asked, self.declared = {"chug": {"client_id": "chug"}}, [], []
        world = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self):
                text = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, body = self.server.respond(self.command, self.path, json.loads(text or b"null"), self.headers)
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_PUT = do_POST = do_PATCH = do_DELETE = answer

        self.servers = []
        for respond, tls in ((self.kubernetes, True), (self.admin, False)):
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.respond = respond
            if tls:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(*certificate)
                server.socket = context.wrap_socket(server.socket, server_side=True)
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
            self.servers.append(server)
        self.api = f"https://127.0.0.1:{self.servers[0].server_port}"
        self.admin_url = f"http://127.0.0.1:{self.servers[1].server_port}"

    def close(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def kubernetes(self, method, path, body, headers):
        self.asked.append(method)
        refused = {"kind": "Status", "message": ANSWERED[2], "seen": self.secret}
        if headers["Authorization"] != f"Bearer {ACCOUNT_TOKEN}":
            return 401, refused
        if method in self.refusals:
            return self.refusals[method], refused
        if (method, path) == ("GET", f"{SECRETS_PATH}/{SECRET}"):
            return (200, self.secret) if self.secret else (404, refused)
        if (method, path) == ("POST", SECRETS_PATH):
            self.secret = self.secret or self.raced
            if self.secret:
                return 409, refused
            self.secret = body
            return 201, body
        return 403, refused

    def admin(self, method, path, body, headers):
        self.declared.append(method)
        if method == "POST" and path == "/admin/clients":
            wanted, status = body["client_id"], 201
        else:
            wanted, status = path.removeprefix("/admin/clients/"), 200
            if wanted not in self.clients:
                return 404, {}
        if method != "GET":
            if self.hydra == "refuses":
                return 400, {"sent": body}
            kept = {**HYDRA_DEFAULTS, **body}
            kept["scope"] = kept["scope"] or HYDRA_DEFAULTS["scope"]
            self.clients[wanted] = kept
            return status, {**kept, "registration_access_token": ANSWERED[0], "client_secret": ANSWERED[1]}
        return status, self.clients[wanted]


# --- the script, run ----------------------------------------------------------

HELD, OTHER = jwk_of(0x1234 << 200 | 0x77), jwk_of(0x4321 << 200 | 0x99)
# A key whose `x` begins with a zero byte.
SHORT = jwk_of(379)
PRESENT, WRITTEN = (["GET"], ["PUT", "POST", "GET"]), (["GET", "POST"], ["PUT", "POST", "GET"])
RACED = (["GET", "POST", "GET"], ["PUT", "POST", "GET"])

# (what it meets, the world, exit, (calls of the API server, calls of Hydra))
SCENARIOS = [
    ("no Secret", {}, 0, WRITTEN),
    ("a Secret with a key", {"secret": secret_of(HELD)}, 0, PRESENT),
    ("a key whose x begins with a zero byte", {"secret": secret_of(SHORT)}, 0, PRESENT),
    ("a Secret another made meanwhile", {"raced": secret_of(OTHER)}, 0, RACED),
    ("a malformed Secret another made meanwhile", {"raced": secret_of("{}")}, 1, (RACED[0], [])),
    ("a read refused 403", {"secret": secret_of(HELD), "refusals": {"GET": 403}}, 1, (["GET"], [])),
    ("a read failed 500", {"refusals": {"GET": 500}}, 1, (["GET"], [])),
    ("a creation refused 403", {"refusals": {"POST": 403}}, 1, (["GET", "POST"], [])),
    ("a creation failed 500", {"refusals": {"POST": 500}}, 1, (["GET", "POST"], [])),
    ("Hydra refusing", {"secret": secret_of(HELD), "hydra": "refuses"}, 1, (["GET"], ["PUT", "POST"])),
] + [
    (f"a Secret holding {what}", {"secret": secret}, 1, (["GET"], []))
    for what, secret in [
        ("no data", {"type": "Opaque", "metadata": {"name": SECRET}}),
        ("another key alone", {**secret_of(HELD), "data": {"other": ""}}),
        ("no JSON", secret_of("-----BEGIN PRIVATE KEY-----")),
        ("a list", secret_of([HELD])),
        ("the public half alone", secret_of({k: v for k, v in HELD.items() if k != "d"})),
        ("31 bytes for d", secret_of({**HELD, "d": b64(unb64(HELD["d"])[1:])})),
        ("zero for d", secret_of({**HELD, "d": b64(bytes(32))})),
        ("the group's order for d", secret_of({**HELD, "d": b64(ORDER.to_bytes(32, "big"))})),
        ("another key's public half", secret_of({**HELD, "x": OTHER["x"], "y": OTHER["y"]})),
        ("another curve's name", secret_of({**HELD, "crv": "P-384"})),
        ("another key's kid", secret_of({**HELD, "kid": OTHER["kid"]})),
    ]
]

OPENSSL = shutil.which("openssl")
# Stands before openssl on the script's PATH, and writes down what it is given.
RECORDER = """#!{python}
import os, sys
with open({seen!r}, "a") as file:
    file.write(repr((sys.argv, dict(os.environ))) + "\\n")
os.execv({openssl!r}, sys.argv)
"""


def forms(jwk):
    """The ways a private member could be written down."""
    d = unb64(jwk["d"])
    return [jwk["d"], d.hex(), base64.b64encode(d).decode().rstrip("="), str(int.from_bytes(d, "big")), secret_of(jwk)["data"][KEY]]


def judged(world, directory):
    """What is wrong with where a run that exited 0 left the two."""
    secret = world.secret
    if secret.get("type") != "Opaque" or set(secret["data"]) != {KEY}:
        return ["the Secret is not Opaque with key.json alone"]
    key = json.loads(base64.b64decode(secret["data"][KEY]))
    if key != jwk_of(int.from_bytes(unb64(key["d"]), "big")) or any(len(unb64(key[m])) != 32 for m in "xyd"):
        return ["the Secret does not hold a P-256 JWK of full-length members and its thumbprint"]
    held = world.clients.get("chug-events")
    public = {k: v for k, v in key.items() if k != "d"}
    out = []
    if held != {**HYDRA_DEFAULTS, **CLIENT, "jwks": {"keys": [public]}}:
        out.append("Hydra does not hold the client as declared with the public half alone")
    elif not verifies(key, held["jwks"]["keys"][0], directory):
        out.append("what the stored key signs does not verify by the registered one")
    return out


def run(world, directory, files_of):
    """The script run once: its result, and any private thing it let out."""
    seen = Path(directory, "openssl-seen")
    seen.write_text("")
    for name, text in files_of.items():
        Path(directory, name).write_text(text)
    result = subprocess.run(
        [sys.executable, "-I", *(str(Path(directory, n)) for n in (SCRIPT, DEFINITION)), world.admin_url, world.api, str(directory)],
        capture_output=True, text=True, timeout=60, env={"PATH": str(directory)},
    )
    let_out = result.stdout + result.stderr + seen.read_text()
    private = [ACCOUNT_TOKEN, *ANSWERED]
    for secret in (world.secret, world.raced):
        try:
            private += forms(json.loads(base64.b64decode(secret["data"][KEY])))
        except (KeyError, TypeError, ValueError):
            pass
    return result, ["it let out a private member, a token or an answer"] if any(p in let_out for p in private) else []


def prepared(directory, authority):
    Path(directory, "token").write_text(ACCOUNT_TOKEN + "\n")
    shutil.copy(authority, Path(directory, "ca.crt"))
    recorder = Path(directory, "openssl")
    recorder.write_text(RECORDER.format(python=sys.executable, seen=str(Path(directory, "openssl-seen")), openssl=OPENSSL))
    recorder.chmod(0o755)


def scenario(files_of, certificate, what, given, status, calls, trusted=None):
    """One run against an API server that serves `certificate`, by an account
    whose CA is `trusted`, or that certificate itself."""
    world = World(certificate, **copy.deepcopy(given))
    before = copy.deepcopy(world.secret or world.raced)
    with tempfile.TemporaryDirectory() as directory:
        prepared(directory, (trusted or certificate)[0])
        try:
            result, wrong = run(world, directory, files_of)
            if (result.returncode, (world.asked, world.declared)) != (status, calls):
                wrong.append(f"it exits {result.returncode} by {world.asked} and {world.declared}, not {status} by {calls}")
            if before and world.secret and world.secret != before:
                wrong.append("it changed a Secret it did not make")
            if status and not before and world.secret:
                wrong.append("it wrote a Secret and failed")
            if not status and not wrong:
                wrong += judged(world, directory)
        finally:
            world.close()
    return [f"{what}: {w}" for w in wrong]


def life(files_of, certificate):
    """One Secret and Hydra through four runs."""
    world = World(certificate)
    kept = lambda: copy.deepcopy((world.secret, world.clients))
    out = []

    def again(what):
        result, wrong = run(world, directory, files_of)
        if result.returncode:
            wrong.append(f"it exits {result.returncode}")
        out.extend(f"{what}: {w}" for w in wrong or judged(world, directory))
        return kept()

    with tempfile.TemporaryDirectory() as directory:
        prepared(directory, certificate[0])
        try:
            first = again("the first run")
            if not out and again("a second run") != first:
                out.append("a second run changes the Secret or the client")
            world.clients = {}
            if not out and again("a Hydra made anew")[0] != first[0]:
                out.append("a Hydra made anew changes the Secret")
            world.secret = None
            if not out and again("the Secret deleted")[1]["chug-events"]["jwks"] == first[1]["chug-events"]["jwks"]:
                out.append("deleting the Secret does not make another key")
        finally:
            world.close()
    return out


# Met by a server that would answer it as one with the key does.
UNTRUSTED = ("an API server whose certificate it does not trust", {"secret": secret_of(HELD)}, 1, ([], []))


def trial(files_of, certificate, stranger, pool):
    """Every scenario over one copy of the script, as futures; `stranger` is
    a certificate for the same address that the account's CA did not sign."""
    return [
        *(pool.submit(scenario, files_of, certificate, *case) for case in SCENARIOS),
        pool.submit(scenario, files_of, stranger, *UNTRUSTED, certificate),
        pool.submit(life, files_of, certificate),
    ]


def edited(name, before, after):
    if FILES[name].count(before) != 1:
        failures.append(f"{name} does not hold `{before}` once, so the copy broken there is not one")
    return {**FILES, name: FILES[name].replace(before, after)}


FILES = dict(files(LAYERS))
BROKEN = [
    ("a key made on any answer but a Secret", SCRIPT, "if status == 404:", "if status != 200:"),
    ("a lost race that fails", SCRIPT, "if status != 409:", "if True:"),
    ("a lost race that keeps its own key", SCRIPT, "if status == 201:", "if status in (201, 409):"),
    ("a Secret not held to its key", SCRIPT, "if private_jwk(d) != held:", "if False:"),
    ("d not held to the group", SCRIPT, "or not 0 < int.from_bytes(d) < ORDER", ""),
    ("coordinates without their zeros", SCRIPT, "base64url(point[:32])", 'base64url(point[:32].lstrip(b"\\0"))'),
    ("a kid that is no thumbprint", SCRIPT, '"kid": base64url(thumbprint)', '"kid": "chug-events"'),
    ("two keys in the Secret", SCRIPT, '"data": {KEY:', '"data": {"more": "", KEY:'),
    ("the private half registered", SCRIPT, 'if member != "d"', "if True"),
    ("any certificate trusted", SCRIPT, "context.verify_flags &= ~ssl.VERIFY_X509_STRICT", "context.check_hostname, context.verify_mode = False, ssl.CERT_NONE"),
    ("d printed", SCRIPT, "created, key {key['kid']}", "created, key {key['d']}"),
    ("the Secret printed", SCRIPT, "    return stored_key(secret)", "    print(secret)\n    return stored_key(secret)"),
    ("d in openssl's environment", SCRIPT, "timeout=60,", 'timeout=60, env={**__import__("os").environ, "D": d.hex()},'),
    ("Hydra's answer printed", DECLARE, "status, _ = call(\"PUT\", url, declared)", "status, _ = call(\"PUT\", url, declared); print(_)"),
    ("an empty scope", DEFINITION, '"scope": " "', '"scope": ""'),
]

with tempfile.TemporaryDirectory() as work:
    certificate, stranger = ((Path(work, f"{name}.crt"), Path(work, f"{name}.key")) for name in ("ca", "stranger"))
    for made, key in (certificate, stranger):
        openssl(
            "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "2",
            "-subj", "/CN=stand-in", "-addext", "subjectAltName=IP:127.0.0.1",
            "-out", str(made), "-keyout", str(key),
        )
    if len(unb64(SHORT["x"]).lstrip(b"\0")) == 32:
        failures.append("the key meant to have an x that begins with a zero byte has not")
    with ThreadPoolExecutor(max_workers=6) as pool:
        for found in trial(FILES, certificate, stranger, pool):
            failures += [f"the script, {wrong}" for wrong in found.result()]
        stop()
        trials = [(what, trial(edited(*change), certificate, stranger, pool)) for what, *change in BROKEN]
        for what, found in trials:
            if not any(f.result() for f in found):
                failures.append(f"the script: the copy broken by `{what}` is not refused")
stop()
print(
    f"AKS Hydra events client: {shown} broken copies of the render and {len(BROKEN)} of the script refused; "
    f"the script run {len(SCENARIOS) + 5} ways; held"
)

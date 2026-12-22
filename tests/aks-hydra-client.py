#!/usr/bin/env python3
"""Refuse a chug CLI's OAuth2 client that is not declared to Hydra as it has to
be, or is not kept there, read off what `kubectl kustomize` renders of the AKS
layer `ory`, and then run: its script against a stand-in Hydra.

    aks-hydra-client.py <repository root>

THE CLIENT is the JSON file the CronJob `hydra-client-chug`'s container reads,
through its mount, from a ConfigMap named for its content. It is CLIENT below,
each field and no other: a secret, a skipped consent, a lifespan or a CORS
origin is a field it does not have. Its redirect ends in a slash because Hydra
lets a loopback redirect take any port and matches its path exactly.

ITS KEEPING. The CronJob runs every ten minutes, unsuspended, one at a time,
so a Hydra whose database is made again gets the client back. It runs
cluster/aks/ory/declare-client.py on that file against the URL of the Service
`hydra-admin`, on the port it publishes, as a pod `ory`'s policies admit to the
admin port. No Service or budget in `ory` selects that pod. It runs one
container by digest, read-only, with no escalation or capability, no API token
and no Secret.

ITS SCRIPT, RUN against a stand-in that answers as Hydra v26.2.0's admin API
does -- PUT replaces a client whole and is 404 for one it does not hold, POST
makes one under the id given and is 409 for one it does -- creates the client
where it is missing, replaces it whole where it differs, does the same again
when run again, never changes its id nor touches another client, and prints no
registration token. It exits 1 when Hydra refuses it or keeps another value.

EACH CHECK IS SHOWN FAILING: the render must pass it, and each broken copy of
the render must be refused by it.

WHAT THIS CANNOT SEE: Hydra itself, and what the CLI sends it.
"""

import copy
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
ORY = ROOT / "cluster" / "aks" / "ory"
NAMESPACE, CRONJOB = "ory", "hydra-client-chug"
ADMIN_SERVICE = "hydra-admin"
CLIENT = {
    "client_id": "chug",
    "client_name": "chug",
    "token_endpoint_auth_method": "none",
    "grant_types": ["authorization_code", "refresh_token"],
    "response_types": ["code"],
    "scope": "openid offline_access",
    "audience": ["https://chug.chug.gy/door"],
    "redirect_uris": ["http://127.0.0.1/"],
}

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


def one(documents, kind, wanted):
    found = [
        d for d in documents
        if d["kind"] == kind and d["metadata"].get("namespace") == NAMESPACE and d["metadata"]["name"] == wanted
    ]
    if len(found) != 1:
        raise Refused(f"the layer renders {len(found)} {kind} {NAMESPACE}/{wanted}, not one")
    return found[0]


def template(documents):
    return one(documents, "CronJob", CRONJOB)["spec"]["jobTemplate"]["spec"]["template"]


def container(documents):
    containers = template(documents)["spec"]["containers"]
    if len(containers) != 1 or template(documents)["spec"].get("initContainers"):
        raise Refused(f"{CRONJOB} does not run one container alone")
    return containers[0]


def command(documents):
    """(script path, definition path, admin URL) of the container's command."""
    box = container(documents)
    words = (box.get("command") or []) + (box.get("args") or [])
    if len(words) != 5 or words[:2] != ["python3", "-I"]:
        raise Refused(f"{CRONJOB} runs {words}, not python3 -I <script> <definition> <admin>")
    return words[2:]


def mounted(documents, path):
    """The ConfigMap, and its key, the container reads `path` from."""
    directory, _, key = path.rpartition("/")
    mounts = [m for m in container(documents).get("volumeMounts") or [] if m["mountPath"] == directory and not m.get("subPath")]
    volumes = {v["name"]: v for v in template(documents)["spec"].get("volumes") or []}
    source = volumes.get(mounts[0]["name"], {}).get("configMap") if len(mounts) == 1 else None
    if not source or source.get("items") or not re.fullmatch(CRONJOB + r"-[a-z0-9]{10}", source["name"]):
        raise Refused(f"{path} is not read from a ConfigMap named for its content: {source}")
    configmap = one(documents, "ConfigMap", source["name"])
    if key not in configmap["data"]:
        raise Refused(f"ConfigMap {source['name']} holds no {key}")
    return configmap, key


def text_at(documents, path):
    configmap, key = mounted(documents, path)
    return configmap["data"][key]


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
    declared = json.loads(text_at(documents, command(documents)[1]))
    return [
        f"{field} is {declared.get(field, 'absent')!r}, not {CLIENT.get(field, 'absent')!r}"
        for field in sorted(set(CLIENT) | set(declared))
        if field not in CLIENT or field not in declared or declared[field] != CLIENT[field]
    ]


def check_keeping(documents):
    out = []
    spec = one(documents, "CronJob", CRONJOB)["spec"]
    if (spec["schedule"], spec.get("concurrencyPolicy"), spec.get("suspend", False)) != ("*/10 * * * *", "Forbid", False):
        out.append("it does not run every ten minutes, one at a time")
    pod, box = template(documents)["spec"], container(documents)
    security = box.get("securityContext") or {}
    if (
        not re.search(r"@sha256:[0-9a-f]{64}$", box["image"])
        or security.get("readOnlyRootFilesystem") is not True
        or security.get("allowPrivilegeEscalation") is not False
        or security.get("capabilities") != {"drop": ["ALL"]}
        or (pod.get("securityContext") or {}).get("runAsNonRoot") is not True
    ):
        out.append("its container is not by digest, unprivileged and read-only")
    if pod.get("automountServiceAccountToken") is not False or pod.get("serviceAccountName", "default") != "default":
        out.append("it mounts an API token or runs as another account")
    if re.search(r'"secret(Name|KeyRef|Ref)?"', json.dumps(pod)):
        out.append("it is given a Secret")
    if text_at(documents, command(documents)[0]) != (ORY / "declare-client.py").read_text():
        out.append("its script is not cluster/aks/ory/declare-client.py")
    return out


def check_reach(documents):
    out = []
    labels = template(documents)["metadata"].get("labels") or {}
    service = one(documents, "Service", ADMIN_SERVICE)
    (port,) = service["spec"]["ports"]
    url, wanted = command(documents)[2], f"http://{ADMIN_SERVICE}.{NAMESPACE}.svc.cluster.local:{port['port']}"
    if url != wanted:
        out.append(f"it asks {url}, not {wanted}")
    server = one(documents, "Deployment", "hydra")["spec"]["template"]
    if not selects({"matchLabels": service["spec"]["selector"]}, server["metadata"]["labels"]):
        raise Refused(f"{ADMIN_SERVICE} does not select Hydra's pods")
    (number,) = [
        p["containerPort"] for c in server["spec"]["containers"] for p in c.get("ports") or []
        if port["targetPort"] in (p.get("name"), p["containerPort"])
    ]
    admitting = [
        rule
        for d in documents
        if d["kind"] == "NetworkPolicy" and selects(d["spec"]["podSelector"], server["metadata"]["labels"])
        for rule in d["spec"].get("ingress") or []
        if any(p.get("port") == number for p in rule.get("ports") or [])
        and any(set(peer) == {"podSelector"} and selects(peer["podSelector"], labels) for peer in rule.get("from") or [])
    ]
    if not admitting:
        out.append(f"ory's policies do not admit it to Hydra's admin port, {number}")
    for d in documents:
        if d["kind"] == "Service" and d["spec"].get("selector") and selects({"matchLabels": d["spec"]["selector"]}, labels):
            out.append(f"Service {d['metadata']['name']} sends its clients to it")
        if d["kind"] == "PodDisruptionBudget" and selects(d["spec"]["selector"], labels):
            out.append(f"PodDisruptionBudget {d['metadata']['name']} counts it")
    return out


def define(**fields):
    """A broken definition: each field set, or taken out where it is None."""
    def change(documents):
        configmap, key = mounted(documents, command(documents)[1])
        declared = {**json.loads(configmap["data"][key]), **fields}
        configmap["data"][key] = json.dumps({k: v for k, v in declared.items() if v is not None})
    return change


def cron(**fields):
    return lambda documents: one(documents, "CronJob", CRONJOB)["spec"].update(fields)


def admit_no_ory(documents):
    for d in documents:
        if d["kind"] == "NetworkPolicy":
            d["spec"]["ingress"] = [r for r in d["spec"]["ingress"] if {"podSelector": {}} not in (r.get("from") or [])]


def edit_script(documents):
    configmap, key = mounted(documents, command(documents)[0])
    configmap["data"][key] += "\n# edited\n"


CHECKS = [
    ("the client", check_client, [(f"no {field}", define(**{field: None})) for field in CLIENT] + [
        ("another id", define(client_id="chug-cli")),
        ("another name", define(client_name="chug-cli")),
        ("a client that authenticates by secret", define(token_endpoint_auth_method="client_secret_basic")),
        ("a secret", define(client_secret="not-a-secret")),
        ("client_credentials granted", define(grant_types=CLIENT["grant_types"] + ["client_credentials"])),
        ("no refresh token", define(grant_types=["authorization_code"])),
        ("the implicit response", define(response_types=["code", "token"])),
        ("no offline_access", define(scope="openid")),
        ("the API's audience too", define(audience=CLIENT["audience"] + ["https://app.chug.gy/api"])),
        ("the redirect without its slash", define(redirect_uris=["http://127.0.0.1"])),
        ("a redirect off the loopback", define(redirect_uris=CLIENT["redirect_uris"] + ["https://chug.gy/"])),
        ("consent skipped", define(skip_consent=True)),
    ]),
    ("its keeping", check_keeping, [
        ("suspended", cron(suspend=True)),
        ("once a day", cron(schedule="0 4 * * *")),
        ("two at once", cron(concurrencyPolicy="Allow")),
        ("the image by tag alone", lambda d: container(d).update(image="python:3.15.3-slim-trixie")),
        ("an API token", lambda d: template(d)["spec"].update(automountServiceAccountToken=True)),
        ("Hydra's Secret in its environment", lambda d: container(d).update(envFrom=[{"secretRef": {"name": "hydra"}}])),
        ("another script", edit_script),
    ]),
    ("its reach", check_reach, [
        ("Hydra's public port", lambda d: container(d)["command"].__setitem__(4, "http://hydra-public.ory.svc.cluster.local:4444")),
        ("`ory` not admitted to the admin port", admit_no_ory),
        ("Hydra's own label", lambda d: template(d)["metadata"].update(labels={"app": "hydra"})),
    ]),
]


def run_check(check, documents):
    try:
        return check(documents)
    except Refused as error:
        return [str(error)]


try:
    LAYER = release_layer.kustomize(ORY)
except release_layer.Unrenderable as error:
    failures.append(str(error))
    stop()
shown = 0
for title, check, breakages in CHECKS:
    failures += [f"{title}: {found}" for found in run_check(check, LAYER)]
    if failures:
        continue
    for breakage, change in breakages:
        copied = copy.deepcopy(LAYER)
        change(copied)
        if not run_check(check, copied):
            failures.append(f"{title}: the broken copy `{breakage}` is not refused")
        shown += 1
stop()

# --- the script, run --------------------------------------------------------

DEFAULTS = {"skip_consent": False, "allowed_cors_origins": [], "metadata": {}}
TOKEN = "ory_at_registration"


class Hydra(BaseHTTPRequestHandler):
    """Hydra v26.2.0's admin API for clients, holding them in `clients`."""

    clients, calls, mode = {}, [], "honest"

    def log_message(self, *args):
        pass

    def answer(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        Hydra.calls.append(self.command)
        if self.command == "POST" and self.path == "/admin/clients":
            wanted, missing, status = body["client_id"], False, 201
            if wanted in Hydra.clients:
                return self.reply(409, {})
        else:
            wanted, status = self.path.removeprefix("/admin/clients/"), 200
            missing = wanted not in Hydra.clients
        if missing:
            return self.reply(404, {})
        if self.command != "GET":
            if Hydra.mode == "refuses":
                return self.reply(400, {})
            Hydra.clients[wanted] = {**DEFAULTS, **body}
            if Hydra.mode == "keeps another audience":
                Hydra.clients[wanted]["audience"] = []
            return self.reply(status, {**Hydra.clients[wanted], "registration_access_token": TOKEN})
        self.reply(status, Hydra.clients[wanted])

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_PUT = do_POST = answer


OTHER = {"client_id": "chuggy-ui", "client_name": "chuggy console"}
HELD = {**DEFAULTS, **CLIENT}
DRIFTED = {**HELD, "redirect_uris": ["http://127.0.0.1"], "skip_consent": True}
RUNS = [
    # (what Hydra holds of chug, how it answers, exit, calls)
    ("missing", None, "honest", 0, ["PUT", "POST", "GET"]),
    ("as declared", HELD, "honest", 0, ["PUT", "GET"]),
    ("changed by hand", DRIFTED, "honest", 0, ["PUT", "GET"]),
    ("missing, and Hydra refuses", None, "refuses", 1, ["PUT", "POST"]),
    ("held, and Hydra refuses", HELD, "refuses", 1, ["PUT"]),
    ("held, and Hydra keeps another audience", HELD, "keeps another audience", 1, ["PUT", "GET"]),
]
server = HTTPServer(("127.0.0.1", 0), Hydra)
threading.Thread(target=server.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as directory:
    script, definition = Path(directory, "declare-client.py"), Path(directory, "client.json")
    script.write_text(text_at(LAYER, command(LAYER)[0]))
    definition.write_text(text_at(LAYER, command(LAYER)[1]))
    for what, held, mode, status, calls in RUNS:
        Hydra.clients = {OTHER["client_id"]: OTHER, **({"chug": held} if held else {})}
        Hydra.mode, Hydra.calls = mode, []
        result = subprocess.run(
            [sys.executable, "-I", str(script), str(definition), f"http://127.0.0.1:{server.server_port}"],
            capture_output=True, text=True, timeout=30,
        )
        if (result.returncode, Hydra.calls) != (status, calls):
            failures.append(f"the script, {what}: exits {result.returncode} by {Hydra.calls}, not {status} by {calls}: {result.stderr}")
        if status == 0 and Hydra.clients != {OTHER["client_id"]: OTHER, "chug": HELD}:
            failures.append(f"the script, {what}: leaves Hydra holding {Hydra.clients}")
        if TOKEN in result.stdout + result.stderr:
            failures.append(f"the script, {what}: prints the registration token")
server.shutdown()
stop()
print(f"AKS Hydra client: {shown} broken copies refused; the script run {len(RUNS)} ways; held")

#!/usr/bin/env python3
"""Refuse a `drift` layer that is more than a nightly read of infra/cloudflare,
read off `kubectl kustomize` output, and run its two scripts.

    aks-drift.py <repository root> <busybox bin> <work directory>

THE LAYER IS ITS OWN. cluster/aks/flux declares `drift`, reading `fabric` at
./cluster/aks/drift, waiting on no other layer, and substituting from
`azure-settings`, required.

ONE IDENTITY, AND NOTHING GRANTED. The namespace `drift` enforces, audits and
warns `restricted`. Across everything the entry point renders it holds OBJECTS
and nothing else, so no Role, binding, Secret or second workload: the service
accounts `cloudflare-planner`, which names its client ID's setting and asks for
a token of 86400 seconds, and `default`, neither with an API token; and two
policies, which let nothing in and let a Job's pod out to DNS and HTTPS alone,
never to the metadata service or Azure's host address. No binding of any kind
has a subject there, by account, user or group. A ClusterRoleBinding of another
subject reaches `drift` as it does every namespace, and is left to
tests/aks-azure-apply.py, which refuses each that grants a write but those it
names.

ONE CRONJOB, WHICH PLANS AND RECORDS. `cloudflare-plan` runs at 04:30 UTC, once
and never retried, as `cloudflare-planner` with no API token, on the pool the
applier's run file selects and with no toleration. `fetch`, `terraform` and
`plan` are init containers in that order and `record` the one container, each
exactly the command, environment and mounts below: `plan` is given
infra/cloudflare in `plan` mode, `record` mounts what it reads read-only, and
Azure's token is kept from `fetch` and `terraform`. Each runs the image and the
security context the applier's step of that name does. The commit is read from
the repository and branch bootstrap.yaml's `fabric` reads. What holds a secret
is on a memory volume, and the providers are not. `drift-scripts` carries
exactly the seven files the containers run, each as the tree has it,
unsubstituted; apply.sh is not one.

readers.py READS WHAT readers.tf WRITES, run by this Python against an Entra
and a Key Vault on loopback. It asks Entra for the vault's scope in exchange
for the pod's token, and the vault for the secret readers.tf names; the program
gets the readers beside the rest of the environment, and its arguments; the
names alone are printed. Two accounts, three, and every key readers.tf's secret
has are taken. A key that is a path, an ARM_ name or another TF_VAR_, an empty
or numeric value, no default account, a list, no JSON and a 403 each run
nothing, and print no value.

head.sh FETCHES ONE COMMIT, run under BusyBox, which the fetch image's `sh` is,
from another directory, with this check's `git` and `fetch.sh`. One line naming
the branch is fetched by its hash, which COMMIT_FILE then holds. No line, two,
a short or uppercase hash and another ref fetch nothing, a branch that is an
option or holds a space is never asked for, and none of them, nor a fetch that
fails, writes COMMIT_FILE.

WHAT THIS CANNOT SEE: that Azure's webhook honours `skip-containers`; what the
account layer grants the identity; that the readers may read what a plan
refreshes; the bindings no layer renders; and the applier's own scripts, which
tests/azure-apply-steps.py runs.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
BUSYBOX = Path(sys.argv[2]).absolute()
WORK = Path(sys.argv[3]).resolve()
AKS = ROOT / "cluster" / "aks"
LAYER = NAMESPACE = "drift"
ACCOUNT = "cloudflare-planner"
CRONJOB = "cloudflare-plan"
SCRIPTS = "drift-scripts"
SETTINGS = [{"kind": "ConfigMap", "name": "azure-settings"}]
SUBSTITUTE = "kustomize.toolkit.fluxcd.io/substitute"
OBJECTS = [
    ("ConfigMap", SCRIPTS),
    ("CronJob", CRONJOB),
    ("NetworkPolicy", "default-deny"),
    ("NetworkPolicy", "plan-egress"),
    ("ServiceAccount", ACCOUNT),
    ("ServiceAccount", "default"),
]
GROUPS = {"system:serviceaccounts", f"system:serviceaccounts:{NAMESPACE}"}
RESTRICTED = {f"pod-security.kubernetes.io/{mode}": "restricted" for mode in ("enforce", "audit", "warn")}
IDENTITY = {
    "azure.workload.identity/client-id": "${CLOUDFLARE_PLANNER_CLIENT_ID}",
    "azure.workload.identity/service-account-token-expiration": "86400",
}
POLICIES = {
    "default-deny": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
    "plan-egress": {
        "podSelector": {"matchExpressions": [{"key": "batch.kubernetes.io/job-name", "operator": "Exists"}]},
        "policyTypes": ["Egress"],
        "egress": [
            {
                "to": [{
                    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
                }],
                "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}],
            },
            {
                "to": [
                    {"ipBlock": {"cidr": "0.0.0.0/0", "except": [
                        "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
                        "192.168.0.0/16", "168.63.129.16/32",
                    ]}},
                    {"ipBlock": {"cidr": "10.0.0.0/8", "except": ["10.42.0.0/16", "10.43.0.0/16"]}},
                ],
                "ports": [{"protocol": "TCP", "port": 443}],
            },
        ],
    },
}
SCHEDULE = {
    "schedule": "30 4 * * *",
    "timeZone": "Etc/UTC",
    "concurrencyPolicy": "Forbid",
    "startingDeadlineSeconds": 3600,
}
JOB = {"backoffLimit": 0, "activeDeadlineSeconds": 3600}
# Each script by its path in the tree, and where the volume puts it.
SCRIPT_FILES = {
    "fetch.sh": ("cluster/build-system/fetch.sh", "fetch.sh"),
    "head.sh": ("cluster/aks/drift/head.sh", "head.sh"),
    "readers.py": ("cluster/aks/drift/readers.py", "readers.py"),
    "fetch-terraform.py": ("cluster/aks/azure-apply/fetch-terraform.py", "azure-apply/fetch-terraform.py"),
    "environment.sh": ("cluster/aks/azure-apply/environment.sh", "azure-apply/environment.sh"),
    "plan.sh": ("cluster/aks/azure-apply/plan.sh", "azure-apply/plan.sh"),
    "record.py": ("cluster/aks/azure-apply/record.py", "azure-apply/record.py"),
}
VOLUMES = {
    "plan": {"emptyDir": {"medium": "Memory", "sizeLimit": "512Mi"}},
    "tools": {"emptyDir": {}},
    "providers": {"emptyDir": {}},
    "tmp": {"emptyDir": {}},
}
INIT = ["fetch", "terraform", "plan"]
WITHOUT_AZURE = ["fetch", "terraform"]
PYTHON = ["python3", "-I", "-B"]
COMMANDS = {
    "fetch": ["/bin/sh", "/scripts/head.sh"],
    "terraform": [*PYTHON, "/scripts/azure-apply/fetch-terraform.py"],
    "plan": [*PYTHON, "/scripts/readers.py", "/bin/sh", "/scripts/azure-apply/plan.sh"],
    "record": [*PYTHON, "/scripts/azure-apply/record.py"],
}
# `fetch`'s URL and BRANCH are bootstrap.yaml's, added below.
ENVIRONMENTS = {
    "fetch": {"DIRECTORY": "/plan/source", "COMMIT_FILE": "/plan/commit"},
    "terraform": {"TOOLS_DIR": "/tools"},
    "plan": {
        "ROOT": "infra/cloudflare",
        "MODE": "plan",
        "SOURCE_DIR": "/plan/source",
        "WORK_DIR": "/plan/work",
        "TOOLS_DIR": "/tools",
        "PROVIDERS_DIR": "/providers",
        "ARM_SUBSCRIPTION_ID": "${SUBSCRIPTION_ID}",
        "KEY_VAULT_URI": "${KEY_VAULT_URI}",
    },
    "record": {
        "MODE": "plan",
        "CHECK": "infra/cloudflare",
        "COMMIT_FILE": "/plan/commit",
        "WORK_DIR": "/plan/work",
        "LOGS_INGESTION_ENDPOINT": "${LOGS_INGESTION_ENDPOINT}",
        "DRIFT_RULE_ID": "${DRIFT_RULE_ID}",
    },
}
# Each mount by its path: the volume, and whether it is read-only.
MOUNTS = {
    "fetch": {"/scripts": ("scripts", True), "/plan": ("plan", False), "/tmp": ("tmp", False)},
    "terraform": {"/scripts": ("scripts", True), "/tools": ("tools", False)},
    "plan": {
        "/scripts": ("scripts", True),
        "/plan": ("plan", False),
        "/tools": ("tools", True),
        "/providers": ("providers", False),
    },
    "record": {"/scripts": ("scripts", True), "/plan": ("plan", True)},
}
CONTAINER_FIELDS = {
    "name", "image", "imagePullPolicy", "command", "env", "resources", "securityContext", "volumeMounts",
}

# From the tree, not beside this file: a check runs this file alone.
_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


def same(what, found, wanted):
    check(found == wanted, f"{what} is {found}, not {wanted}")


def finish():
    for failure in failures:
        print(f"aks-drift: {failure}", file=sys.stderr)
    if failures:
        raise SystemExit(1)


def key(document):
    metadata = document.get("metadata") or {}
    return (document.get("kind"), metadata.get("namespace"), metadata.get("name"))


# --- the layer --------------------------------------------------------------

layers = {}
try:
    for declared in release_layer.kustomize(AKS / "flux"):
        if declared.get("kind") == "Kustomization":
            layers[declared["metadata"]["name"]] = (declared, release_layer.render(ROOT, declared))
except release_layer.Unrenderable as error:
    check(False, str(error))
check(LAYER in layers, f"cluster/aks/flux declares no layer `{LAYER}`")
finish()

spec = layers[LAYER][0]["spec"]
same(f"layer {LAYER}'s source", spec.get("sourceRef"), {"kind": "GitRepository", "name": "fabric"})
same(f"layer {LAYER}'s path", spec.get("path"), f"./cluster/aks/{LAYER}")
check(not spec.get("dependsOn"), f"layer {LAYER} waits on {spec.get('dependsOn')}, and is a layer of its own")
same(f"layer {LAYER}'s substituteFrom", (spec.get("postBuild") or {}).get("substituteFrom"), SETTINGS)

everything = [document for _, rendered in layers.values() for document in rendered]

# --- the namespace, and who is in it ----------------------------------------

namespaces = [d for d in everything if key(d) == ("Namespace", None, NAMESPACE)]
check(len(namespaces) == 1, f"{len(namespaces)} layers declare Namespace {NAMESPACE}, not one")
for namespace in namespaces:
    labels = namespace["metadata"].get("labels") or {}
    same(f"Namespace {NAMESPACE}'s pod security", {k: labels.get(k) for k in RESTRICTED}, RESTRICTED)

here = {}
for document in everything:
    kind, namespace, name = key(document)
    if namespace == NAMESPACE:
        # The ConfigMap's name carries its content's hash.
        here.setdefault((kind, re.sub(r"-[a-z0-9]{10}$", "", name) if kind == "ConfigMap" else name), []).append(document)
same(f"what {NAMESPACE} holds", sorted(k for k, found in here.items() for _ in found), OBJECTS)
if set(OBJECTS) - set(here):
    finish()

for name in (ACCOUNT, "default"):
    same(f"ServiceAccount {name}'s automount", here["ServiceAccount", name][0].get("automountServiceAccountToken"), False)
same(f"ServiceAccount {ACCOUNT}'s annotations", here["ServiceAccount", ACCOUNT][0]["metadata"].get("annotations"), IDENTITY)
for name, wanted in POLICIES.items():
    same(f"NetworkPolicy {name}", here["NetworkPolicy", name][0].get("spec"), wanted)

for binding in everything:
    if binding.get("kind") not in ("RoleBinding", "ClusterRoleBinding"):
        continue
    for subject in binding.get("subjects") or []:
        kind, name = subject.get("kind"), str(subject.get("name"))
        namespace = subject.get("namespace") or binding["metadata"].get("namespace")
        check(
            not (kind == "ServiceAccount" and namespace == NAMESPACE)
            and not (kind == "Group" and name in GROUPS)
            and not (kind == "User" and name.startswith(f"system:serviceaccount:{NAMESPACE}:")),
            f"{binding['kind']} {binding['metadata'].get('namespace', '')}/{binding['metadata']['name']} "
            f"binds {kind} {name}, a subject in {NAMESPACE}",
        )

# --- the CronJob ------------------------------------------------------------

bootstrap = [d for d in yaml.safe_load_all((AKS / "bootstrap.yaml").read_text()) if d]
fabric = next(d for d in bootstrap if key(d) == ("GitRepository", "flux-system", "fabric"))["spec"]
ENVIRONMENTS["fetch"] |= {"URL": fabric["url"], "BRANCH": fabric["ref"]["branch"]}
task = next(d for d in layers["azure-apply"][1] if key(d) == ("Task", "chuggy-apply", "apply-azure"))
applier = {step["name"]: step for step in task["spec"]["steps"]}
run_file = yaml.safe_load((AKS / "azure-apply" / "runs" / "apply-azure-run.yaml").read_text())
POOL = run_file["spec"]["taskRunTemplate"]["podTemplate"]["nodeSelector"]

cronjob = dict(here["CronJob", CRONJOB][0]["spec"])
job = dict(cronjob.pop("jobTemplate")["spec"])
template = job.pop("template")
pod = template["spec"]
same(f"CronJob {CRONJOB}'s schedule", cronjob, SCHEDULE)
same(f"CronJob {CRONJOB}'s Job", job, JOB)
same("the pod's workload identity label", (template["metadata"].get("labels") or {}).get("azure.workload.identity/use"), "true")
skipped = (template["metadata"].get("annotations") or {}).get("azure.workload.identity/skip-containers", "")
same("the pod's skip-containers", skipped.split(";"), WITHOUT_AZURE)
same("the pod's service account", pod.get("serviceAccountName"), ACCOUNT)
same("the pod's automount", pod.get("automountServiceAccountToken"), False)
same("the pod's restartPolicy", pod.get("restartPolicy"), "Never")
same("the pod's nodeSelector", pod.get("nodeSelector"), POOL)
check("tolerations" not in pod, f"the pod tolerates {pod.get('tolerations')}")

volumes = {volume["name"]: {k: v for k, v in volume.items() if k != "name"} for volume in pod.get("volumes") or []}
configmap = here["ConfigMap", SCRIPTS][0]
scripts = volumes.pop("scripts", {})
same("the pod's volumes but `scripts`", volumes, VOLUMES)
placed = {"configMap": {
    "name": configmap["metadata"]["name"],
    "items": [{"key": name, "path": path} for name, (_, path) in SCRIPT_FILES.items()],
}}
same("the volume `scripts`", scripts, placed)
same(f"{SCRIPTS}' files", sorted(configmap.get("data") or {}), sorted(SCRIPT_FILES))
for name, (path, _) in SCRIPT_FILES.items():
    check((configmap.get("data") or {}).get(name) == (ROOT / path).read_text(), f"{SCRIPTS}' {name} is not {path}")
same(f"{SCRIPTS}' substitution", (configmap["metadata"].get("annotations") or {}).get(SUBSTITUTE), "disabled")

same("the init containers", [c["name"] for c in pod.get("initContainers") or []], INIT)
same("the containers", [c["name"] for c in pod["containers"]], ["record"])
for container in (pod.get("initContainers") or []) + pod["containers"]:
    name = container["name"]
    if name not in COMMANDS:
        continue
    check(set(container) <= CONTAINER_FIELDS, f"container {name} sets {sorted(set(container) - CONTAINER_FIELDS)}")
    same(f"container {name}'s command", container.get("command"), COMMANDS[name])
    given = container.get("env") or []
    same(f"container {name}'s environment", {e["name"]: e.get("value") for e in given}, ENVIRONMENTS[name])
    check(len(given) == len(ENVIRONMENTS[name]), f"container {name} is given a variable twice")
    mounts = {m["mountPath"]: (m["name"], m.get("readOnly", False)) for m in container.get("volumeMounts") or []}
    same(f"container {name}'s mounts", mounts, MOUNTS[name])
    for field in ("image", "securityContext"):
        same(f"container {name}'s {field}", container.get(field), applier[name].get(field))

# --- readers.py -------------------------------------------------------------

READERS_TF = (ROOT / "infra/cloudflare/readers.tf").read_text()
secret = re.search(r'resource "azurerm_key_vault_secret" "readers" \{\n(.*?)\n\}', READERS_TF, re.S)
named = re.search(r'^  name\s*=\s*"([^"]+)"', secret[1], re.M) if secret else None
encoded = re.search(r"jsonencode\(\{\n(.*?)\n  \}\)", secret[1], re.S) if secret else None
SECRET = named[1] if named else None
KEYS = re.findall(r"^\s*(\w+)\s*=", encoded[1], re.M) if encoded else []
check(SECRET and KEYS, "infra/cloudflare/readers.tf names no Key Vault secret `readers` of a JSON object")
finish()

FEDERATED, ISSUED, VALUE = "FEDERATED-TOKEN-VALUE", "ISSUED-ACCESS-TOKEN", "READER-TOKEN-VALUE"
CLIENT, TENANT = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
PROGRAM = WORK / "program.py"
PROGRAM.write_text(
    "import json, os, sys\n"
    "open(sys.argv[1], 'w').write(json.dumps([sys.argv[2:], dict(os.environ)]))\n"
)


class Azure(BaseHTTPRequestHandler):
    """Entra's token endpoint, and a vault holding `held` under readers.tf's
    name and answering `status`."""

    asked, status, held = [], 200, ""

    def log_message(self, *arguments):
        pass

    def reply(self, status, body):
        body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        form = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        Azure.asked.append((self.path, dict(urllib.parse.parse_qsl(form))))
        self.reply(200, {"access_token": ISSUED})

    def do_GET(self):
        Azure.asked.append((self.path, self.headers.get("Authorization")))
        if urllib.parse.urlsplit(self.path).path != f"/secrets/{SECRET}":
            self.reply(404, {"error": {"code": "SecretNotFound"}})
        elif Azure.status != 200:
            self.reply(Azure.status, {"error": {"code": "Forbidden"}})
        else:
            self.reply(200, {"value": Azure.held})


server = ThreadingHTTPServer(("127.0.0.1", 0), Azure)
threading.Thread(target=server.serve_forever, daemon=True).start()
ADDRESS = f"http://127.0.0.1:{server.server_address[1]}"
ASKED = [
    (f"/{TENANT}/oauth2/v2.0/token", {
        "grant_type": "client_credentials",
        "client_id": CLIENT,
        "scope": "https://vault.azure.net/.default",
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
        "client_assertion": FEDERATED,
    }),
    (f"/secrets/{SECRET}?api-version=7.4", f"Bearer {ISSUED}"),
]


def read(name, held, status=200):
    """Run readers.py over a vault holding `held`. (exit, what the program was
    given or None, printed, the environment readers.py was given)"""
    base = WORK / f"readers-{name}"
    base.mkdir()
    (base / "token").write_text(FEDERATED)
    environment = {
        "PATH": str(BUSYBOX), "KEPT": "kept", "KEY_VAULT_URI": f"{ADDRESS}/", "AZURE_AUTHORITY_HOST": f"{ADDRESS}/",
        "AZURE_TENANT_ID": TENANT, "AZURE_CLIENT_ID": CLIENT, "AZURE_FEDERATED_TOKEN_FILE": str(base / "token"),
        "no_proxy": "127.0.0.1",
    }
    Azure.asked.clear()
    Azure.status, Azure.held = status, held if isinstance(held, str) else json.dumps(held)
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(AKS / LAYER / "readers.py"),
         sys.executable, "-I", str(PROGRAM), str(base / "given"), "an argument", "another"],
        env=environment, capture_output=True, text=True,
    )
    printed = result.stdout + result.stderr
    for value in (VALUE, FEDERATED, ISSUED):
        check(value not in printed, f"readers.py, {name}: printed {value}: {printed}")
    given = json.loads((base / "given").read_text()) if (base / "given").exists() else None
    return result.returncode, given, printed, environment


def tokens(*names):
    return {name: f"{VALUE}-{index}" for index, name in enumerate(names)}


DEFAULT, SECOND, THIRD = "CLOUDFLARE_API_TOKEN", "TF_VAR_personal_token_admin", "TF_VAR_company_token_admin"
for name, readers in {
    "two": tokens(DEFAULT, SECOND),
    "three": tokens(DEFAULT, SECOND, THIRD),
    "readers-tf": tokens(*KEYS),
}.items():
    status, given, printed, environment = read(name, readers)
    check(status == 0 and given is not None, f"readers.py, {name}: exit {status}, ran {given is not None}: {printed}")
    same(f"readers.py, {name}: what it asked", Azure.asked, ASKED)
    same(f"readers.py, {name}: what it printed", printed, f"readers: {' '.join(sorted(readers))}\n")
    if given:
        same(f"readers.py, {name}: the program's arguments", given[0], ["an argument", "another"])
        # A Python adds names of its own to an environment, a wrapped one more.
        wanted = environment | readers
        same(f"readers.py, {name}: the program's environment", {k: given[1].get(k) for k in wanted}, wanted)

GOOD = tokens(DEFAULT, SECOND)
for name, held in {
    "a-path": GOOD | {"PATH": VALUE},
    "an-arm-name": GOOD | {"ARM_CLIENT_ID": VALUE},
    "another-tf-var": GOOD | {"TF_VAR_account_name": VALUE},
    "a-newline": GOOD | {f"{SECOND}\n": VALUE},
    "an-empty-value": GOOD | {THIRD: ""},
    "a-numeric-value": GOOD | {THIRD: 7},
    "no-default": tokens(SECOND, THIRD),
    "a-list": [DEFAULT, VALUE],
    "not-json": f'{{"{DEFAULT}": {VALUE}',
}.items():
    status, given, printed, _ = read(name, held)
    check(status == 1 and given is None and "nothing is run" in printed,
          f"readers.py, {name}: exit {status}, ran {given is not None}: {printed}")
status, given, printed, _ = read("a-403", GOOD, status=403)
check(status == 1 and given is None and "403" in printed, f"readers.py, a-403: exit {status}, ran {given is not None}: {printed}")
server.shutdown()

# --- head.sh ----------------------------------------------------------------

URL, HASH, OTHER = "https://fabric.invalid/fabric.git", "0123456789abcdef" * 2 + "01234567", "f" * 40
SH = BUSYBOX / "sh"


def script(path, text):
    path.write_text(f"#!{SH}\nset -eu\n{text}")
    path.chmod(0o755)


def head(name, answer, branch="main", fetches=0):
    """Run head.sh where git answers `answer`. (exit, git's arguments, what
    fetch.sh was given, COMMIT_FILE's text, printed); None for what never was."""
    base = WORK / f"head-{name}"
    (base / "bin").mkdir(parents=True)
    (base / "scripts").mkdir()
    (base / "elsewhere").mkdir()
    (base / "scripts/head.sh").write_text((AKS / LAYER / "head.sh").read_text())
    (base / "answer").write_text(answer)
    script(base / "bin/git", f"printf '%s\\n' \"$@\" >{base}/asked\ncat {base}/answer\n")
    # It notes COMMIT_FILE where that is written before the fetch has ended.
    script(
        base / "scripts/fetch.sh",
        f"printf '%s\\n' \"$URL\" \"$COMMIT\" \"$DIRECTORY\" >{base}/fetched\n"
        f"[ ! -e \"$COMMIT_FILE\" ] || echo early >>{base}/fetched\nexit {fetches}\n",
    )
    result = subprocess.run(
        [str(SH), str(base / "scripts/head.sh")], cwd=base / "elsewhere", capture_output=True, text=True,
        env={"PATH": f"{base / 'bin'}:{BUSYBOX}", "URL": URL, "BRANCH": branch, "DIRECTORY": str(base / "source"),
             "COMMIT_FILE": str(base / "commit")},
    )
    left = [(base / name).read_text() if (base / name).exists() else None for name in ("asked", "fetched", "commit")]
    return (result.returncode, *left, result.stdout + result.stderr)


LINE = f"{HASH}\trefs/heads/main\n"
status, asked, fetched, commit, printed = head("one", LINE)
check(status == 0, f"head.sh, one: exit {status}: {printed}")
same("head.sh, one: what git was asked", asked, f"ls-remote\n{URL}\nrefs/heads/main\n")
same("head.sh, one: what fetch.sh was given", fetched, f"{URL}\n{HASH}\n{WORK / 'head-one' / 'source'}\n")
same("head.sh, one: COMMIT_FILE", commit, f"{HASH}\n")

for name, answer in {
    "none": "",
    "two": f"{OTHER}\trefs/heads/x/refs/heads/main\n{LINE}",
    "twice": LINE * 2,
    "short": LINE[1:],
    "long": f"0{LINE}",
    "upper": f"{HASH.upper()}\trefs/heads/main\n",
    "another-ref": f"{HASH}\trefs/heads/other\n",
    "a-longer-ref": f"{HASH}\trefs/heads/x/refs/heads/main\n",
}.items():
    status, _, fetched, commit, printed = head(name, answer)
    check(status == 1 and fetched is None and commit is None,
          f"head.sh, {name}: exit {status}, fetched {fetched!r}, wrote {commit!r}: {printed}")
for name, branch in {"option": "--upload-pack=x", "spaced": "main other", "glob": "ma*n"}.items():
    status, asked, fetched, commit, printed = head(name, f"{HASH}\trefs/heads/{branch}\n", branch=branch)
    check(status == 1 and asked is None and fetched is None and commit is None,
          f"head.sh, branch {name}: exit {status}, asked {asked!r}, fetched {fetched!r}, wrote {commit!r}: {printed}")
status, _, fetched, commit, printed = head("failed-fetch", LINE, fetches=1)
check(status != 0 and fetched is not None and "early" not in fetched and commit is None,
      f"head.sh, failed-fetch: exit {status}, fetched {fetched!r}, wrote {commit!r}: {printed}")

finish()
print(f"AKS drift: {NAMESPACE} holds {ACCOUNT} alone, which is granted nothing in the cluster, and plans infra/cloudflare each night as the readers, records what differs, and applies nothing")

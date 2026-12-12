#!/usr/bin/env python3
"""Refuse an AKS layer whose admission policies the cluster's API server would
refuse, by creating each one in a kube-apiserver of the cluster's minor
version.

    aks-admission-policies.py <repository root> <tofu output -json sample> <work directory>

kube-apiserver, etcd and kubectl are found on PATH.

A POLICY'S CEL IS COMPILED WHEN IT IS CREATED, AND A POLICY THAT DOES NOT
COMPILE IS REFUSED, which fails its layer's apply whole: Flux applies nothing
of it past the namespaces. No reading of the YAML can say what compiles,
because the CEL environment is the API server's and grows with its version.
So every admission policy and policy binding, validating and mutating, of
every layer cluster/aks/flux/ declares is rendered as kustomize-controller
renders it, substituted from the settings cluster/aks/settings.py renders out
of the sample, and created, the policies first, in an API server started here
over an etcd started here. Every refusal is reported, not the first.

THE SERVER IS THE CLUSTER'S MINOR. The kube-apiserver on PATH has to report
the minor infra/azure/environments/production.tfvars sets as
`kubernetes_version`, so an upgrade of the cluster is an upgrade of this.

THE HOSTED WORKERS' POLICIES ARE ALSO RUN, against that server
(cluster/aks/chuggy-apps/workers.yaml). Each request below is a server-side
dry run, made as the account it names by impersonation:
  - a worker pod the scheduler creates in `chuggy-work` gains the pool's
    toleration, keeps the tolerations and node selector it had, and has each
    `registry.chuggy.internal/` image named under the Container Registry at
    the same digest. Images under another host are not changed;
  - the same pod from any other account in `chuggy-work`, or from the
    scheduler in another namespace, is not changed, and is refused if it
    carries the toleration;
  - a Deployment or CronJob carrying the toleration is refused, in
    `chuggy-work` and anywhere else;
  - an ordinary pod in another namespace is admitted unchanged.
A policy takes effect a moment after it is created, so each check is retried
until it holds or a minute passes.

A LAYER WITH NO POLICY IS A RUN THAT DID NOT HAPPEN. The layers declare
policies today; a render that finds none has stopped reading them, and that is
refused rather than passed.

WHAT THIS CANNOT SEE: policies a HelmRelease's chart renders, which are
helm-controller's; and the type checking a policy's status reports against
the schemas of the kinds it matches and its params, which warns and does not
refuse, and needs the CRDs, Tekton's and Flux's, installed.
"""

import importlib.util
import json
import re
import secrets
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
SAMPLE = Path(sys.argv[2]).resolve()
WORK = Path(sys.argv[3]).resolve()
AKS = ROOT / "cluster" / "aks"
TFVARS = ROOT / "infra" / "azure" / "environments" / "production.tfvars"
DISABLED = "kustomize.toolkit.fluxcd.io/substitute"
KINDS = (
    "ValidatingAdmissionPolicy",
    "MutatingAdmissionPolicy",
    "ValidatingAdmissionPolicyBinding",
    "MutatingAdmissionPolicyBinding",
)

failures = []


def refuse(message):
    failures.append(message)


def cannot_run(message):
    print(f"cannot run: {message}", file=sys.stderr)
    raise SystemExit(2)


def kustomize(path):
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        cannot_run(f"{path} does not render: {result.stderr.strip()}")
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def substituted(document, settings):
    """The document as Flux applies it, every `${NAME}` the setting's."""
    annotations = (document.get("metadata") or {}).get("annotations") or {}
    if annotations.get(DISABLED) == "disabled":
        return document
    text = json.dumps(document)
    for variable, value in settings.items():
        text = text.replace("${" + variable + "}", value)
    return json.loads(text)


# --- the policies, as Flux applies them -------------------------------------

rendered_settings = subprocess.run(
    [sys.executable, str(AKS / "settings.py")], input=SAMPLE.read_text(), capture_output=True, text=True
)
if rendered_settings.returncode != 0:
    cannot_run(f"settings.py refused the sample: {rendered_settings.stderr.strip()}")
settings = yaml.safe_load(rendered_settings.stdout)["data"]

# `chuggy` and `chuggy-migrate` read chuggy's release, rendered as
# tests/aks-release-layer.py builds one.
_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)


def layer_documents(layer):
    try:
        return release_layer.render(ROOT, layer)
    except release_layer.Unrenderable as error:
        cannot_run(str(error))


policies = []
for layer in kustomize(AKS / "flux"):
    for document in layer_documents(layer):
        if document.get("apiVersion", "").startswith("admissionregistration.k8s.io/") and document.get("kind") in KINDS:
            policies.append((layer["metadata"]["name"], substituted(document, settings)))
if not any(document["kind"] == "ValidatingAdmissionPolicy" for _, document in policies):
    cannot_run("no layer under cluster/aks/flux renders a ValidatingAdmissionPolicy")
policies.sort(key=lambda found: KINDS.index(found[1]["kind"]))

# --- the hosted workers' policies, run -------------------------------------

SCHEDULER = "system:serviceaccount:chuggy:chuggy-scheduler"
WORKER_TOLERATION = {"key": "chuggy.dev/node-role", "operator": "Equal", "value": "worker", "effect": "NoSchedule"}
WORKER_SELECTOR = {"chuggy.dev/node-role": "worker"}
DIGEST = "@sha256:" + "ab" * 32


def worker_pod(namespace, tolerations=None):
    """A pod as the scheduler builds a worker: on the pool by selector, its
    images named under gtr's registry host, and a sidecar's under another."""
    spec = {
        "serviceAccountName": "chuggy-worker",
        "automountServiceAccountToken": False,
        "nodeSelector": dict(WORKER_SELECTOR),
        "initContainers": [{"name": "runtime", "image": "registry.chuggy.internal/chuggy/worker-runtime" + DIGEST}],
        "containers": [
            {"name": "worker", "image": "registry.chuggy.internal/chuggy/worker" + DIGEST},
            {"name": "postgres", "image": "postgres:18.4-alpine3.23" + DIGEST},
        ],
    }
    if tolerations is not None:
        spec["tolerations"] = tolerations
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "worker", "namespace": namespace},
        "spec": spec,
    }


def deployment(namespace):
    pod = worker_pod(namespace, [WORKER_TOLERATION])
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "beside-the-workers", "namespace": namespace},
        "spec": {
            "selector": {"matchLabels": {"app": "beside-the-workers"}},
            "template": {"metadata": {"labels": {"app": "beside-the-workers"}}, "spec": pod["spec"]},
        },
    }


def cronjob(namespace):
    pod = worker_pod(namespace, [WORKER_TOLERATION])
    pod["spec"]["restartPolicy"] = "Never"
    return {
        "apiVersion": "batch/v1",
        "kind": "CronJob",
        "metadata": {"name": "beside-the-workers", "namespace": namespace},
        "spec": {"schedule": "0 0 * * *", "jobTemplate": {"spec": {"template": {"spec": pod["spec"]}}}},
    }


def hosted_workers(kubectl, registry):
    """Each claim of the header's on the hosted workers, as a list of what
    did not hold; empty when all of them did."""

    def dry_run(document, user):
        result = subprocess.run(
            kubectl + [f"--as={user}", "create", "--dry-run=server", "-o", "json", "-f", "-"],
            input=json.dumps(document),
            capture_output=True,
            text=True,
        )
        return (json.loads(result.stdout), None) if result.returncode == 0 else (None, result.stderr.strip())

    def tolerations(pod):
        return [t for t in pod["spec"].get("tolerations", []) if t.get("key") == WORKER_TOLERATION["key"]]

    def images(pod):
        return [c["image"] for c in pod["spec"].get("initContainers", []) + pod["spec"]["containers"]]

    def unchanged(sent, user, what):
        pod, error = dry_run(sent, user)
        if pod is None:
            return [f"{what} is refused: {error}"]
        wrong = []
        if tolerations(pod) != tolerations(sent):
            wrong.append(f"{what} has its worker tolerations changed to {tolerations(pod)}")
        if images(pod) != images(sent):
            wrong.append(f"{what} has its images changed to {images(pod)}")
        if pod["spec"].get("nodeSelector") != sent["spec"].get("nodeSelector"):
            wrong.append(f"{what} has its node selector changed to {pod['spec'].get('nodeSelector')}")
        return wrong

    def ordinary():
        pod = worker_pod("elsewhere")
        del pod["spec"]["nodeSelector"]
        return pod

    def refused(document, user, what):
        made, error = dry_run(document, user)
        if made is not None:
            return [f"{what} is admitted"]
        if "chuggy.dev/node-role=worker" not in error:
            return [f"{what} is refused, but not by the hosted workers' policy: {error}"]
        return []

    def scheduler_pod():
        sent = worker_pod("chuggy-work", [{"key": "example.com/other", "operator": "Exists"}])
        pod, error = dry_run(sent, SCHEDULER)
        if pod is None:
            return [f"the scheduler's worker pod is refused: {error}"]
        wrong = []
        if pod["spec"].get("tolerations", [])[:1] != sent["spec"]["tolerations"]:
            wrong.append(f"the scheduler's worker pod loses the toleration it carried: {pod['spec'].get('tolerations')}")
        if tolerations(pod) != [WORKER_TOLERATION]:
            wrong.append(f"the scheduler's worker pod tolerates {tolerations(pod)}, not the pool's taint once")
        if pod["spec"].get("nodeSelector") != WORKER_SELECTOR:
            wrong.append(f"the scheduler's worker pod's node selector is {pod['spec'].get('nodeSelector')}")
        expected = [
            registry + "/chuggy/worker-runtime" + DIGEST,
            registry + "/chuggy/worker" + DIGEST,
            "postgres:18.4-alpine3.23" + DIGEST,
        ]
        if images(pod) != expected:
            wrong.append(f"the scheduler's worker pod pulls {images(pod)}, not {expected}")
        return wrong

    def scheduler_pod_tolerating():
        pod, error = dry_run(worker_pod("chuggy-work", [WORKER_TOLERATION]), SCHEDULER)
        if pod is None:
            return [f"the scheduler's worker pod already carrying the toleration is refused: {error}"]
        if tolerations(pod) != [WORKER_TOLERATION]:
            return [f"the scheduler's worker pod already carrying the toleration tolerates {tolerations(pod)}"]
        return []

    other = "system:serviceaccount:chuggy-work:chuggy-worker"
    checks = [
        scheduler_pod,
        scheduler_pod_tolerating,
        lambda: unchanged(worker_pod("chuggy-work"), other, "a worker pod another account creates in chuggy-work"),
        lambda: unchanged(worker_pod("chuggy-work"), "admin", "a worker pod an administrator creates in chuggy-work"),
        lambda: unchanged(worker_pod("elsewhere"), SCHEDULER, "a pod the scheduler creates outside chuggy-work"),
        lambda: unchanged(ordinary(), "admin", "an ordinary pod in another namespace"),
        lambda: refused(worker_pod("chuggy-work", [WORKER_TOLERATION]), other,
                        "a pod tolerating the pool another account creates in chuggy-work"),
        lambda: refused(worker_pod("chuggy-work", [{"key": "chuggy.dev/node-role", "operator": "Exists"}]), "admin",
                        "a pod tolerating the pool's key an administrator creates in chuggy-work"),
        lambda: refused(worker_pod("elsewhere", [WORKER_TOLERATION]), SCHEDULER,
                        "a pod tolerating the pool the scheduler creates outside chuggy-work"),
        lambda: refused(worker_pod("elsewhere", [WORKER_TOLERATION]), "admin",
                        "a pod tolerating the pool in another namespace"),
        lambda: refused(deployment("chuggy-work"), SCHEDULER, "a Deployment tolerating the pool in chuggy-work"),
        lambda: refused(deployment("elsewhere"), "admin", "a Deployment tolerating the pool in another namespace"),
        lambda: refused(cronjob("elsewhere"), "admin", "a CronJob tolerating the pool in another namespace"),
        lambda: unchanged(worker_pod("elsewhere", [{"operator": "Exists"}]), "admin",
                          "a pod tolerating every taint, as AKS's DaemonSets do,"),
    ]
    for namespace in ("chuggy", "chuggy-work", "elsewhere"):
        subprocess.run(kubectl + ["create", "namespace", namespace], check=True, capture_output=True)
        subprocess.run(
            kubectl + ["-n", namespace, "create", "serviceaccount", "chuggy-worker"], check=True, capture_output=True
        )
    deadline = time.monotonic() + 60
    while True:
        wrong = [finding for check in checks for finding in check()]
        if not wrong or time.monotonic() > deadline:
            return wrong
        time.sleep(2)


# --- the server -------------------------------------------------------------

wanted = re.search(r'^kubernetes_version\s*=\s*"(\d+\.\d+)"', TFVARS.read_text(), re.MULTILINE)
if not wanted:
    cannot_run(f"{TFVARS} sets no kubernetes_version")
version = subprocess.run(["kube-apiserver", "--version"], capture_output=True, text=True).stdout
started = re.search(r"v(\d+\.\d+)\.", version)
if not started or started.group(1) != wanted.group(1):
    cannot_run(f"kube-apiserver is {version.strip()}, and the cluster is {wanted.group(1)}")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


WORK.mkdir(parents=True, exist_ok=True)
token = secrets.token_hex(16)
(WORK / "tokens.csv").write_text(f"{token},admin,admin,system:masters\n")
subprocess.run(
    ["openssl", "genrsa", "-out", str(WORK / "service-account.key"), "2048"], check=True, capture_output=True
)
etcd_client, etcd_peer, secure = free_port(), free_port(), free_port()
logs = {name: open(WORK / f"{name}.log", "w") for name in ("etcd", "kube-apiserver")}
processes = [
    subprocess.Popen(
        [
            "etcd",
            f"--data-dir={WORK / 'etcd'}",
            f"--listen-client-urls=http://127.0.0.1:{etcd_client}",
            f"--advertise-client-urls=http://127.0.0.1:{etcd_client}",
            f"--listen-peer-urls=http://127.0.0.1:{etcd_peer}",
            f"--initial-advertise-peer-urls=http://127.0.0.1:{etcd_peer}",
            f"--initial-cluster=default=http://127.0.0.1:{etcd_peer}",
        ],
        stdout=logs["etcd"],
        stderr=subprocess.STDOUT,
    ),
    subprocess.Popen(
        [
            "kube-apiserver",
            f"--etcd-servers=http://127.0.0.1:{etcd_client}",
            "--bind-address=127.0.0.1",
            "--advertise-address=127.0.0.1",
            f"--secure-port={secure}",
            f"--cert-dir={WORK / 'certificates'}",
            f"--token-auth-file={WORK / 'tokens.csv'}",
            "--authorization-mode=AlwaysAllow",
            f"--service-account-key-file={WORK / 'service-account.key'}",
            f"--service-account-signing-key-file={WORK / 'service-account.key'}",
            "--service-account-issuer=https://kubernetes.default.svc",
            "--service-cluster-ip-range=10.0.0.0/24",
        ],
        stdout=logs["kube-apiserver"],
        stderr=subprocess.STDOUT,
    ),
]

try:
    insecure = ssl.create_default_context()
    insecure.check_hostname = False
    insecure.verify_mode = ssl.CERT_NONE
    deadline = time.monotonic() + 120
    while True:
        if any(process.poll() is not None for process in processes):
            cannot_run(f"etcd or kube-apiserver exited; their logs are in {WORK}")
        try:
            request = urllib.request.Request(
                f"https://127.0.0.1:{secure}/readyz", headers={"Authorization": f"Bearer {token}"}
            )
            if urllib.request.urlopen(request, context=insecure, timeout=5).status == 200:
                break
        except OSError:
            pass
        if time.monotonic() > deadline:
            cannot_run(f"kube-apiserver is not ready after two minutes; its log is {WORK / 'kube-apiserver.log'}")
        time.sleep(1)

    kubectl = ["kubectl", f"--server=https://127.0.0.1:{secure}", "--insecure-skip-tls-verify", f"--token={token}"]
    for layer, document in policies:
        created = subprocess.run(kubectl + ["create", "-f", "-"], input=json.dumps(document), capture_output=True, text=True)
        if created.returncode != 0:
            refuse(f"layer {layer}: kube-apiserver {started.group(1)} refuses {document['kind']} "
                   f"{document['metadata']['name']}: {created.stderr.strip()}")
    if not failures:
        for finding in hosted_workers(kubectl, settings["REGISTRY_LOGIN_SERVER"]):
            refuse(f"hosted workers: {finding}")
finally:
    # The server first: one whose etcd has gone waits on it and does not exit.
    for process in reversed(processes):
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS admission policies: {len(policies)} created in kube-apiserver {started.group(1)}")

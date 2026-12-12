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
So every ValidatingAdmissionPolicy and ValidatingAdmissionPolicyBinding of
every layer cluster/aks/flux/ declares is rendered as kustomize-controller
renders it, substituted from the settings cluster/aks/settings.py renders out
of the sample, and created, the policies first, in an API server started here
over an etcd started here. Every refusal is reported, not the first.

THE SERVER IS THE CLUSTER'S MINOR. The kube-apiserver on PATH has to report
the minor infra/azure/environments/production.tfvars sets as
`kubernetes_version`, so an upgrade of the cluster is an upgrade of this.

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
KINDS = ("ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding")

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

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

THE POLICIES OF `chuggy-apply` ARE RUN TOO (cluster/aks/azure-apply/
admission.yaml), over Tekton's CRDs from the vendored release and Flux's
GitRepository's from cluster/flux-system/gotk-components.yaml, each installed
and `Established` before any policy is created, and `fabric-azure` as the
layer renders it, holding a commit and a digest set through the status
subresource. The run file is written from it as run-trigger.sh writes it:
  - created as `build-trigger` in `apply` mode or in `plan`, it is admitted;
  - with `mode: destroy` or `mode: Apply`, another commit, another URL or
    another digest, a `pipelineSpec` for its `pipelineRef`, `taskRunSpecs`
    beside its spec, or without its annotation, it is refused;
  - a pod there from Tekton's controller is admitted, and from an
    administrator refused; a TaskRun from the controller in `apply` or
    `plan` mode is admitted, and from an administrator, or from the
    controller with `mode: destroy`, refused.

THE POLICIES ON THE ORCHESTRATOR'S TRIGGER ARE RUN TOO (cluster/aks/chug-triggers/
admission.yaml), over the source `chug` as its layer renders it, holding a
commit. The run file written from it is admitted from the trigger's account, and
refused from it with another commit, another image, a parameter more, steps of
its own beside the Task, another account, a label, an annotation, or in another
namespace; a person's run at another commit is admitted. Then the source is
deleted: a person's run in `chug-build` and one in another namespace are
admitted, and one from the trigger with steps of its own is still refused.
Each refusal is held to its own rule's message, read off the policy: a
policy whose param does not resolve refuses everything, and a refusal for
that reason would otherwise pass for any of these.

THE POLICY ON THE ORCHESTRATOR'S KEY IS RUN TOO (cluster/aks/ory/
chug-events-client.yaml). The Secret chug-events-key in `chug`, Opaque with
`key.json` alone, is admitted from the account `hydra-client-chug-events`, and
refused from it under another name or a generated one, in another namespace, of
another type, or with another key, one more or none. An administrator's Secret
of any name is admitted.

THE POLICY ON THE TEST PEOPLE'S SECRET IS RUN THE SAME WAY (cluster/aks/ory/
test-people.yaml): the Secret chug-test-people, with `people.json` alone, from
the account `kratos-test-people`.

A LAYER WITH NO POLICY IS A RUN THAT DID NOT HAPPEN. The layers declare
policies today; a render that finds none has stopped reading them, and that is
refused rather than passed.

WHAT THIS CANNOT SEE: policies a HelmRelease's chart renders, which are
helm-controller's; the type checking a policy's status reports against the
schemas of the kinds it matches and its params, which warns and does not
refuse; and Tekton's webhook, which in the cluster defaults a run before
admission reads it, and is not run here.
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
azure_source = None
chug_source = None
for layer in kustomize(AKS / "flux"):
    for document in layer_documents(layer):
        if document.get("apiVersion", "").startswith("admissionregistration.k8s.io/") and document.get("kind") in KINDS:
            policies.append((layer["metadata"]["name"], substituted(document, settings)))
        metadata = document.get("metadata") or {}
        if (document.get("kind"), metadata.get("namespace"), metadata.get("name")) == ("GitRepository", "flux-system", "fabric-azure"):
            azure_source = substituted(document, settings)
        if (document.get("kind"), metadata.get("namespace"), metadata.get("name")) == ("GitRepository", "chug-build", "chug"):
            chug_source = substituted(document, settings)
if chug_source is None:
    cannot_run("no layer under cluster/aks/flux renders the GitRepository chug-build/chug")
if azure_source is None:
    cannot_run("no layer under cluster/aks/flux renders the GitRepository flux-system/fabric-azure")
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


# --- the runs in chuggy-apply ----------------------------------------------

TEKTON_RELEASE = ROOT / "cluster" / "build-system" / "vendor" / "tekton-v1.12.0" / "release.yaml"
FLUX_COMPONENTS = ROOT / "cluster" / "flux-system" / "gotk-components.yaml"
RUN_FILE = AKS / "azure-apply" / "runs" / "apply-azure-run.yaml"
APPLY = "chuggy-apply"
BUILD_TRIGGER = "system:serviceaccount:chuggy-triggers:build-trigger"
AZURE_COMMIT = "c" * 40
AZURE_DIGEST = "sha256:" + "d" * 64


def definitions():
    """Tekton's CRDs, and Flux's GitRepository's."""
    tekton = [d for d in yaml.safe_load_all(TEKTON_RELEASE.read_text()) if d and d.get("kind") == "CustomResourceDefinition"]
    flux = [
        d for d in yaml.safe_load_all(FLUX_COMPONENTS.read_text())
        if d and d.get("kind") == "CustomResourceDefinition"
        and d["metadata"]["name"] == "gitrepositories.source.toolkit.fluxcd.io"
    ]
    if not tekton or len(flux) != 1:
        cannot_run(f"{TEKTON_RELEASE} or {FLUX_COMPONENTS} holds no CRD to install")
    return tekton + flux


def tekton_controller():
    """The user Tekton's controller acts as: the account its Deployment in the
    vendored release runs as."""
    found = [
        d for d in yaml.safe_load_all(TEKTON_RELEASE.read_text())
        if d and d.get("kind") == "Deployment" and d["metadata"]["name"] == "tekton-pipelines-controller"
    ]
    if len(found) != 1:
        cannot_run(f"{TEKTON_RELEASE} declares {len(found)} Deployments tekton-pipelines-controller")
    account = found[0]["spec"]["template"]["spec"].get("serviceAccountName")
    return f"system:serviceaccount:{found[0]['metadata']['namespace']}:{account}"


def message(name, fragment):
    """The message of the one validation of the policy whose expression holds
    the fragment."""
    policy = next((d for _, d in policies if d["kind"] == "ValidatingAdmissionPolicy" and d["metadata"]["name"] == name), None)
    found = [v["message"] for v in (policy or {}).get("spec", {}).get("validations", []) if fragment in v["expression"]]
    if len(found) != 1:
        cannot_run(f"policy {name} has {len(found)} validations holding `{fragment}`, not one")
    return " ".join(found[0].split())


def azure_runs(kubectl):
    """Each claim of the header's on `chuggy-apply`, as a list of what did not
    hold; empty when all of them did."""
    controller = tekton_controller()
    url = azure_source["spec"]["url"]
    rules = {
        "mode": message("apply-azure-runs-the-run-file", 'param.name == "mode"'),
        "source": message("apply-azure-runs-the-run-file", "params.status.artifact"),
        "spec": message("apply-azure-runs-the-run-file", "variables.spec"),
        "annotation": message("apply-azure-runs-the-run-file", "annotations.all("),
        "creator": message("apply-azure-pods-are-tektons", "request.userInfo.username"),
        "taskrun": message("apply-azure-pods-are-tektons", '"taskruns"'),
    }

    def dry_run(document, user):
        result = subprocess.run(
            kubectl + [f"--as={user}", "create", "--dry-run=server", "-o", "json", "-f", "-"],
            input=json.dumps(document),
            capture_output=True,
            text=True,
        )
        return result.returncode == 0, " ".join(result.stderr.split())

    def admitted(document, user, what):
        made, error = dry_run(document, user)
        return [] if made else [f"{what} is refused: {error}"]

    def refused(document, user, rule, what):
        made, error = dry_run(document, user)
        if made:
            return [f"{what} is admitted"]
        if rules[rule] not in error:
            return [f"{what} is refused, but not by the rule `{rules[rule]}`: {error}"]
        return []

    def run(commit=AZURE_COMMIT, address=None, digest=AZURE_DIGEST):
        text = (
            RUN_FILE.read_text()
            .replace("@source-url@", address or url)
            .replace("@source-commit@", commit)
            .replace("@source-inputs@", digest)
        )
        return yaml.safe_load(text)

    def in_mode(mode):
        found = run()
        for param in found["spec"]["params"]:
            if param["name"] == "mode":
                param["value"] = mode
        return found

    def own_pipeline():
        found = run()
        del found["spec"]["pipelineRef"]
        found["spec"]["pipelineSpec"] = {"tasks": [{"name": "apply", "taskRef": {"name": "apply-azure"}}]}
        return found

    def task_run_specs():
        found = run()
        found["spec"]["taskRunSpecs"] = [{"pipelineTaskName": "apply", "serviceAccountName": "default"}]
        return found

    def unannotated():
        found = run()
        del found["metadata"]["annotations"]
        return found

    def pod():
        return {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"generateName": "apply-azure-", "namespace": APPLY},
            "spec": {
                "serviceAccountName": "azure-applier",
                "automountServiceAccountToken": False,
                "containers": [{"name": "step-plan", "image": "busybox" + DIGEST}],
            },
        }

    def taskrun(mode="plan"):
        return {
            "apiVersion": "tekton.dev/v1",
            "kind": "TaskRun",
            "metadata": {"generateName": "apply-azure-apply-", "namespace": APPLY},
            "spec": {
                "taskRef": {"name": "apply-azure"},
                "params": [
                    {"name": "url", "value": url},
                    {"name": "commit", "value": AZURE_COMMIT},
                    {"name": "mode", "value": mode},
                ],
            },
        }

    checks = [
        lambda: admitted(run(), BUILD_TRIGGER, "the run file, written from fabric-azure, as build-trigger"),
        lambda: admitted(in_mode("apply"), BUILD_TRIGGER, "the run file in apply mode, as build-trigger"),
        lambda: admitted(in_mode("plan"), BUILD_TRIGGER, "the run file in plan mode, as build-trigger"),
        lambda: refused(in_mode("destroy"), BUILD_TRIGGER, "mode", "the run file in destroy mode"),
        lambda: refused(in_mode("Apply"), BUILD_TRIGGER, "mode", "the run file in mode Apply"),
        lambda: refused(run(commit="e" * 40), BUILD_TRIGGER, "source", "the run file at another commit"),
        lambda: refused(run(address="https://github.com/example/elsewhere.git"), BUILD_TRIGGER, "source",
                        "the run file at another URL"),
        lambda: refused(run(digest="sha256:" + "e" * 64), BUILD_TRIGGER, "source", "the run file for other inputs"),
        lambda: refused(own_pipeline(), BUILD_TRIGGER, "spec", "the run file with a pipelineSpec for its pipelineRef"),
        lambda: refused(task_run_specs(), BUILD_TRIGGER, "spec", "the run file with taskRunSpecs beside its spec"),
        lambda: refused(unannotated(), BUILD_TRIGGER, "annotation", "the run file without its annotation"),
        lambda: admitted(pod(), controller, "a pod in chuggy-apply from Tekton's controller"),
        lambda: refused(pod(), "admin", "creator", "a pod in chuggy-apply from an administrator"),
        lambda: admitted(taskrun("apply"), controller, "a TaskRun in apply mode from Tekton's controller"),
        lambda: admitted(taskrun("plan"), controller, "a TaskRun in plan mode from Tekton's controller"),
        lambda: refused(taskrun(), "admin", "creator", "a TaskRun from an administrator"),
        lambda: refused(taskrun("destroy"), controller, "taskrun", "a TaskRun in destroy mode from Tekton's controller"),
    ]
    deadline = time.monotonic() + 60
    while True:
        wrong = [finding for check in checks for finding in check()]
        if not wrong or time.monotonic() > deadline:
            return wrong
        time.sleep(2)


# --- the orchestrator's trigger ---------------------------------------------

CHUG_RUN_FILE = AKS / "chug-build" / "runs" / "build-chug-run.yaml"
CHUG_TRIGGER = "system:serviceaccount:chug-triggers:build-trigger"
CHUG_RUN_POLICY = "chug-trigger-creates-the-run-file"
CHUG_COMMIT_POLICY = "chug-trigger-builds-what-chug-holds"


def chug_runs(kubectl):
    """Each claim of the header's on the orchestrator's trigger, as a list of
    what did not hold; empty when all of them did."""
    rules = {
        "kind": message(CHUG_RUN_POLICY, "request.namespace"),
        "label": message(CHUG_RUN_POLICY, "metadata.labels"),
        "annotation": message(CHUG_RUN_POLICY, "metadata.annotations"),
        "spec": message(CHUG_RUN_POLICY, "variables.spec"),
        "params": message(CHUG_RUN_POLICY, 'param.name != "image"'),
        "source": message(CHUG_COMMIT_POLICY, "params.status.artifact"),
    }

    def run(change=lambda found: None, commit=AZURE_COMMIT):
        found = yaml.safe_load(CHUG_RUN_FILE.read_text().replace("@source-commit@", commit))
        change(found)
        return found

    def tried(what, document, rule=None, user=CHUG_TRIGGER):
        result = subprocess.run(
            kubectl + [f"--as={user}", "create", "--dry-run=server", "-o", "json", "-f", "-"],
            input=json.dumps(document),
            capture_output=True,
            text=True,
        )
        error = " ".join(result.stderr.split())
        if rule is None:
            return [] if result.returncode == 0 else [f"{what} is refused: {error}"]
        if result.returncode == 0:
            return [f"{what} is admitted"]
        return [] if rules[rule] in error else [f"{what} is refused, but not by the rule `{rules[rule]}`: {error}"]

    other = "e" * 40
    checks = [
        ("the run file, written from chug", run(), None),
        ("the run file at another commit", run(commit=other), "source"),
        ("the run file for another image", run(lambda r: r["spec"]["params"][1].update(value="chug/other")), "params"),
        ("a parameter more", run(lambda r: r["spec"]["params"].append({"name": "x", "value": "y"})), "params"),
        ("steps of its own", run(lambda r: r["spec"].update(taskSpec={"steps": [{"name": "x", "image": "x"}]})), "spec"),
        ("another account", run(lambda r: r["spec"].update(serviceAccountName="default")), "spec"),
        ("a label", run(lambda r: r["metadata"].update(labels={"x": "y"})), "label"),
        ("an annotation", run(lambda r: r["metadata"].update(annotations={"x": "y"})), "annotation"),
        ("a run in another namespace", run(lambda r: r["metadata"].update(namespace="elsewhere")), "kind"),
        ("a person's run at another commit", run(commit=other), None, "admin"),
    ]

    def settled(checks):
        deadline = time.monotonic() + 60
        while True:
            wrong = [finding for check in checks for finding in tried(*check)]
            if not wrong or time.monotonic() > deadline:
                return wrong
            time.sleep(2)

    wrong = settled(checks)
    if wrong:
        return wrong
    subprocess.run(
        kubectl + ["-n", "chug-build", "delete", "gitrepositories.source.toolkit.fluxcd.io", "chug"],
        check=True, capture_output=True,
    )
    # The first is refused until the server has seen the source go, so the rest
    # are not passed on the source it still remembers.
    return settled([
        ("with no source, the run file at another commit", run(commit=other)),
        ("with no source, a person's run", run(commit=other), None, "admin"),
        ("with no source, a person's run in another namespace",
         run(lambda r: r["metadata"].update(namespace="elsewhere")), None, "admin"),
        ("with no source, steps of its own",
         run(lambda r: r["spec"].update(taskSpec={"steps": [{"name": "x", "image": "x"}]})), "spec"),
    ])


# --- the Secrets a job in `ory` makes in `chug` --------------------------------

# (what the Secret is, the job's account in `ory`, its policy, the Secret, its key)
MADE_SECRETS = (
    ("the orchestrator's key", "hydra-client-chug-events", "hydra-client-chug-events-creates-its-key",
     "chug-events-key", "key.json"),
    ("the test people's Secret", "kratos-test-people", "kratos-test-people-creates-its-secret",
     "chug-test-people", "people.json"),
)


def made_secret(kubectl, account, policy, name, key):
    """Each claim of the header's on a Secret a job makes, as a list of what
    did not hold; empty when all of them did."""
    rules = {
        "name": message(policy, "request.namespace"),
        "type": message(policy, "object.type"),
        "data": message(policy, "object.data"),
    }

    def secret(type="Opaque", data=(key,), namespace="chug", **metadata):
        return {
            "apiVersion": "v1",
            "kind": "Secret",
            "type": type,
            "metadata": {"namespace": namespace, **(metadata or {"name": name})},
            "data": {each: "e30=" for each in data},
        }

    checks = [
        ("the job's Secret", secret(), None),
        ("another name", secret(name="chug-server"), "name"),
        ("a generated name", secret(generateName=name), "name"),
        ("another namespace", secret(namespace="elsewhere"), "name"),
        ("another type", secret(type="example.com/other"), "type"),
        ("an account's token Secret",
         secret(type="kubernetes.io/service-account-token", name=name,
                annotations={"kubernetes.io/service-account.name": "default"}), "type"),
        ("another key", secret(data=("token",)), "data"),
        ("a key more", secret(data=(key, "token")), "data"),
        ("no key", secret(data=()), "data"),
        ("an administrator's Secret", secret(name="chug-server", data=("server.json",)), None, "admin"),
    ]

    def tried(what, document, rule, user=f"system:serviceaccount:ory:{account}"):
        result = subprocess.run(
            kubectl + [f"--as={user}", "create", "--dry-run=server", "-o", "name", "-f", "-"],
            input=json.dumps(document),
            capture_output=True,
            text=True,
        )
        error = " ".join(result.stderr.split())
        if rule is None:
            return [] if result.returncode == 0 else [f"{what} is refused: {error}"]
        if result.returncode == 0:
            return [f"{what} is admitted"]
        return [] if rules[rule] in error else [f"{what} is refused, but not by the rule `{rules[rule]}`: {error}"]

    deadline = time.monotonic() + 60
    while True:
        wrong = [finding for check in checks for finding in tried(*check)]
        if not wrong or time.monotonic() > deadline:
            return wrong
        time.sleep(2)


def install_kinds_and_source(kubectl):
    """Tekton's and Flux's kinds, `Established`; then the namespaces, the
    account a run's pods name, and `fabric-azure` and `chug` holding a commit
    and a digest."""
    names = []
    for definition in definitions():
        created = subprocess.run(kubectl + ["create", "-f", "-"], input=json.dumps(definition), capture_output=True, text=True)
        if created.returncode != 0:
            cannot_run(f"CRD {definition['metadata']['name']} is refused: {created.stderr.strip()}")
        names.append(f"crd/{definition['metadata']['name']}")
    waited = subprocess.run(
        kubectl + ["wait", "--for=condition=Established", "--timeout=60s"] + names, capture_output=True, text=True
    )
    if waited.returncode != 0:
        cannot_run(f"the CRDs are not Established: {waited.stderr.strip()}")
    for namespace in ("flux-system", APPLY, "chug-build"):
        subprocess.run(kubectl + ["create", "namespace", namespace], check=True, capture_output=True)
    subprocess.run(kubectl + ["-n", APPLY, "create", "serviceaccount", "azure-applier"], check=True, capture_output=True)
    for source in (azure_source, chug_source):
        install_source(kubectl, source)


def install_source(kubectl, rendered):
    """The source as its layer renders it, holding a commit and a digest."""
    namespace, name = rendered["metadata"]["namespace"], rendered["metadata"]["name"]
    source = {key: value for key, value in rendered.items() if key != "status"}
    created = subprocess.run(kubectl + ["create", "-f", "-"], input=json.dumps(source), capture_output=True, text=True)
    if created.returncode != 0:
        cannot_run(f"GitRepository {name} is refused: {created.stderr.strip()}")
    status = {
        "status": {
            "artifact": {
                "revision": f"main@sha1:{AZURE_COMMIT}",
                "digest": AZURE_DIGEST,
                "path": f"gitrepository/{namespace}/{name}/{AZURE_COMMIT}.tar.gz",
                "url": f"http://source-controller.flux-system.svc.cluster.local./gitrepository/{namespace}/{name}/latest.tar.gz",
                "lastUpdateTime": "2026-01-01T00:00:00Z",
            }
        }
    }
    patched = subprocess.run(
        kubectl + ["-n", namespace, "patch", "gitrepositories.source.toolkit.fluxcd.io", name,
                   "--subresource=status", "--type=merge", "-p", json.dumps(status)],
        capture_output=True,
        text=True,
    )
    if patched.returncode != 0:
        cannot_run(f"GitRepository {name}'s status is refused: {patched.stderr.strip()}")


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
    install_kinds_and_source(kubectl)
    for layer, document in policies:
        created = subprocess.run(kubectl + ["create", "-f", "-"], input=json.dumps(document), capture_output=True, text=True)
        if created.returncode != 0:
            refuse(f"layer {layer}: kube-apiserver {started.group(1)} refuses {document['kind']} "
                   f"{document['metadata']['name']}: {created.stderr.strip()}")
    if not failures:
        for finding in hosted_workers(kubectl, settings["REGISTRY_LOGIN_SERVER"]):
            refuse(f"hosted workers: {finding}")
        for finding in azure_runs(kubectl):
            refuse(f"chuggy-apply: {finding}")
        for finding in chug_runs(kubectl):
            refuse(f"the orchestrator's trigger: {finding}")
        subprocess.run(kubectl + ["create", "namespace", "chug"], check=True, capture_output=True)
        for what, *made in MADE_SECRETS:
            for finding in made_secret(kubectl, *made):
                refuse(f"{what}: {finding}")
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

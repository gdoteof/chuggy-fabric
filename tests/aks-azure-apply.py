#!/usr/bin/env python3
"""Refuse an `azure-apply` layer that gives a run of infra/azure more than it
stands in, read off `kubectl kustomize` output and never off the files.

    aks-azure-apply.py <repository root>

THE LAYER IS ITS OWN. cluster/aks/flux declares `azure-apply`, reading
`fabric` at ./cluster/aks/azure-apply, waiting on no other layer, and
substituting from `azure-settings`, required, as every layer does.

ITS NAMESPACE HOLDS ONE IDENTITY. `chuggy-apply` enforces, audits and warns
`restricted`, and holds the service accounts `azure-applier` and `default`
and no third: whatever may create a pod there may run it as any account
there. Neither mounts an API token by default. `azure-applier` names the
client ID's setting, and asks for a token of 86400 seconds, the longest
Azure's workload identity takes, since Terraform presents the token it read
at a process's start whenever it next signs in.

IT MAY REWRITE THE SETTINGS AND NOTHING ELSE. Across everything the AKS entry
point renders, the only binding that reaches an account in `chuggy-apply`,
as a ServiceAccount subject there or through the groups
`system:serviceaccounts` and `system:serviceaccounts:chuggy-apply`, is the
RoleBinding of `azure-applier` in `flux-system` to ROLE, and it binds no other
subject. ROLE's one rule patches the ConfigMap `azure-settings` and nothing
else. `system:authenticated` and `system:unauthenticated` are granted no verb
beyond get, list and watch, as tests/aks-build-system.py holds for
`chuggy-build`.

NOTHING REACHES A POD THERE, AND A POD REACHES ONLY DNS AND HTTPS. Every pod
in the namespace is denied ingress, and allowed none; every egress rule names
its ports, and no port but 53 and 443; and no rule reaches the instance
metadata service's range or Azure's host address, 169.254.0.0/16 and
168.63.129.16.

`fabric-azure` IS `fabric`, KEEPING WHAT A RUN APPLIES. It reads the
repository and branch ../cluster/aks/bootstrap.yaml's `fabric` reads, keeps
/infra/azure/ and /cluster/aks/settings.py and nothing else, and no
Kustomization reads it.

THE RUN IS NINE STEPS IN ONE POD, AND THE GUARD A GATE. The Task
`apply-azure` runs fetch, terraform, plan, record, approvals, guard, apply,
render and settings, in that order, each by `command:` naming its script in
`apply-scripts`, never by `script:`, with no `onError` and no relative
`workingDir`. Every image is named by digest: `fetch` publish-release's fetch
image, `settings` the triggers' alpine/k8s, and the seven between them the
Python image. Every step has the one security context publish-release's steps
have.

THE GUARD READS WHAT CHUGGY APPROVED. `approvals` is given APPROVALS, ACTIONS
(the address the Pipeline reports to) with `/apply-azure/approvals`, COMMIT
the param, BEARER under the Task's one volume of REPORT_SECRET, which projects
`token` alone, optional, field for field as `report-actions`' volume does and
is mounted by `approvals` alone, and ANSWER on the 512Mi memory volume.
`guard`'s last two arguments are that ANSWER and the param commit.

WHAT THE PLAN FOUND IS RECORDED. `record` is given exactly MODE and COMMIT
from the params, CHECK, which is the ROOT `plan` is given, WORK_DIR, and the
endpoint and rule the settings name, and mounts the scripts and the memory
volume alone, both read-only.

AZURE'S TOKEN REACHES PLAN, RECORD AND APPLY, THE API'S REACHES SETTINGS, THE
BEARER APPROVALS. The Task is
labelled for the webhook, and `skip-containers` names `prepare` and every
`step-<name>` but `step-plan`, `step-record` and `step-apply`. No volume of the layer's
Tasks projects a service account token but the one `settings` alone mounts,
at the path kubectl reads in a pod, beside `kube-root-ca.crt`'s `ca.crt` and
the namespace. The Task carries `safe-to-evict: "false"`.

WHAT HOLDS A SECRET IS IN MEMORY. Every SOURCE_DIR and WORK_DIR a step is
given lies on a `medium: Memory` volume of 512Mi that step mounts; `fetch`
writes to SOURCE_DIR; and plan and apply are given ARM_SUBSCRIPTION_ID as
`${SUBSCRIPTION_ID}`, and plan, record and apply MODE from the param.

THE SCRIPTS ARE THE TREE'S. `apply-scripts` carries exactly the twelve files the
steps run, each as the tree has it, unhashed and unsubstituted. The Task's
volume puts environment.sh beside plan.sh and apply.sh, and settings.py in
the parent of guard.py's and render.sh's directory, where they find it.

THE PIPELINE RUNS IT ONCE AND REPORTS IT. `apply-azure` has one task, `apply`,
with no `retries`, and a `finally` reporting `$(params.mode)-azure
$(tasks.apply.status)` at the run's commit to ACTIONS through
`report-actions`, which reads `chuggy-report-azure`.

THE RUN FILE IS IN APPLY MODE. runs/apply-azure-run.yaml, which the layer
does not render, starts `apply-azure` with run-trigger.sh's three
placeholders, the inputs' as its one annotation, and `mode: apply`, as
`azure-applier` with no API token, on the `core` pool with no toleration,
under timeouts of 3h30m, 3h10m and 15m. It holds no `${` anywhere, since
`build-system` substitutes `trigger-runs` strictly.

`build-trigger` STARTS IT, AND NOTHING ELSE REACHES THE NAMESPACE. Of every
line of every trigger list `trigger-runs` carries, one names `chuggy-apply`,
and it is LINE, whose INPUTS_ANNOTATION is the run file's annotation and
IMAGE its mode; `trigger-runs` carries the run file as the tree has it, under
the name the line's RUN_MANIFEST reads. `build-trigger-reads-sources` gets
`fabric-azure` and the Kustomization `azure-apply` by name. This layer binds
`build-trigger` to `build-trigger-runs` in `chuggy-apply`, which lists,
creates and deletes PipelineRuns and nothing else. Across every layer, no
other binding grants a verb but get, list and watch on anything in
`chuggy-apply`, the account `azure-applier` included, whose token and
impersonation are verbs on `serviceaccounts` there, but Tekton's
controller's two ClusterRoles bound to its account: writing the Task, the
Pipeline or `apply-scripts` is the applier's identity as surely as a run is.
Three ClusterRoleBindings are exempt by name, each for what this holds of it:
`github-app-token-minter`, which writes Secrets alone, every write of its
account held by `github-app-token-minter-writes-its-tokens`, bound to deny,
to named Secrets none of them in `chuggy-apply`, and `Opaque`, so never a
token Secret of `azure-applier`; `tekton-events-controller-cluster-access`,
writing `events` alone; and `tekton-pipelines-resolvers`, writing
`resolutionrequests` alone, which a `pipelineRef` by name never makes.
A ClusterRoleBinding reaches every namespace; a rule reaches `chuggy-apply`
unless every resource it names is cluster-scoped. A binding to a role no
layer renders grants everything but `view`'s, which reads: `edit` and
`admin` aggregate `tekton-aggregate-edit`, which creates runs. Headlamp's
chart binds its account to `cluster-admin` unless its values set
`clusterRoleBinding.create: false`.

NO RUN STARTS WHEN AKS MAY DRAIN ITS NODE. infra/azure/aks.tf declares
exactly two `maintenance_window*` blocks, each of flat attributes, Weekly,
every week, at `+00:00` on a weekday. For each, every UTC day from its
opening less the run file's pipeline timeout to its close is a day LINE's
NOT_ON names: a run started before the window opens has ended by then, and
none starts inside it.

`plan-trigger` STARTS ONE IN PLAN MODE EACH NIGHT. The CronJob runs
plan-trigger.sh as `build-trigger`, once at 04:00 UTC with no retry, in one
container given exactly PLAN_TRIGGER_ENV, with `trigger-scripts` carrying the
script as the tree has it and the run file at RUN_MANIFEST. It starts late by
no more than its deadline, and a run started then ends before a maintenance
window opens that day. What it starts is tests/plan-trigger.py's.

ADMISSION HOLDS EVERY RUN THERE TO THE FILE. `apply-azure-runs-the-run-file`
matches the PipelineRuns created in `chuggy-apply`, of anyone, and holds
their spec but params to the run file's, their param names and order to the
file's, `mode` to MODES, which hold the file's, and their annotations to the
file's; its binding denies, and reads `flux-system/fabric-azure`, refusing
every run where it is not there. `apply-azure-pods-are-tektons` matches the
pods and TaskRuns created there and admits those of the account the vendored
release's controller Deployment runs as, a TaskRun's `mode` held to MODES.
`build-trigger-creates-a-run-file` does not
match `chuggy-apply`. That each refuses what it says is
tests/aks-admission-policies.py's.

WHAT THIS CANNOT SEE: that Azure honours the token-expiration annotation;
that the identity's federated subject is this account, which is the account
layer's to state (chuggy-ai/chuggy-azure); a binding a HelmRelease renders,
which `kubectl kustomize` never shows, but Headlamp's; and the bindings no
layer renders: AKS's own, Flux's `cluster-reconciler-flux-system`, which
binds its controllers to `cluster-admin`, and the kube-system controllers'.
"""

import importlib.util
import ipaddress
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
AKS = ROOT / "cluster" / "aks"
LAYER = "azure-apply"
NAMESPACE = "chuggy-apply"
ACCOUNT = "azure-applier"
ACCOUNTS = {ACCOUNT, "default"}
SETTINGS_CONFIGMAP = "azure-settings"
ROLE = ("Role", "flux-system", "azure-applier-writes-settings")
SOURCE = "fabric-azure"
KEPT = ["/*", "!/infra/azure/", "!/cluster/aks/settings.py"]
CLIENT_ID = "${AZURE_APPLIER_CLIENT_ID}"
TOKEN_LIFE = "86400"
GROUPS = {"system:serviceaccounts", f"system:serviceaccounts:{NAMESPACE}"}
EVERYONE = {"system:authenticated", "system:unauthenticated"}
READS = {"get", "list", "watch"}
PORTS = {53, 443}
METADATA = [ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("168.63.129.16/32")]
RESTRICTED = {
    f"pod-security.kubernetes.io/{mode}": "restricted" for mode in ("enforce", "audit", "warn")
}

# From the tree, not beside this file: a check runs this file alone.
_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

failures = []


def refuse(message):
    failures.append(message)


def key(document):
    metadata = document.get("metadata") or {}
    return (document.get("kind"), metadata.get("namespace"), metadata.get("name"))


# --- the layers -------------------------------------------------------------

layers = {}
try:
    declared = release_layer.kustomize(AKS / "flux")
except release_layer.Unrenderable as error:
    print(str(error), file=sys.stderr)
    raise SystemExit(1)
for layer in declared:
    if layer.get("kind") != "Kustomization":
        continue
    try:
        layers[layer["metadata"]["name"]] = (layer, release_layer.render(ROOT, layer))
    except release_layer.Unrenderable as error:
        refuse(str(error))

if LAYER not in layers:
    print(f"cluster/aks/flux declares no layer `{LAYER}`", file=sys.stderr)
    raise SystemExit(1)

spec = layers[LAYER][0].get("spec") or {}
if spec.get("sourceRef") != {"kind": "GitRepository", "name": "fabric"} or spec.get("path") != f"./cluster/aks/{LAYER}":
    refuse(f"layer {LAYER} applies {spec.get('sourceRef')} at {spec.get('path')}, not fabric at ./cluster/aks/{LAYER}")
if spec.get("dependsOn"):
    refuse(f"layer {LAYER} waits on {spec['dependsOn']}, and is a layer of its own")
if (spec.get("postBuild") or {}).get("substituteFrom") != [{"kind": "ConfigMap", "name": SETTINGS_CONFIGMAP}]:
    refuse(f"layer {LAYER} does not substitute from ConfigMap {SETTINGS_CONFIGMAP}, and only it, required")

layer = layers[LAYER][1]
everything = [document for _, rendered in layers.values() for document in rendered]
objects = {key(d): d for d in layer}

# --- the namespace and its accounts -----------------------------------------

namespace = objects.get(("Namespace", None, NAMESPACE))
if namespace is None:
    refuse(f"layer {LAYER} declares no Namespace {NAMESPACE}")
else:
    labels = (namespace.get("metadata") or {}).get("labels") or {}
    for label, value in RESTRICTED.items():
        if labels.get(label) != value:
            refuse(f"Namespace {NAMESPACE} does not set {label}: {value}")

accounts = {d["metadata"]["name"]: d for d in everything if key(d)[:2] == ("ServiceAccount", NAMESPACE)}
if set(accounts) != ACCOUNTS:
    refuse(f"{NAMESPACE} holds the service accounts {sorted(accounts)}, not {sorted(ACCOUNTS)}")
for name in sorted(ACCOUNTS & set(accounts)):
    if accounts[name].get("automountServiceAccountToken") is not False:
        refuse(f"ServiceAccount {NAMESPACE}/{name} does not set automountServiceAccountToken: false")
annotations = ((accounts.get(ACCOUNT) or {}).get("metadata") or {}).get("annotations") or {}
if annotations.get("azure.workload.identity/client-id") != CLIENT_ID:
    refuse(f"ServiceAccount {NAMESPACE}/{ACCOUNT} does not name {CLIENT_ID} as its identity")
if annotations.get("azure.workload.identity/service-account-token-expiration") != TOKEN_LIFE:
    refuse(f"ServiceAccount {NAMESPACE}/{ACCOUNT} does not ask for a token of {TOKEN_LIFE} seconds")

# --- what reaches an account there ------------------------------------------

roles = {key(d): d for d in everything if d.get("kind") in ("Role", "ClusterRole")}


def role_of(binding):
    reference = binding.get("roleRef") or {}
    scope = binding["metadata"].get("namespace") if reference.get("kind") == "Role" else None
    return (reference.get("kind"), scope, reference.get("name"))


reaching = []
for binding in everything:
    if binding.get("kind") not in ("RoleBinding", "ClusterRoleBinding"):
        continue
    where = f"{binding['kind']} {binding['metadata'].get('namespace', '')}/{binding['metadata']['name']}"
    for subject in binding.get("subjects") or []:
        kind, name = subject.get("kind"), subject.get("name")
        account_namespace = subject.get("namespace") or binding["metadata"].get("namespace")
        if (kind == "ServiceAccount" and account_namespace == NAMESPACE) or (kind == "Group" and name in GROUPS):
            reaching.append(binding)
        if kind == "Group" and name in EVERYONE:
            role = roles.get(role_of(binding))
            if role is None:
                refuse(f"{where} grants {name} {role_of(binding)}, which no layer renders")
            elif any(set(rule.get("verbs") or []) - READS for rule in role.get("rules") or []):
                refuse(f"{where} grants {name} more than get, list and watch")

if len(reaching) != 1:
    refuse(f"{len(reaching)} bindings reach an account in {NAMESPACE}, not one")
for binding in reaching:
    subjects = [
        (s.get("kind"), s.get("namespace") or binding["metadata"].get("namespace"), s.get("name"))
        for s in binding.get("subjects") or []
    ]
    if (binding.get("kind"), role_of(binding)) != ("RoleBinding", ROLE) or subjects != [("ServiceAccount", NAMESPACE, ACCOUNT)]:
        refuse(
            f"{binding['kind']} {binding['metadata'].get('namespace', '')}/{binding['metadata']['name']} "
            f"binds {subjects} to {role_of(binding)}, not {NAMESPACE}/{ACCOUNT} alone to {ROLE}"
        )

role = roles.get(ROLE)
if role is None:
    refuse(f"no layer renders {ROLE}")
elif role.get("rules") != [
    {"apiGroups": [""], "resources": ["configmaps"], "resourceNames": [SETTINGS_CONFIGMAP], "verbs": ["patch"]}
]:
    refuse(f"{ROLE} does not patch ConfigMap {SETTINGS_CONFIGMAP} alone: {role.get('rules')}")

# --- where a pod may go -----------------------------------------------------

policies = [d for d in everything if key(d)[:2] == ("NetworkPolicy", NAMESPACE)]
if not any(
    (p.get("spec") or {}).get("podSelector") == {} and "Ingress" in ((p.get("spec") or {}).get("policyTypes") or [])
    for p in policies
):
    refuse(f"no NetworkPolicy denies ingress to every pod in {NAMESPACE}")
if not any(
    (p.get("spec") or {}).get("podSelector") == {} and "Egress" in ((p.get("spec") or {}).get("policyTypes") or [])
    for p in policies
):
    refuse(f"no NetworkPolicy denies egress from every pod in {NAMESPACE}")


def reaches_metadata(peers):
    if not peers:
        return True
    for peer in peers:
        block = peer.get("ipBlock")
        if not block:
            continue
        cidr = ipaddress.ip_network(block["cidr"], strict=False)
        excepted = [ipaddress.ip_network(e, strict=False) for e in block.get("except") or []]
        for shut in METADATA:
            if shut.version == cidr.version and shut.overlaps(cidr) and not any(
                shut.version == e.version and shut.subnet_of(e) for e in excepted
            ):
                return True
    return False


for policy in policies:
    spec = policy.get("spec") or {}
    where = f"NetworkPolicy {NAMESPACE}/{policy['metadata']['name']}"
    if spec.get("ingress"):
        refuse(f"{where} lets something reach a pod in {NAMESPACE}")
    for rule in spec.get("egress") or []:
        ports = rule.get("ports") or []
        if not ports:
            refuse(f"{where} has an egress rule open on every port")
        for port in ports:
            if port.get("port") not in PORTS or "endPort" in port:
                refuse(f"{where} opens port {port.get('port')}{'-' + str(port['endPort']) if 'endPort' in port else ''}, not 53 or 443")
        if reaches_metadata(rule.get("to")):
            refuse(f"{where} has an egress rule reaching 169.254.0.0/16 or 168.63.129.16")

# --- the source a trigger will read -----------------------------------------

bootstrap = [d for d in yaml.safe_load_all((AKS / "bootstrap.yaml").read_text()) if d]
fabric = next((d for d in bootstrap if key(d) == ("GitRepository", "flux-system", "fabric")), None)
source = objects.get(("GitRepository", "flux-system", SOURCE))
if fabric is None:
    refuse("cluster/aks/bootstrap.yaml declares no GitRepository flux-system/fabric")
elif source is None:
    refuse(f"layer {LAYER} declares no GitRepository flux-system/{SOURCE}")
else:
    ours, theirs = source.get("spec") or {}, fabric.get("spec") or {}
    if (ours.get("url"), ours.get("ref")) != (theirs.get("url"), theirs.get("ref")):
        refuse(f"GitRepository {SOURCE} reads {ours.get('url')} at {ours.get('ref')}, not what `fabric` reads")
    kept = [line.strip() for line in (ours.get("ignore") or "").splitlines() if line.strip() and not line.strip().startswith("#")]
    if kept != KEPT:
        refuse(f"GitRepository {SOURCE} ignores {kept}, not {KEPT}")
    extra = set(ours) - {"interval", "url", "ref", "ignore"}
    if extra:
        refuse(f"GitRepository {SOURCE} sets {sorted(extra)}, which can change what it keeps")
for document in declared + everything:
    if document.get("kind") == "Kustomization" and ((document.get("spec") or {}).get("sourceRef") or {}).get("name") == SOURCE:
        refuse(f"Kustomization {document['metadata'].get('name')} reads {SOURCE}, which a trigger reads alone")

# --- the run ----------------------------------------------------------------

TASK = "apply-azure"
STEPS = ["fetch", "terraform", "plan", "record", "approvals", "guard", "apply", "render", "settings"]
WITH_AZURE = {"plan", "record", "apply"}
WITH_TERRAFORM = {"plan", "apply"}
PLANNED = "infra/azure"
RECORD_ENV = {
    "MODE": "$(params.mode)",
    "CHECK": PLANNED,
    "COMMIT": "$(params.commit)",
    "WORK_DIR": "/apply/work",
    "LOGS_INGESTION_ENDPOINT": "${LOGS_INGESTION_ENDPOINT}",
    "DRIFT_RULE_ID": "${DRIFT_RULE_ID}",
}
RECORD_MOUNTS = [
    {"name": "scripts", "mountPath": "/scripts", "readOnly": True},
    {"name": "apply", "mountPath": "/apply", "readOnly": True},
]
STEP_SCRIPTS = {
    "fetch": "fetch.sh",
    "terraform": "fetch-terraform.py",
    "plan": "plan.sh",
    "record": "record.py",
    "approvals": "approvals.py",
    "guard": "guard.py",
    "apply": "apply.sh",
    "render": "render.sh",
    "settings": "settings.sh",
}
SCRIPTS = "apply-scripts"
SCRIPT_FILES = {
    "fetch.sh": "cluster/build-system/fetch.sh",
    "report.sh": "cluster/build-system/report.sh",
    "fetch-terraform.py": "cluster/aks/azure-apply/fetch-terraform.py",
    "plan.sh": "cluster/aks/azure-apply/plan.sh",
    "record.py": "cluster/aks/azure-apply/record.py",
    "approvals.py": "cluster/aks/azure-apply/approvals.py",
    "guard.py": "cluster/aks/azure-apply/guard.py",
    "apply.sh": "cluster/aks/azure-apply/apply.sh",
    "render.sh": "cluster/aks/azure-apply/render.sh",
    "settings.sh": "cluster/aks/azure-apply/settings.sh",
    "environment.sh": "cluster/aks/azure-apply/environment.sh",
    "settings.py": "cluster/aks/settings.py",
}
PYTHON = "python:3.15.3-slim-trixie@"
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
KUBE_API = "/var/run/secrets/kubernetes.io/serviceaccount"
REPORT_SECRET = "chuggy-report-azure"
ACTIONS = "https://app.chug.gy/api/v1/tenants/vteng/projects/chuggy/actions"
APPROVALS = f"{ACTIONS}/apply-azure/approvals"
MEMORY = {"medium": "Memory", "sizeLimit": "512Mi"}
STATUSES = "$(params.mode)-azure $(tasks.apply.status)"
RUN_FILE = AKS / LAYER / "runs" / "apply-azure-run.yaml"
RUN_ANNOTATIONS = {"fabric.chuggy.dev/azure-inputs": "@source-inputs@"}
RUN_PARAMS = [
    {"name": "url", "value": "@source-url@"},
    {"name": "commit", "value": "@source-commit@"},
    {"name": "mode", "value": "apply"},
]
MODES = ["plan", "apply"]
TIMEOUTS = {"pipeline": "3h30m0s", "tasks": "3h10m0s", "finally": "15m0s"}
CORE = {"chuggy.dev/durable": "true", "kubernetes.io/os": "linux", "kubernetes.io/arch": "arm64"}


def env_of(step):
    return {e.get("name"): e.get("value") for e in step.get("env") or []}


def mounts_of(step):
    return {m.get("mountPath"): m.get("name") for m in step.get("volumeMounts") or []}


def volume_under(step, path, volumes):
    """The volume `step` reaches `path` through, by its deepest mount."""
    best = None
    for mount, name in mounts_of(step).items():
        if isinstance(mount, str) and (path == mount or path.startswith(mount.rstrip("/") + "/")):
            if best is None or len(mount) > len(best[0]):
                best = (mount, name)
    return volumes.get(best[1]) if best else None


build_system = layers.get("build-system", (None, []))[1]
publish_release = next((d for d in build_system if key(d) == ("Task", "chuggy-publish", "publish-release")), None)
if publish_release is None:
    refuse("the build-system layer renders no Task chuggy-publish/publish-release to hold the steps to")
    contexts, fetch_image = [], None
else:
    their_steps = (publish_release.get("spec") or {}).get("steps") or []
    contexts = [s.get("securityContext") for s in their_steps]
    fetch_image = next((s.get("image") for s in their_steps if s.get("name") == "fetch"), None)
    if not contexts or any(c != contexts[0] for c in contexts):
        refuse("publish-release's steps do not share one security context to hold these to")
kubectl_images = {
    c.get("image")
    for d in build_system
    if d.get("kind") == "CronJob"
    for c in ((((d.get("spec") or {}).get("jobTemplate") or {}).get("spec") or {}).get("template") or {}).get("spec", {}).get("containers") or []
    if str(c.get("image", "")).startswith("alpine/k8s:")
}
if len(kubectl_images) != 1:
    refuse(f"the triggers run {sorted(kubectl_images)} as their alpine/k8s image, not one")

task = objects.get(("Task", NAMESPACE, TASK))
configmap = objects.get(("ConfigMap", NAMESPACE, SCRIPTS))
if task is None:
    refuse(f"layer {LAYER} declares no Task {NAMESPACE}/{TASK}")
else:
    metadata = task.get("metadata") or {}
    spec = task.get("spec") or {}
    steps = spec.get("steps") or []
    volumes = {v.get("name"): v for v in spec.get("volumes") or []}
    names = [s.get("name") for s in steps]
    if names != STEPS:
        refuse(f"Task {TASK} runs the steps {names}, not {STEPS}")
    if spec.get("sidecars") or spec.get("stepTemplate"):
        refuse(f"Task {TASK} has sidecars or a stepTemplate, which the steps here are not held to")
    if (metadata.get("labels") or {}).get("azure.workload.identity/use") != "true":
        refuse(f"Task {TASK} is not labelled azure.workload.identity/use: \"true\"")
    task_annotations = metadata.get("annotations") or {}
    if task_annotations.get("cluster-autoscaler.kubernetes.io/safe-to-evict") != "false":
        refuse(f"Task {TASK} does not carry cluster-autoscaler.kubernetes.io/safe-to-evict: \"false\"")
    skipped = task_annotations.get("azure.workload.identity/skip-containers", "").split(";")
    wanted = ["prepare"] + [f"step-{n}" for n in names if n not in WITH_AZURE]
    if sorted(skipped) != sorted(wanted) or len(set(skipped)) != len(skipped):
        refuse(f"Task {TASK} keeps Azure's token from {skipped}, not {wanted}")

    tokens = [
        name for name, volume in volumes.items()
        if any("serviceAccountToken" in source for source in ((volume.get("projected") or {}).get("sources") or []))
    ]
    if len(tokens) != 1:
        refuse(f"Task {TASK} projects a service account token in {tokens}, not one volume")
    else:
        sources = volumes[tokens[0]]["projected"]["sources"]
        expected_sources = [
            {"serviceAccountToken": {"path": "token"}},
            {"configMap": {"name": "kube-root-ca.crt", "items": [{"key": "ca.crt", "path": "ca.crt"}]}},
            {"downwardAPI": {"items": [{"path": "namespace", "fieldRef": {"fieldPath": "metadata.namespace"}}]}},
        ]
        if sources != expected_sources:
            refuse(f"Task {TASK}'s volume {tokens[0]} projects {sources}, not the token, ca.crt and namespace alone")
        holders = [s.get("name") for s in steps if tokens[0] in mounts_of(s).values()]
        if holders != ["settings"]:
            refuse(f"the API token is mounted by {holders}, not by `settings` alone")
        settings_step = next((s for s in steps if s.get("name") == "settings"), {})
        if mounts_of(settings_step).get(KUBE_API) != tokens[0]:
            refuse(f"`settings` does not mount the API token at {KUBE_API}")

    scripts_volume = next(
        (v for v in volumes.values() if (v.get("configMap") or {}).get("name") == SCRIPTS), None
    )
    items = {}
    if scripts_volume is None:
        refuse(f"Task {TASK} mounts no volume of ConfigMap {SCRIPTS}")
    else:
        items = {i.get("key"): i.get("path") for i in scripts_volume["configMap"].get("items") or []}
        azure_apply = [k for k, f in SCRIPT_FILES.items() if f.startswith(f"cluster/aks/{LAYER}/")]
        directories = {posixpath.dirname(items.get(k) or "") for k in azure_apply}
        if any(k not in items for k in azure_apply) or len(directories) != 1:
            refuse(f"Task {TASK} does not put {sorted(azure_apply)} in one directory: {items}")
        guard_path = items.get("guard.py") or ""
        where = posixpath.join(posixpath.dirname(posixpath.dirname(guard_path)), "settings.py")
        if items.get("settings.py") != where:
            refuse(f"Task {TASK} puts settings.py at {items.get('settings.py')}, not {where}, where guard.py and render.sh look")

    python_images = set()
    for step in steps:
        name = step.get("name")
        where = f"step {name} of Task {TASK}"
        image = str(step.get("image", ""))
        if not DIGEST.search(image):
            refuse(f"{where} runs {image}, not an image by digest")
        if name in {"terraform", "plan", "record", "approvals", "guard", "apply", "render"}:
            python_images.add(image)
            if not image.startswith(PYTHON):
                refuse(f"{where} runs {image}, not {PYTHON}")
        elif name == "fetch" and image != fetch_image:
            refuse(f"{where} runs {image}, not publish-release's fetch image {fetch_image}")
        elif name == "settings" and image not in kubectl_images:
            refuse(f"{where} runs {image}, not the triggers' {sorted(kubectl_images)}")
        if contexts and step.get("securityContext") != contexts[0]:
            refuse(f"{where} has the security context {step.get('securityContext')}, not publish-release's")
        for field in ("script", "onError", "args"):
            if field in step:
                refuse(f"{where} sets `{field}`")
        working = step.get("workingDir")
        if working is not None and not str(working).startswith("/"):
            refuse(f"{where} sets a relative workingDir, which adds an init container the webhook would give Azure's token")
        command = step.get("command") or []
        scripts_mount = next((m for m, v in mounts_of(step).items() if v == (scripts_volume or {}).get("name")), None)
        script = STEP_SCRIPTS.get(name)
        if script is None or scripts_mount is None or f"{scripts_mount}/{items.get(script)}" not in command:
            refuse(f"{where} does not run {script} from {SCRIPTS} by `command:`: {command}")
        env = env_of(step)
        for variable in ("SOURCE_DIR", "WORK_DIR"):
            if variable in env:
                volume = volume_under(step, str(env[variable]), volumes) or {}
                if (volume.get("emptyDir") or {}) != MEMORY:
                    refuse(f"{where} has {variable} at {env[variable]}, not on a memory volume of 512Mi")
        if name in WITH_TERRAFORM and env.get("ARM_SUBSCRIPTION_ID") != "${SUBSCRIPTION_ID}":
            refuse(f"{where} is not given ARM_SUBSCRIPTION_ID as ${{SUBSCRIPTION_ID}}")
        if name in WITH_AZURE and env.get("MODE") != "$(params.mode)":
            refuse(f"{where} is not given MODE from the param")
        if name == "plan" and env.get("ROOT") != PLANNED:
            refuse(f"{where} plans {env.get('ROOT')}, not {PLANNED}")
        if name == "record":
            if env != RECORD_ENV or len(step.get("env") or []) != len(RECORD_ENV):
                refuse(f"{where} is given {step.get('env')}, not {RECORD_ENV}")
            if step.get("volumeMounts") != RECORD_MOUNTS:
                refuse(f"{where} mounts {step.get('volumeMounts')}, not {RECORD_MOUNTS}")
        if name == "fetch":
            sources = {env_of(s).get("SOURCE_DIR") for s in steps if "SOURCE_DIR" in env_of(s)}
            if (env.get("URL"), env.get("COMMIT")) != ("$(params.url)", "$(params.commit)") or sources != {env.get("DIRECTORY")}:
                refuse(f"{where} does not fetch the params' commit into SOURCE_DIR")
            if (volume_under(step, str(env.get("DIRECTORY")), volumes) or {}).get("emptyDir", {}).get("medium") != "Memory":
                refuse(f"{where} fetches outside the memory volume")
    if len(python_images) > 1:
        refuse(f"Task {TASK}'s Python steps run {sorted(python_images)}, not one image")

    # What chuggy approved: asked by `approvals` with the reporter's bearer,
    # kept on the memory volume, and read by `guard`.
    by_name = {s.get("name"): s for s in steps}
    asking = by_name.get("approvals") or {}
    asked = env_of(asking)
    if asked.get("APPROVALS") != APPROVALS or asked.get("COMMIT") != "$(params.commit)":
        refuse(f"`approvals` asks {asked.get('APPROVALS')} at {asked.get('COMMIT')}, not {APPROVALS} at the param")
    bearers = [n for n, v in volumes.items() if (v.get("secret") or {}).get("secretName") == REPORT_SECRET]
    report_task = objects.get(("Task", NAMESPACE, "report-actions")) or {}
    theirs = [v for v in (report_task.get("spec") or {}).get("volumes") or []
              if (v.get("secret") or {}).get("secretName") == REPORT_SECRET]
    if len(bearers) != 1:
        refuse(f"Task {TASK} has {len(bearers)} volumes of {REPORT_SECRET}, not one")
    else:
        secret = volumes[bearers[0]].get("secret") or {}
        if secret.get("items") != [{"key": "token", "path": "token"}] or secret.get("optional") is not True:
            refuse(f"Task {TASK}'s volume {bearers[0]} projects {secret.get('items')}, optional "
                   f"{secret.get('optional')}, not `token` alone and optional")
        if len(theirs) != 1 or volumes[bearers[0]] != theirs[0]:
            refuse(f"Task {TASK}'s volume {bearers[0]} is not report-actions' volume of {REPORT_SECRET}")
        holders = [s.get("name") for s in steps if bearers[0] in mounts_of(s).values()]
        if holders != ["approvals"]:
            refuse(f"the bearer is mounted by {holders}, not by `approvals` alone")
        mount = next((m for m, v in mounts_of(asking).items() if v == bearers[0]), None)
        if mount is None or asked.get("BEARER") != f"{mount}/token":
            refuse(f"`approvals` reads BEARER at {asked.get('BEARER')}, not the token of its mount {mount}")
    answer = asked.get("ANSWER")
    if not answer or ((volume_under(asking, str(answer), volumes) or {}).get("emptyDir") or {}) != MEMORY:
        refuse(f"`approvals` keeps ANSWER at {answer}, not on a memory volume of 512Mi")
    guarding = by_name.get("guard") or {}
    guard_command = guarding.get("command") or []
    if guard_command[-2:] != [answer, "$(params.commit)"]:
        refuse(f"`guard` ends {guard_command[-2:]}, not the answer {answer} and the param commit")
    elif volume_under(guarding, str(answer), volumes) is not volume_under(asking, str(answer), volumes):
        refuse(f"`guard` does not read {answer} on the volume `approvals` keeps it on")

if configmap is None:
    refuse(f"layer {LAYER} declares no ConfigMap {NAMESPACE}/{SCRIPTS}, unhashed")
else:
    data = configmap.get("data") or {}
    if set(data) != set(SCRIPT_FILES):
        refuse(f"ConfigMap {SCRIPTS} carries {sorted(data)}, not {sorted(SCRIPT_FILES)}")
    for name, path in SCRIPT_FILES.items():
        if name in data and data[name] != (ROOT / path).read_text():
            refuse(f"ConfigMap {SCRIPTS}'s {name} is not {path}")
    if ((configmap.get("metadata") or {}).get("annotations") or {}).get("kustomize.toolkit.fluxcd.io/substitute") != "disabled":
        refuse(f"ConfigMap {SCRIPTS} is substituted by Flux")

report = objects.get(("Task", NAMESPACE, "report-actions"))
if report is None:
    refuse(f"layer {LAYER} declares no Task {NAMESPACE}/report-actions")
elif not any(
    (v.get("secret") or {}).get("secretName") == REPORT_SECRET for v in (report.get("spec") or {}).get("volumes") or []
):
    refuse(f"Task report-actions does not read the Secret {REPORT_SECRET}")

pipeline = objects.get(("Pipeline", NAMESPACE, TASK))
if pipeline is None:
    refuse(f"layer {LAYER} declares no Pipeline {NAMESPACE}/{TASK}")
else:
    spec = pipeline.get("spec") or {}
    tasks = spec.get("tasks") or []
    if [(t.get("name"), (t.get("taskRef") or {}).get("name")) for t in tasks] != [("apply", TASK)]:
        refuse(f"Pipeline {TASK} runs {[t.get('name') for t in tasks]}, not `apply` of Task {TASK} alone")
    for t in tasks:
        if t.get("retries"):
            refuse(f"Pipeline {TASK}'s task {t.get('name')} is retried")
    final = spec.get("finally") or []
    params = {p.get("name"): p.get("value") for p in (final[0].get("params") or [])} if len(final) == 1 else {}
    if (
        len(final) != 1
        or (final[0].get("taskRef") or {}).get("name") != "report-actions"
        or str(params.get("statuses", "")).strip() != STATUSES
        or params.get("commit") != "$(params.commit)"
        or params.get("actions") != ACTIONS
    ):
        refuse(f"Pipeline {TASK}'s finally does not report `{STATUSES}` at the run's commit alone, to {ACTIONS}")
    if {p.get("name") for p in spec.get("params") or []} != {"url", "commit", "mode"}:
        refuse(f"Pipeline {TASK} does not take url, commit and mode")

for document in layer:
    if document.get("kind") in ("PipelineRun", "TaskRun"):
        refuse(f"layer {LAYER} renders a {document['kind']}, which is a person's or a trigger's to create")

try:
    run = [d for d in yaml.safe_load_all(RUN_FILE.read_text()) if d]
except (OSError, yaml.YAMLError) as error:
    refuse(f"{RUN_FILE.relative_to(ROOT)} cannot be read: {error}")
    run = []
if len(run) != 1:
    refuse(f"{RUN_FILE.relative_to(ROOT)} holds {len(run)} documents, not one PipelineRun")
else:
    run = run[0]
    metadata, spec = run.get("metadata") or {}, run.get("spec") or {}
    template = spec.get("taskRunTemplate") or {}
    pod = template.get("podTemplate") or {}
    where = RUN_FILE.relative_to(ROOT)
    if (run.get("kind"), metadata.get("generateName"), metadata.get("namespace")) != ("PipelineRun", "apply-azure-", NAMESPACE):
        refuse(f"{where} is not a PipelineRun generated as apply-azure- in {NAMESPACE}")
    if (spec.get("pipelineRef") or {}) != {"name": TASK}:
        refuse(f"{where} does not run Pipeline {TASK}")
    if spec.get("params") != RUN_PARAMS:
        refuse(f"{where} has the params {spec.get('params')}, not {RUN_PARAMS}")
    if spec.get("timeouts") != TIMEOUTS:
        refuse(f"{where} has the timeouts {spec.get('timeouts')}, not {TIMEOUTS}")
    if template.get("serviceAccountName") != ACCOUNT:
        refuse(f"{where} does not run as {ACCOUNT}")
    if pod.get("automountServiceAccountToken") is not False:
        refuse(f"{where}'s pods may mount an API token")
    if pod.get("nodeSelector") != CORE or pod.get("tolerations"):
        refuse(f"{where} selects {pod.get('nodeSelector')} with {pod.get('tolerations')}, not the core pool {CORE} untolerated")
    if spec.get("taskRunSpecs"):
        refuse(f"{where} gives a task its own pod template")
    if metadata.get("annotations") != RUN_ANNOTATIONS:
        refuse(f"{where} carries the annotations {metadata.get('annotations')}, not {RUN_ANNOTATIONS}")
if "${" in RUN_FILE.read_text():
    refuse(f"{RUN_FILE.relative_to(ROOT)} holds `${{`, which `build-system`'s strict substitution reads as a setting")

# --- the trigger ------------------------------------------------------------

TRIGGER = ("ServiceAccount", "chuggy-triggers", "build-trigger")
LINE = (
    "apply-azure run-trigger.sh SOURCE=fabric-azure RUNS_NAMESPACE=chuggy-apply KIND=pipelineruns "
    "TASK=apply-azure SUBJECT_PARAM=mode IMAGE=apply INPUTS_ANNOTATION=fabric.chuggy.dev/azure-inputs "
    "RUN_MANIFEST=/runs/apply-azure-run.yaml NO_RETRY=true WAIT_FOR_LAYER=azure-apply NOT_ON=Sunday"
)
RUNS_ROLE = [{"apiGroups": ["tekton.dev"], "resources": ["pipelineruns"], "verbs": ["list", "create", "delete"]}]

# The ConfigMap is hashed, and found by the CronJob's volume of it.
cronjob = next((d for d in build_system if key(d) == ("CronJob", "chuggy-triggers", "build-trigger")), None)
mounted = [
    (volume.get("configMap") or {}).get("name")
    for volume in ((((cronjob or {}).get("spec") or {}).get("jobTemplate") or {}).get("spec", {}).get("template") or {}).get("spec", {}).get("volumes") or []
    if volume.get("name") == "runs"
]
trigger_runs = next((d for d in build_system if mounted and key(d) == ("ConfigMap", "chuggy-triggers", mounted[0])), None)
if trigger_runs is None:
    refuse("the build-system layer renders no ConfigMap the build-trigger CronJob mounts as `runs`")
else:
    data = trigger_runs.get("data") or {}
    lines = [
        line.split()
        for name, text in data.items()
        if not name.endswith(".yaml")
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    naming = [words for words in lines if any(NAMESPACE in word for word in words)]
    if naming != [LINE.split()]:
        refuse(f"the trigger lists name {NAMESPACE} in {[' '.join(w) for w in naming]}, not in `{LINE}` alone")
    if [words for words in lines if f"SOURCE={SOURCE}" in words] != [LINE.split()]:
        refuse(f"a trigger line other than `{LINE.split()[0]}` reads {SOURCE}")
    variables = dict(word.split("=", 1) for word in LINE.split()[2:])
    if run and isinstance(run, dict):
        annotations = list(((run.get("metadata") or {}).get("annotations") or {}))
        if annotations != [variables["INPUTS_ANNOTATION"]]:
            refuse(f"the line compares {variables['INPUTS_ANNOTATION']}, and the run file carries {annotations}")
        mode = [p.get("value") for p in (run.get("spec") or {}).get("params") or [] if p.get("name") == variables["SUBJECT_PARAM"]]
        if mode != [variables["IMAGE"]]:
            refuse(f"the line's runs are those with {variables['SUBJECT_PARAM']} {variables['IMAGE']}, and the run file's is {mode}")
    carried = posixpath.basename(variables["RUN_MANIFEST"])
    if data.get(carried) != RUN_FILE.read_text():
        refuse(f"trigger-runs does not carry {RUN_FILE.relative_to(ROOT)} as {carried}, as the tree has it")

reads = next((d for d in build_system if key(d) == ("Role", "flux-system", "build-trigger-reads-sources")), None)
rules = (reads or {}).get("rules") or []
if not any(
    r.get("apiGroups") == ["source.toolkit.fluxcd.io"] and r.get("resources") == ["gitrepositories"]
    and SOURCE in (r.get("resourceNames") or []) and r.get("verbs") == ["get"]
    for r in rules
):
    refuse(f"build-trigger-reads-sources does not get GitRepository {SOURCE} by name")
if {"apiGroups": ["kustomize.toolkit.fluxcd.io"], "resources": ["kustomizations"], "resourceNames": [LAYER], "verbs": ["get"]} not in rules:
    refuse(f"build-trigger-reads-sources does not get the Kustomization {LAYER} by name")

runs_role = objects.get(("Role", NAMESPACE, "build-trigger-runs"))
runs_binding = objects.get(("RoleBinding", NAMESPACE, "build-trigger-runs"))
if runs_role is None or runs_role.get("rules") != RUNS_ROLE:
    refuse(f"layer {LAYER} does not declare Role {NAMESPACE}/build-trigger-runs as {RUNS_ROLE}")
if runs_binding is None or runs_binding.get("roleRef") != {
    "apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "build-trigger-runs"
} or [(s.get("kind"), s.get("namespace"), s.get("name")) for s in runs_binding.get("subjects") or []] != [TRIGGER]:
    refuse(f"layer {LAYER} does not bind {TRIGGER} alone to Role {NAMESPACE}/build-trigger-runs")

# --- the nightly plan -------------------------------------------------------

PLAN_TRIGGER = "plan-trigger"
PLAN_TRIGGER_ENV = {
    "HOME": "/tmp",
    "SOURCES_NAMESPACE": "flux-system",
    "SOURCE": SOURCE,
    "RUNS_NAMESPACE": NAMESPACE,
    "RUN_MANIFEST": f"/runs/{RUN_FILE.name}",
    "KEEP_RUNS": "7",
}
PLAN_TRIGGER_SCRIPT = AKS / "build-system" / "plan-trigger.sh"
PLAN_TRIGGER_AT = "0 4 * * *"
# Minutes into the day the nightly run may last start.
nightly_latest = None

nightly = next((d for d in build_system if key(d) == ("CronJob", "chuggy-triggers", PLAN_TRIGGER)), None)
if nightly is None:
    refuse(f"the build-system layer renders no CronJob chuggy-triggers/{PLAN_TRIGGER}")
else:
    where = f"CronJob {PLAN_TRIGGER}"
    spec = nightly.get("spec") or {}
    job = (spec.get("jobTemplate") or {}).get("spec") or {}
    template = job.get("template") or {}
    pod = template.get("spec") or {}
    if (spec.get("schedule"), spec.get("timeZone")) != (PLAN_TRIGGER_AT, "Etc/UTC") or spec.get("suspend"):
        refuse(f"{where} runs at {spec.get('schedule')} {spec.get('timeZone')}, suspended {spec.get('suspend')}, "
               f"not at {PLAN_TRIGGER_AT} Etc/UTC")
    if spec.get("concurrencyPolicy") != "Forbid":
        refuse(f"{where} has the concurrencyPolicy {spec.get('concurrencyPolicy')}, not Forbid")
    if not isinstance(spec.get("startingDeadlineSeconds"), int):
        refuse(f"{where} has no startingDeadlineSeconds, so a night may start at any hour")
    else:
        nightly_latest = 4 * 60 + -(-spec["startingDeadlineSeconds"] // 60)
    if job.get("backoffLimit") != 0 or pod.get("restartPolicy") != "Never":
        refuse(f"{where} is retried: backoffLimit {job.get('backoffLimit')}, restartPolicy {pod.get('restartPolicy')}")
    if ((template.get("metadata") or {}).get("labels") or {}).get("app") != PLAN_TRIGGER:
        refuse(f"{where}'s pods are not labelled app: {PLAN_TRIGGER}")
    if pod.get("serviceAccountName") != TRIGGER[2]:
        refuse(f"{where} runs as {pod.get('serviceAccountName')}, not {TRIGGER[2]}")
    containers = pod.get("containers") or []
    if len(containers) != 1 or pod.get("initContainers"):
        refuse(f"{where}'s pod is not one container")
    else:
        container = containers[0]
        if container.get("command") != ["/bin/sh", f"/scripts/{PLAN_TRIGGER_SCRIPT.name}"] or "args" in container:
            refuse(f"{where} runs {container.get('command')} {container.get('args')}, not {PLAN_TRIGGER_SCRIPT.name}")
        if env_of(container) != PLAN_TRIGGER_ENV or len(container.get("env") or []) != len(PLAN_TRIGGER_ENV):
            refuse(f"{where} is given {container.get('env')}, not {PLAN_TRIGGER_ENV}")
        volumes = {v.get("name"): v for v in pod.get("volumes") or []}

        def carried_at(path):
            """The text the container reads at `path` from a ConfigMap."""
            volume = volume_under(container, path, volumes) or {}
            name = (volume.get("configMap") or {}).get("name")
            found = next((d for d in build_system if key(d) == ("ConfigMap", "chuggy-triggers", name)), None) or {}
            return (found.get("data") or {}).get(posixpath.basename(path))

        for path, file in (
            (f"/scripts/{PLAN_TRIGGER_SCRIPT.name}", PLAN_TRIGGER_SCRIPT),
            (PLAN_TRIGGER_ENV["RUN_MANIFEST"], RUN_FILE),
        ):
            if not file.is_file() or carried_at(path) != file.read_text():
                refuse(f"{where} does not read {file.relative_to(ROOT)} at {path}, as the tree has it")

# --- the maintenance windows ------------------------------------------------

AKS_TF = ROOT / "infra" / "azure" / "aks.tf"
WINDOWS = {"maintenance_window_auto_upgrade", "maintenance_window_node_os"}
# Monday first, so that a day's index over a week of minutes counts from
# Monday 00:00.
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DAY = 24 * 60


def minutes_of(timeout):
    found = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", timeout or "")
    if not found or not timeout:
        return None
    hours, minutes, seconds = (int(part or 0) for part in found.groups())
    return hours * 60 + minutes + (1 if seconds else 0)


not_on = set(dict(word.split("=", 1) for word in LINE.split()[2:]).get("NOT_ON", "").split(","))
longest = minutes_of(TIMEOUTS["pipeline"])
tf = AKS_TF.read_text()
blocks = re.findall(r"^\s*(maintenance_window\w*)\s*\{([^}]*)\}", tf, re.MULTILINE)
if sorted(re.findall(r"\b(maintenance_window\w*)\b", tf)) != sorted(WINDOWS) or sorted(name for name, _ in blocks) != sorted(WINDOWS):
    refuse(f"{AKS_TF.relative_to(ROOT)} declares {re.findall(r'(maintenance_window[A-Za-z_]*)', tf)}, not {sorted(WINDOWS)} once each")
for name, body in blocks:
    if "{" in body:
        refuse(f"{name} in {AKS_TF.relative_to(ROOT)} nests a block, which this does not read")
        continue
    attributes = dict(re.findall(r'^\s*(\w+)\s*=\s*"?([^"\n]*?)"?\s*$', body, re.MULTILINE))
    start = re.fullmatch(r"(\d\d):(\d\d)", attributes.get("start_time", ""))
    if (
        attributes.get("frequency") != "Weekly"
        or attributes.get("interval") != "1"
        or attributes.get("utc_offset") != "+00:00"
        or attributes.get("day_of_week") not in WEEKDAYS
        or not start
        or not attributes.get("duration", "").isdigit()
    ):
        refuse(f"{name} in {AKS_TF.relative_to(ROOT)} is {attributes}, not Weekly every week at +00:00 on a weekday")
        continue
    opens = WEEKDAYS.index(attributes["day_of_week"]) * DAY + int(start.group(1)) * 60 + int(start.group(2))
    closes = opens + int(attributes["duration"]) * 60
    if nightly_latest is not None and nightly_latest + longest > opens % DAY:
        refuse(f"a run {PLAN_TRIGGER} starts at its deadline may go on past {attributes['start_time']} UTC, when {name} opens")
    days = [WEEKDAYS[day % 7] for day in range((opens - longest) // DAY, closes // DAY + 1)]
    if not set(days) <= not_on:
        refuse(
            f"{name} opens {attributes['day_of_week']} {attributes['start_time']} UTC for {attributes['duration']}h, so a run "
            f"started on {', '.join(sorted(set(days) - not_on))} may meet it within its {TIMEOUTS['pipeline']}, and "
            f"`{LINE.split()[0]}` holds only {sorted(not_on)}"
        )

# --- nothing else writes there ----------------------------------------------

CONTROLLER_DEPLOYMENT = ("Deployment", "tekton-pipelines", "tekton-pipelines-controller")
CONTROLLER_ROLES = {"tekton-pipelines-controller-cluster-access", "tekton-pipelines-controller-tenant-access"}
# Kinds no namespace holds, of Kubernetes itself; a CustomResourceDefinition
# a layer renders says its own scope.
CLUSTER_SCOPED = {
    "nodes", "namespaces", "persistentvolumes", "componentstatuses",
    "customresourcedefinitions", "apiservices",
    "mutatingwebhookconfigurations", "validatingwebhookconfigurations",
    "validatingadmissionpolicies", "validatingadmissionpolicybindings",
    "mutatingadmissionpolicies", "mutatingadmissionpolicybindings",
    "clusterroles", "clusterrolebindings", "certificatesigningrequests",
    "tokenreviews", "subjectaccessreviews", "selfsubjectaccessreviews", "selfsubjectrulesreviews",
    "storageclasses", "csidrivers", "csinodes", "volumeattachments", "priorityclasses",
    "runtimeclasses", "ingressclasses", "flowschemas", "prioritylevelconfigurations",
}
CLUSTER_SCOPED |= {
    (d.get("spec") or {}).get("names", {}).get("plural")
    for d in everything
    if d.get("kind") == "CustomResourceDefinition" and (d.get("spec") or {}).get("scope") == "Cluster"
}

controller = next((d for d in build_system if key(d) == CONTROLLER_DEPLOYMENT), None)
controller_account = None
if controller is None:
    refuse(f"the build-system layer renders no {CONTROLLER_DEPLOYMENT}")
else:
    controller_account = (
        "ServiceAccount",
        controller["metadata"]["namespace"],
        ((controller.get("spec") or {}).get("template") or {}).get("spec", {}).get("serviceAccountName"),
    )


def reaches_here(rule):
    """Whether a rule bound across the cluster names something `chuggy-apply`
    holds."""
    if "resources" not in rule:
        return False
    return any(r == "*" or r.split("/")[0] not in CLUSTER_SCOPED for r in rule.get("resources") or [])


def writes(rules):
    return [rule for rule in rules if set(rule.get("verbs") or []) - READS]


def writes_alone(group, resource):
    """That every write granted is of the resource, or its status, in the
    group."""
    def held(granted, subjects):
        others = [
            rule for rule in granted
            if rule.get("apiGroups") != [group]
            or any(r not in (resource, f"{resource}/status") for r in rule.get("resources") or [])
        ]
        return [f"writes {others}, not {resource} alone"] if others else []
    return held


MINTER_POLICY = "github-app-token-minter-writes-its-tokens"


def minter_held(granted, subjects):
    """That the minter writes Secrets alone, and that its policy holds every
    write of its account to named Secrets, none here, and Opaque."""
    reasons = []
    if any(rule.get("apiGroups") != [""] or rule.get("resources") != ["secrets"] for rule in granted):
        reasons.append(f"writes {granted}, not Secrets alone")
    if len(subjects) != 1 or subjects[0][0] != "ServiceAccount":
        return reasons + [f"binds {subjects}, not one account"]
    user = f"system:serviceaccount:{subjects[0][1]}:{subjects[0][2]}"
    policy = next((d for d in everything if key(d) == ("ValidatingAdmissionPolicy", None, MINTER_POLICY)), None)
    found = [
        d for d in everything
        if d.get("kind") == "ValidatingAdmissionPolicyBinding" and (d.get("spec") or {}).get("policyName") == MINTER_POLICY
    ]
    if len(found) != 1 or (found[0].get("spec") or {}) != {"policyName": MINTER_POLICY, "validationActions": ["Deny"]}:
        reasons.append(f"{MINTER_POLICY} is not bound once, denying, everywhere it matches")
    if policy is None:
        return reasons + [f"no layer renders {MINTER_POLICY}"]
    spec = policy.get("spec") or {}
    constraints = spec.get("matchConstraints") or {}
    matched = [
        rule for rule in constraints.get("resourceRules") or []
        if rule.get("apiGroups") == [""] and rule.get("resources") == ["secrets"]
        and {"CREATE", "UPDATE"} <= set(rule.get("operations") or [])
    ]
    if spec.get("failurePolicy") != "Fail" or not matched or set(constraints) - {"resourceRules"}:
        reasons.append(f"{MINTER_POLICY} does not fail closed on every create and update of a Secret")
    conditions = [c.get("expression", "").strip() for c in spec.get("matchConditions") or []]
    if conditions != [f'request.userInfo.username == "{user}"']:
        reasons.append(f"{MINTER_POLICY} matches {conditions}, not the writes of {user}")
    validations = [" ".join(v.get("expression", "").split()) for v in spec.get("validations") or []]
    names = [
        re.findall(r'"([^"/]+)/([^"]+)"', v) for v in validations
        if "request.namespace" in v and "object.metadata.name" in v
    ]
    if len(names) != 1 or not names[0]:
        reasons.append(f"{MINTER_POLICY} does not hold the minter to named Secrets")
    elif any(namespace == NAMESPACE for namespace, _ in names[0]):
        reasons.append(f"{MINTER_POLICY} lets the minter write {[n for ns, n in names[0] if ns == NAMESPACE]} in {NAMESPACE}")
    if 'object.type == "Opaque"' not in validations:
        reasons.append(f"{MINTER_POLICY} does not hold a Secret the minter writes to Opaque")
    return reasons


# Bindings that write where `chuggy-apply` is, each exempt for what this holds
# of it: none writes what a run of infra/azure is, or acts as `azure-applier`.
EXEMPT = {
    "github-app-token-minter": minter_held,
    "tekton-events-controller-cluster-access": writes_alone("", "events"),
    # A `pipelineRef` by name makes no ResolutionRequest.
    "tekton-pipelines-resolvers": writes_alone("resolution.tekton.dev", "resolutionrequests"),
}

bindings = [d for d in everything if d.get("kind") in ("RoleBinding", "ClusterRoleBinding")]
headlamp =[d for d in everything if d.get("kind") == "HelmRelease" and ((d.get("spec") or {}).get("chart") or {}).get("spec", {}).get("chart") == "headlamp"]
if len(headlamp) != 1:
    refuse(f"the AKS layers release headlamp {len(headlamp)} times, not once")
elif (((headlamp[0].get("spec") or {}).get("values") or {}).get("clusterRoleBinding") or {}).get("create") is not False:
    bindings.append({
        "kind": "ClusterRoleBinding",
        "metadata": {"name": "headlamp (its chart's, which its values do not turn off)"},
        "roleRef": {"kind": "ClusterRole", "name": "cluster-admin"},
        "subjects": [{"kind": "ServiceAccount", "name": "headlamp", "namespace": "headlamp"}],
    })

for binding in bindings:
    metadata = binding.get("metadata") or {}
    scope = metadata.get("namespace") if binding["kind"] == "RoleBinding" else None
    if binding["kind"] == "RoleBinding" and scope != NAMESPACE:
        continue
    where = f"{binding['kind']} {scope or ''}/{metadata.get('name')}"
    reference = role_of(binding)
    role = roles.get(reference)
    if role is not None:
        granted = [rule for rule in writes(role.get("rules") or []) if scope == NAMESPACE or reaches_here(rule)]
    elif reference[2] == "view" and reference[0] == "ClusterRole":
        granted = []
    else:
        granted = [{"resources": ["*"], "verbs": ["*"], "role": f"{reference}, which no layer renders"}]
    if not granted:
        continue
    subjects = [(s.get("kind"), s.get("namespace") or scope, s.get("name")) for s in binding.get("subjects") or []]
    if binding["kind"] == "RoleBinding" and metadata.get("name") == "build-trigger-runs" and reference == ("Role", NAMESPACE, "build-trigger-runs"):
        continue
    if binding["kind"] == "ClusterRoleBinding" and reference[2] in CONTROLLER_ROLES and controller_account and subjects == [controller_account]:
        continue
    if binding["kind"] == "ClusterRoleBinding" and metadata.get("name") in EXEMPT:
        for reason in EXEMPT[metadata["name"]](granted, subjects):
            refuse(f"{where} is exempt for what it writes, and {reason}")
        continue
    refuse(f"{where} grants {subjects} more than a read in {NAMESPACE}: {granted}")

# --- admission --------------------------------------------------------------

RUNS_POLICY = "apply-azure-runs-the-run-file"
PODS_POLICY = "apply-azure-pods-are-tektons"
HERE = {"matchLabels": {"kubernetes.io/metadata.name": NAMESPACE}}


def cel_literal(text):
    """A CEL literal of maps, lists, strings and booleans, each value maybe in
    dyn(), as JSON: tests/aks-build-system.py's reading."""
    out, stack, i = [], [], 0
    while i < len(text):
        if text[i] == '"':
            end = i + 1
            while text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            out.append(text[i : end + 1])
            i = end + 1
        elif text.startswith("dyn(", i):
            stack.append("dyn")
            i += 4
        elif text[i] == "(":
            stack.append("(")
            out.append("(")
            i += 1
        elif text[i] == ")":
            if stack.pop() != "dyn":
                out.append(")")
            i += 1
        else:
            out.append(text[i])
            i += 1
    return json.loads("".join(out))


def selects(selector, labels):
    """Whether a label selector of matchLabels and In and NotIn expressions
    selects the labels."""
    if any(labels.get(k) != v for k, v in (selector.get("matchLabels") or {}).items()):
        return False
    for expression in selector.get("matchExpressions") or []:
        value, values = labels.get(expression.get("key")), expression.get("values") or []
        operator = expression.get("operator")
        if (operator == "In" and value not in values) or (operator == "NotIn" and value in values):
            return False
        if operator not in ("In", "NotIn"):
            refuse(f"a policy selects namespaces with {operator}, which this does not read")
    return True


def policy_of(name):
    return next((d for d in everything if key(d) == ("ValidatingAdmissionPolicy", None, name)), None)


def binding_of(name):
    found = [
        d for d in everything
        if d.get("kind") == "ValidatingAdmissionPolicyBinding" and (d.get("spec") or {}).get("policyName") == name
    ]
    return found[0] if len(found) == 1 else None


def held(policy, resources):
    """Whether the policy fails closed on CREATE of the resources in this
    namespace and nowhere else, as publish.yaml's policies match theirs."""
    spec = policy.get("spec") or {}
    constraints = spec.get("matchConstraints") or {}
    matched = sorted(
        resource
        for rule in constraints.get("resourceRules") or []
        if rule.get("operations") == ["CREATE"]
        for resource in rule.get("resources") or []
    )
    return (
        spec.get("failurePolicy") == "Fail"
        and constraints.get("namespaceSelector") == HERE
        and matched == sorted(resources)
        and not spec.get("matchConditions")
    )


runs_policy, pods_policy = policy_of(RUNS_POLICY), policy_of(PODS_POLICY)
if runs_policy is None or objects.get(key(runs_policy)) is None:
    refuse(f"layer {LAYER} declares no ValidatingAdmissionPolicy {RUNS_POLICY}")
else:
    spec = runs_policy.get("spec") or {}
    if not held(runs_policy, ["pipelineruns"]):
        refuse(f"{RUNS_POLICY} does not fail closed on every PipelineRun created in {NAMESPACE}, of anyone")
    if spec.get("paramKind") != {"apiVersion": "source.toolkit.fluxcd.io/v1", "kind": "GitRepository"}:
        refuse(f"{RUNS_POLICY} does not take a GitRepository as its param")
    expressions = {v.get("name"): v.get("expression", "") for v in spec.get("variables") or []}
    validations = [v.get("expression", "") for v in spec.get("validations") or []]
    if isinstance(run, dict):
        file_spec = dict(run.get("spec") or {})
        file_params = file_spec.pop("params", [])
        try:
            policy_spec = cel_literal(expressions.get("spec", ""))
        except (ValueError, IndexError) as error:
            refuse(f"{RUNS_POLICY}'s `spec` is not a literal this reads: {error}")
            policy_spec = None
        if policy_spec != file_spec:
            refuse(f"{RUNS_POLICY} holds a run's spec to {policy_spec}, and the run file's is {file_spec}")
        names = next((json.loads(m.group(1)) for v in validations for m in [re.search(r"param\.name\) == (\[[^\]]*\])", v)] if m), None)
        if names != [p.get("name") for p in file_params]:
            refuse(f"{RUNS_POLICY} holds a run's params to {names}, and the run file passes {[p.get('name') for p in file_params]}")
        file_mode = [p.get("value") for p in file_params if p.get("name") == "mode"]
        if len(file_mode) != 1 or file_mode[0] not in MODES:
            refuse(f"the run file's mode is {file_mode}, not one of {MODES}")
        allowed = next(
            (json.loads(m.group(1)) for v in validations
             for m in [re.search(r"name in\s+(\[[^\]]*\])", v)] if m and "annotations" in v),
            None,
        )
        if allowed != list(RUN_ANNOTATIONS):
            refuse(f"{RUNS_POLICY} allows the annotations {allowed}, and the run file carries {list(RUN_ANNOTATIONS)}")
    binding = binding_of(RUNS_POLICY)
    if binding is None or (binding.get("spec") or {}).get("validationActions") != ["Deny"] or (binding.get("spec") or {}).get("paramRef") != {
        "name": SOURCE, "namespace": "flux-system", "parameterNotFoundAction": "Deny"
    } or (binding.get("spec") or {}).get("matchResources"):
        refuse(f"{RUNS_POLICY} is not bound once, denying, to flux-system/{SOURCE}, refusing where it is not there")

def modes_of(policy):
    """What each of the policy's validations that holds `"mode"`'s value holds
    it in, None where that is not a list."""
    found = []
    for validation in (policy.get("spec") or {}).get("validations") or []:
        expression = validation.get("expression", "")
        if '"mode"' in expression and "param.value" in expression:
            listed = re.search(r"param\.value in (\[[^\]]*\])", expression)
            found.append(json.loads(listed.group(1)) if listed else None)
    return found


for name, policy in ((RUNS_POLICY, runs_policy), (PODS_POLICY, pods_policy)):
    if policy is not None and modes_of(policy) != [MODES]:
        refuse(f"{name} holds a mode to {modes_of(policy)}, not to {MODES} once")

if pods_policy is None or objects.get(key(pods_policy)) is None:
    refuse(f"layer {LAYER} declares no ValidatingAdmissionPolicy {PODS_POLICY}")
else:
    if not held(pods_policy, ["pods", "taskruns"]):
        refuse(f"{PODS_POLICY} does not fail closed on every pod and TaskRun created in {NAMESPACE}, of anyone")
    account = f"system:serviceaccount:{controller_account[1]}:{controller_account[2]}" if controller_account else None
    if not any(
        v.get("expression", "").strip() == f'request.userInfo.username == "{account}"'
        for v in (pods_policy.get("spec") or {}).get("validations") or []
    ):
        refuse(f"{PODS_POLICY} does not admit the account Tekton's controller runs as, {account}, alone")
    binding = binding_of(PODS_POLICY)
    if binding is None or (binding.get("spec") or {}).get("validationActions") != ["Deny"] or set(binding.get("spec") or {}) - {"policyName", "validationActions"}:
        refuse(f"{PODS_POLICY} is not bound once, denying, everywhere it matches")

build_policy = policy_of("build-trigger-creates-a-run-file")
if build_policy is None:
    refuse("no layer renders build-trigger-creates-a-run-file")
elif selects(
    ((build_policy.get("spec") or {}).get("matchConstraints") or {}).get("namespaceSelector") or {},
    {"kubernetes.io/metadata.name": NAMESPACE},
):
    refuse(f"build-trigger-creates-a-run-file matches {NAMESPACE}, and refuses every run there")

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(f"AKS azure-apply: {NAMESPACE} holds {ACCOUNT} alone, which may patch {SETTINGS_CONFIGMAP} and nothing else, and runs {TASK} as the run file starts it, in apply mode, when build-trigger does, and never in a maintenance window; and plan-trigger plans it each night")

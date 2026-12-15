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

THE RUN IS SEVEN STEPS IN ONE POD, AND THE GUARD A GATE. The Task
`apply-azure` runs fetch, terraform, plan, guard, apply, render and settings,
in that order, each by `command:` naming its script in `apply-scripts`,
never by `script:`, with no `onError` and no relative `workingDir`. Every
image is named by digest: `fetch` publish-release's fetch image, `settings`
the triggers' alpine/k8s, and the five between them the Python image. Every
step has the one security context publish-release's steps have.

AZURE'S TOKEN REACHES PLAN AND APPLY, THE API'S REACHES SETTINGS. The Task is
labelled for the webhook, and `skip-containers` names `prepare` and every
`step-<name>` but `step-plan` and `step-apply`. No volume of the layer's
Tasks projects a service account token but the one `settings` alone mounts,
at the path kubectl reads in a pod, beside `kube-root-ca.crt`'s `ca.crt` and
the namespace. The Task carries `safe-to-evict: "false"`.

WHAT HOLDS A SECRET IS IN MEMORY. Every SOURCE_DIR and WORK_DIR a step is
given lies on a `medium: Memory` volume of 512Mi that step mounts; `fetch`
writes to SOURCE_DIR; and plan and apply are given ARM_SUBSCRIPTION_ID as
`${SUBSCRIPTION_ID}`, apply MODE from the param.

THE SCRIPTS ARE THE TREE'S. `apply-scripts` carries exactly the ten files the
steps run, each as the tree has it, unhashed and unsubstituted. The Task's
volume puts environment.sh beside plan.sh and apply.sh, and settings.py in
the parent of guard.py's and render.sh's directory, where they find it.

THE PIPELINE RUNS IT ONCE AND REPORTS IT. `apply-azure` has one task, `apply`,
with no `retries`, and a `finally` reporting `$(params.mode)-azure
$(tasks.apply.status)` at the run's commit through `report-actions`, which
reads `chuggy-report-azure`.

A PERSON'S RUN IS IN PLAN MODE. runs/apply-azure-run.yaml, which the layer
does not render, starts `apply-azure` with run-trigger.sh's two placeholders
and `mode: plan`, as `azure-applier` with no API token, on the `core` pool
with no toleration, under timeouts of 3h30m, 3h10m and 15m.

WHAT THIS CANNOT SEE: that Azure honours the token-expiration annotation;
that the identity's federated subject is this account, which is the account
layer's to state (chuggy-ai/chuggy-azure); and a binding a HelmRelease
renders, which `kubectl kustomize` never shows.
"""

import importlib.util
import ipaddress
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
STEPS = ["fetch", "terraform", "plan", "guard", "apply", "render", "settings"]
WITH_AZURE = {"plan", "apply"}
STEP_SCRIPTS = {
    "fetch": "fetch.sh",
    "terraform": "fetch-terraform.py",
    "plan": "plan.sh",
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
STATUSES = "$(params.mode)-azure $(tasks.apply.status)"
RUN_FILE = AKS / LAYER / "runs" / "apply-azure-run.yaml"
RUN_PARAMS = [
    {"name": "url", "value": "@source-url@"},
    {"name": "commit", "value": "@source-commit@"},
    {"name": "mode", "value": "plan"},
]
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
        if name in {"terraform", "plan", "guard", "apply", "render"}:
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
                if (volume.get("emptyDir") or {}) != {"medium": "Memory", "sizeLimit": "512Mi"}:
                    refuse(f"{where} has {variable} at {env[variable]}, not on a memory volume of 512Mi")
        if name in WITH_AZURE and env.get("ARM_SUBSCRIPTION_ID") != "${SUBSCRIPTION_ID}":
            refuse(f"{where} is not given ARM_SUBSCRIPTION_ID as ${{SUBSCRIPTION_ID}}")
        if name == "apply" and env.get("MODE") != "$(params.mode)":
            refuse(f"{where} is not given MODE from the param")
        if name == "fetch":
            sources = {env_of(s).get("SOURCE_DIR") for s in steps if "SOURCE_DIR" in env_of(s)}
            if (env.get("URL"), env.get("COMMIT")) != ("$(params.url)", "$(params.commit)") or sources != {env.get("DIRECTORY")}:
                refuse(f"{where} does not fetch the params' commit into SOURCE_DIR")
            if (volume_under(step, str(env.get("DIRECTORY")), volumes) or {}).get("emptyDir", {}).get("medium") != "Memory":
                refuse(f"{where} fetches outside the memory volume")
    if len(python_images) > 1:
        refuse(f"Task {TASK}'s Python steps run {sorted(python_images)}, not one image")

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
    ):
        refuse(f"Pipeline {TASK}'s finally does not report `{STATUSES}` at the run's commit alone")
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

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(f"AKS azure-apply: {NAMESPACE} holds {ACCOUNT} alone, which may patch {SETTINGS_CONFIGMAP} and nothing else, and runs {TASK} as the run file starts it")

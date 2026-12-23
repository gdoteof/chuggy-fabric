#!/usr/bin/env python3
"""Refuse an orchestrator build that holds what its code could misuse, or that
is bound to the shared build system, read off what `kubectl kustomize` renders
from cluster/aks/chug-build/, its run file and infra/azure/chug.tf.

    aks-chug-build.py <repository root>

THE DEPLOY KEY IS IN `fetch` ALONE. `build-chug` has one Secret volume, of
`chug-source`, optional; `fetch` mounts it read-only and whole at
/var/run/source-key and no other step mounts it; the Task has no
`stepTemplate` or `sidecars`; no ServiceAccount lists `secrets`; and nothing
else the layer renders, nor the run file, names the Secret. `fetch` reaches
chuggy-ai/chuggy over SSH on 443 with that key and the pinned host keys, and
StrictHostKeyChecking.

NO TOKEN WHERE THE COMMIT'S CODE RUNS. The Task signs in by workload identity,
and its `skip-containers` names exactly `fetch` and `build`, which mount
neither `registry` nor any Secret but the key above.

THE LAST TWO STEPS READ NOTHING A CODE STEP WROTE. `tags` and `release` mount
the scripts, the credential's volume and, `release` alone, the three layers'
manifests, and pass on nothing through /workspace; `release` takes the digest
from the Task's result, which `tag` wrote.

ONE PLATFORM, linux/arm64. The build script builds that platform alone, on
aarch64 alone, and gives the Dockerfile no build argument; the push and the tag are of arm64; the run places its pod on
the arm64 builder pool and tolerates its taint.

DOCKER HUB THROUGH THE MIRROR. `build` gives BuildKit the shared
buildkitd.toml, which the scripts it mounts hold.

ITS OWN IDENTITY AND GRANT, AND NOTHING OF app.chug.gy. The login signs in to
REGISTRY_LOGIN_SERVER, the push and the tag write `chug/server` there, and the
release `chug/release`, whose tags the step before it lists; `builder` is annotated with
CHUG_BUILDER_CLIENT_ID, which chug.tf federates with `chug-build/builder`
alone and grants Container Registry Repository Writer on the repositories
under `chug/` alone, by name and not through registry-pushes.json, whose
identities and grants never name it; nothing rendered, in the run file or
among the scripts names app.chug.gy or the build system's identities; the Task
has no `finally` and the layer binds no role.

EGRESS IS chuggy-build's. No NetworkPolicy admits 169.254.0.0/16 or
168.63.129.16.

THE RUN FILE IS THE TRIGGER'S AND A PERSON'S. It is in runs/, which the layer
does not apply: a TaskRun of `build-chug` in `chug-build`, as `builder`, with no
API token, passing the commit, and the image the trigger knows this build's runs
by, which no step reads. The trigger is another layer's
(tests/aks-chug-triggers.py), and this one binds no role.

WHAT THIS CANNOT SEE: that the identity may push to the registry, which is
Azure's role assignments, and that the build succeeds, which is a run's.
"""

import ipaddress
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
LAYER = ROOT / "cluster" / "aks" / "chug-build"
NAMESPACE = "chug-build"
TASK = "build-chug"
SECRET = "chug-source"
KEY_MOUNT = {"name": "source-key", "mountPath": "/var/run/source-key", "readOnly": True}
KEY_VOLUME = {
    "name": "source-key",
    "secret": {
        "secretName": SECRET,
        "defaultMode": 0o444,
        "optional": True,
        "items": [{"key": "identity", "path": "identity"}, {"key": "known_hosts", "path": "known_hosts"}],
    },
}
SSH = (
    "ssh -i /var/run/source-key/identity -o IdentitiesOnly=yes"
    " -o UserKnownHostsFile=/var/run/source-key/known_hosts -o GlobalKnownHostsFile=/dev/null"
    " -o StrictHostKeyChecking=yes"
)
URL = "ssh://git@ssh.github.com:443/chuggy-ai/chuggy.git"
CODE = {"fetch", "build"}
SCRIPTS = {"name": "scripts", "mountPath": "/scripts", "readOnly": True}
MANIFESTS = {"name": "manifests", "mountPath": "/manifests", "readOnly": True}
REGISTRY = {"name": "registry", "mountPath": "/registry"}
RELEASE = "${REGISTRY_LOGIN_SERVER}/chug/release"
RELEASED = {
    "tags": (["/bin/sh", "/scripts/image.sh", "tags"], [SCRIPTS, REGISTRY], {
        "IMAGE": RELEASE, "TAGS": "/registry/tags", "HOME": "/registry", "DOCKER_CONFIG": "/registry/.docker",
    }),
    "release": (
        ["/bin/sh", "/scripts/release.sh"],
        [SCRIPTS, MANIFESTS, REGISTRY],
        {
            "RELEASE": RELEASE, "TAGS": "/registry/tags", "WORK": "/registry/release", "MANIFESTS": "/manifests",
            "DIGEST_FILE": "$(results.digest.path)", "COMMIT": "$(params.commit)",
            "TMPDIR": "/registry", "DOCKER_CONFIG": "/registry/.docker", "RESULT_VERSION": "$(results.release.path)",
        },
    ),
}
IMAGE = "${REGISTRY_LOGIN_SERVER}/chug/server"
SHARED = ("app.chug.gy", "BUILD_PUSH_CLIENT_ID", "RELEASE_PUBLISH_CLIENT_ID")
BUILDER = {"chuggy.dev/node-role": "builder", "kubernetes.io/os": "linux", "kubernetes.io/arch": "arm64"}
TOLERATION = {"key": "chuggy.dev/node-role", "operator": "Equal", "value": "builder", "effect": "NoSchedule"}

failures = []


def refuse(message):
    failures.append(message)


rendered = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(LAYER)],
    capture_output=True,
    text=True,
)
if rendered.returncode != 0:
    print(f"cluster/aks/chug-build does not render: {rendered.stderr.strip()}", file=sys.stderr)
    raise SystemExit(1)
documents = [d for d in yaml.safe_load_all(rendered.stdout) if d]


def name(document):
    return f"{document['kind']} {document['metadata'].get('namespace')}/{document['metadata']['name']}"


for document in documents:
    namespace = document["metadata"].get("namespace")
    if document["kind"] == "Namespace":
        if document["metadata"]["name"] != NAMESPACE:
            refuse(f"the layer makes the namespace {document['metadata']['name']}, not {NAMESPACE} alone")
    elif namespace != NAMESPACE:
        refuse(f"the layer renders {name(document)}, outside {NAMESPACE}")
    if document["kind"] in ("Role", "ClusterRole", "RoleBinding", "ClusterRoleBinding"):
        refuse(f"the layer renders {name(document)}: nothing in {NAMESPACE} is granted anything")

# --- the Task ---------------------------------------------------------------

tasks = [d for d in documents if d["kind"] == "Task"]
if [t["metadata"]["name"] for t in tasks] != [TASK]:
    refuse(f"the layer renders the Tasks {[t['metadata']['name'] for t in tasks]}, not {TASK} alone")
    raise SystemExit("\n".join(failures))
(task,) = tasks
spec = task["spec"]
steps = {step["name"]: step for step in spec["steps"]}
env = {step: {e["name"]: e.get("value") for e in s.get("env", [])} for step, s in steps.items()}

for field in ("stepTemplate", "sidecars", "finally"):
    if field in spec:
        refuse(f"{TASK} has a `{field}`")
secret_volumes = [v for v in spec.get("volumes", []) if set(v) - {"name"} not in ({"configMap"}, {"emptyDir"})]
if secret_volumes != [KEY_VOLUME]:
    refuse(f"{TASK}'s volumes beyond ConfigMaps and emptyDirs are {secret_volumes}, not {[KEY_VOLUME]}")
for step_name, step in steps.items():
    mounts = [m for m in step.get("volumeMounts", []) if m["name"] == KEY_MOUNT["name"]]
    if step_name == "fetch":
        if mounts != [KEY_MOUNT]:
            refuse(f"fetch mounts the key as {mounts}, not read-only and whole at {KEY_MOUNT['mountPath']}")
    elif mounts:
        refuse(f"step {step_name} mounts the deploy key, which only fetch may")
if not CODE <= set(steps):
    refuse(f"{TASK} has no steps {sorted(CODE - set(steps))}")
if env.get("fetch", {}).get("GIT_SSH_COMMAND") != SSH:
    refuse(f"fetch's GIT_SSH_COMMAND is {env.get('fetch', {}).get('GIT_SSH_COMMAND')!r}, not {SSH!r}")
if env.get("fetch", {}).get("URL") != URL:
    refuse(f"fetch reaches {env.get('fetch', {}).get('URL')!r}, not {URL}")

metadata = task["metadata"]
if metadata.get("labels", {}).get("azure.workload.identity/use") != "true":
    refuse(f"{TASK} does not sign in by workload identity")
skipped = set(filter(None, metadata.get("annotations", {}).get("azure.workload.identity/skip-containers", "").split(";")))
if skipped != {f"step-{step}" for step in CODE}:
    refuse(f"{TASK} keeps the token from {sorted(skipped)}, not from {sorted(CODE)}, which run the commit's code")
for step_name in CODE & set(steps):
    held = {m["name"] for m in steps[step_name].get("volumeMounts", [])} & {"registry"}
    if held:
        refuse(f"step {step_name} runs the commit's code and mounts {sorted(held)}")

if env.get("login", {}).get("REGISTRY") != "${REGISTRY_LOGIN_SERVER}":
    refuse(f"login signs in to {env.get('login', {}).get('REGISTRY')!r}, not the shared registry")
for step_name, platform in (("push", ("PLATFORM", "arm64")), ("tag", ("PLATFORMS", "arm64"))):
    if env.get(step_name, {}).get("IMAGE") != IMAGE:
        refuse(f"{step_name} writes {env.get(step_name, {}).get('IMAGE')!r}, not {IMAGE}")
    if env.get(step_name, {}).get(platform[0]) != platform[1]:
        refuse(f"{step_name}'s {platform[0]} is {env.get(step_name, {}).get(platform[0])!r}, not arm64 alone")

if [s["name"] for s in spec["steps"]] != ["login", "fetch", "build", "push", "tag", *RELEASED]:
    refuse(f"{TASK}'s steps are {[s['name'] for s in spec['steps']]}: a release follows its image's tag")
for step_name, (command, mounts, wanted) in RELEASED.items():
    step = steps.get(step_name) or {}
    if step.get("command") != command or step.get("volumeMounts") != mounts:
        refuse(f"{step_name} runs {step.get('command')} with {step.get('volumeMounts')}, not {command} with {mounts}")
    held = env.get(step_name, {})
    if not wanted.items() <= held.items() or any("/workspace" in str(value) for value in held.values()):
        refuse(f"{step_name}'s environment is {held}, not {wanted} and nothing of /workspace")
    if (step.get("securityContext") or {}).get("runAsUser") != 1000:
        refuse(f"{step_name} does not run as 1000, the one user that reads the registry's credential")

scripts = next((d for d in documents if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "chug-build-scripts"), None)
build = ((scripts or {}).get("data") or {}).get("build.sh", "")
if "--opt platform=linux/arm64" not in build or "amd64" in build or 'machine" = aarch64' not in build:
    refuse("build.sh does not build linux/arm64 alone, on aarch64 alone")
if "build-arg:" in build:
    refuse("build.sh gives the Dockerfile a build argument")

if "--config /scripts/buildkitd.toml" not in (env.get("build", {}).get("BUILDKITD_FLAGS") or ""):
    refuse("build does not start BuildKit with /scripts/buildkitd.toml")
shared = (ROOT / "cluster" / "aks" / "build-system" / "buildkitd.toml").read_text()
if ((scripts or {}).get("data") or {}).get("buildkitd.toml") != shared:
    refuse("chug-build-scripts does not hold the build system's buildkitd.toml")

# --- the accounts -----------------------------------------------------------

accounts = {d["metadata"]["name"]: d for d in documents if d["kind"] == "ServiceAccount"}
for account_name, account in accounts.items():
    if account.get("automountServiceAccountToken") is not False:
        refuse(f"ServiceAccount {account_name} is not declared to mount no API token")
    if "secrets" in account:
        refuse(f"ServiceAccount {account_name} lists `secrets`, which Tekton gives every step of its runs")
if set(accounts) != {"builder", "default"}:
    refuse(f"the layer declares the accounts {sorted(accounts)}, not builder and default")
elif accounts["builder"].get("metadata", {}).get("annotations", {}).get("azure.workload.identity/client-id") != "${CHUG_BUILDER_CLIENT_ID}":
    refuse("builder is not annotated with CHUG_BUILDER_CLIENT_ID")
terraform = (ROOT / "infra" / "azure" / "chug.tf").read_text()
if terraform.count('subject                   = "system:serviceaccount:chug-build:builder"') != 1:
    refuse("infra/azure/chug.tf does not federate the orchestrator's builder with chug-build/builder, once")
grant = re.search(r'^resource "azurerm_role_assignment" "chug_registry_push" \{\n(.*?)^\}\n', terraform, re.M | re.S)
if grant is None:
    refuse("infra/azure/chug.tf makes no grant chug_registry_push")
else:
    body = grant.group(1)
    for line in (
        "  scope                = azurerm_container_registry.main.id\n",
        '  role_definition_name = "Container Registry Repository Writer"\n',
        "  principal_id         = azurerm_user_assigned_identity.chug_builder.principal_id\n",
        '  condition_version = "2.0"\n',
        "    join(\"\\n  AND\\n\", [for action in sort(data.azurerm_role_definition.registry[\"write\"].permissions[0].data_actions) : \"  !(ActionMatches{'${action}'})\"]),\n",
    ):
        if body.count(line) != 1:
            refuse(f"chug_registry_push does not hold, once, {line.strip()!r}")
    named = re.findall(r"@Request\[Microsoft\.ContainerRegistry/registries/repositories:name\] (\w+) '([^']*)'", body)
    if named != [("StringStartsWithIgnoreCase", "chug/")]:
        refuse(f"chug_registry_push reaches the repositories {named}, not those under chug/ alone")
pushes = (ROOT / "infra" / "azure" / "registry-pushes.json").read_text()
if "chug/" in pushes or "chug-build" in pushes:
    refuse("infra/azure/registry-pushes.json names the orchestrator's repositories or account, which its own grant holds")
for network in (ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("168.63.129.16/32")):
    for policy in (d for d in documents if d["kind"] == "NetworkPolicy"):
        for rule in policy["spec"].get("egress", []):
            for peer in rule.get("to", []):
                block = peer.get("ipBlock")
                if not block:
                    continue
                excepted = [ipaddress.ip_network(e) for e in block.get("except", [])]
                if network.subnet_of(ipaddress.ip_network(block["cidr"])) and not any(network.subnet_of(e) for e in excepted):
                    refuse(f"{name(policy)} admits {network} through {block['cidr']}")

# Port 80 is for Debian's mirrors, on public addresses alone.
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "100.64.0.0/10", "172.16.0.0/12", "192.168.0.0/16")]
for policy in (d for d in documents if d["kind"] == "NetworkPolicy"):
    for rule in policy["spec"].get("egress", []):
        if not any(p.get("port") == 80 for p in rule.get("ports", [])):
            continue
        for peer in rule.get("to", []):
            block = peer.get("ipBlock")
            if not block:
                refuse(f"{name(policy)} admits port 80 to a peer that is not an address block")
                continue
            excepted = [ipaddress.ip_network(e) for e in block.get("except", [])]
            for network in PRIVATE:
                if network.overlaps(ipaddress.ip_network(block["cidr"])) and not any(network.subnet_of(e) for e in excepted):
                    refuse(f"{name(policy)} admits port 80 to the private range {network} through {block['cidr']}")

# --- nothing of the shared build system or of app.chug.gy -------------------

run_path = LAYER / "runs" / "build-chug-run.yaml"
seen = {"the render": yaml.safe_dump_all(documents), "runs/build-chug-run.yaml": run_path.read_text()}
for path in sorted(LAYER.glob("*.sh")):
    seen[path.name] = path.read_text()
for where, text in seen.items():
    for shared in SHARED:
        if shared in text:
            refuse(f"{where} names {shared}")
volume_free = yaml.safe_dump_all([d for d in documents if d is not task]) + yaml.safe_dump(
    {**spec, "volumes": [v for v in spec.get("volumes", []) if v != KEY_VOLUME]}
)
if SECRET in volume_free or SECRET in seen["runs/build-chug-run.yaml"]:
    refuse(f"something but {TASK}'s volume names {SECRET}")

# --- the run file -----------------------------------------------------------

run = yaml.safe_load(run_path.read_text())
run_spec = run.get("spec") or {}
pod = run_spec.get("podTemplate") or {}
if (run.get("kind"), run["metadata"].get("namespace")) != ("TaskRun", NAMESPACE):
    refuse(f"runs/build-chug-run.yaml is a {run.get('kind')} in {run['metadata'].get('namespace')}, not a TaskRun in {NAMESPACE}")
if run_spec.get("taskRef") != {"name": TASK, "kind": "Task"}:
    refuse(f"runs/build-chug-run.yaml runs {run_spec.get('taskRef')}, not {TASK}")
PASSED = [{"name": "commit", "value": "@source-commit@"}, {"name": "image", "value": "chug/server"}]
if run_spec.get("params") != PASSED:
    refuse(f"runs/build-chug-run.yaml passes {run_spec.get('params')}, not {PASSED}")
if [p["name"] for p in spec.get("params", [])] != [p["name"] for p in PASSED]:
    refuse(f"{TASK} takes {[p['name'] for p in spec.get('params', [])]}, not what the run file passes")
if "$(params.image)" in yaml.safe_dump(spec):
    refuse(f"{TASK} reads the parameter `image`, and what it builds is not the run's to say")
if run_spec.get("serviceAccountName") != "builder" or pod.get("automountServiceAccountToken") is not False:
    refuse("runs/build-chug-run.yaml does not run as builder with no API token")
if pod.get("nodeSelector") != BUILDER or pod.get("tolerations") != [TOLERATION]:
    refuse(f"runs/build-chug-run.yaml places its pod {pod.get('nodeSelector')}, not on the arm64 builder pool")
applied = (yaml.safe_load((LAYER / "kustomization.yaml").read_text()) or {}).get("resources") or []
if any(Path(resource).parts[:1] == ("runs",) for resource in applied):
    refuse("the layer applies runs/, which the trigger and a person create")

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS chug build: {TASK}, its {len(steps)} steps and its run file, held")

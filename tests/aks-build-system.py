#!/usr/bin/env python3
"""Refuse an AKS build system whose two halves can reach each other, read off
what `kubectl kustomize` renders from cluster/aks/build-system/, its run files
and README.md.

    aks-build-system.py <repository root>

EACH PIPELINE AND TASK RUNS IN ITS NAMESPACE, AS ITS ACCOUNT. A run file
under runs/ is the only manifest for a run in the layer's namespaces. The
trigger lists name one other, the `apply-azure` line's apply of infra/azure in
`chuggy-apply`, which is read apart: that line and its run file are
tests/aks-azure-apply.py's to hold. One in `chuggy-build` runs as `builder`,
one in `chuggy-publish` as `release-publisher`, each of a Pipeline or Task its
own namespace declares, which is the only namespace a reference resolves in. Neither account and neither namespace's `default` mounts an API
token, and no run file's pods ask for one.

NOTHING IN `chuggy-build` CAN START ANYTHING IN `chuggy-publish`. Whatever may
create a pod, a TaskRun or a PipelineRun there runs it as
`release-publisher`, whose identity publishes. Of every binding the layer
renders, the subjects that may create one there are `publish-trigger` and
Tekton's controller, and nothing at all is bound to a subject of
`chuggy-build`; Tekton's binding of `system:authenticated` grants a read.

ADMISSION IS THE RUN FILES. The policies that hold what each trigger creates
list, per Pipeline or Task, the spec a run file gives it but its params, and
each run file's params as `<reference> <name>=<value>...`; both are what the
run files the trigger's list names say, so a run file changed without its
policy, or the reverse, is refused here and not by the cluster at cutover.

A STEP THAT RUNS A COMMIT'S CODE HOLDS NOTHING. Every Task that signs in to
the registry names, in `azure.workload.identity/skip-containers`, exactly the
steps that do not, which are those that fetch or run a commit; none of those
mounts the `registry` volume the credential is written to, or a Secret, but
one step of each Task in SOURCES: its `fetch` mounts `source-key`, its own
repository's Secret and no other's, read-only and whole at
/var/run/source-key. That is a read-only deploy key on one private
repository, which a fetch with no credential cannot read:
`build-half-chuggy-hosting` holds `chuggy-hosting-source`, on
chuggy-ai/chuggy-hosting, and `build-half-identity` `identity-source`, on
chuggy-ai/identity. Either Task mounting the other's key is refused.

EACH KEY REACHES NO OTHER STEP BY ANOTHER ROAD. Each Secret's name is in
nothing else the layer renders but its own Task's volume, the other Task and
the ConfigMap of run files among them, and in no file under runs/, so no run
can mount it on a step of its own; neither Task has a `stepTemplate` or
`sidecars`, which would give the mount to every step; and no ServiceAccount
in `chuggy-build` or `chuggy-publish` lists `secrets`, the list Tekton's
credential init copies into every step of a run as that account.

EACH COPY IS ITS ORIGINAL. Each Task in SOURCES is `build-half`, and its
Pipeline `build-two-platform-image`, once the name, the `source-key` volume,
its mount and `fetch`'s GIT_SSH_COMMAND, each held to exactly what it is,
and the halves' Task are set aside: a change to the original not made to a
copy is refused, as is one made to a copy alone.

EGRESS IS PLATFORM.YAML'S, ADAPTED. No NetworkPolicy of the layer's
namespaces admits 169.254.0.0/16, where the node's metadata service hands any
pod the node's identities, or 168.63.129.16, Azure's host endpoint.

EVERY BUILD PULLS DOCKER HUB THROUGH THE MIRROR. Each step that starts
BuildKit gives it buildkitd.toml from the scripts it mounts, whose one mirror
of docker.io is mirror.gcr.io.

THE TRIGGERS AND THE ADMITS RUN ON ONE CLUSTER AT A TIME. AKS's two triggers
and two admits are suspended together, and every CronJob gtr's
cluster/build-system renders runs, or the reverse: the cutover's switch stops
gtr's and starts AKS's in one change (README.md, "The build system";
cutover/README.md, "Switch"), and no commit has both publishing every release
or neither publishing any.

EACH IDENTITY'S REPOSITORIES ARE ITS OWN. README.md's table names what each
pushes, a trailing `/` a prefix; no repository is on both lists, every image a
`chuggy-build` run or Pipeline writes is on the builder's, and every one a
`chuggy-publish` run or Pipeline writes is on the publisher's.

Terraform grants each identity the repositories in
infra/azure/registry-pushes.json, whose `write` lists are the table's rows,
row for row.

WHAT THIS CANNOT SEE: Azure's role assignments themselves, which Terraform
makes from that file (infra/azure/registry.tf); RBAC AKS itself binds, among
it the aggregation of `tekton-aggregate-edit` into `edit`, which is bound to
people and not to anything here; and that a policy's CEL compiles, which
tests/aks-admission-policies.py holds, or means what it says, which is the API
server's.
"""

import copy
import ipaddress
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
LAYER = ROOT / "cluster" / "aks" / "build-system"
BUILD, PUBLISH, TRIGGERS, ADMIT = "chuggy-build", "chuggy-publish", "chuggy-triggers", "chuggy-admit"
ACCOUNT = {BUILD: "builder", PUBLISH: "release-publisher"}
REGISTRY = "${REGISTRY_LOGIN_SERVER}/"
STARTS = {"pods", "taskruns", "pipelineruns", "*"}
MAY_START_PUBLISH = {
    ("ServiceAccount", TRIGGERS, "publish-trigger"),
    ("ServiceAccount", "tekton-pipelines", "tekton-pipelines-controller"),
}
# The steps of each Task that fetch or run a commit, or the fabric.
CODE = {
    (BUILD, "build-half"): {"fetch", "build"},
    (BUILD, "stage-worker-contract"): {"fetch", "prepare"},
    (BUILD, "stage-runner-release"): {"fetch", "prepare"},
    (PUBLISH, "publish-release"): {"fetch"},
}
# The Secrets a step that runs a commit's code may mount, one a private
# repository: the deploy key each copy of build-half fetches its repository
# with, and the copies of build-half and build-two-platform-image, in
# chuggy-build, whose `fetch` alone mounts it.
SOURCES = {
    "chuggy-hosting-source": {"Task": "build-half-chuggy-hosting", "Pipeline": "build-chuggy-hosting-image"},
    "identity-source": {"Task": "build-half-identity", "Pipeline": "build-identity-image"},
}
SOURCE_FETCH = "fetch"
for source in SOURCES.values():
    CODE[(BUILD, source["Task"])] = {"fetch", "build"}
# Each copy in chuggy-build, and its original.
COPIES = {
    (kind, source[kind]): original
    for source in SOURCES.values()
    for kind, original in (("Task", "build-half"), ("Pipeline", "build-two-platform-image"))
}
# The Secret each copy of build-half is given.
SOURCE_OF = {source["Task"]: secret for secret, source in SOURCES.items()}


def source_volume(secret):
    return {
        "name": "source-key",
        "secret": {
            "secretName": secret,
            "defaultMode": 0o444,
            "optional": True,
            "items": [{"key": "identity", "path": "identity"}, {"key": "known_hosts", "path": "known_hosts"}],
        },
    }


SOURCE_MOUNT = {"name": "source-key", "mountPath": "/var/run/source-key", "readOnly": True}
SOURCE_SSH = {
    "name": "GIT_SSH_COMMAND",
    "value": "ssh -i /var/run/source-key/identity -o IdentitiesOnly=yes"
    " -o UserKnownHostsFile=/var/run/source-key/known_hosts -o GlobalKnownHostsFile=/dev/null"
    " -o StrictHostKeyChecking=yes",
}
METADATA = [ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("168.63.129.16/32")]
SUSPENDED = {(TRIGGERS, "build-trigger"), (TRIGGERS, "publish-trigger"), (ADMIT, "worker-admit"), (ADMIT, "chug-gy-admit")}

failures = []


def refuse(message):
    failures.append(message)


rendered = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(LAYER)],
    capture_output=True,
    text=True,
)
if rendered.returncode != 0:
    print(f"cluster/aks/build-system does not render: {rendered.stderr.strip()}", file=sys.stderr)
    raise SystemExit(1)
documents = [d for d in yaml.safe_load_all(rendered.stdout) if d]


def of(kind, namespace=None):
    return {
        d["metadata"]["name"]: d
        for d in documents
        if d["kind"] == kind and d["metadata"].get("namespace") == namespace
    }


# --- Each run in its namespace, as its account ------------------------------

runs = {}
for path in sorted((LAYER / "runs").glob("*-run.yaml")):
    run = yaml.safe_load(path.read_text())
    runs[path.name] = run
    namespace = run["metadata"].get("namespace")
    spec = run["spec"]
    if namespace not in ACCOUNT:
        refuse(f"runs/{path.name} is in {namespace}, not {BUILD} or {PUBLISH}")
        continue
    if run["kind"] == "PipelineRun":
        reference, kind = spec.get("pipelineRef", {}).get("name"), "Pipeline"
        template = spec.get("taskRunTemplate", {})
    else:
        reference, kind = spec.get("taskRef", {}).get("name"), "Task"
        template = spec
    if reference not in of(kind, namespace):
        refuse(f"runs/{path.name} runs {kind} {reference}, which {namespace} does not declare")
    if template.get("serviceAccountName") != ACCOUNT[namespace]:
        refuse(f"runs/{path.name} runs as {template.get('serviceAccountName')}, not {ACCOUNT[namespace]}")
    if template.get("podTemplate", {}).get("automountServiceAccountToken") is not False:
        refuse(f"runs/{path.name}'s pods do not refuse an API token")
    for task_spec in spec.get("taskRunSpecs", []) + template.get("taskRunSpecs", []):
        if task_spec.get("serviceAccountName") not in (None, ACCOUNT[namespace]):
            refuse(f"runs/{path.name} runs {task_spec.get('pipelineTaskName')} as another account")

for namespace, account in ACCOUNT.items():
    accounts = of("ServiceAccount", namespace)
    for name in (account, "default"):
        if accounts.get(name, {}).get("automountServiceAccountToken") is not False:
            refuse(f"ServiceAccount {namespace}/{name} is not declared to mount no API token")

for namespace in ACCOUNT:
    tasks = of("Task", namespace)
    for name, pipeline in of("Pipeline", namespace).items():
        for task in pipeline["spec"].get("tasks", []) + pipeline["spec"].get("finally", []):
            reference = task.get("taskRef", {}).get("name")
            if reference not in tasks:
                refuse(f"Pipeline {namespace}/{name} runs Task {reference}, which {namespace} does not declare")

# --- Nothing in chuggy-build starts anything in chuggy-publish --------------


def subject(entry, binding_namespace):
    return (entry["kind"], entry.get("namespace", binding_namespace if entry["kind"] == "ServiceAccount" else None), entry["name"])


def starts(rules):
    return any(
        set(rule.get("apiGroups") or []) & {"", "tekton.dev", "*"}
        and set(rule.get("resources") or []) & STARTS
        and set(rule.get("verbs") or []) & {"create", "*"}
        for rule in rules or []
    )


roles = {(d["kind"], d["metadata"].get("namespace"), d["metadata"]["name"]): d for d in documents if d["kind"] in ("Role", "ClusterRole")}
for binding in documents:
    if binding["kind"] not in ("RoleBinding", "ClusterRoleBinding"):
        continue
    namespace = binding["metadata"].get("namespace")
    reference = binding["roleRef"]
    role = roles.get((reference["kind"], namespace if reference["kind"] == "Role" else None, reference["name"]))
    if role is None:
        refuse(f"{binding['kind']} {binding['metadata']['name']} binds {reference['kind']} {reference['name']}, which the layer does not declare")
        continue
    for entry in binding.get("subjects", []):
        who = subject(entry, namespace)
        if who[1] == BUILD or who[2] in (f"system:serviceaccounts:{BUILD}", "system:serviceaccounts"):
            refuse(f"{binding['kind']} {binding['metadata']['name']} grants {who} of {BUILD} something")
        if who[2] in ("system:authenticated", "system:unauthenticated") and any(
            set(rule.get("verbs") or []) - {"get", "list", "watch"} for rule in role.get("rules") or []
        ):
            refuse(f"{binding['kind']} {binding['metadata']['name']} grants every user more than a read")
        if starts(role.get("rules")) and namespace in (PUBLISH, None) and who not in MAY_START_PUBLISH:
            refuse(f"{who} may start a pod or a run in {PUBLISH}, by {binding['kind']} {binding['metadata']['name']}")

# --- Admission is the run files ---------------------------------------------


def cel_literal(text):
    """A CEL literal of maps, lists and strings, each value maybe in dyn(),
    as JSON."""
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


def variable(policy, name):
    return next(v["expression"] for v in policy["spec"]["variables"] if v["name"] == name)


# The line of the apply of infra/azure, in `chuggy-apply`: tests/aks-azure-apply.py's.
APART = {"apply-azure"}


def run_files(listing):
    return [
        re.search(r"RUN_MANIFEST=/runs/(\S+)", line).group(1)
        for line in (LAYER / "runs" / listing).read_text().splitlines()
        if line.strip() and not line.startswith("#") and line.split()[0] not in APART
    ]


policies = of("ValidatingAdmissionPolicy")
for trigger, namespace, listing in (("build-trigger", BUILD, "build-triggers"), ("publish-trigger", PUBLISH, "publish-triggers")):
    policy = policies.get(f"{trigger}-creates-a-run-file")
    if policy is None:
        refuse(f"no policy holds what {trigger} creates to a run file")
        continue
    specs = cel_literal(variable(policy, "specs"))
    listed = cel_literal(variable(policy, "runs"))
    bare = json.loads(re.search(r"param\.name in (\[[^\]]*\])", variable(policy, "params")).group(1))
    expected_specs, expected_runs = {}, []
    annotations = set()
    for name in run_files(listing):
        run = runs.get(name)
        if run is None:
            refuse(f"runs/{listing} names runs/{name}, which is not there")
            continue
        if run["metadata"]["namespace"] != namespace:
            refuse(f"runs/{listing} names runs/{name}, which is not in {namespace}")
        spec = dict(run["spec"])
        params = spec.pop("params", [])
        reference = (spec.get("pipelineRef") or spec.get("taskRef"))["name"]
        if expected_specs.setdefault(reference, spec) != spec:
            refuse(f"runs/{listing} names two runs of {reference} that differ but in their params")
        expected_runs.append(" ".join([reference] + [p["name"] if p["name"] in bare else f"{p['name']}={p['value']}" for p in params]))
        annotations |= set(run["metadata"].get("annotations", {}))
    if specs != expected_specs:
        refuse(f"{policy['metadata']['name']} holds runs to {specs}, and the run files {trigger} creates from say {expected_specs}")
    if sorted(listed) != sorted(expected_runs):
        refuse(f"{policy['metadata']['name']} lists {sorted(listed)}, and the run files {trigger} creates from say {sorted(expected_runs)}")
    if not any(v["expression"] == f'request.namespace == "{namespace}"' for v in policy["spec"]["validations"]):
        refuse(f"{policy['metadata']['name']} does not hold its runs to {namespace}")
    allowed = next(
        (set(json.loads(m.group(1))) for v in policy["spec"]["validations"]
         for m in [re.search(r"name in\s+(\[[^\]]*\])", v["expression"])] if m and "annotations" in v["expression"]),
        None,
    )
    if allowed != annotations:
        refuse(f"{policy['metadata']['name']} allows the annotations {allowed}, and the run files {trigger} creates from carry {annotations}")

# --- A step that runs a commit's code holds nothing -------------------------

for namespace in ACCOUNT:
    for name, task in of("Task", namespace).items():
        meta = task["metadata"]
        signs_in = meta.get("labels", {}).get("azure.workload.identity/use") == "true"
        steps = {step["name"]: step for step in task["spec"]["steps"]}
        code = CODE.get((namespace, name), set())
        if not signs_in:
            if any(m["name"] == "registry" for s in steps.values() for m in s.get("volumeMounts", [])):
                refuse(f"Task {namespace}/{name} mounts a registry credential and has no workload identity")
            continue
        skipped = set(filter(None, meta.get("annotations", {}).get("azure.workload.identity/skip-containers", "").split(";")))
        if skipped != {f"step-{step}" for step in code}:
            refuse(f"Task {namespace}/{name} keeps the token from {sorted(skipped)}, not from the steps that run code, {sorted(code)}")
        if not code <= set(steps):
            refuse(f"Task {namespace}/{name} has no steps {sorted(code - set(steps))}")
        volumes = {v["name"]: v for v in task["spec"].get("volumes", [])}
        secret_volumes = {v for v, volume in volumes.items() if "secret" in volume or "projected" in volume}
        for step in code & set(steps):
            mounts = steps[step].get("volumeMounts", [])
            mounted = {m["name"] for m in mounts}
            allowed = set()
            if namespace == BUILD and name in SOURCE_OF and step == SOURCE_FETCH and SOURCE_MOUNT["name"] in mounted:
                expected = source_volume(SOURCE_OF[name])
                if volumes.get(SOURCE_MOUNT["name"]) != expected:
                    refuse(f"Task {namespace}/{name}'s volume {SOURCE_MOUNT['name']} is {volumes.get(SOURCE_MOUNT['name'])}, not {expected}")
                elif [m for m in mounts if m["name"] == SOURCE_MOUNT["name"]] != [SOURCE_MOUNT]:
                    refuse(f"step {step} of Task {namespace}/{name} mounts {SOURCE_MOUNT['name']} other than read-only and whole at {SOURCE_MOUNT['mountPath']}")
                else:
                    allowed = {SOURCE_MOUNT["name"]}
            held = mounted & ({"registry"} | secret_volumes) - allowed
            if held:
                refuse(f"step {step} of Task {namespace}/{name} runs code and mounts {sorted(held)}")

# --- Every build pulls Docker Hub through the mirror ------------------------

builders = 0
for name, task in of("Task", BUILD).items():
    configmaps = {v["name"]: v["configMap"].get("name") for v in task["spec"].get("volumes", []) if "configMap" in v}
    for step in task["spec"]["steps"]:
        flags = next((e.get("value", "") for e in step.get("env", []) if e["name"] == "BUILDKITD_FLAGS"), None)
        if flags is None:
            if "build-half.sh" in " ".join(step.get("command", [])):
                refuse(f"step {step['name']} of Task {name} starts BuildKit with no BUILDKITD_FLAGS")
            continue
        builders += 1
        if "--config /scripts/buildkitd.toml" not in flags:
            refuse(f"step {step['name']} of Task {name} starts BuildKit with {flags!r}, and not with /scripts/buildkitd.toml")
        scripts = next((configmaps.get(m["name"]) for m in step.get("volumeMounts", []) if m["mountPath"] == "/scripts"), None)
        held = (of("ConfigMap", BUILD).get(scripts) or {}).get("data", {}).get("buildkitd.toml")
        mirrors = tomllib.loads(held or "").get("registry", {}).get("docker.io", {}).get("mirrors")
        if mirrors != ["mirror.gcr.io"]:
            refuse(f"step {step['name']} of Task {name} has docker.io's mirrors as {mirrors}, not mirror.gcr.io")
if not builders:
    refuse("no step starts BuildKit")

# --- Each key reaches no other step by another road -------------------------

for secret, source in SOURCES.items():
    task_name = source["Task"]
    source_task = of("Task", BUILD).get(task_name)
    if source_task is None:
        refuse(f"no Task {BUILD}/{task_name} is rendered, which is what fetches with {secret}")
    else:
        for field in ("stepTemplate", "sidecars"):
            if field in source_task["spec"]:
                refuse(f"Task {BUILD}/{task_name} has a `{field}`, which reaches beyond `{SOURCE_FETCH}`")
    for document in documents:
        seen = document
        if document is source_task:
            # Its one naming, the volume's, set aside.
            seen = copy.deepcopy(document)
            for volume in seen["spec"].get("volumes", []):
                if volume.get("name") == SOURCE_MOUNT["name"] and volume.get("secret", {}).get("secretName") == secret:
                    del volume["secret"]["secretName"]
        if secret in json.dumps(seen):
            meta = document["metadata"]
            refuse(f"{document['kind']} {meta.get('namespace')}/{meta['name']} names {secret}, which only the volume of {task_name} may")
    for path in sorted((LAYER / "runs").iterdir()):
        if secret in path.read_text():
            refuse(f"runs/{path.name} names {secret}, which no run may mount")
for namespace in ACCOUNT:
    for name, account in of("ServiceAccount", namespace).items():
        if "secrets" in account:
            refuse(f"ServiceAccount {namespace}/{name} lists `secrets`, which Tekton gives every step of its runs")

# --- Each copy is its original ----------------------------------------------


def set_aside(kind, document, original, source):
    """The copy as its original would be, once what it is a copy for is
    taken out, each piece held to exactly what it is."""
    secret, task_name = source
    document = copy.deepcopy(document)
    document["metadata"]["name"] = original
    spec = document["spec"]
    if kind == "Pipeline":
        for task in spec.get("tasks", []):
            if task.get("taskRef", {}).get("name") == task_name:
                task["taskRef"]["name"] = COPIES[("Task", task_name)]
        return document
    volume = source_volume(secret)
    if volume not in spec.get("volumes", []):
        refuse(f"{kind} {document['metadata']['namespace']}/{task_name} has no volume {volume}")
    spec["volumes"] = [v for v in spec.get("volumes", []) if v != volume]
    for step in spec.get("steps", []):
        if step["name"] != SOURCE_FETCH:
            continue
        for field, entry in (("volumeMounts", SOURCE_MOUNT), ("env", SOURCE_SSH)):
            if entry not in step.get(field, []):
                refuse(f"step {step['name']} of {task_name} has no {field} entry {entry}")
            step[field] = [e for e in step.get(field, []) if e != entry]
    return document


for secret, source in SOURCES.items():
    for kind in ("Task", "Pipeline"):
        name, original = source[kind], COPIES[(kind, source[kind])]
        copied, origin = of(kind, BUILD).get(name), of(kind, BUILD).get(original)
        if copied is None or origin is None:
            refuse(f"{kind} {BUILD}/{name} or its original {original} is not rendered")
        elif set_aside(kind, copied, original, (secret, source["Task"])) != origin:
            refuse(f"{kind} {BUILD}/{name} is not {original} but for what it is a copy for")

# --- Egress -----------------------------------------------------------------

for namespace in (BUILD, PUBLISH, TRIGGERS, ADMIT):
    for name, policy in of("NetworkPolicy", namespace).items():
        for rule in policy["spec"].get("egress", []):
            for peer in rule.get("to", []):
                block = peer.get("ipBlock")
                if not block:
                    continue
                cidr = ipaddress.ip_network(block["cidr"])
                excepted = [ipaddress.ip_network(e) for e in block.get("except", [])]
                for network in METADATA:
                    if network.subnet_of(cidr) and not any(network.subnet_of(e) for e in excepted):
                        refuse(f"NetworkPolicy {namespace}/{name} admits {network} through {cidr}")

# --- One cluster's triggers -------------------------------------------------

aks_suspended = set()
for namespace, name in sorted(SUSPENDED):
    job = of("CronJob", namespace).get(name)
    if job is None:
        refuse(f"CronJob {namespace}/{name} is not rendered")
    else:
        aks_suspended.add(job["spec"].get("suspend") is True)
gtr_rendered = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(ROOT / "cluster" / "build-system")],
    capture_output=True,
    text=True,
)
if gtr_rendered.returncode != 0:
    refuse(f"cluster/build-system does not render: {gtr_rendered.stderr.strip()}")
gtr_cronjobs = {
    f"{d['metadata'].get('namespace')}/{d['metadata']['name']}": d["spec"].get("suspend") is True
    for d in yaml.safe_load_all(gtr_rendered.stdout)
    if d and d.get("kind") == "CronJob"
}
if not gtr_cronjobs:
    refuse("cluster/build-system renders no CronJob")
if len(aks_suspended) != 1:
    refuse("AKS's triggers and admits are not all suspended or all running")
elif len(set(gtr_cronjobs.values())) != 1:
    refuse(f"gtr's build-system CronJobs are not all suspended or all running: {gtr_cronjobs}")
elif aks_suspended == set(gtr_cronjobs.values()):
    which = "suspended" if aks_suspended == {True} else "running"
    refuse(f"AKS's triggers and admits and gtr's are all {which}: one cluster's must run, and one only")

# --- Each identity's repositories -------------------------------------------

readme = (ROOT / "README.md").read_text()
pushes = {}
for namespace, account in ACCOUNT.items():
    row = re.search(rf"^\| `{namespace}/{account}` \|.*\| (.*) \|$", readme, re.M)
    if row is None:
        refuse(f"README.md has no row of what {namespace}/{account} pushes")
        continue
    pushes[namespace] = re.findall(r"`([a-z0-9./_-]+)`", row.group(1))


granted = json.loads((ROOT / "infra" / "azure" / "registry-pushes.json").read_text())
identities_tf = (ROOT / "infra" / "azure" / "identities.tf").read_text()
for identity, lists in granted.items():
    block = re.search(
        rf'^\s*{re.escape(identity)} = \{{\s*namespace\s*= "([^"]+)"\s*service_account\s*= "([^"]+)"', identities_tf, re.M
    )
    if block is None or "/".join(block.groups()) != lists.get("account"):
        refuse(f"infra/azure/registry-pushes.json grants {identity}, which is not federated with {lists.get('account')!r}")
    namespace, _, account = lists.get("account", "").partition("/")
    if ACCOUNT.get(namespace) != account:
        refuse(f"infra/azure/registry-pushes.json's {identity} names {lists.get('account')!r}, which is no identity of the build system")
    elif namespace in pushes and sorted(pushes[namespace]) != sorted(lists.get("write", [])):
        refuse(f"infra/azure/registry-pushes.json lets {identity} write {sorted(lists.get('write', []))}, and README.md's row for {lists['account']} says {sorted(pushes[namespace])}")
if sorted(lists.get("account") for lists in granted.values()) != sorted(f"{n}/{a}" for n, a in ACCOUNT.items()):
    refuse("infra/azure/registry-pushes.json does not name each identity of the build system once")
reads = {lists.get("account", "").partition("/")[0]: lists.get("read", []) for lists in granted.values()}
writes = {lists.get("account", "").partition("/")[0]: lists.get("write", []) for lists in granted.values()}
if reads.get(BUILD):
    refuse(f"infra/azure/registry-pushes.json lets the builder read {reads[BUILD]}: it reads what it writes, and nothing else")
if sorted(reads.get(PUBLISH, [])) != sorted(writes.get(BUILD, [])):
    refuse("infra/azure/registry-pushes.json lets the publisher read other than what the builder writes")


def under(repository, names):
    return any(repository == n or (n.endswith("/") and repository.startswith(n)) for n in names)


if len(pushes) == 2:
    builds, publishes = pushes[BUILD], pushes[PUBLISH]
    for name in builds:
        if under(name, publishes) or any(under(p, [name]) for p in publishes):
            refuse(f"README.md has {name} on both identities' lists")
    for namespace in ACCOUNT:
        written = []
        for run in runs.values():
            if run["metadata"]["namespace"] == namespace:
                written += [p["value"] for p in run["spec"].get("params", []) if p["name"] == "image"]
        for pipeline in of("Pipeline", namespace).values():
            for task in pipeline["spec"].get("tasks", []):
                written += [p["value"] for p in task.get("params", []) if p["name"] in ("image", "release")]
        for image in written:
            if not image.startswith(REGISTRY):
                continue
            if not under(image[len(REGISTRY):], pushes[namespace]):
                refuse(f"{namespace} writes {image}, which README.md does not list for {ACCOUNT[namespace]}")

# --- A credential read as the user that wrote it ----------------------------
# acr-login.sh writes the registry's credential under umask 077, readable by
# the login step's user alone. A later step of the same Task that mounts it
# and runs as another user finds no credential, and its push or pull goes
# unauthorized: the release's publish did, as nobody, until AKS first ran it.

for namespace in (BUILD, PUBLISH):
    for name, task in of("Task", namespace).items():
        steps = task["spec"].get("steps", [])
        # Found by its script, wherever the scripts are mounted.
        logins = [s for s in steps if any(str(word).endswith("/acr-login.sh") for word in (s.get("command") or []) + (s.get("args") or []))]
        for login in logins:
            config = next((e["value"] for e in login.get("env", []) if e["name"] == "CONFIG"), None)
            mount = next((m for m in login.get("volumeMounts", []) if config and (config == m["mountPath"] or config.startswith(m["mountPath"].rstrip("/") + "/"))), None)
            if mount is None:
                refuse(f"{namespace}/{name}'s login writes {config}, which none of its mounts holds")
                continue
            writer = (login.get("securityContext") or {}).get("runAsUser")
            # Unset, each step would run as its own image's user, and they differ.
            if writer is None:
                refuse(f"{namespace}/{name}'s login names no runAsUser")
            for step in steps:
                if step is login or not any(m["name"] == mount["name"] for m in step.get("volumeMounts", [])):
                    continue
                reader = (step.get("securityContext") or {}).get("runAsUser")
                if reader is None:
                    refuse(f"{namespace}/{name}: step {step['name']} reads the login's credential and names no runAsUser")
                elif reader != writer:
                    refuse(f"{namespace}/{name}: step {step['name']} reads the login's credential as {reader}, and login wrote it as {writer}, readable by that user alone")

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS build system: {len(runs)} run files, each namespace's own, held")

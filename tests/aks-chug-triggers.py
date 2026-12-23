#!/usr/bin/env python3
"""Refuse a trigger of the orchestrator's build that may do more than start it,
and run the trigger over recorded states of the cluster, read off what
`kubectl kustomize` renders from cluster/aks/chug-triggers/.

    aks-chug-triggers.py <repository root> <busybox's bin> <work directory>

ITS GRANT IS ONE SOURCE AND THE BUILD'S RUNS. The layer binds one Role, in
`chug-build`, to the account the CronJob runs as: `get` on the GitRepository
`chug`, and `list`, `create` and `delete` on TaskRuns. Nothing in the layer is
granted more, and it renders no Secret. The source reads chuggy-ai/chuggy's
`main` with the build's own deploy key, in the namespace that holds the key.

WHAT IT CREATES IS THE RUN FILE. One policy's `spec` is every field of the run
file's but `params`, and it reads no source; the other is bound to the source
`chug`, and lets a run by where there is none, because it would otherwise refuse
every Tekton run in the cluster. Both match the account the CronJob runs as, and
deny. The CronJob
mounts the run file as cluster/aks/chug-build/ holds it, and run-trigger.sh as
the build system holds it. Whether each rule refuses what it should is
tests/aks-admission-policies.py's, over an API server.

ITS PODS ARE CLOSED. The namespace is `restricted`, every pod is denied all
traffic but DNS and 443 outside the pod and service ranges, and none reaches the
metadata addresses.

THE CASES run the CronJob's own command under a BusyBox shell with the
environment it gives, over tests/run-trigger.py's stand-in for kubectl, which
answers only what the rendered Role grants and only the calls the script makes.
The source holds its rendered address:
- no run at all, or none that names the image, starts one, of the run file, for
  the commit held; so does a newest run for another commit, however it ended;
- the newest run built the commit held: nothing starts;
- a run that has not finished: nothing starts, whatever has merged since;
- two commits merged while a build ran: the one run started when it has ended is
  for the newer;
- a failed run for the commit held starts nothing inside the retry delay and one
  past it, and one for an older commit does not wait for the delay;
- a source holding nothing yet starts nothing.
"""

import importlib.util
import ipaddress
import json
import stat
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT, BUSYBOX, WORK = (Path(argument).resolve() for argument in sys.argv[1:4])
AKS = ROOT / "cluster" / "aks"
LAYER, NAMESPACE, BUILD = "chug-triggers", "chug-triggers", "chug-build"
ACCOUNT = "build-trigger"
RUN_POLICY, COMMIT_POLICY = "chug-trigger-creates-the-run-file", "chug-trigger-builds-what-chug-holds"
RUN_FILE = AKS / "chug-build" / "runs" / "build-chug-run.yaml"
STAND_IN = ROOT / "tests" / "run-trigger.py"

_spec = importlib.util.spec_from_file_location("run_trigger", STAND_IN)
run_trigger = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_trigger)

failures = []


def refuse(message):
    failures.append(message)


def kustomize(path):
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)], capture_output=True, text=True
    )
    if result.returncode != 0:
        raise SystemExit(f"{path} does not render: {result.stderr.strip()}")
    return [d for d in yaml.safe_load_all(result.stdout) if d]


documents = kustomize(AKS / LAYER)


def one(kind, name=None):
    found = [d for d in documents if d["kind"] == kind and name in (None, d["metadata"]["name"])]
    if len(found) != 1:
        raise SystemExit(f"the layer renders {len(found)} {kind} {name or ''}, not one")
    return found[0]


def expect(what, held, wanted):
    if held != wanted:
        refuse(f"{what} is {held}, not {wanted}")


# --- the layer, its source and its grant ------------------------------------

flux = next((d for d in kustomize(AKS / "flux") if d["metadata"]["name"] == LAYER), None)
if flux is None:
    raise SystemExit(f"cluster/aks/flux declares no layer {LAYER}")
expect("the layer's path", flux["spec"].get("path"), f"./cluster/aks/{LAYER}")
expect("what the layer waits on", flux["spec"].get("dependsOn"), [{"name": BUILD}])

source = one("GitRepository")
expect("the source", (source["metadata"]["namespace"], source["metadata"]["name"]), (BUILD, "chug"))
expect("the source's address", source["spec"].get("url"), "ssh://ssh.github.com:443/chuggy-ai/chuggy.git")
expect("the source's branch", source["spec"].get("ref"), {"branch": "main"})
expect("the source's Secret", source["spec"].get("secretRef"), {"name": "chug-source"})
expect("how often the source is read", source["spec"].get("interval"), "1m")

role, binding = one("Role"), one("RoleBinding")
expect("the Role's namespace", role["metadata"]["namespace"], BUILD)
expect("the RoleBinding's namespace", binding["metadata"]["namespace"], BUILD)
expect("the bound role", binding["roleRef"], {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": role["metadata"]["name"]})
expect("the bound account", binding["subjects"], [{"kind": "ServiceAccount", "name": ACCOUNT, "namespace": NAMESPACE}])
expect("the grant", role["rules"], [
    {"apiGroups": ["source.toolkit.fluxcd.io"], "resources": ["gitrepositories"], "resourceNames": ["chug"], "verbs": ["get"]},
    {"apiGroups": ["tekton.dev"], "resources": ["taskruns"], "verbs": ["list", "create", "delete"]},
])
for document in documents:
    if document["kind"] in ("ClusterRole", "ClusterRoleBinding", "Secret", "ExternalSecret"):
        refuse(f"the layer renders the {document['kind']} {document['metadata']['name']}")

# --- the CronJob ------------------------------------------------------------

cronjob = one("CronJob")
job = cronjob["spec"]
expect("the schedule", job["schedule"], "* * * * *")
expect("the concurrency", job.get("concurrencyPolicy"), "Forbid")
# Written, so that Flux starts a paused trigger again when its layer resumes.
expect("`suspend`", job.get("suspend"), False)
pod = job["jobTemplate"]["spec"]["template"]["spec"]
expect("the account", (cronjob["metadata"]["namespace"], pod["serviceAccountName"]), (NAMESPACE, ACCOUNT))
(container,) = pod["containers"]
expect("the command", container.get("command"), ["/bin/sh", "/scripts/run-trigger.sh"])
environment = {e["name"]: e["value"] for e in container["env"]}
volumes = {v["name"]: v for v in pod["volumes"]}
mounted = {}
for mount in container["volumeMounts"]:
    volume = volumes[mount["name"]]
    if "configMap" in volume:
        config = one("ConfigMap", volume["configMap"]["name"])
        expect(
            f"what Flux writes in {config['metadata']['name']}",
            (config["metadata"].get("annotations") or {}).get("kustomize.toolkit.fluxcd.io/substitute"),
            "disabled",
        )
        for name, text in config["data"].items():
            mounted[f"{mount['mountPath']}/{name}"] = text
    elif "emptyDir" not in volume:
        refuse(f"the trigger mounts {volume}")
expect("the files the trigger mounts", mounted, {
    "/scripts/run-trigger.sh": (AKS / "build-system" / "run-trigger.sh").read_text(),
    "/runs/build-chug-run.yaml": RUN_FILE.read_text(),
})

# --- the admission policies -------------------------------------------------


def literal(value):
    """A value as the CEL literal the policy writes, each field's in dyn()."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(k)}: dyn({literal(v)})" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(literal, value)) + "]"
    return json.dumps(value)


run_file = yaml.safe_load(RUN_FILE.read_text())
wanted_spec = literal({k: v for k, v in run_file["spec"].items() if k != "params"})
policy = one("ValidatingAdmissionPolicy", RUN_POLICY)["spec"]
variables = {v["name"]: v["expression"] for v in policy["variables"]}
expect("the policy's `spec`", variables.get("spec"), wanted_spec)
for name, kind, bound in (
    (RUN_POLICY, None, {}),
    (COMMIT_POLICY, {"apiVersion": source["apiVersion"], "kind": source["kind"]},
     {"paramRef": {"name": "chug", "namespace": BUILD, "parameterNotFoundAction": "Allow"}}),
):
    policy = one("ValidatingAdmissionPolicy", name)["spec"]
    expect(f"{name}'s failure", policy.get("failurePolicy"), "Fail")
    expect(f"what {name} reads", policy.get("paramKind"), kind)
    expect(f"whom {name} holds", [c["expression"] for c in policy.get("matchConditions", [])],
           [f'request.userInfo.username == "system:serviceaccount:{NAMESPACE}:{ACCOUNT}"'])
    expect(f"{name}'s binding", one("ValidatingAdmissionPolicyBinding", name)["spec"],
           {"policyName": name, "validationActions": ["Deny"], **bound})

# --- where its pods may go --------------------------------------------------

labels = one("Namespace")["metadata"].get("labels", {})
expect("the namespace", one("Namespace")["metadata"]["name"], NAMESPACE)
expect("what the namespace admits", labels.get("pod-security.kubernetes.io/enforce"), "restricted")
expect("the namespace's denial", one("NetworkPolicy", "default-deny")["spec"],
       {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]})
egress = one("NetworkPolicy", "trigger-egress")["spec"]
expect("the egress policy's reach", (egress["podSelector"], egress["policyTypes"]), ({}, ["Egress"]))
for rule in egress["egress"]:
    ports = {p["port"] for p in rule["ports"]}
    for peer in rule["to"]:
        block = peer.get("ipBlock")
        expect(f"the ports open to {peer}", ports, {443} if block else {53})
        if not block:
            continue
        cidr, excepted = ipaddress.ip_network(block["cidr"]), [ipaddress.ip_network(e) for e in block.get("except", [])]
        for never in ("169.254.0.0/16", "168.63.129.16/32", "10.42.0.0/16", "10.43.0.0/16"):
            never = ipaddress.ip_network(never)
            if never.overlaps(cidr) and not any(never.subnet_of(e) for e in excepted):
                refuse(f"the trigger's pods reach {never} through {cidr}")

# --- the cases --------------------------------------------------------------

NOW = int(time.time())
OLD, HELD, NEWER = "a" * 40, "b" * 40, "c" * 40
DELAY = int(environment["RETRY_DELAY_SECONDS"])


def recorded(name, commit, state, created, decided=None, image="chug/server"):
    """A run of build-chug, created and decided so many seconds ago."""
    params = [{"name": "commit", "value": commit}] + ([{"name": "image", "value": image}] if image else [])
    found = {
        "apiVersion": "tekton.dev/v1",
        "kind": "TaskRun",
        "metadata": {"name": name, "namespace": BUILD, "creationTimestamp": run_trigger.stamp(NOW - created)},
        "spec": {"taskRef": {"name": "build-chug"}, "params": params},
    }
    status = {"running": "Unknown", "succeeded": "True", "failed": "False"}[state]
    at = run_trigger.stamp(NOW - (created if decided is None else decided))
    found["status"] = {"conditions": [{"type": "Succeeded", "status": status, "lastTransitionTime": at}]}
    return found


def triggered(name, runs, commit=HELD):
    """The runs the trigger starts, once, over those runs and a source holding
    the commit."""
    case = WORK / name
    (case / "bin").mkdir(parents=True)
    (case / "tmp").mkdir()
    held = {**source, "status": {"artifact": {"revision": f"main@sha1:{commit}", "digest": "sha256:" + "f" * 64}} if commit else {}}
    grants = [
        {"namespace": role["metadata"]["namespace"], "groups": r["apiGroups"], "resources": r["resources"],
         "verbs": r["verbs"], "names": r.get("resourceNames", [])}
        for r in role["rules"]
    ]
    state = case / "state.json"
    state.write_text(json.dumps({
        "grants": grants,
        "objects": {run_trigger.SOURCES: {BUILD: {"chug": held}}},
        "resource": "taskruns.tekton.dev",
        "runs": {BUILD: runs},
        "made": 0,
        "calls": [],
    }))
    programs = {
        "kubectl": f"import sys\nsys.argv = [{str(STAND_IN)!r}, '--as-kubectl', {str(state)!r}] + sys.argv[1:]\n"
        "exec(compile(open(sys.argv[0]).read(), sys.argv[0], 'exec'))\n",
        "date": f"import os, sys\nif sys.argv[1:] == ['+%s']:\n    print({NOW})\nelse:\n"
        f"    os.execv({str(BUSYBOX / 'date')!r}, ['date'] + sys.argv[1:])\n",
    }
    for program, text in programs.items():
        path = case / "bin" / program
        path.write_text(f"#!{sys.executable}\n{text}")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    for path, text in mounted.items():
        target = case / path.lstrip("/")
        target.parent.mkdir(exist_ok=True)
        target.write_text(text)
    given = {k: str(case / v.lstrip("/")) if v.startswith("/") else v for k, v in environment.items()}
    done = subprocess.run(
        [str(BUSYBOX / "sh"), str(case / container["command"][1].lstrip("/"))],
        env={**given, "PATH": f"{case / 'bin'}:{BUSYBOX}"},
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        refuse(f"{name}: the trigger exited {done.returncode}: {(done.stdout + done.stderr).strip()}")
    before = {r["metadata"]["name"] for r in runs}
    return [r for r in json.loads(state.read_text())["runs"][BUILD] if r["metadata"]["name"] not in before]


def starts(name, runs, commit=HELD):
    wanted = yaml.safe_load(RUN_FILE.read_text().replace("@source-commit@", commit))["spec"]
    expect(f"{name}: what starts", [r["spec"] for r in triggered(name, runs, commit)], [wanted])


def nothing(name, runs, commit=HELD):
    expect(f"{name}: what starts", [r["spec"] for r in triggered(name, runs, commit)], [])


starts("no-run", [])
starts("only-runs-that-name-no-image", [recorded("r1", HELD, "succeeded", 3600, image=None)])
starts("a-newer-commit", [recorded("r1", OLD, "succeeded", 60)])
starts("a-newer-commit-after-a-failure", [recorded("r1", OLD, "failed", 60, 1)])
nothing("built", [recorded("r1", OLD, "succeeded", 7200), recorded("r2", HELD, "succeeded", 3600)])
nothing("running", [recorded("r1", HELD, "running", 60)])
merging = [recorded("r1", OLD, "running", 600)]
nothing("one-merged-during-a-build", merging)
nothing("two-merged-during-a-build", merging, NEWER)
starts("two-merged-and-the-build-ended", [recorded("r1", OLD, "succeeded", 700, 5)], NEWER)
nothing("failed-inside-the-delay", [recorded("r1", HELD, "failed", DELAY + 600, DELAY - 30)])
starts("failed-past-the-delay", [recorded("r1", HELD, "failed", DELAY + 600, DELAY + 30)])
nothing("no-commit-held", [], None)

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print("AKS chug triggers: its grant, its policies and its twelve cases, held")

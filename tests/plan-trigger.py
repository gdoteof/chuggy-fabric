#!/usr/bin/env python3
"""Run `plan-trigger.sh` as the AKS `plan-trigger` CronJob runs it, and hold
what it starts and what it deletes.

    plan-trigger.py <repository root> <rendered build-system> \\
        <rendered azure-apply> <busybox bin> <work directory>

THE POD IS THE RENDER'S. The script and the run file are those of the
ConfigMaps the rendered CronJob mounts, and its own `command` is run under a
BusyBox shell with every environment value the manifest writes. `kubectl` is
tests/run-trigger.py's stand-in: only the calls that script or this one makes,
the script's own `jsonpath` evaluated over whole objects, and each call only
where a Role grants it. The grants are those the two renders' RoleBindings give
the pod's service account: its sources in `flux-system` from the build-system
layer, its runs in `chuggy-apply` from the azure-apply layer.

THE CASES:

- no run: one is started, of the run file but for its mode, `plan`, at the
  source's URL and commit and with its digest as the annotation;
- an unfinished apply-mode run, not yet decided or `Unknown`, starts nothing,
  deletes nothing and says so; a finished one, an unfinished plan-mode run, and
  an unfinished run of another Pipeline do not hold it;
- of the plan-mode runs the newest KEEP_RUNS are kept, the one started among
  them, and the finished ones beyond are deleted; an unfinished one is never
  deleted, however old, and nor is an apply-mode run or another Pipeline's;
- refused, starting and deleting nothing: a source with no artifact, a
  revision that is a tag's or names 39 or 41 digits or one not hexadecimal, a
  digest that is short, not hexadecimal or of another algorithm, a URL that
  would write into the `sed` or the manifest, a source no Role grants, whose
  `Forbidden` is said; a KEEP_RUNS of 0, nothing, `7x` or -1; and a run file
  whose mode is quoted, absent, or in apply mode twice.
"""

import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

import yaml

CRONJOB = "plan-trigger"
PIPELINE = "apply-azure"
ANNOTATION = "fabric.chuggy.dev/azure-inputs"
UNGRANTED = "fabric"
FAILURES = []


def refuse(message):
    raise SystemExit(f"plan-trigger: {message}")


def report(case, message):
    FAILURES.append(case)
    print(f"plan-trigger: {case}: {message}", file=sys.stderr)


class Suite:
    def __init__(self, root, build_system, azure_apply, busybox, work):
        self.stand_in = Path(root).resolve() / "tests" / "run-trigger.py"
        spec = importlib.util.spec_from_file_location("run_trigger", self.stand_in)
        sys.dont_write_bytecode = True
        self.shared = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.shared)
        self.busybox, self.work = Path(busybox), Path(work)
        self.now = int(time.time())

        documents = self.shared.objects(build_system)
        cronjob = self.shared.one(documents, "CronJob", CRONJOB)
        namespace = cronjob["metadata"]["namespace"]
        pod = cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        if len(pod["containers"]) != 1 or pod.get("initContainers"):
            refuse("the pod is not one container")
        container = pod["containers"][0]
        self.command = container["command"]
        if self.command[:1] != ["/bin/sh"] or len(self.command) != 2:
            refuse(f"the pod runs {self.command}, not /bin/sh over one script")
        self.env = {entry["name"]: entry["value"] for entry in container["env"]}
        volumes = {volume["name"]: volume for volume in pod["volumes"]}
        self.mounts, self.files = [], {}
        for mount in container["volumeMounts"]:
            self.mounts.append(mount["mountPath"])
            volume = volumes[mount["name"]]
            if "configMap" in volume:
                config = self.shared.one(documents, "ConfigMap", volume["configMap"]["name"], namespace)
                for name, text in config["data"].items():
                    self.files[f"{mount['mountPath']}/{name}"] = text
        for path in (self.command[1], self.env["RUN_MANIFEST"]):
            if path not in self.files:
                refuse(f"{path} is not a file of a ConfigMap the pod mounts")
        self.keep = int(self.env["KEEP_RUNS"])
        self.runs_in = self.env["RUNS_NAMESPACE"]
        self.grants = self.granted(documents + self.shared.objects(azure_apply), namespace, pod["serviceAccountName"])
        self.manifest = self.files[self.env["RUN_MANIFEST"]]

    def granted(self, documents, namespace, account):
        """What the Roles bound to the account grant, as the stand-in reads
        them."""
        grants = []
        for binding in documents:
            if binding["kind"] not in ("RoleBinding", "ClusterRoleBinding") or not any(
                (s.get("kind"), s.get("namespace"), s.get("name")) == ("ServiceAccount", namespace, account)
                for s in binding.get("subjects") or []
            ):
                continue
            if (binding["kind"], binding["roleRef"]["kind"]) != ("RoleBinding", "Role"):
                refuse(f"{binding['kind']} {binding['metadata']['name']} grants {account} past one namespace")
            where = binding["metadata"]["namespace"]
            for rule in self.shared.one(documents, "Role", binding["roleRef"]["name"], where)["rules"]:
                grants.append({
                    "namespace": where, "groups": rule["apiGroups"], "resources": rule["resources"],
                    "verbs": rule["verbs"], "names": rule.get("resourceNames", []),
                })
        return grants

    def source(self, name=None, **changes):
        """The source as the API server holds it, with its URL, revision or
        digest changed, or with no artifact."""
        held = self.shared.source(name or self.env["SOURCE"])
        if "url" in changes:
            held["spec"]["url"] = changes["url"]
        if changes.get("artifact", True) is None:
            held["status"] = {}
        for field in ("revision", "digest"):
            if field in changes:
                held["status"]["artifact"][field] = changes[field]
        return held

    def a_run(self, name, hours, mode="plan", state="True", pipeline=PIPELINE):
        """A run created `hours` ago. `state` is its `Succeeded` condition's
        status, or None where it has none yet."""
        found = {
            "apiVersion": "tekton.dev/v1",
            "kind": "PipelineRun",
            "metadata": {
                "name": name, "namespace": self.runs_in,
                "creationTimestamp": self.shared.stamp(self.now - int(hours * 3600)),
            },
            "spec": {
                "pipelineRef": {"name": pipeline},
                "params": [
                    {"name": "url", "value": self.shared.SOURCE_URL},
                    {"name": "commit", "value": self.shared.OTHER_COMMIT},
                    {"name": "mode", "value": mode},
                ],
            },
        }
        if state is not None:
            found["status"] = {"conditions": [{"type": "Succeeded", "status": state}]}
        return found

    def case(self, name, runs=(), held=None, manifest=None, **variables):
        case = self.work / name
        programs = case / "bin"
        programs.mkdir(parents=True)
        (case / "tmp").mkdir()
        held = held or self.source()
        state = {
            "grants": self.grants,
            "objects": {self.shared.SOURCES: {self.env["SOURCES_NAMESPACE"]: {held["metadata"]["name"]: held}}},
            "resource": "pipelineruns.tekton.dev",
            "runs": {self.runs_in: list(runs)},
            "made": 0,
            "calls": [],
        }
        state_path = case / "state.json"
        state_path.write_text(json.dumps(state))
        kubectl = programs / "kubectl"
        kubectl.write_text(
            f"#!{sys.executable}\nimport sys\n"
            f"sys.argv = [{str(self.stand_in)!r}, '--as-kubectl', {str(state_path)!r}] + sys.argv[1:]\n"
            f"exec(compile(open(sys.argv[0]).read(), sys.argv[0], 'exec'))\n"
        )
        kubectl.chmod(kubectl.stat().st_mode | stat.S_IXUSR)

        def here(value):
            """A path in the pod, as the case's directory holds it."""
            if any(value == mount or value.startswith(mount + "/") for mount in self.mounts):
                return str(case / value.lstrip("/"))
            return value

        for path, text in self.files.items():
            target = Path(here(path))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(manifest if manifest is not None and path == self.env["RUN_MANIFEST"] else text)
        environment = {key: here(value) for key, value in {**self.env, **variables}.items()}
        environment["PATH"] = f"{programs}:{self.busybox}"
        if "PYTHONPATH" in os.environ:
            # The stand-in's, where PyYAML is not the interpreter's own.
            environment["PYTHONPATH"] = os.environ["PYTHONPATH"]
        completed = subprocess.run(
            [str(self.busybox / "sh"), here(self.command[1])], env=environment, text=True, capture_output=True
        )
        left = json.loads(state_path.read_text())["runs"][self.runs_in]
        before = [run["metadata"]["name"] for run in runs]
        after = [run["metadata"]["name"] for run in left]
        return {
            "completed": completed,
            "said": (completed.stdout + completed.stderr).strip(),
            "started": [run for run in left if run["metadata"]["name"] not in before],
            "deleted": sorted(set(before) - set(after)),
        }

    def starts(self, name, deleted=(), **arguments):
        """One run, of the run file in plan mode at what the source holds."""
        result = self.case(name, **arguments)
        if result["completed"].returncode != 0:
            report(name, f"exited {result['completed'].returncode}: {result['said']}")
        if len(result["started"]) != 1:
            report(name, f"started {len(result['started'])} runs, not one: {result['said']}")
        for run in result["started"]:
            wanted = yaml.safe_load(self.manifest)
            values = {"url": self.shared.SOURCE_URL, "commit": self.shared.COMMIT, "mode": "plan"}
            wanted["spec"]["params"] = [{"name": p["name"], "value": values[p["name"]]} for p in wanted["spec"]["params"]]
            if run["spec"] != wanted["spec"]:
                report(name, f"started {run['spec']}, not {wanted['spec']}")
            if run["metadata"].get("annotations") != {ANNOTATION: self.shared.DIGEST}:
                report(name, f"started a run annotated {run['metadata'].get('annotations')}")
        if result["deleted"] != sorted(deleted):
            report(name, f"deleted {result['deleted']}, not {sorted(deleted)}: {result['said']}")

    def nothing(self, name, says, fails=True, **arguments):
        """Nothing started and nothing deleted."""
        result = self.case(name, **arguments)
        if fails != (result["completed"].returncode != 0):
            report(name, f"exited {result['completed'].returncode}: {result['said']}")
        if result["started"] or result["deleted"]:
            report(name, f"started {len(result['started'])} runs and deleted {result['deleted']}: {result['said']}")
        if says not in result["said"]:
            report(name, f"did not say `{says}`: {result['said']}")


def main():
    if len(sys.argv) != 6:
        refuse("usage: plan-trigger.py ROOT RENDERED_BUILD_SYSTEM RENDERED_AZURE_APPLY BUSYBOX_BIN WORK")
    suite = Suite(*sys.argv[1:])
    a_run, source, keep = suite.a_run, suite.source, suite.keep

    suite.starts("no-run")

    # What holds a night, and what does not. More plan-mode runs than are kept,
    # so that a hold that still expired would be seen.
    old = [a_run(f"old{index:02}", 24 * (index + 1)) for index in range(keep + 2)]
    for state, label in ((None, "undecided"), ("Unknown", "running")):
        suite.nothing(
            f"apply-{label}", "going has not finished: no plan is started tonight", fails=False,
            runs=[a_run("going", 1, "apply", state), *old],
        )
    suite.starts("apply-succeeded", runs=[a_run("done", 1, "apply")])
    suite.starts("apply-failed", runs=[a_run("done", 1, "apply", "False")])
    suite.starts("plan-running", runs=[a_run("going", 1, "plan", "Unknown")])
    suite.starts("another-pipeline-running", runs=[a_run("going", 1, "apply", "Unknown", pipeline="other")])

    # What is kept: the run started and the newest KEEP_RUNS - 1 before it.
    suite.starts("one-under", runs=old[: keep - 1])
    suite.starts("at-the-count", runs=old[:keep], deleted=[f"old{keep - 1:02}"])
    suite.starts("past-the-count", runs=old, deleted=[f"old{index:02}" for index in range(keep - 1, keep + 2)])
    suite.starts(
        "a-failed-one-expires", runs=[*old[: keep - 1], a_run("failed", 9000, state="False")], deleted=["failed"],
    )
    suite.starts(
        "never-these",
        runs=[
            *old[:keep],
            a_run("running", 9000, state="Unknown"),
            a_run("undecided", 9001, state=None),
            a_run("applied", 9002, "apply"),
            a_run("apply-failed", 9003, "apply", "False"),
            a_run("other", 9004, pipeline="other"),
        ],
        deleted=[f"old{keep - 1:02}"],
    )
    # An apply-mode run counts toward no plan-mode run's keeping.
    suite.starts(
        "applies-are-not-counted", runs=[*old[: keep - 1], *(a_run(f"a{index}", index + 1, "apply") for index in range(keep))],
    )
    suite.starts("keep-one", runs=old[:2], deleted=["old00", "old01"], KEEP_RUNS="1")

    # Refused.
    commit, digest = suite.shared.COMMIT, suite.shared.DIGEST
    for name, held, says in (
        ("no-artifact", source(artifact=None), "not a ref and a commit"),
        ("tag-revision", source(revision="v1.2.3"), "not a ref and a commit"),
        ("no-ref", source(revision=f"@sha1:{commit}"), "not a ref and a commit"),
        ("short-commit", source(revision=f"main@sha1:{commit[1:]}"), "names no full commit hash"),
        ("long-commit", source(revision=f"main@sha1:{commit}a"), "names no full commit hash"),
        ("uppercase-commit", source(revision=f"main@sha1:{commit.upper()}"), "names no full commit hash"),
        ("short-digest", source(digest=digest[:-1]), "is not a full sha256"),
        ("not-hex-digest", source(digest=digest[:-1] + "g"), "is not a full sha256"),
        ("another-digest", source(digest="sha512:" + "f" * 64), "is not a sha256"),
        ("no-url", source(url=""), "is not one this writes"),
        ("url-has-a-bar", source(url="https://source.example.invalid/x|e"), "not a ref and a commit"),
        ("url-has-a-quote", source(url='https://source.example.invalid/"x'), "is not one this writes"),
        ("url-has-an-ampersand", source(url="https://source.example.invalid/&"), "is not one this writes"),
    ):
        suite.nothing(name, says, held=held, runs=old)
    suite.nothing("ungranted-source", "Forbidden", held=source(UNGRANTED), runs=old, SOURCE=UNGRANTED)
    for index, value in enumerate(("0", "", "7x", "-1")):
        suite.nothing(f"keep-runs-{index}", "KEEP_RUNS", runs=old, KEEP_RUNS=value)

    file = suite.manifest
    if len(re.findall(r"^    value: apply$", file, re.M)) != 1:
        refuse("the run file has not one `value: apply` to change")
    for name, manifest, says in (
        ("mode-quoted", file.replace("value: apply", 'value: "apply"'), "no mode this rewrites"),
        ("mode-absent", file.replace("  - name: mode\n    value: apply\n", ""), "no mode this rewrites"),
        ("mode-twice", file.replace("value: apply", "value: apply # value: apply"), "still in apply mode"),
    ):
        suite.nothing(name, says, manifest=manifest, runs=old)

    if FAILURES:
        raise SystemExit(f"plan-trigger: {len(FAILURES)} failed: {', '.join(FAILURES)}")
    print("plan-trigger: a plan-mode run each night, held by an apply, and the newest kept")


if __name__ == "__main__":
    main()

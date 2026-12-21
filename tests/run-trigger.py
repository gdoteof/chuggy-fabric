#!/usr/bin/env python3
"""Run a line of `runs/build-triggers` through `run-trigger.sh` as the AKS
`build-trigger` CronJob runs it, with the three rules a line may add set on
it, and hold what it starts.

THE SAME HARNESS AS image-trigger.py, OVER triggers.sh. The scripts, the run
files and the trigger list are the files of the ConfigMaps the rendered
CronJob mounts, and the pod's own `command`, `triggers.sh`, is run under a
BusyBox shell with every environment value the manifest writes. TRIGGERS is a
list of one line: a line the render carries (`contract`, unless the command
line names another), with `${REGISTRY_LOGIN_SERVER}` written as Flux would,
and NO_RETRY, WAIT_FOR_LAYER and NOT_ON added as a case says, refused where
the line sets one already. `kubectl` and `date +%s` are stood in for as
image-trigger.py's header argues: only the calls the script makes, only where
a Role bound to the pod's ServiceAccount grants them, the script's own
`jsonpath` evaluated over whole objects. `date +%s` is the present, or the
instant a case names, and the case's runs are stamped against it.

THE GRANTS ARE THE RENDER'S. The render grants the trigger `get` on one
Kustomization in `flux-system`, `azure-apply`, the layer the `apply-azure`
line waits for, and a render that grants any other is refused. The cases wait
for that layer, and one for another, to hold that a read the API server
refuses is a failure and not a wait.

THE CASES:

- a line that sets neither: a failed run for what the source holds inside the
  delay starts nothing, past it starts one, an unfinished run starts nothing,
  and a run for another commit or other inputs starts one;
- NO_RETRY=true: a failed run for what the source holds starts nothing inside
  the delay or a day past it, a failed run for another starts one, and so does
  the source once that failed run is deleted; any other value is refused;
- WAIT_FOR_LAYER: a run is started when the Kustomization last applied the
  revision the source holds, and nothing when it applied another or none yet,
  a retry included; nothing is read of it when nothing would be started; one
  that is not there, or a read refused, is a failure that starts nothing; a
  name that is not one is refused;
- both: a failed run is not retried though the layer is current, and a new
  commit waits for the layer and then starts;
- NOT_ON=Sunday: a run starts at the last second of Saturday (UTC) and the
  first of Monday, and not at the first or the last of Sunday; a failed run
  past the delay is not retried at Sunday's last second and is at Monday's
  first; with WAIT_FOR_LAYER, nothing is read of the layer on Sunday;
  `Saturday,Sunday` holds Saturday and starts on Monday; a value that is not
  days spelled out and separated by commas is refused.
"""

import datetime
import json
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

import yaml

LINE = "contract"
CRONJOB = "build-trigger"
SOURCES = "gitrepositories.source.toolkit.fluxcd.io"
LAYERS = "kustomizations.kustomize.toolkit.fluxcd.io"
LAYER = "azure-apply"
UNGRANTED_LAYER = "infra"
REGISTRY = "registry.example.invalid"

COMMIT = "a" * 40
OTHER_COMMIT = "b" * 40
DIGEST = "sha256:" + "f" * 64
OTHER_DIGEST = "sha256:" + "e" * 64
SOURCE_URL = "https://source.example.invalid/repository.git"

# Instants, in seconds since 1970-01-01 (a Thursday), UTC.
SATURDAY_LAST = 1797724799  # Saturday 23:59:59
SUNDAY_FIRST = 1797724800  # Sunday 00:00:00
SUNDAY_LAST = 1797811199  # Sunday 23:59:59
MONDAY_FIRST = 1797811200  # Monday 00:00:00

FAILURES = []


def refuse(message):
    raise SystemExit(f"run-trigger: {message}")


def report(case, message):
    FAILURES.append(case)
    print(f"run-trigger: {case}: {message}", file=sys.stderr)


def stamp(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


# --------------------------------------------------------------------------
# The stand-in for kubectl, image-trigger.py's with Kustomizations.


def select(nodes, path):
    """Apply one jsonpath path to the nodes. Known: `.field`, with `\\.` for a
    dot in the name; `[*]`; `[?(@.field=="value")]`. A field an object lacks
    selects nothing, as kubectl does by default."""
    rest = path
    while rest:
        field = re.match(r"\.((?:\\.|[A-Za-z0-9_/-])+)", rest)
        every = rest.startswith("[*]")
        only = re.match(r'\[\?\(@\.([A-Za-z]+)=="([^"]*)"\)\]', rest)
        if field:
            name = field.group(1).replace("\\.", ".")
            nodes = [node[name] for node in nodes if isinstance(node, dict) and name in node]
            rest = rest[field.end():]
        elif every:
            nodes = [item for node in nodes if isinstance(node, list) for item in node]
            rest = rest[3:]
        elif only:
            nodes = [
                item
                for node in nodes
                if isinstance(node, list)
                for item in node
                if isinstance(item, dict) and item.get(only.group(1)) == only.group(2)
            ]
            rest = rest[only.end():]
        else:
            raise SystemExit(f"stand-in kubectl: jsonpath `{path}` is past what this evaluates")
    return nodes


def evaluate(template, root):
    blocks = re.findall(r'\{((?:"(?:[^"\\]|\\.)*"|[^{}"])*)\}', template)
    if "".join("{" + block + "}" for block in blocks) != template:
        raise SystemExit(f"stand-in kubectl: template `{template}` is past what this evaluates")

    def run(index, node, out):
        while index < len(blocks):
            block = blocks[index]
            if block == "end":
                return index
            if block.startswith("range "):
                items = select([node], block[len("range "):])
                end = None
                for item in items:
                    end = run(index + 1, item, out)
                if end is None:
                    end = run(index + 1, None, [])
                index = end + 1
                continue
            if block.startswith('"'):
                out.append(json.loads(block))
            else:
                found = select([node], block)
                if any(not isinstance(value, str) for value in found):
                    raise SystemExit(f"stand-in kubectl: `{block}` selects what is not text")
                out.append(" ".join(found))
            index += 1
        return index

    out = []
    run(0, root, out)
    return "".join(out)


def allowed(state, namespace, resource, verb, name=None):
    kind, _, group = resource.partition(".")
    for grant in state["grants"]:
        if (
            grant["namespace"] == namespace
            and group in grant["groups"]
            and kind in grant["resources"]
            and verb in grant["verbs"]
            and (not grant["names"] or name in grant["names"])
        ):
            return True
    return False


def forbidden(resource, verb, namespace):
    sys.exit(
        f'Error from server (Forbidden): {resource} is forbidden: cannot {verb} '
        f'resource in the namespace "{namespace}"'
    )


def kubectl(state_path, argv):
    state = json.loads(Path(state_path).read_text())
    state["calls"].append(argv)
    runs_resource = state["resource"]

    def save():
        Path(state_path).write_text(json.dumps(state))

    save()
    namespace = None
    if argv[:1] == ["--namespace"]:
        namespace, argv = argv[1], argv[2:]

    if argv[:1] == ["get"] and len(argv) == 5 and argv[1] in (SOURCES, LAYERS) and argv[3] == "--output":
        resource, name, template = argv[1], argv[2], argv[4]
        if not allowed(state, namespace, resource, "get", name):
            forbidden(resource, "get", namespace)
        found = state["objects"].get(resource, {}).get(namespace, {}).get(name)
        if found is None:
            sys.exit(f'Error from server (NotFound): {resource} "{name}" not found')
        sys.stdout.write(evaluate(template.removeprefix("jsonpath="), found))
    elif argv[:1] == ["get"] and len(argv) == 4 and argv[1] == runs_resource and argv[2] == "--output":
        if not allowed(state, namespace, runs_resource, "list"):
            forbidden(runs_resource, "list", namespace)
        named = sorted(state["runs"].get(namespace, []), key=lambda run: run["metadata"]["name"])
        sys.stdout.write(evaluate(argv[3].removeprefix("jsonpath="), {"kind": "List", "items": named}))
    elif argv == ["create", "--filename", "-", "--output", "name"]:
        made = yaml.safe_load(sys.stdin.read())
        metadata = made["metadata"]
        resource = made["kind"].lower() + "s." + made["apiVersion"].split("/")[0]
        if not allowed(state, metadata.get("namespace"), resource, "create"):
            forbidden(resource, "create", metadata.get("namespace"))
        if resource != runs_resource or "name" in metadata:
            sys.exit(f"stand-in kubectl: not an object this creates: {resource} {metadata}")
        state["made"] += 1
        metadata["name"] = f"{metadata.pop('generateName')}new{state['made']}"
        metadata["creationTimestamp"] = stamp(time.time())
        state["runs"].setdefault(metadata["namespace"], []).append(made)
        save()
        print(f"{resource}/{metadata['name']}")
    elif argv[:3] == ["delete", runs_resource, "--wait=false"] and len(argv) > 3:
        if not allowed(state, namespace, runs_resource, "delete"):
            forbidden(runs_resource, "delete", namespace)
        runs = state["runs"].get(namespace, [])
        for name in argv[3:]:
            kept = [run for run in runs if run["metadata"]["name"] != name]
            if len(kept) == len(runs):
                sys.exit(f'Error from server (NotFound): {runs_resource} "{name}" not found')
            runs[:] = kept
        save()
    else:
        sys.exit(f"stand-in kubectl: not a call this suite answers: {argv}")


# --------------------------------------------------------------------------
# The suite.


def objects(path):
    return [document for document in yaml.safe_load_all(Path(path).read_text()) if document]


def one(documents, kind, name, namespace=None):
    found = [
        document
        for document in documents
        if document["kind"] == kind
        and document["metadata"]["name"] == name
        and (namespace is None or document["metadata"].get("namespace") == namespace)
    ]
    if len(found) != 1:
        refuse(f"the render holds {len(found)} {kind} {name}, not one")
    return found[0]


class Pod:
    """What the rendered CronJob gives its one container, and the line of its
    trigger list this suite runs."""

    def __init__(self, rendered, line):
        documents = objects(rendered)
        cronjob = one(documents, "CronJob", CRONJOB)
        self.namespace = cronjob["metadata"]["namespace"]
        pod = cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        if len(pod["containers"]) != 1 or pod.get("initContainers"):
            refuse("the trigger's pod is not one container")
        container = pod["containers"][0]
        command = container.get("command")
        if not command or command[0] != "/bin/sh" or len(command) != 2:
            refuse(f"the trigger runs {command}, not /bin/sh over one script")
        self.script = command[1]
        volumes = {volume["name"]: volume for volume in pod["volumes"]}
        self.mounts = []
        self.files = {}
        for mount in container["volumeMounts"]:
            volume = volumes[mount["name"]]
            self.mounts.append(mount["mountPath"])
            if "configMap" in volume:
                config = one(documents, "ConfigMap", volume["configMap"]["name"], self.namespace)
                for name, text in config["data"].items():
                    # Flux writes the registry's name into what it substitutes.
                    if config["metadata"].get("annotations", {}).get("kustomize.toolkit.fluxcd.io/substitute") != "disabled":
                        text = text.replace("${REGISTRY_LOGIN_SERVER}", REGISTRY)
                    self.files[f"{mount['mountPath']}/{name}"] = text
            elif "emptyDir" not in volume:
                refuse(f"the trigger mounts {mount['name']}, which this suite does not stand in for")
        if self.script not in self.files:
            refuse(f"{self.script} is not a file of a ConfigMap the trigger mounts")
        self.env = {}
        for entry in container["env"]:
            if set(entry) != {"name", "value"}:
                refuse(f"the trigger takes {entry['name']} from a source this suite does not stand in for")
            self.env[entry["name"]] = entry["value"]
        self.delay = int(self.env["RETRY_DELAY_SECONDS"])
        self.sources = self.env["SOURCES_NAMESPACE"]
        self.runs = self.env["RUNS_NAMESPACE"]

        listed = [
            text.split()
            for text in self.files[self.env["TRIGGERS"]].splitlines()
            if text.strip() and not text.startswith("#")
        ]
        found = [words for words in listed if words[0] == line]
        if len(found) != 1:
            refuse(f"the trigger list has {len(found)} lines named {line}, not one")
        self.line = found[0]
        if self.line[1] != "run-trigger.sh":
            refuse(f"{line} runs {self.line[1]}, not run-trigger.sh")
        variables = dict(word.split("=", 1) for word in self.line[2:])
        for name in ("NO_RETRY", "WAIT_FOR_LAYER", "NOT_ON"):
            if name in variables:
                refuse(f"{line} sets {name} already, and this suite adds it")
        self.source = variables["SOURCE"]
        self.task = variables["TASK"]
        self.image = variables["IMAGE"]
        self.kind = variables["KIND"]
        self.resource = f"{self.kind}.tekton.dev"
        self.subject = variables.get("SUBJECT_PARAM", "image")
        self.inputs = variables.get("INPUTS_ANNOTATION")

        account = pod["serviceAccountName"]
        self.grants = []
        for binding in documents:
            if binding["kind"] != "RoleBinding":
                continue
            if not any(
                subject.get("kind") == "ServiceAccount"
                and subject.get("name") == account
                and subject.get("namespace") == self.namespace
                for subject in binding.get("subjects", [])
            ):
                continue
            if binding["roleRef"]["kind"] != "Role":
                refuse(f"RoleBinding {binding['metadata']['name']} binds the trigger to what is not a Role")
            role = one(documents, "Role", binding["roleRef"]["name"], binding["metadata"]["namespace"])
            for rule in role["rules"]:
                self.grants.append(
                    {
                        "namespace": role["metadata"]["namespace"],
                        "groups": rule["apiGroups"],
                        "resources": rule["resources"],
                        "verbs": rule["verbs"],
                        "names": rule.get("resourceNames", []),
                    }
                )
        layers = [grant for grant in self.grants if "kustomizations" in grant["resources"] or "*" in grant["resources"]]
        if layers != [READS_LAYERS]:
            refuse(f"the render grants the trigger {layers} on Kustomizations, not {READS_LAYERS}")


# What the render grants the trigger of Kustomizations.
READS_LAYERS = {
    "namespace": "flux-system",
    "groups": ["kustomize.toolkit.fluxcd.io"],
    "resources": ["kustomizations"],
    "verbs": ["get"],
    "names": [LAYER],
}


def source(name, commit=COMMIT, digest=DIGEST):
    return {
        "apiVersion": "source.toolkit.fluxcd.io/v1",
        "kind": "GitRepository",
        "metadata": {"name": name, "namespace": "flux-system"},
        "spec": {"url": SOURCE_URL, "ref": {"branch": "main"}},
        "status": {"artifact": {"revision": f"main@sha1:{commit}", "digest": digest}},
    }


def layer(commit=COMMIT, name=LAYER):
    """The Kustomization WAIT_FOR_LAYER names, having last applied the commit,
    or nothing yet where it is None."""
    found = {
        "apiVersion": "kustomize.toolkit.fluxcd.io/v1",
        "kind": "Kustomization",
        "metadata": {"name": name, "namespace": "flux-system"},
        "spec": {"sourceRef": {"kind": "GitRepository", "name": "flux-system"}},
    }
    if commit:
        found["status"] = {"lastAppliedRevision": f"main@sha1:{commit}"}
    return found


class Suite:
    def __init__(self, rendered, busybox, work, line=LINE):
        self.pod = Pod(rendered, line)
        self.busybox = Path(busybox)
        self.work = Path(work)
        self.now = int(time.time())

    def run(self, name, created, state, commit=COMMIT, decided=None, now=None):
        """A run of the line's Task for its image as the API server holds it,
        for COMMIT or another and, where the line compares inputs, for
        theirs. `created` and `decided` are seconds before now, or before the
        instant given."""
        pod = self.pod
        now = self.now if now is None else now
        reference = "pipelineRef" if pod.kind == "pipelineruns" else "taskRef"
        found = {
            "apiVersion": "tekton.dev/v1",
            "kind": "PipelineRun" if pod.kind == "pipelineruns" else "TaskRun",
            "metadata": {"name": name, "namespace": pod.runs, "creationTimestamp": stamp(now - created)},
            "spec": {
                reference: {"name": pod.task},
                "params": [
                    {"name": "url", "value": SOURCE_URL},
                    {"name": "commit", "value": commit},
                    {"name": pod.subject, "value": pod.image.replace("${REGISTRY_LOGIN_SERVER}", REGISTRY)},
                ],
            },
        }
        if pod.inputs:
            found["metadata"]["annotations"] = {pod.inputs: DIGEST if commit == COMMIT else OTHER_DIGEST}
        if state != "new":
            status = {"running": "Unknown", "succeeded": "True", "failed": "False"}[state]
            when = created if decided is None else decided
            found["status"] = {
                "conditions": [{"type": "Succeeded", "status": status, "lastTransitionTime": stamp(now - when)}]
            }
        return found

    def case(self, name, runs=(), held=None, layers=(), now=None, **variables):
        """Run triggers.sh over a list of the line, with the variables added
        to it, once, with `date +%s` the present or the instant given."""
        pod = self.pod
        now = self.now if now is None else now
        case = self.work / name
        case.mkdir(parents=True)
        held = held or source(pod.source)
        state = {
            "grants": pod.grants,
            "objects": {
                SOURCES: {pod.sources: {held["metadata"]["name"]: held}},
                LAYERS: {"flux-system": {found["metadata"]["name"]: found for found in layers}},
            },
            "resource": pod.resource,
            "runs": {pod.runs: list(runs)},
            "made": 0,
            "calls": [],
        }
        state_path = case / "state.json"
        state_path.write_text(json.dumps(state))

        programs = case / "bin"
        programs.mkdir()
        stand_in = programs / "kubectl"
        stand_in.write_text(
            f"#!{sys.executable}\nimport sys\n"
            f"sys.argv = [{str(Path(__file__).resolve())!r}, '--as-kubectl', {str(state_path)!r}] + sys.argv[1:]\n"
            f"exec(compile(open(sys.argv[0]).read(), sys.argv[0], 'exec'))\n"
        )
        clock = programs / "date"
        clock.write_text(
            f"#!{sys.executable}\nimport os, sys\n"
            f"if sys.argv[1:] == ['+%s']:\n    print({now})\nelse:\n"
            f"    os.execv({str(self.busybox / 'date')!r}, ['date'] + sys.argv[1:])\n"
        )
        for program in (stand_in, clock):
            program.chmod(program.stat().st_mode | stat.S_IXUSR)

        def here(value):
            """A path in the pod, as the case's directory holds it."""
            if any(value == mount or value.startswith(mount + "/") for mount in pod.mounts):
                return str(case / value.lstrip("/"))
            if value.startswith("/"):
                refuse(f"the trigger is given the path {value}, which this suite does not stand in for")
            return value

        for path, text in pod.files.items():
            target = case / path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        (case / "tmp").mkdir(exist_ok=True)
        words = pod.line[:2] + [
            f"{key}={here(value)}"
            for key, value in (word.split("=", 1) for word in pod.line[2:] + [f"{k}={v}" for k, v in variables.items()])
        ]
        triggers = case / "triggers"
        triggers.write_text(" ".join(words).replace("${REGISTRY_LOGIN_SERVER}", REGISTRY) + "\n")

        environment = {key: here(value) for key, value in pod.env.items()}
        environment["TRIGGERS"] = str(triggers)
        environment["PATH"] = f"{programs}:{self.busybox}"
        completed = subprocess.run(
            [str(self.busybox / "sh"), here(pod.script)], env=environment, text=True, capture_output=True
        )
        left = json.loads(state_path.read_text())
        before = {run["metadata"]["name"] for run in runs}
        return {
            "name": name,
            "completed": completed,
            "started": [run for run in left["runs"][pod.runs] if run["metadata"]["name"] not in before],
            "read_layer": any(LAYERS in call for call in left["calls"]),
        }

    def expect(self, result, started=0, says=None, fails=False, reads_layer=None):
        name, completed = result["name"], result["completed"]
        said = completed.stdout + completed.stderr
        if fails != (completed.returncode != 0):
            report(name, f"exited {completed.returncode}: {said.strip()}")
        if len(result["started"]) != started:
            report(name, f"started {len(result['started'])} runs, not {started}: {said.strip()}")
        if says and says not in said:
            report(name, f"did not say `{says}`: {said.strip()}")
        if reads_layer is not None and result["read_layer"] != reads_layer:
            report(name, "read the layer" if result["read_layer"] else "did not read the layer")

    def nothing(self, name, says="nothing is started", **arguments):
        expected = {key: arguments.pop(key) for key in ("reads_layer",) if key in arguments}
        self.expect(self.case(name, **arguments), says=says, **expected)

    def starts(self, name, says=None, commit=COMMIT, **arguments):
        expected = {key: arguments.pop(key) for key in ("reads_layer",) if key in arguments}
        result = self.case(name, **arguments)
        self.expect(result, started=1, says=says, **expected)
        for run in result["started"]:
            params = {param["name"]: param["value"] for param in run["spec"]["params"]}
            if params.get("commit") != commit:
                report(name, f"started a run for commit {params.get('commit')}, not {commit}")


def main():
    if len(sys.argv) not in (4, 5):
        refuse("usage: run-trigger.py RENDERED_AKS_BUILD_SYSTEM BUSYBOX_BIN WORK [LINE]")
    suite = Suite(*sys.argv[1:])
    run = suite.run
    inside, past, a_day = suite.pod.delay - 20, suite.pod.delay + 20, 86400
    if inside <= 0:
        refuse(f"a retry delay of {suite.pod.delay} seconds leaves no case inside it")
    failed_lately = [run("r1", 3600, "failed", decided=inside)]
    failed_long_ago = [run("r1", 3600, "failed", decided=past)]
    failed_a_day_ago = [run("r1", a_day + 60, "failed", decided=a_day)]
    for_another = [run("r1", 600, "succeeded", OTHER_COMMIT)]
    moved = source(suite.pod.source, OTHER_COMMIT, OTHER_DIGEST)

    # Neither set: as image-trigger.sh decides.
    suite.nothing("failed-inside-the-delay", runs=failed_lately, says="inside the retry delay")
    suite.starts("failed-past-the-delay", runs=failed_long_ago, says="retrying")
    suite.nothing("unfinished", runs=[run("r1", 30, "running", OTHER_COMMIT)], says="r1 has not finished")
    suite.starts("for-other-inputs", runs=for_another)

    # NO_RETRY.
    suite.nothing("no-retry-inside-the-delay", runs=failed_lately, says="is not retried", NO_RETRY="true")
    suite.nothing("no-retry-past-the-delay", runs=failed_long_ago, says="is not retried", NO_RETRY="true")
    suite.nothing("no-retry-a-day-on", runs=failed_a_day_ago, says="is not retried", NO_RETRY="true")
    suite.starts(
        "no-retry-another-commit",
        runs=[run("r1", 3600, "failed", decided=past)],
        held=moved,
        commit=OTHER_COMMIT,
        NO_RETRY="true",
    )
    suite.starts(
        "no-retry-the-failed-run-deleted",
        runs=[run("r0", a_day * 2, "succeeded", OTHER_COMMIT)],
        NO_RETRY="true",
    )
    suite.nothing("no-retry-unfinished", runs=[run("r1", 30, "running")], says="r1 has not finished", NO_RETRY="true")
    for value in ("1", "false", "yes"):
        suite.expect(suite.case(f"no-retry-is-{value}", runs=failed_long_ago, NO_RETRY=value), fails=True, says="neither true nor unset")

    # WAIT_FOR_LAYER.
    suite.starts("layer-current", runs=for_another, layers=[layer()], reads_layer=True, WAIT_FOR_LAYER=LAYER)
    suite.nothing(
        "layer-behind", runs=for_another, layers=[layer(OTHER_COMMIT)], says=f"{LAYER} has applied 'main@sha1:{OTHER_COMMIT}'",
        WAIT_FOR_LAYER=LAYER,
    )
    suite.nothing("layer-applied-nothing", runs=for_another, layers=[layer(None)], says=f"{LAYER} has applied ''", WAIT_FOR_LAYER=LAYER)
    suite.nothing("layer-behind-a-retry", runs=failed_long_ago, layers=[layer(OTHER_COMMIT)], says="has applied", WAIT_FOR_LAYER=LAYER)
    suite.starts("layer-current-a-retry", runs=failed_long_ago, layers=[layer()], says="retrying", WAIT_FOR_LAYER=LAYER)
    suite.nothing(
        "layer-not-read-when-nothing-would-start",
        runs=[run("r1", 600, "succeeded")],
        layers=[layer(OTHER_COMMIT)],
        says="nothing is started",
        reads_layer=False,
        WAIT_FOR_LAYER=LAYER,
    )
    suite.expect(suite.case("layer-not-there", runs=for_another, WAIT_FOR_LAYER=LAYER), fails=True, says="NotFound")
    suite.expect(
        suite.case(
            "layer-read-refused", runs=for_another, layers=[layer(name=UNGRANTED_LAYER)], WAIT_FOR_LAYER=UNGRANTED_LAYER
        ),
        fails=True,
        says="Forbidden",
    )
    suite.expect(suite.case("layer-is-no-name", runs=for_another, WAIT_FOR_LAYER="infra;x"), fails=True, says="is not a Kustomization's name")

    # Both.
    suite.nothing(
        "both-failed-layer-current", runs=failed_long_ago, layers=[layer()], says="is not retried",
        NO_RETRY="true", WAIT_FOR_LAYER=LAYER,
    )
    suite.nothing(
        "both-new-commit-layer-behind", runs=failed_long_ago, held=moved, layers=[layer()], says="has applied",
        NO_RETRY="true", WAIT_FOR_LAYER=LAYER,
    )
    suite.starts(
        "both-new-commit-layer-current", runs=failed_long_ago, held=moved, layers=[layer(OTHER_COMMIT)],
        commit=OTHER_COMMIT, NO_RETRY="true", WAIT_FOR_LAYER=LAYER,
    )

    # NOT_ON.
    for instant, day in ((SATURDAY_LAST, "saturday-last"), (MONDAY_FIRST, "monday-first")):
        suite.starts(
            f"not-on-sunday-{day}", runs=[run("r1", 600, "succeeded", OTHER_COMMIT, now=instant)], now=instant,
            NOT_ON="Sunday",
        )
    for instant, day in ((SUNDAY_FIRST, "sunday-first"), (SUNDAY_LAST, "sunday-last")):
        suite.nothing(
            f"not-on-sunday-{day}", runs=[run("r1", 600, "succeeded", OTHER_COMMIT, now=instant)], now=instant,
            says="it is Sunday, UTC, and no run of", NOT_ON="Sunday",
        )
    suite.nothing(
        "not-on-a-retry", runs=[run("r1", 3600, "failed", decided=past, now=SUNDAY_LAST)], now=SUNDAY_LAST,
        says="it is Sunday, UTC", NOT_ON="Sunday",
    )
    suite.starts(
        "not-on-a-retry-monday", runs=[run("r1", 3600, "failed", decided=past, now=MONDAY_FIRST)], now=MONDAY_FIRST,
        says="retrying", NOT_ON="Sunday",
    )
    suite.nothing(
        "not-on-reads-no-layer", runs=[run("r1", 600, "succeeded", OTHER_COMMIT, now=SUNDAY_FIRST)],
        layers=[layer()], now=SUNDAY_FIRST, says="it is Sunday, UTC", reads_layer=False,
        NOT_ON="Sunday", WAIT_FOR_LAYER=LAYER,
    )
    suite.nothing(
        "not-on-saturday-and-sunday", runs=[run("r1", 600, "succeeded", OTHER_COMMIT, now=SATURDAY_LAST)],
        now=SATURDAY_LAST, says="it is Saturday, UTC", NOT_ON="Saturday,Sunday",
    )
    suite.starts(
        "not-on-saturday-and-sunday-monday", runs=[run("r1", 600, "succeeded", OTHER_COMMIT, now=MONDAY_FIRST)],
        now=MONDAY_FIRST, NOT_ON="Saturday,Sunday",
    )
    for index, value in enumerate(("sunday", "Sun", "0", "Sunday,", ",Sunday", "Saturday,,Sunday", "Sunday;x")):
        suite.expect(
            suite.case(f"not-on-is-not-days-{index}", runs=for_another, NOT_ON=value), fails=True, says=f"NOT_ON '{value}'"
        )

    if FAILURES:
        raise SystemExit(f"run-trigger: {len(FAILURES)} failed: {', '.join(FAILURES)}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--as-kubectl"]:
        kubectl(sys.argv[2], sys.argv[3:])
    else:
        main()

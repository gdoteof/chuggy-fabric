#!/usr/bin/env python3
"""Run the `fetch` and `build` steps as their pods are given them, against a
repository that is a directory and a registry that is a file, and the `build`
and `index` steps of `build-two-platform-image` as worker-image-run.yaml's pod
is given them.

WHAT IS RENDERED AND WHAT IS THIS SUITE'S. Each script is the bytes of the
ConfigMap the rendered step mounts, run by that step's own `command` under a
BusyBox shell, which is what the step's image has. Its environment is the
step's, with each `$(params.…)` resolved as the rendered Pipeline passes it to
`build-api`, a path of the pod's put under the case's own directory, and
`TMPDIR` as the BuildKit image sets it, which has to be a directory the step
mounts because the root is read-only. `git` is the real one, against a
repository this suite commits to and serves from a directory. Two programs
are stood in for, because the build has neither: `wget`, which answers each
question about a tag in the form the image's BusyBox prints one, in the order
the case lists; and `buildctl-daemonless.sh`, which keeps what it was called
with and writes the metadata file BuildKit writes. A build of two platforms
stands in for `buildctl` as well, which writes the archive the Mac sends back,
and the two wait for each other, so a script that ran them one after the other
fails. `index` stands in for `regctl`, which answers each call the script
makes from the case and refuses any other.

A reference this does not know how to resolve is refused rather than skipped:
it is one the pod would have and this run would not.

`publish-release` fetches with the same file under the same three names, which
is held, so the fetch cases stand for both.

THE CASES, and the part of a script each is the only reader of.

fetch.sh:

- the tip of a branch and a commit that is no branch's tip are each checked
  out, alone, with no history behind them;
- a branch's name, a branch whose name is made of the digits of a hash, and a
  hash cut short are each refused before anything is fetched: the two tests of
  the parameter, the second of which is all that keeps the second of those a
  refusal by name;
- the hash of an annotated tag is fetched and is refused after the checkout,
  because what git checked out is the commit the tag names: the test of what
  git wrote;
- a hash the repository does not have, and a repository that is not there,
  fail, and nothing says the commit is in the directory.

build.sh:

- a tag the registry serves is the result and BuildKit is not run, whatever
  case the registry writes the header in, with or without a carriage return,
  and after a redirect;
- a tag it does not have is built, by one call that is held whole -- the
  output, the cache's own reference in and out, plain HTTP in all three, the
  platform, the context and the Dockerfile's directory -- and the result is the
  digest read back, with no newline after it;
- a registry that answers an error, or does not answer, is not one that lacks
  the tag: nothing is built and nothing is written;
- a tag served with no digest is refused rather than built;
- after a build, a registry that serves another digest under the tag, none, or
  an error, is refused, and so is a build that reports no digest or fails
  after it pushed;
- `target` is passed when the run names a stage and not otherwise;
- an image that is no registry and repository, a commit that is no full hash,
  a context or a Dockerfile the commit does not have, are each refused before
  the registry is asked or BuildKit is run.

build.sh, for two platforms:

- a tag the registry serves is left for `index` and neither half is built;
- a tag it does not have is built twice at once, each call held whole -- the
  amd64 half pushed by digest alone with the cache as one platform has it, the
  arm64 half sent to the run's daemon with the three files it is spoken to
  with and the daemon's address as the certificate's name, and written back
  as an archive -- and each half's digest is left for `index`, the result not
  written, each half's lines on either stream headed by its platform;
- `target` is passed to both when the run names a stage;
- either half failing, or reporting no digest, is refused, with no digest
  left;
- no daemon, a daemon that is not a tcp:// address with a port, and a missing
  file to speak to it with, are refused before the registry is asked.

index.sh:

- a served tag that is an index of linux/amd64 and linux/arm64, each entry
  one image of its platform, is the result, after the build above, and
  nothing is pushed; one that is one image, an index of other platforms, or
  one with an entry that is an index or an image of the other platform, is
  refused and nothing is pushed;
- after the build above, the archive is pushed under its half's digest, each
  half is held to being one image of its platform, the index of the two is
  pushed under the tag, and the result is the digest the registry serves
  under it, each call held whole;
- a half that is an index, or an image of the other platform, is refused
  before the tag is pushed;
- a registry that serves another index under the tag, or none, or one that
  lists other than the two halves, is refused, and so is a push that reports
  no digest;
- a half with no digest or one that is not a digest, and a missing archive,
  are refused before regctl is run, and a failed import before the tag is
  pushed.

THE AKS BUILD SYSTEM, cluster/aks/build-system, rendered unsubstituted, its
steps run the same way. Its `regctl` stand-in is a registry that keeps what it
holds in a file, so a case lays out what the registry has and reads back what
the step left there; `uname` stands in for the node and
`buildctl-daemonless.sh` for BuildKit. Its fetch is gtr's fetch.sh, held to be
the same bytes, and its publish.sh is gtr's but where it reads the registry
and where it names the images as this cluster pulls them, held to differ in
those places alone.

build-half.sh:

- a half is built on a node of its own platform, by one call held whole: the
  half's platform, `target` when the run names a stage, an OCI archive and
  the metadata file out, and no cache in or out;
- a half on a node of the other platform, or of a platform that is neither,
  is refused before BuildKit runs, and so is a Dockerfile the commit lacks.

image.sh:

- `push` pushes the archive under its digest and no tag, and refuses one whose
  image is of the other platform;
- `index` writes the commit's tag once, as the index of linux/amd64 and then
  linux/arm64, and leaves its digest; a half of the other platform, or one
  the staging repository does not hold, is refused and nothing is written; a
  tag already there as the index is the answer and nothing is written, and
  one there as one image is refused; one platform's tag is that half;
- `served` answers no for an absent tag and yes for the index, and refuses a
  tag of another shape and a registry that does not answer;
- `publish` copies the digest the staging tag names to the release tag, and
  refuses a commit with nothing staged, a staged tag of another shape, and a
  release tag at another digest, which it does not overwrite;
- `tags` lists a release repository's tags, and none of one the registry
  does not have.

handoff.sh:

- what a prepare step left is staged as the commit's artifact once, and a
  stage again writes nothing; a pull unpacks it;
- an archive with a link, or with an entry out of its directory, is refused
  and nothing is unpacked.
"""

import difflib
import io
import json
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from pathlib import Path

import yaml

TASK = "build-image"
TWO_PLATFORM_TASK = "build-two-platform-image"
PIPELINE = "chuggy-release"
PIPELINE_TASK = "build-api"
OTHER_FETCH = ("publish-release", "fetch")
# What `docker run --entrypoint env` prints for the image both steps run.
IMAGE_TMPDIR = "/home/user/.local/tmp"

COMMIT = "f22d1b8b70070de0cb53dc2b628335b7a069d5f3"
SERVED = "sha256:" + "3" * 64
BUILT = "sha256:2c6e48db34e5db3148f0bf2646be91e02416d7a8829820e7fe672d9216b58c77"
OTHER = "sha256:" + "4" * 64
ACCEPT = (
    "Accept: application/vnd.oci.image.index.v1+json, "
    "application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)

# The file BuildKit v0.26.2 wrote for a build this repository's pipeline made
# of a two-line Dockerfile, with nothing changed but the image's name. It
# carries four digests and the image's is one of them.
METADATA = """{
  "cache.manifest": "{\\"mediaType\\":\\"application/vnd.oci.image.manifest.v1+json\\",\\"digest\\":\\"sha256:b16856b152213ebe38812fbe57fca35f1506cd65de449d13f0e2b50ebc1aade1\\",\\"size\\":1232}",
  "containerimage.config.digest": "sha256:62ef512471055f54add464082f04d22d6f495a265b5ce71d284f5d65f4c434e9",
  "containerimage.descriptor": {
    "mediaType": "application/vnd.docker.distribution.manifest.v2+json",
    "digest": "sha256:2c6e48db34e5db3148f0bf2646be91e02416d7a8829820e7fe672d9216b58c77",
    "size": 890,
    "platform": {
      "architecture": "amd64",
      "os": "linux"
    }
  },
  "containerimage.digest": "sha256:2c6e48db34e5db3148f0bf2646be91e02416d7a8829820e7fe672d9216b58c77",
  "image.name": "registry.example.invalid:5000/chuggy/api:f22d1b8b70070de0cb53dc2b628335b7a069d5f3"
}"""

AMD64 = "sha256:" + "a" * 64
ARM64 = "sha256:" + "b" * 64
INDEXED = "sha256:" + "c" * 64
# What index.sh asks regctl, by `--format`: a manifest's media type, an
# image's platform, an index's entries, and the digest of an index it pushed.
KIND = "{{ .GetDescriptor.MediaType }}"
CONFIG = "{{ .OS }}/{{ .Architecture }}"
LISTING = "{{ range .Manifests }}{{ .Platform.OS }}/{{ .Platform.Architecture }} {{ .Digest }}{{ println }}{{ end }}"
PUSHED = "{{ .Manifest.GetDescriptor.Digest }}"
OCI_IMAGE = "application/vnd.oci.image.manifest.v1+json"
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
# How long a half waits for the other to start before it says they were not
# run at once: a bound on a hang, not on a build.
RENDEZVOUS_SECONDS = 60

FAILURES = []


def refuse(message):
    raise SystemExit(f"release-build: {message}")


def report(case, message):
    FAILURES.append(case)
    print(f"release-build: {case}: {message}", file=sys.stderr)


def objects(text):
    return [document for document in yaml.safe_load_all(text) if document]


def one(documents, kind, name):
    found = [
        document
        for document in documents
        if document["kind"] == kind and document["metadata"]["name"] == name
    ]
    if len(found) != 1:
        refuse(f"the render holds {len(found)} {kind} {name}, not one")
    return found[0]


class Step:
    """One rendered step: its script, and its environment as a pod has it."""

    def __init__(self, documents, task_name, step_name):
        self.name = f"Task {task_name} step {step_name}"
        self.task = one(documents, "Task", task_name)
        steps = [step for step in self.task["spec"]["steps"] if step["name"] == step_name]
        if len(steps) != 1:
            refuse(f"Task {task_name} has {len(steps)} steps named {step_name}")
        self.step = steps[0]
        command = self.step.get("command")
        if not command or command[0] != "/bin/sh" or len(command) != 2:
            refuse(f"{self.name} runs {command}, not /bin/sh over one script")
        self.mounts = {mount["mountPath"]: mount["name"] for mount in self.step["volumeMounts"]}
        directory, _, self.file = command[1].rpartition("/")
        volume = [
            volume
            for volume in self.task["spec"]["volumes"]
            if volume["name"] == self.mounts.get(directory)
        ]
        if len(volume) != 1 or "configMap" not in volume[0]:
            refuse(f"{command[1]} is not a file of a ConfigMap {self.name} mounts")
        config = one(documents, "ConfigMap", volume[0]["configMap"]["name"])
        if config["metadata"].get("namespace") != self.task["metadata"].get("namespace"):
            refuse(f"ConfigMap {config['metadata']['name']} is not in the Task's namespace")
        if self.file not in config["data"]:
            refuse(f"ConfigMap {config['metadata']['name']} holds no {self.file}")
        self.config = config["metadata"]["name"]
        self.script = config["data"][self.file]

    def environment(self, root, params):
        """What the pod's container has, with each of the pod's paths under
        `root`."""

        def resolved(match):
            kind, _, rest = match.group(1).partition(".")
            if kind == "params" and rest in params:
                return params[rest]
            if kind == "results" and rest.endswith(".path"):
                return f"/tekton/results/{rest[: -len('.path')]}"
            refuse(f"{self.name} reads $({match.group(1)}), which this suite does not stand in for")

        environment = {}
        for entry in self.step["env"]:
            if set(entry) != {"name", "value"}:
                refuse(f"{self.name} takes {entry['name']} from a source this suite does not stand in for")
            value = re.sub(r"\$\(([^)]+)\)", resolved, entry["value"])
            environment[entry["name"]] = str(root / value.lstrip("/")) if value.startswith("/") else value
        return environment


def executable(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def answer(status, headers=()):
    return {"status": status, "headers": list(headers)}


def has(digest, name="Docker-Content-Digest", end=""):
    """A 200 in the lines the image's BusyBox printed for a tag the registry
    serves, with the digest's header written as the case says."""
    return answer(
        200,
        [
            "Content-Length: 890" + end,
            "Content-Type: application/vnd.docker.distribution.manifest.v2+json" + end,
            f"{name}: {digest}{end}",
            "Docker-Distribution-Api-Version: registry/2.0" + end,
            f'Etag: "{digest}"{end}',
            "Connection: close" + end,
        ],
    )


ABSENT = answer(404)
REDIRECT = answer(307, ["Location: http://registry.example.invalid:5000/elsewhere"])


def stand_ins(case):
    """`wget` and `buildctl-daemonless.sh`, each answering from a file the case
    writes and keeping what it was asked."""
    programs = case / "bin"
    programs.mkdir()
    wget(programs, case)
    executable(
        programs / "buildctl-daemonless.sh",
        f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
open({str(case / 'buildctl.log')!r}, "a").write(json.dumps(argv) + "\\n")
build = json.load(open({str(case / 'build.json')!r}))
if build["metadata"] is not None and "--metadata-file" in argv:
    open(argv[argv.index("--metadata-file") + 1], "w").write(build["metadata"])
sys.exit(build["exit"])
""",
    )
    return programs


def wget(programs, case):
    executable(
        programs / "wget",
        f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
if argv[:4] != ["-q", "-S", "--spider", "--header"] or len(argv) != 6:
    sys.exit(f"stand-in wget: not the call this suite answers: {{argv}}")
log = {str(case / 'wget.log')!r}
open(log, "a").write(json.dumps(argv[4:]) + "\\n")
asked = len(open(log).read().splitlines())
answers = json.load(open({str(case / 'registry.json')!r}))
if asked > len(answers):
    sys.exit("stand-in wget: asked once more than this case answers")
reasons = {{200: "OK", 307: "Temporary Redirect", 404: "Not Found", 500: "Internal Server Error"}}
for reply in answers[asked - 1]:
    if reply["status"] is None:
        sys.exit("wget: can't connect to remote host (10.43.0.1): Connection refused")
    line = f"HTTP/1.1 {{reply['status']}} {{reasons[reply['status']]}}"
    sys.stderr.write(f"  {{line}}\\n")
    if reply["status"] >= 400:
        sys.exit(f"wget: server returned error: {{line}}")
    for header in reply["headers"]:
        sys.stderr.write(f"  {{header}}\\n")
    sys.stderr.write("  \\n")
""",
    )


def two_platform_stand_ins(case):
    """`buildctl-daemonless.sh` and `buildctl`, which meet before either
    answers, and `regctl`, each answering from a file the case writes and
    keeping what it was asked."""
    programs = case / "bin"
    programs.mkdir()
    wget(programs, case)
    for program, platform in (("buildctl-daemonless.sh", "amd64"), ("buildctl", "arm64")):
        other = "arm64" if platform == "amd64" else "amd64"
        executable(
            programs / program,
            f"""#!{sys.executable}
import json, os, sys, time
argv = sys.argv[1:]
open({str(case / (platform + '.log'))!r}, "a").write(json.dumps(argv) + "\\n")
open({str(case / (platform + '.started'))!r}, "w").close()
deadline = time.monotonic() + {RENDEZVOUS_SECONDS}
while not os.path.exists({str(case / (other + '.started'))!r}):
    if time.monotonic() > deadline:
        sys.exit("stand-in {program}: the linux/{other} half was not run at once with this one")
    time.sleep(0.05)
half = json.load(open({str(case / 'halves.json')!r}))[{platform!r}]
print("a line of the {platform} build")
print("a line of the {platform} build's progress", file=sys.stderr)
if half["metadata"] is not None and "--metadata-file" in argv:
    open(argv[argv.index("--metadata-file") + 1], "w").write(half["metadata"])
outputs = [argv[i + 1] for i, arg in enumerate(argv) if arg == "--output"]
for output in outputs:
    fields = dict(field.split("=", 1) for field in output.split(","))
    if fields.get("type") == "oci":
        open(fields["dest"], "w").write("an archive of the {platform} half")
sys.exit(half["exit"])
""",
        )
    executable(
        programs / "regctl",
        f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
open({str(case / 'regctl.log')!r}, "a").write(json.dumps(argv) + "\\n")
registry = json.load(open({str(case / 'regctl.json')!r}))
if argv[:2] != ["--host", registry["host"]]:
    sys.exit(f"stand-in regctl: not told the registry serves no TLS: {{argv}}")
call = tuple(argv[2:4])
if call == ("image", "import"):
    sys.exit(registry["import"])
if call == ("index", "create"):
    sys.stdout.write(registry["pushed"])
elif call == ("manifest", "head"):
    if registry["served"] is None:
        sys.exit("failed to request manifest head: not found")
    sys.stdout.write(registry["served"])
elif call in (("manifest", "get"), ("image", "config")) and argv[-2] == "--format":
    answers = registry["answers"].get(" ".join(call) + " " + argv[-1], {{}})
    if argv[4] not in answers:
        sys.exit(f"failed to get {{argv[4]}}: not found")
    sys.stdout.write(answers[argv[4]])
else:
    sys.exit(f"stand-in regctl: not a call this suite answers: {{argv}}")
""",
    )
    return programs


def half(digest):
    return {"exit": 0, "metadata": METADATA.replace(BUILT, digest)}


class Suite:
    def __init__(self, rendered, busybox, work, run):
        documents = objects(Path(rendered).read_text())
        self.fetch = Step(documents, TASK, "fetch")
        self.build = Step(documents, TASK, "build")
        self.two = Step(documents, TWO_PLATFORM_TASK, "build")
        self.index = Step(documents, TWO_PLATFORM_TASK, "index")
        if self.two.script != self.build.script:
            refuse(f"{self.two.name} runs another build.sh than {self.build.name}")
        # The run as its trigger creates it, with the commit written in.
        manifest = yaml.safe_load(
            Path(run).read_text().replace("@source-commit@", COMMIT).replace("@source-url@", "https://chuggy.example.invalid/chuggy.git").replace("@source-inputs@", "sha256:" + "f" * 64)
        )
        if manifest["spec"]["taskRef"]["name"] != TWO_PLATFORM_TASK:
            refuse(f"{run} is not a run of {TWO_PLATFORM_TASK}")
        self.two_passed = {
            **{param["name"]: param["default"] for param in self.two.task["spec"]["params"] if "default" in param},
            **{param["name"]: param["value"] for param in manifest["spec"]["params"]},
        }
        other = Step(documents, *OTHER_FETCH)
        mine = (self.fetch.config, self.fetch.file, sorted(entry["name"] for entry in self.fetch.step["env"]))
        theirs = (other.config, other.file, sorted(entry["name"] for entry in other.step["env"]))
        if mine != theirs:
            refuse(f"{other.name} fetches with {theirs} and {self.fetch.name} with {mine}, so these cases are not both's")
        if IMAGE_TMPDIR not in self.build.mounts:
            refuse(f"{self.build.name} mounts nothing at {IMAGE_TMPDIR}, where its image makes its temporary files")

        pipeline = one(documents, "Pipeline", PIPELINE)
        tasks = [task for task in pipeline["spec"]["tasks"] if task["name"] == PIPELINE_TASK]
        if len(tasks) != 1 or tasks[0]["taskRef"]["name"] != TASK:
            refuse(f"Pipeline {PIPELINE} has no task {PIPELINE_TASK} of {TASK}")
        self.passed = {param["name"]: param["value"] for param in tasks[0]["params"]}
        self.defaults = {
            param["name"]: param["default"]
            for param in self.build.task["spec"]["params"]
            if "default" in param
        }
        self.busybox = Path(busybox)
        self.work = Path(work)
        self.git = Path(shutil.which("git")).parent
        self.repository = self.work / "repository"
        self.commits = self.committed()

    def git_in(self, directory, *arguments):
        return subprocess.run(
            ["git", "-C", str(directory), "-c", "user.name=suite", "-c", "user.email=suite@example.invalid", *arguments],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            env={"PATH": str(self.git), "HOME": str(self.work), "GIT_CONFIG_NOSYSTEM": "1"},
        ).stdout.strip()

    def committed(self):
        """A repository with a commit behind its branch's tip, a second branch
        named in the digits of a hash, and an annotated tag."""
        self.repository.mkdir(parents=True)
        self.git_in(self.repository, "init", "--quiet", "--initial-branch=main")
        # What a host that serves any commit by its hash allows, as the one
        # the pipeline fetches from does.
        self.git_in(self.repository, "config", "uploadpack.allowAnySHA1InWant", "true")
        commits = {}
        for name in ("earlier", "tip"):
            (self.repository / "which").write_text(name + "\n")
            self.git_in(self.repository, "add", "which")
            self.git_in(self.repository, "commit", "--quiet", "--message", name)
            commits[name] = self.git_in(self.repository, "rev-parse", "HEAD")
        self.git_in(self.repository, "branch", "deadbeef", commits["earlier"])
        self.git_in(self.repository, "tag", "--annotate", "--message", "a tag", "v1", commits["tip"])
        commits["tag"] = self.git_in(self.repository, "rev-parse", "refs/tags/v1")
        if commits["tag"] == commits["tip"]:
            refuse("the annotated tag has its commit's hash, so it is not a second object")
        return commits

    def run(self, step, case, params, path):
        root = case / "root"
        environment = step.environment(root, params)
        environment["TMPDIR"] = str(root / IMAGE_TMPDIR.lstrip("/"))
        for mount in step.mounts:
            (root / mount.lstrip("/")).mkdir(parents=True, exist_ok=True)
        (root / "workspace").mkdir(exist_ok=True)
        (root / "tekton" / "results").mkdir(parents=True, exist_ok=True)
        environment["PATH"] = path
        (case / "script").write_text(step.script)
        completed = subprocess.run(
            [str(self.busybox / "sh"), str(case / "script")],
            env=environment,
            text=True,
            capture_output=True,
        )
        return root, completed, environment

    # fetch.sh

    def fetched(self, name, commit, url=None):
        case = self.work / name
        case.mkdir()
        params = {"url": url or f"file://{self.repository}", "commit": commit}
        root, completed, environment = self.run(self.fetch, case, params, f"{self.busybox}:{self.git}")
        return Path(environment["DIRECTORY"]), completed

    def checked_out(self, name, which):
        commit = self.commits[which]
        directory, completed = self.fetched(name, commit)
        if completed.returncode != 0:
            report(name, f"exited {completed.returncode}: {completed.stderr.strip()}")
            return
        if f" at {commit} is in " not in completed.stdout:
            report(name, f"did not say the commit is there: {completed.stdout.strip()}")
        head = self.git_in(directory, "rev-parse", "HEAD")
        holds = (directory / "which").read_text().strip()
        history = self.git_in(directory, "rev-list", "--count", "HEAD")
        if (head, holds, history) != (commit, which, "1"):
            report(name, f"checked out {head} holding `{holds}` with {history} commits, not {commit} alone")

    def not_fetched(self, name, commit, said=None, url=None, after_fetching=False):
        directory, completed = self.fetched(name, commit, url)
        if completed.returncode == 0:
            report(name, "fetched, and it is a fetch this must refuse")
        elif said is not None and said not in completed.stderr:
            report(name, f"was refused without saying `{said}`: {completed.stderr.strip()}")
        if " is in " in completed.stdout:
            report(name, f"failed and said the commit is there: {completed.stdout.strip()}")
        if (directory / ".git").exists() != after_fetching:
            report(name, f"was refused {'before' if after_fetching else 'after'} the repository was asked")

    # build.sh

    def built(self, name, registry, build=None, params=None):
        """Lay one case out and run the build step in it."""
        case = self.work / name
        case.mkdir()
        (case / "registry.json").write_text(json.dumps(registry))
        (case / "build.json").write_text(json.dumps(build or {"exit": 0, "metadata": METADATA}))
        programs = stand_ins(case)
        values = {"params.chuggy-url": "https://chuggy.example.invalid/chuggy.git", "params.chuggy-commit": COMMIT}

        def from_pipeline(match):
            if match.group(1) not in values:
                refuse(f"the Pipeline passes $({match.group(1)}), which this suite does not stand in for")
            return values[match.group(1)]

        resolved = {
            **self.defaults,
            **{key: re.sub(r"\$\(([^)]+)\)", from_pipeline, value) for key, value in self.passed.items()},
            **(params or {}),
        }
        dockerfile = case / "root" / "workspace" / "source" / self.passed["dockerfile"]
        dockerfile.parent.mkdir(parents=True)
        dockerfile.write_text("FROM scratch\n")
        root, completed, environment = self.run(self.build, case, resolved, f"{programs}:{self.busybox}")

        def logged(file):
            path = case / file
            return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

        results = {path.name: path.read_text() for path in (root / "tekton" / "results").iterdir()}
        return completed, logged("wget.log"), logged("buildctl.log"), results, environment, resolved

    def asked_of(self, resolved):
        registry, _, repository = resolved["image"].partition("/")
        return [ACCEPT, f"http://{registry}/v2/{repository}/manifests/{resolved['commit']}"]

    def reused(self, name, registry):
        completed, asked, builds, results, _, resolved = self.built(name, registry)
        if builds:
            report(name, f"BuildKit was run for a commit the registry has an image of: {builds}")
            return
        if completed.returncode != 0:
            report(name, f"exited {completed.returncode}: {completed.stderr.strip()}")
            return
        if asked != [self.asked_of(resolved)]:
            report(name, f"the registry was asked {asked}")
        if results != {"digest": SERVED}:
            report(name, f"the results are {results}")

    def builds(self, name, target=None):
        params = {} if target is None else {"target": target}
        completed, asked, builds, results, environment, resolved = self.built(name, [[ABSENT], [has(BUILT)]], params=params)
        if completed.returncode != 0:
            report(name, f"exited {completed.returncode}: {completed.stderr.strip()}")
            return
        image, commit, source = resolved["image"], resolved["commit"], environment["SOURCE"]
        dockerfile = Path(resolved["dockerfile"])
        expected = [
            "build",
            "--frontend=dockerfile.v0",
            "--opt", f"filename={dockerfile.name}",
            "--opt", "platform=linux/amd64",
            "--local", f"context={source}/{resolved['context']}",
            "--local", f"dockerfile={source}/{dockerfile.parent}",
            "--output", f"type=image,name={image}:{commit},push=true,registry.insecure=true",
            "--import-cache", f"type=registry,ref={image}:buildcache,registry.insecure=true",
            "--export-cache", f"type=registry,ref={image}:buildcache,mode=max,registry.insecure=true",
            "--metadata-file", None,
            "--progress=plain",
        ] + ([] if target is None else ["--opt", f"target={target}"])
        if len(builds) != 1 or len(builds[0]) != len(expected):
            report(name, f"BuildKit was called with {builds}, not once with {expected}")
            return
        where = expected.index(None)
        if not builds[0][where].startswith(environment["TMPDIR"] + "/"):
            report(name, f"the metadata file is {builds[0][where]}, which is not under the image's TMPDIR")
        expected[where] = builds[0][where]
        if builds[0] != expected:
            report(name, f"BuildKit was called with {builds[0]}, not {expected}")
        if asked != [self.asked_of(resolved)] * 2:
            report(name, f"the registry was asked {asked}")
        if results != {"digest": BUILT}:
            report(name, f"the results are {results}")

    # build.sh and index.sh, for two platforms

    def two_built(self, name, registry, halves=None, params=None, files=("ca.crt", "tls.crt", "tls.key")):
        """Lay one case out and run the two-platform build step in it."""
        case = self.work / name
        case.mkdir()
        (case / "registry.json").write_text(json.dumps(registry))
        (case / "halves.json").write_text(json.dumps(halves or {"amd64": half(AMD64), "arm64": half(ARM64)}))
        programs = two_platform_stand_ins(case)
        resolved = {**self.two_passed, **(params or {})}
        dockerfile = case / "root" / "workspace" / "source" / resolved["dockerfile"]
        dockerfile.parent.mkdir(parents=True)
        dockerfile.write_text("FROM scratch\n")
        tls = Path(self.two.environment(case / "root", resolved)["ARM64_BUILDER_TLS"])
        tls.mkdir(parents=True)
        for file in files:
            (tls / file).write_text(f"a stand-in for {file}, not one\n")
        root, completed, environment = self.run(self.two, case, resolved, f"{programs}:{self.busybox}")

        def logged(file):
            path = case / file
            return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

        results = {path.name: path.read_text() for path in (root / "tekton" / "results").iterdir()}
        left = {
            name: (Path(environment["INDEX"]) / name).read_text()
            for name in ("amd64", "arm64", "served")
            if (Path(environment["INDEX"]) / name).exists()
        }
        builds = {platform: logged(platform + ".log") for platform in ("amd64", "arm64")}
        return case, completed, logged("wget.log"), builds, results, left, environment, resolved

    def two_reused(self, name):
        """A served tag left for `index`, and nothing built. Returns the case."""
        case, completed, asked, builds, results, left, _, resolved = self.two_built(name, [[has(SERVED)]])
        if completed.returncode != 0:
            report(name, f"exited {completed.returncode}: {completed.stderr.strip()}")
            return None
        if builds != {"amd64": [], "arm64": []}:
            report(name, f"a half was built for a commit the registry has an image of: {builds}")
        if asked != [self.asked_of(resolved)]:
            report(name, f"the registry was asked {asked}")
        if results or left != {"served": SERVED}:
            report(name, f"the results are {results} and the build left {left}")
        return case

    def two_builds(self, name, target=None):
        """The halves built at once, each call held whole. Returns the case."""
        params = {} if target is None else {"target": target}
        case, completed, asked, builds, results, left, environment, resolved = self.two_built(name, [[ABSENT]], params=params)
        if completed.returncode != 0:
            report(name, f"exited {completed.returncode}: {completed.stderr.strip()}")
            return None
        image, source, index, tls = resolved["image"], environment["SOURCE"], environment["INDEX"], environment["ARM64_BUILDER_TLS"]
        address = re.fullmatch(r"tcp://(.+):\d+", resolved["arm64-builder"]).group(1)
        dockerfile = Path(resolved["dockerfile"])
        common = [
            "--frontend=dockerfile.v0",
            "--opt", f"filename={dockerfile.name}",
            "--local", f"context={source}/{resolved['context']}",
            "--local", f"dockerfile={source}/{dockerfile.parent}",
            "--progress=plain",
        ] + ([] if target is None else ["--opt", f"target={target}"])
        expected = {
            "amd64": [
                ["build", *common,
                 "--opt", "platform=linux/amd64",
                 "--output", f"type=image,name={image},push-by-digest=true,oci-mediatypes=true,push=true,registry.insecure=true",
                 "--import-cache", f"type=registry,ref={image}:buildcache,registry.insecure=true",
                 "--export-cache", f"type=registry,ref={image}:buildcache,mode=max,registry.insecure=true",
                 "--metadata-file", f"{index}/amd64.json"],
            ],
            "arm64": [
                ["--addr", resolved["arm64-builder"],
                 "--tlsservername", address,
                 "--tlscacert", f"{tls}/ca.crt", "--tlscert", f"{tls}/tls.crt", "--tlskey", f"{tls}/tls.key",
                 "build", *common,
                 "--opt", "platform=linux/arm64",
                 "--output", f"type=oci,dest={index}/arm64.tar",
                 "--metadata-file", f"{index}/arm64.json"],
            ],
        }
        if builds != expected:
            report(name, f"BuildKit was called with {builds}, not {expected}")
        if asked != [self.asked_of(resolved)]:
            report(name, f"the registry was asked {asked}")
        if results or left != {"amd64": AMD64, "arm64": ARM64}:
            report(name, f"the results are {results} and the halves left {left}")
        for platform in ("amd64", "arm64"):
            for line in (f"a line of the {platform} build", f"a line of the {platform} build's progress"):
                if f"linux/{platform}: {line}" not in completed.stdout.splitlines():
                    report(name, f"`{line}` is not headed by its platform: {completed.stdout.strip()}")
        return case

    def two_not_built(self, name, said, registry, asked, ran, **arguments):
        """A run that must fail saying `said`, having asked the registry
        `asked` times, run each half `ran` times, and left nothing."""
        _, completed, questions, builds, results, left, _, _ = self.two_built(name, registry, **arguments)
        if completed.returncode == 0:
            report(name, "ended well, and it is a build this must refuse")
        elif said not in completed.stderr:
            report(name, f"was refused without saying `{said}`: {completed.stderr.strip()}")
        if len(questions) != asked:
            report(name, f"asked the registry {len(questions)} times, not {asked}")
        if {platform: len(calls) for platform, calls in builds.items()} != {"amd64": ran, "arm64": ran}:
            report(name, f"built the halves {builds}, not each {ran} times")
        if results or left:
            report(name, f"was refused and wrote {results} and left {left}")

    def indexed(self, name, case, regctl):
        """Run the index step in `case`'s pod, after its build step. Returns
        what it did."""
        root = case / "root"
        image = self.two_passed["image"]
        (case / "regctl.json").write_text(json.dumps({"host": f"reg={image.partition('/')[0]},tls=disabled", **regctl}))
        _, completed, environment = self.run(self.index, case, self.two_passed, f"{case / 'bin'}:{self.busybox}")
        path = case / "regctl.log"
        calls = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        results = {path.name: path.read_text() for path in (root / "tekton" / "results").iterdir()}
        return completed, [call[2:] for call in calls], results, environment

    def regctl_answers(self, served=INDEXED, listed=None, imported=0, pushed=INDEXED, kinds=None, configs=None, served_listed=None):
        """What the stand-in regctl answers: by default, of the two halves
        build left, of the index of them, and of SERVED as such an index."""
        image = self.two_passed["image"]
        halves = f"linux/amd64 {AMD64}\nlinux/arm64 {ARM64}\n"
        listed = halves if listed is None else listed
        return {
            "import": imported,
            "pushed": pushed,
            "served": served,
            "answers": {
                f"manifest get {KIND}": {
                    f"{image}@{digest}": kind
                    for digest, kind in {AMD64: OCI_IMAGE, ARM64: OCI_IMAGE, SERVED: OCI_INDEX, **(kinds or {})}.items()
                },
                f"image config {CONFIG}": {
                    f"{image}@{digest}": platform
                    for digest, platform in {AMD64: "linux/amd64", ARM64: "linux/arm64", **(configs or {})}.items()
                },
                f"manifest get {LISTING}": {
                    f"{image}@{served}": listed,
                    f"{image}@{SERVED}": halves if served_listed is None else served_listed,
                },
            },
        }

    def index_pushes(self, name):
        case = self.two_builds(name)
        if case is None:
            return
        completed, calls, results, environment = self.indexed(name, case, self.regctl_answers())
        if completed.returncode != 0:
            report(name, f"index exited {completed.returncode}: {completed.stderr.strip()}")
            return
        image, commit = self.two_passed["image"], self.two_passed["commit"]
        expected = [
            ["image", "import", f"{image}@{ARM64}", f"{environment['INDEX']}/arm64.tar"],
            ["manifest", "get", f"{image}@{AMD64}", "--format", KIND],
            ["image", "config", f"{image}@{AMD64}", "--format", CONFIG],
            ["manifest", "get", f"{image}@{ARM64}", "--format", KIND],
            ["image", "config", f"{image}@{ARM64}", "--format", CONFIG],
            ["index", "create", f"{image}:{commit}", "--ref", f"{image}@{AMD64}", "--ref", f"{image}@{ARM64}", "--format", PUSHED],
            ["manifest", "head", f"{image}:{commit}"],
            ["manifest", "get", f"{image}@{INDEXED}", "--format", LISTING],
        ]
        if calls != expected:
            report(name, f"regctl was called with {calls}, not {expected}")
        if results != {"digest": INDEXED}:
            report(name, f"the results are {results}")

    def index_served(self, name):
        """After a build that found the tag served, the tag is the result as
        an index of the two, and nothing is pushed."""
        case = self.two_reused(name)
        if case is None:
            return
        completed, calls, results, _ = self.indexed(name, case, self.regctl_answers())
        if completed.returncode != 0:
            report(name, f"index exited {completed.returncode}: {completed.stderr.strip()}")
            return
        image = self.two_passed["image"]
        expected = [
            ["manifest", "get", f"{image}@{SERVED}", "--format", KIND],
            ["manifest", "get", f"{image}@{SERVED}", "--format", LISTING],
            ["manifest", "get", f"{image}@{AMD64}", "--format", KIND],
            ["image", "config", f"{image}@{AMD64}", "--format", CONFIG],
            ["manifest", "get", f"{image}@{ARM64}", "--format", KIND],
            ["image", "config", f"{image}@{ARM64}", "--format", CONFIG],
        ]
        if calls != expected:
            report(name, f"regctl was called with {calls}, not {expected}")
        if results != {"digest": SERVED}:
            report(name, f"the results are {results}")

    def index_refused(self, name, said, regctl=None, left=None, archive=True, called=0, pushed=False):
        """An index step that must fail saying `said`, having made `called`
        calls of regctl and written no result. The tag's push is among them
        only when `pushed`: a refusal before it pushes nothing under the tag."""
        case = self.work / name
        index = case / "root" / "workspace" / "index"
        index.mkdir(parents=True)
        (case / "root" / "tekton" / "results").mkdir(parents=True)
        two_platform_stand_ins(case)
        for file, digest in (left if left is not None else {"amd64": AMD64, "arm64": ARM64}).items():
            (index / file).write_text(digest)
        if archive:
            (index / "arm64.tar").write_text("an archive of the arm64 half")
        completed, calls, results, _ = self.indexed(name, case, regctl or self.regctl_answers())
        if completed.returncode == 0:
            report(name, "ended well, and it is an index this must refuse")
        elif said not in completed.stderr:
            report(name, f"was refused without saying `{said}`: {completed.stderr.strip()}")
        if len(calls) != called:
            report(name, f"called regctl {len(calls)} times, not {called}: {calls}")
        creates = [call for call in calls if call[:2] == ["index", "create"]]
        if len(creates) != (1 if pushed else 0):
            report(name, f"pushed the tag {len(creates)} times, not {1 if pushed else 0}: {calls}")
        if results:
            report(name, f"was refused and wrote {results}")

    def not_built(self, name, said, registry, ran=0, asked=None, **arguments):
        """A run that must fail saying `said`, having run BuildKit `ran` times
        and written no result."""
        completed, questions, builds, results, _, resolved = self.built(name, registry, **arguments)
        if completed.returncode == 0:
            report(name, "gave a digest, and it is a build this must refuse")
        elif said is not None and said not in completed.stderr:
            report(name, f"was refused without saying `{said}`: {completed.stderr.strip()}")
        if len(builds) != ran:
            report(name, f"ran BuildKit {len(builds)} times, not {ran}")
        if asked is not None and len(questions) != asked:
            report(name, f"asked the registry {len(questions)} times, not {asked}")
        if results:
            report(name, f"was refused and wrote {results}")


# The AKS build system's steps: cluster/aks/build-system, rendered.
#
# Each step is run as Step runs gtr's, by the `command` the render gives it,
# under BusyBox, with the arguments after the script's path. The registry is
# a stand-in `regctl` that keeps what it holds in a file, so that a run of
# `push` and then `index` against it is what a run of the Pipeline would leave,
# and `uname` and `buildctl-daemonless.sh` stand in for the node and BuildKit.

AKS_REGISTRY = "chuggy.example.invalid"
AKS_STAGING = f"{AKS_REGISTRY}/staging/chuggy/worker"
AKS_RELEASE = f"{AKS_REGISTRY}/chuggy/worker"
AKS_INDEX = "sha256:" + "d" * 64

AKS_REGCTL = r'''#!PYTHON
import hashlib, json, os, sys
STATE, LOG = sys.argv[1], sys.argv[2]
argv = sys.argv[3:]
open(LOG, "a").write(json.dumps(argv) + "\n")
state = json.load(open(STATE))

def save():
    json.dump(state, open(STATE, "w"))

def split(ref):
    if "@" in ref:
        repository, digest = ref.split("@", 1)
        return repository, digest, None
    repository, _, tag = ref.rpartition(":")
    return repository, state["tags"].get(f"{repository}:{tag}"), tag

def held(ref):
    repository, digest, _ = split(ref)
    if state.get("broken"):
        sys.exit("failed to request manifest head: dial tcp: connection refused")
    if digest is None or digest not in state["repositories"].get(repository, []):
        sys.exit(f"failed to request manifest head {ref}: not found")
    return digest

def kept(repository, digest, manifest):
    state["manifests"].setdefault(digest, manifest)
    state["repositories"].setdefault(repository, [])
    if digest not in state["repositories"][repository]:
        state["repositories"][repository].append(digest)

call = tuple(argv[:2])
if call == ("manifest", "head"):
    print(held(argv[2]))
elif call == ("manifest", "get") and argv[3] == "--format":
    manifest = state["manifests"][held(argv[2])]
    if "MediaType" in argv[4]:
        print(manifest["type"])
    else:
        sys.stdout.write("".join(f"{platform} {digest}\n" for platform, digest in manifest["entries"]))
elif call == ("image", "config") and argv[3] == "--format":
    print(state["manifests"][held(argv[2])]["config"])
elif call == ("image", "import"):
    repository, digest, tag = split(argv[2])
    if tag is not None:
        sys.exit("stand-in regctl: imported under a tag")
    config = open(argv[3]).read().strip()
    kept(repository, digest, {"type": "application/vnd.oci.image.manifest.v1+json", "config": config, "entries": []})
    save()
elif call == ("index", "create"):
    repository, _, tag = argv[2].rpartition(":")
    refs = [argv[i + 1] for i, arg in enumerate(argv) if arg == "--ref"]
    entries = [[state["manifests"][held(ref)]["config"], held(ref)] for ref in refs]
    digest = "sha256:" + "d" * 64
    kept(repository, digest, {"type": "application/vnd.oci.image.index.v1+json", "config": None, "entries": entries})
    state["tags"][f"{repository}:{tag}"] = digest
    state["written"].append(argv[2])
    save()
    print(digest)
elif call == ("image", "copy"):
    digest = held(argv[2])
    repository, _, tag = argv[3].rpartition(":")
    kept(repository, digest, state["manifests"][digest])
    state["tags"][f"{repository}:{tag}"] = digest
    state["written"].append(argv[3])
    save()
elif call == ("tag", "ls"):
    if argv[2] not in state["repositories"]:
        sys.exit(f"failed to list tags of {argv[2]}: NAME_UNKNOWN")
    for name in sorted(state["tags"]):
        if name.rpartition(":")[0] == argv[2]:
            print(name.rpartition(":")[2])
elif call == ("artifact", "put"):
    ref = argv[-1]
    repository, _, tag = ref.rpartition(":")
    data = open(argv[argv.index("--file") + 1], "rb").read()
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    kept(repository, digest, {"type": "application/vnd.oci.image.manifest.v1+json", "config": None, "entries": [], "file": data.hex()})
    state["tags"][f"{repository}:{tag}"] = digest
    state["written"].append(ref)
    save()
elif call == ("artifact", "get"):
    sys.stdout.buffer.write(bytes.fromhex(state["manifests"][held(argv[2])]["file"]))
else:
    sys.exit(f"stand-in regctl: not a call this suite answers: {argv}")
'''


def aks_image(config, entries=()):
    if config is None:
        return {"type": OCI_INDEX, "config": None, "entries": [list(entry) for entry in entries]}
    return {"type": OCI_IMAGE, "config": config, "entries": []}


class Aks:
    """The steps of cluster/aks/build-system that read or write the registry,
    and the step that builds a half."""

    def __init__(self, rendered, gtr_documents, busybox, work):
        self.documents = objects(Path(rendered).read_text())
        self.busybox = Path(busybox)
        self.work = Path(work) / "aks"
        self.work.mkdir()
        # publish.sh is gtr's but where it reads the registry and where it
        # names the images as this cluster pulls them. Each place is the gtr
        # line a hunk changes, or for a hunk that only adds, the line before.
        gtr = one(gtr_documents, "ConfigMap", "release-pipeline-scripts")["data"]["publish.sh"]
        aks = one(self.documents, "ConfigMap", "publish-scripts")["data"]["publish.sh"]
        allowed = (
            # Where it reads the registry.
            "# The second step of `publish-release` runs this.",
            "# PLAIN HTTP, BY THE REGISTRY'S NAME.",
            ': "${RELEASE:?}" "${RESULT_VERSION:?}" "${RESULT_DIGEST:?}"',
            "# Every tag of the release repository, one a line.",
            '  answer=$(wget -q -S -O "$WORK/tags"',
            # Where it names the images as this cluster pulls them.
            "# as its one resource and carries the two image digests",
            "# alone. Every line naming either image is an image line",
            'for name in "$API_IMAGE" "$CONSOLE_IMAGE" "$RELEASE"; do',
            '[ "$API_IMAGE" != "$CONSOLE_IMAGE" ] || refuse',
            "  - name: $API_IMAGE",
            "  - name: $CONSOLE_IMAGE",
            "# annotation's line, an `annotations:` key left holding nothing",
            '  awk -v api="$API_IMAGE" -v console="$CONSOLE_IMAGE"',
            "      if (rest == api ||",
            "      if (rest == console ||",
            '    -v api="$API_IMAGE" -v api_digest="$API_DIGEST"',
            "    function image_line(image, digest,",
            '        if (rest == image "@" digest)',
            '      wrong("this line names " image " and is not an image line at "',
            "    { image_line(api, api_digest);",
            'echo "publish: the overlay writes $api_lines image lines',
        )
        theirs, mine = gtr.splitlines(), aks.splitlines()
        hunks = [op for op in difflib.SequenceMatcher(None, theirs, mine, autojunk=False).get_opcodes() if op[0] != "equal"]
        for _, start, end, first, _ in hunks:
            anchor = theirs[start] if start < end else theirs[start - 1] if start else ""
            if not anchor.startswith(allowed):
                refuse(f"the AKS publish.sh differs from gtr's at its line {first + 1}, outside where it reads the registry or names the pulled images")
        if len(hunks) != len(allowed):
            refuse(f"the AKS publish.sh differs from gtr's in {len(hunks)} places, not the {len(allowed)} allowed")
        # The fetch is gtr's file.
        gtr_fetch = one(gtr_documents, "ConfigMap", "release-pipeline-scripts")["data"]["fetch.sh"]
        for name in ("build-scripts", "publish-scripts"):
            if one(self.documents, "ConfigMap", name)["data"]["fetch.sh"] != gtr_fetch:
                refuse(f"ConfigMap {name}'s fetch.sh is not gtr's, so its fetch cases are not this one's")

    def step(self, task_name, step_name):
        task = one(self.documents, "Task", task_name)
        steps = [step for step in task["spec"]["steps"] if step["name"] == step_name]
        if len(steps) != 1:
            refuse(f"AKS Task {task_name} has {len(steps)} steps named {step_name}")
        step = steps[0]
        command = step["command"]
        if command[0] != "/bin/sh" or not command[1].startswith("/scripts/"):
            refuse(f"AKS Task {task_name} step {step_name} runs {command}")
        config = next(v["configMap"]["name"] for v in task["spec"]["volumes"] if v["name"] == "scripts")
        script = one(self.documents, "ConfigMap", config)["data"][command[1][len("/scripts/"):]]
        return task, step, script, command[2:]

    def run(self, name, task_name, step_name, params, state=None, machine="x86_64", before=None):
        task, step, script, arguments = self.step(task_name, step_name)
        case = self.work / name
        case.mkdir()
        root = case / "root"
        defaults = {p["name"]: p["default"] for p in task["spec"]["params"] if "default" in p}
        params = {**defaults, **params}

        def resolved(match):
            kind, _, rest = match.group(1).partition(".")
            if kind == "params" and rest in params:
                return params[rest]
            if kind == "results" and rest.endswith(".path"):
                return f"/tekton/results/{rest[: -len('.path')]}"
            refuse(f"AKS Task {task_name} step {step_name} reads $({match.group(1)}), which this suite does not stand in for")

        environment = {}
        for entry in step["env"]:
            value = re.sub(r"\$\(([^)]+)\)", resolved, entry["value"])
            environment[entry["name"]] = str(root / value.lstrip("/")) if value.startswith("/") else value
        for mount in step["volumeMounts"]:
            (root / mount["mountPath"].lstrip("/")).mkdir(parents=True, exist_ok=True)
        (root / "workspace").mkdir(parents=True, exist_ok=True)
        (root / "tekton" / "results").mkdir(parents=True, exist_ok=True)
        programs = case / "bin"
        programs.mkdir()
        state_file = case / "registry.json"
        state_file.write_text(json.dumps({"tags": {}, "repositories": {}, "manifests": {}, "written": [], **(state or {})}))
        executable(case / "regctl.py", AKS_REGCTL.replace("#!PYTHON", f"#!{sys.executable}"))
        executable(programs / "regctl", f'#!/bin/sh\nexec {case / "regctl.py"} {state_file} {case / "regctl.log"} "$@"\n')
        executable(programs / "uname", f"#!/bin/sh\n[ \"$1\" = -m ] || exit 9\necho {machine}\n")
        executable(
            programs / "buildctl-daemonless.sh",
            f"""#!{sys.executable}
import json, sys
argv = sys.argv[1:]
open({str(case / 'buildctl.log')!r}, "a").write(json.dumps(argv) + "\\n")
platform = argv[argv.index("--opt", argv.index("--opt") + 1) + 1].split("=", 1)[1]
for i, arg in enumerate(argv):
    if arg == "--output":
        open(argv[i + 1].split("dest=", 1)[1], "w").write(platform + "\\n")
    if arg == "--metadata-file":
        digest = {AMD64!r} if platform == "linux/amd64" else {ARM64!r}
        open(argv[i + 1], "w").write(json.dumps({{"containerimage.digest": digest}}))
""",
        )
        environment["PATH"] = f"{programs}:{self.busybox}"
        if before:
            before(root, environment)
        (case / "script").write_text(script)
        completed = subprocess.run(
            [str(self.busybox / "sh"), str(case / "script"), *arguments], env=environment, text=True, capture_output=True
        )
        state = json.loads(state_file.read_text())
        calls = [json.loads(line) for line in (case / "regctl.log").read_text().splitlines()] if (case / "regctl.log").exists() else []
        builds = [json.loads(line) for line in (case / "buildctl.log").read_text().splitlines()] if (case / "buildctl.log").exists() else []
        results = {path.name: path.read_text() for path in (root / "tekton" / "results").iterdir()}
        return completed, state, calls, builds, results, root

    def expect(self, name, completed, refused):
        if refused is None and completed.returncode != 0:
            report(name, f"exited {completed.returncode}: {completed.stderr.strip()}")
            return False
        if refused is not None:
            if completed.returncode == 0:
                report(name, "succeeded, and it is a step this must refuse")
                return False
            if refused not in completed.stderr:
                report(name, f"was refused without saying `{refused}`: {completed.stderr.strip()}")
                return False
        return True

    # build-half.sh

    def half(self, name, platform, machine, target="", refused=None, source=True):
        params = {"url": "unused", "commit": COMMIT, "image": AKS_STAGING, "dockerfile": "images/worker/Dockerfile", "target": target, "platform": platform}

        def checkout(root, environment):
            (root / "workspace" / "source" / "images" / "worker").mkdir(parents=True)
            if source:
                (root / "workspace" / "source" / "images" / "worker" / "Dockerfile").write_text("FROM scratch\n")

        completed, _, _, builds, _, root = self.run(name, "build-half", "build", params, machine=machine, before=checkout)
        if not self.expect(name, completed, refused):
            return
        if refused is not None:
            if builds:
                report(name, "was refused after BuildKit ran")
            return
        source_dir, work = root / "workspace" / "source", root / "workspace" / "half"
        expected = [
            "build",
            "--frontend=dockerfile.v0",
            "--opt", "filename=Dockerfile",
            "--opt", f"platform=linux/{platform}",
            "--local", f"context={source_dir}/.",
            "--local", f"dockerfile={source_dir}/images/worker",
            "--output", f"type=oci,dest={work}/image.tar",
            "--metadata-file", f"{work}/metadata.json",
            "--progress=plain",
        ] + (["--opt", f"target={target}"] if target else [])
        if builds != [expected]:
            report(name, f"ran BuildKit as {builds}, not once as {expected}: no cache in or out, the half's own platform")

    # image.sh

    def push(self, name, platform, built, refused=None):
        def archive(root, environment):
            work = Path(environment["WORK"])
            work.mkdir(parents=True)
            (work / "image.tar").write_text(f"linux/{built}\n")
            (work / "metadata.json").write_text(json.dumps({"containerimage.digest": AMD64 if built == "amd64" else ARM64}))

        params = {"image": AKS_STAGING, "platform": platform}
        completed, state, _, _, results, _ = self.run(name, "build-half", "push", params, before=archive)
        if not self.expect(name, completed, refused):
            return
        digest = ARM64 if built == "arm64" else AMD64
        if refused is not None:
            if results:
                report(name, f"was refused and wrote {results}")
            return
        if results != {"digest": digest} or state["tags"] or state["repositories"] != {AKS_STAGING: [digest]}:
            report(name, f"left {results}, tags {state['tags']}, holding {state['repositories']}: not the half under its digest alone")

    def halves(self, amd64="linux/amd64", arm64="linux/arm64"):
        return {
            "repositories": {AKS_STAGING: [AMD64, ARM64]},
            "manifests": {AMD64: aks_image(amd64), ARM64: aks_image(arm64)},
        }

    def index(self, name, state, platforms="amd64 arm64", refused=None, written=None, result=None):
        params = {"image": AKS_STAGING, "commit": COMMIT, "platforms": platforms, "amd64-digest": AMD64, "arm64-digest": ARM64 if " " in platforms else ""}
        completed, after, _, _, results, _ = self.run(name, "image-index", "index", params, state=state)
        if not self.expect(name, completed, refused):
            return
        if after["written"] != (written or []):
            report(name, f"wrote {after['written']}, not {written or []}: the tag is written once, as the index, or not at all")
        if refused is None and results != {"digest": result}:
            report(name, f"left {results}, not the digest {result}")
        if refused is not None and results:
            report(name, f"was refused and wrote {results}")
        if refused is None and " " in platforms and after["manifests"][after["tags"][f"{AKS_STAGING}:{COMMIT}"]]["entries"] != [["linux/amd64", AMD64], ["linux/arm64", ARM64]]:
            report(name, "wrote a tag that is not the index of linux/amd64 and then linux/arm64")

    def served(self, name, state, expected=None, refused=None):
        params = {"image": AKS_STAGING, "commit": COMMIT, "platforms": "amd64 arm64"}
        completed, after, _, _, results, _ = self.run(name, "image-served", "served", params, state=state)
        if not self.expect(name, completed, refused):
            return
        if after["written"]:
            report(name, f"wrote {after['written']}")
        if refused is None and results != {"served": expected}:
            report(name, f"left {results}, not served {expected}")

    def publish(self, name, state, refused=None, written=None):
        params = {"image": AKS_RELEASE, "staging": AKS_STAGING, "commit": COMMIT, "platforms": "amd64 arm64"}
        completed, after, _, _, results, _ = self.run(name, "publish-image", "publish", params, state=state)
        if not self.expect(name, completed, refused):
            return
        if after["written"] != (written or []):
            report(name, f"wrote {after['written']}, not {written or []}")
        if refused is None:
            if results != {"digest": AKS_INDEX} or after["tags"].get(f"{AKS_RELEASE}:{COMMIT}") != AKS_INDEX:
                report(name, f"left {results} and the release tag at {after['tags'].get(f'{AKS_RELEASE}:{COMMIT}')}, not the staging tag's digest")
        elif results:
            report(name, f"was refused and wrote {results}")

    def tags(self, name, state, expected):
        completed, _, _, _, _, root = self.run(name, "publish-release", "tags", {"release": f"{AKS_REGISTRY}/chuggy/release"}, state=state)
        if not self.expect(name, completed, None):
            return
        listed = (root / "workspace" / "tags").read_text()
        if listed != expected:
            report(name, f"listed {listed!r}, not {expected!r}")

    # handoff.sh

    def handoff(self, name, entries, refused=None):
        """Stage what a prepare step left, and pull it in a publish: what is
        pulled is what was left, each directory and each file's bytes."""
        artifact = f"{AKS_REGISTRY}/staging/chuggy/contract"
        left = {}

        def prepared(root, environment):
            directory = Path(environment["DIRECTORY"])
            entries(directory)
            left.clear()
            left.update(tree(directory))

        params = {"url": "unused", "commit": COMMIT, "repository": "kasofsk/chuggy", "image": artifact}
        completed, state, _, _, _, _ = self.run(name + "-stage", "stage-worker-contract", "stage", params, before=prepared)
        if not self.expect(name + "-stage", completed, None):
            return
        if state["written"] != [f"{artifact}:{COMMIT}"]:
            report(name + "-stage", f"wrote {state['written']}, not the commit's artifact once")
        again, state_again, _, _, _, _ = self.run(name + "-stage-again", "stage-worker-contract", "stage", params, state={**state, "written": []}, before=prepared)
        if self.expect(name + "-stage-again", again, None) and state_again["written"]:
            report(name + "-stage-again", f"wrote {state_again['written']} over a staged commit")
        pulled, _, _, _, _, root = self.run(name + "-pull", "publish-worker-contract", "pull", {"commit": COMMIT, "repository": "kasofsk/chuggy", "staging": artifact}, state={**state, "written": []})
        if not self.expect(name + "-pull", pulled, refused):
            return
        directory = root / "handoff"
        if refused is None and tree(directory) != left:
            report(name + "-pull", f"unpacked {sorted(tree(directory))}, not what was staged, {sorted(left)}, byte for byte")
        if refused is not None and directory.exists() and any(directory.iterdir()):
            report(name + "-pull", f"was refused and unpacked {sorted(p.name for p in directory.iterdir())}")


    def raw(self, name, entries, refused, tail=bytes(1024)):
        """Pull an archive of headers written byte by byte, each `(name,
        type, size field)` or `(name, type, size field, link name)`, with no
        data after it, for the fields `tarfile` will not write wrong; `tail`
        ends it. Where `refused` names a refusal it is refused,
        saying so, and nothing is unpacked; where it is None, each entry is
        unpacked."""
        crafted = b""
        for entry, kind, size, *link in entries:
            header = bytearray(512)
            header[0 : len(entry)] = entry.encode()
            header[100:108] = b"0000644\0"
            header[108:116] = b"0001750\0"
            header[116:124] = b"0001750\0"
            header[124:136] = size
            header[136:148] = b"00000000000\0"
            header[156:157] = kind
            link = link[0] if link else b"/etc" if kind == tarfile.SYMTYPE else b""
            header[157 : 157 + len(link)] = link
            header[257:265] = b"ustar\x0000"
            header[148:156] = b" " * 8
            header[148:156] = b"%06o\0 " % sum(header)
            assert len(header) == 512, f"{name}: a header of {len(header)} bytes"
            crafted += bytes(header)
        crafted += tail
        root = self.pull(name, crafted, refused)
        if refused is None:
            for entry, *_ in entries:
                if not (root / "handoff" / entry).is_file():
                    report(name, f"did not unpack {entry}")

    def crafted(self, name, entries, refused, form=tarfile.USTAR_FORMAT):
        """Pull an archive no stage wrote: each entry a TarInfo, its data
        `{}\\n` when a file, or None for a block of zeroes, which BusyBox
        tar skips and reads on after. It is refused, saying so, and nothing
        is unpacked, in the directory or out of it."""
        crafted = b""
        for info in entries:
            if info is None:
                crafted += bytes(512)
                continue
            one = io.BytesIO()
            with tarfile.open(fileobj=one, mode="w", format=form) as archive:
                data = b"{}\n" if info.isreg() else b""
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            crafted += one.getvalue().rstrip(bytes(1))
            crafted += bytes(-len(crafted) % 512)
        crafted += bytes(1024)
        self.pull(name, crafted, refused)

    def pull(self, name, crafted, refused):
        artifact = f"{AKS_REGISTRY}/staging/chuggy/contract"
        digest = "sha256:" + "e" * 64
        completed, _, _, _, _, root = self.run(
            name,
            "publish-worker-contract",
            "pull",
            {"commit": COMMIT, "repository": "kasofsk/chuggy", "staging": artifact},
            state={
                "repositories": {artifact: [digest]},
                "tags": {f"{artifact}:{COMMIT}": digest},
                "manifests": {digest: {"type": OCI_IMAGE, "config": None, "entries": [], "file": crafted.hex()}},
            },
        )
        if self.expect(name, completed, refused) and refused is not None:
            if (root / "escape").exists() or ((root / "handoff").exists() and any((root / "handoff").iterdir())):
                report(name, "was refused and unpacked something")
        return root


def tree(directory):
    """Each path under DIRECTORY, a directory as None and a file as its
    bytes; a link or anything else as what it is, which no handoff holds."""
    if not directory.is_dir():
        return {}
    found = {}
    for path in sorted(directory.rglob("*")):
        relative = str(path.relative_to(directory))
        if path.is_symlink():
            found[relative] = "link"
        elif path.is_dir():
            found[relative] = None
        elif path.is_file():
            found[relative] = path.read_bytes()
        else:
            found[relative] = "other"
    return found


def aks_cases(aks):
    aks.half("aks-half-arm64-native", "arm64", "aarch64", target="chat")
    aks.half("aks-half-amd64-native", "amd64", "x86_64")
    aks.half("aks-half-arm64-on-x86_64", "arm64", "x86_64", refused="this node is x86_64, and the linux/arm64 half is built on aarch64 alone")
    aks.half("aks-half-amd64-on-aarch64", "amd64", "aarch64", refused="this node is aarch64, and the linux/amd64 half is built on x86_64 alone")
    aks.half("aks-half-other-platform", "riscv64", "riscv64", refused="PLATFORM is 'riscv64'")
    aks.half("aks-half-no-dockerfile", "amd64", "x86_64", refused="is not a file of the commit", source=False)

    aks.push("aks-push-arm64", "arm64", "arm64")
    aks.push("aks-push-amd64", "amd64", "amd64")
    aks.push("aks-push-of-the-other-platform", "arm64", "amd64", refused="is an image for 'linux/amd64'")

    tag = f"{AKS_STAGING}:{COMMIT}"
    aks.index("aks-index-two-halves", aks.halves(), written=[tag], result=AKS_INDEX)
    aks.index("aks-index-arm64-half-of-amd64", aks.halves(arm64="linux/amd64"), refused=f"the linux/arm64 image at {AKS_STAGING}@{ARM64} is an image for 'linux/amd64'")
    aks.index("aks-index-amd64-half-of-arm64", aks.halves(amd64="linux/arm64"), refused=f"the linux/amd64 image at {AKS_STAGING}@{AMD64} is an image for 'linux/arm64'")
    aks.index("aks-index-half-not-in-staging", {**aks.halves(), "repositories": {AKS_STAGING: [AMD64]}}, refused="not found")
    built = aks.halves()
    built["manifests"][AKS_INDEX] = aks_image(None, [("linux/amd64", AMD64), ("linux/arm64", ARM64)])
    built["repositories"][AKS_STAGING].append(AKS_INDEX)
    built["tags"] = {tag: AKS_INDEX}
    aks.index("aks-index-already-written", built, result=AKS_INDEX)
    one_image = {**aks.halves(), "tags": {tag: AMD64}}
    aks.index("aks-index-already-one-image", one_image, refused="is one image, not an index of linux/amd64 and linux/arm64")
    aks.index("aks-index-one-platform", aks.halves(), platforms="amd64", written=[tag], result=AMD64)

    aks.served("aks-served-absent", aks.halves(), expected="no")
    aks.served("aks-served-index", built, expected="yes")
    aks.served("aks-served-one-image", one_image, refused="is one image, not an index")
    aks.served("aks-served-registry-fails", {**aks.halves(), "broken": True}, refused="the registry did not say whether it has")

    aks.publish("aks-publish-copies-the-staged-digest", built, written=[f"{AKS_RELEASE}:{COMMIT}"])
    aks.publish("aks-publish-nothing-staged", aks.halves(), refused="nothing of that commit was built")
    aks.publish("aks-publish-staged-one-image", one_image, refused="is one image, not an index")
    elsewhere = json.loads(json.dumps(built))
    elsewhere["repositories"][AKS_RELEASE] = [AMD64]
    elsewhere["tags"][f"{AKS_RELEASE}:{COMMIT}"] = AMD64
    aks.publish("aks-publish-release-at-another-digest", elsewhere, refused="a commit's image is published once")
    again = json.loads(json.dumps(built))
    again["repositories"][AKS_RELEASE] = [AKS_INDEX]
    again["tags"][f"{AKS_RELEASE}:{COMMIT}"] = AKS_INDEX
    aks.publish("aks-publish-already-published", again)

    aks.tags("aks-tags-of-no-repository", {}, "")
    aks.tags(
        "aks-tags-listed",
        {"repositories": {f"{AKS_REGISTRY}/chuggy/release": [AMD64]}, "tags": {f"{AKS_REGISTRY}/chuggy/release:v1": AMD64, f"{AKS_REGISTRY}/chuggy/release:v2": AMD64}},
        "v1\nv2\n",
    )

    aks.handoff("aks-handoff", lambda d: (d / "release.json").write_text("{}\n"))
    aks.handoff("aks-handoff-link", lambda d: ((d / "release.json").write_text("{}\n"), (d / "key").symlink_to("/etc/passwd")), refused="is not a directory of regular files")
    aks.handoff("aks-handoff-long-name", lambda d: ((d / "release.json").write_text("{}\n"), (d / ("n" * 120)).mkdir(), (d / ("n" * 120) / ("m" * 110)).write_text("{}\n")))

    def entry(name, kind=tarfile.REGTYPE, link=""):
        info = tarfile.TarInfo(name)
        info.type, info.linkname = kind, link
        return info

    outside = "names an entry outside its directory"
    aks.crafted("aks-handoff-out-of-its-directory", [entry("release.json"), entry("../escape")], outside)
    aks.crafted("aks-handoff-absolute", [entry("release.json"), entry("/escape")], outside)
    aks.crafted("aks-handoff-up-from-a-subdirectory", [entry("release.json"), entry("pack/../../escape")], outside)
    aks.crafted("aks-handoff-long-name-out", [entry("release.json"), entry("../" + "a" * 120)], outside, tarfile.GNU_FORMAT)
    aks.crafted("aks-handoff-pax-name-out", [entry("release.json"), entry("../" + "a" * 120)], outside, tarfile.PAX_FORMAT)
    aks.crafted("aks-handoff-after-a-zero-block", [entry("release.json"), None, entry("../escape")], outside)
    aks.crafted("aks-handoff-symlink-out", [entry("release.json"), entry("key", tarfile.SYMTYPE, "../../etc/passwd")], "is not a directory of regular files")
    aks.crafted("aks-handoff-hardlink-out", [entry("release.json"), entry("key", tarfile.LNKTYPE, "../escape")], "is not a directory of regular files")
    # A size BusyBox reads as 0 and a reader past its NUL or space as 511,
    # hiding the link after it from that reader.
    aks.raw("aks-handoff-size-past-a-nul", [("release.json", tarfile.REGTYPE, b"0\0" + b"0000000777"), ("key", tarfile.SYMTYPE, b"00000000000\0")], "is not a directory of regular files")
    aks.raw("aks-handoff-size-past-a-space", [("release.json", tarfile.REGTYPE, b"0 " + b"0000000777"), ("key", tarfile.SYMTYPE, b"00000000000\0")], "is not a directory of regular files")
    # A size as the standard allows it, spaces before its digits and spaces
    # and NULs after, is read and unpacked.
    # A plain file whose name ends in `/` is a directory to BusyBox, of no
    # size whatever its header says; an entry naming a link target, of any
    # type, is a link to it. Neither is taken.
    aks.raw("aks-handoff-file-named-as-a-directory", [("d/", tarfile.REGTYPE, b"00000001000\0"), ("key", tarfile.SYMTYPE, b"00000000000\0")], "is not a directory of regular files")
    aks.raw("aks-handoff-file-naming-a-link", [("release.json", tarfile.REGTYPE, b"00000000000\0"), ("key", tarfile.REGTYPE, b"00000000000\0", b"release.json")], "is not a directory of regular files")
    aks.raw("aks-handoff-long-name-last", [("release.json", tarfile.REGTYPE, b"00000000000\0"), ("x", tarfile.GNUTYPE_LONGNAME, b"00000000000\0")], "is not a directory of regular files", tail=b"")
    aks.raw("aks-handoff-past-its-end", [("release.json", tarfile.REGTYPE, b"00000001000\0")], "is not a directory of regular files", tail=b"")
    aks.raw("aks-handoff-size-spaced", [("release.json", tarfile.REGTYPE, b"  0000000\0 \0"), ("key.json", tarfile.REGTYPE, b"00000000000 ")], None)


def main():
    if len(sys.argv) != 6:
        refuse("usage: release-build.py RENDERED_BUILD_SYSTEM BUSYBOX_BIN WORK TWO_PLATFORM_RUN RENDERED_AKS_BUILD_SYSTEM")
    suite = Suite(*sys.argv[1:5])
    aks_cases(Aks(sys.argv[5], objects(Path(sys.argv[1]).read_text()), sys.argv[2], sys.argv[3]))

    suite.checked_out("fetch-tip", "tip")
    suite.checked_out("fetch-behind-the-tip", "earlier")
    suite.not_fetched("fetch-branch", "main", "main is not a commit hash")
    suite.not_fetched("fetch-branch-named-in-hex", "deadbeef", "deadbeef is not a full commit hash")
    short = suite.commits["tip"][:12]
    suite.not_fetched("fetch-short-hash", short, f"{short} is not a full commit hash")
    suite.not_fetched(
        "fetch-hash-of-a-tag",
        suite.commits["tag"],
        f"for {suite.commits['tag']} and checked out {suite.commits['tip']}",
        after_fetching=True,
    )
    suite.not_fetched("fetch-absent-hash", "0" * 39 + "1", after_fetching=True)
    suite.not_fetched(
        "fetch-absent-repository", suite.commits["tip"], url=f"file://{suite.work}/nowhere", after_fetching=True
    )

    suite.reused("served", [[has(SERVED)]])
    suite.reused("served-header-in-lower-case", [[has(SERVED, name="docker-content-digest")]])
    suite.reused("served-with-carriage-returns", [[has(SERVED, end="\r")]])
    suite.reused("served-after-a-redirect", [[REDIRECT, has(SERVED)]])
    suite.builds("absent")
    suite.builds("absent-with-a-target", target="worker")

    could_not_ask = "the registry did not say whether it has"
    suite.not_built("registry-fails", could_not_ask, [[answer(500)]], asked=1)
    suite.not_built("registry-unreachable", could_not_ask, [[answer(None)]], asked=1)
    suite.not_built(
        "served-with-no-digest",
        "names no digest for it",
        [[answer(200, ["Content-Length: 890", "Connection: close"])]],
        asked=1,
    )
    suite.not_built("pushed-and-another-is-served", f"as {BUILT} and the registry serves '{OTHER}' under it", [[ABSENT], [has(OTHER)]], ran=1)
    suite.not_built("pushed-and-none-is-served", f"as {BUILT} and the registry serves '' under it", [[ABSENT], [ABSENT]], ran=1)
    suite.not_built("pushed-and-the-registry-fails", could_not_ask, [[ABSENT], [answer(500)]], ran=1, asked=2)
    suite.not_built(
        "build-reports-no-digest",
        "BuildKit reported no digest",
        [[ABSENT], [has(BUILT)]],
        ran=1,
        asked=1,
        build={"exit": 0, "metadata": METADATA.replace('"containerimage.digest"', '"containerimage.other"')},
    )
    suite.not_built(
        "build-fails-after-pushing",
        None,
        [[ABSENT], [has(BUILT)]],
        ran=1,
        asked=1,
        build={"exit": 7, "metadata": METADATA},
    )

    unasked = {"registry": [[has(SERVED)]], "asked": 0}
    suite.not_built("image-with-no-repository", "names no repository under a registry", params={"image": "api"}, **unasked)
    suite.not_built(
        "image-that-is-a-reference",
        "is not a registry and a repository",
        params={"image": "registry.example.invalid:5000/chuggy/api@sha256:" + "5" * 64},
        **unasked,
    )
    suite.not_built("commit-that-is-a-branch", "main is not a commit hash", params={"commit": "main"}, **unasked)
    suite.not_built("commit-cut-short", "is not a full commit hash", params={"commit": COMMIT[:39]}, **unasked)
    suite.not_built("commit-with-one-more", "is not a full commit hash", params={"commit": COMMIT + "0"}, **unasked)
    suite.not_built(
        "context-not-in-the-commit",
        "elsewhere is not a directory of the commit",
        [[ABSENT]],
        params={"context": "elsewhere"},
    )
    suite.not_built(
        "dockerfile-not-in-the-commit",
        "images/api/Elsewhere is not a file of the commit",
        [[ABSENT]],
        params={"dockerfile": "images/api/Elsewhere"},
    )

    suite.two_builds("two-absent")
    suite.two_builds("two-absent-with-a-target", target="runtime")
    for platform in ("amd64", "arm64"):
        other = "arm64" if platform == "amd64" else "amd64"
        digests = {"amd64": AMD64, "arm64": ARM64}
        suite.two_not_built(
            f"two-{platform}-fails",
            f"the linux/{platform} half of {suite.two_passed['image']}:{COMMIT} ended 7",
            [[ABSENT]],
            asked=1,
            ran=1,
            halves={platform: {**half(digests[platform]), "exit": 7}, other: half(digests[other])},
        )
        suite.two_not_built(
            f"two-{platform}-reports-no-digest",
            f"BuildKit reported no digest for the linux/{platform} half",
            [[ABSENT]],
            asked=1,
            ran=1,
            halves={
                platform: {"exit": 0, "metadata": METADATA.replace('"containerimage.digest"', '"containerimage.other"')},
                other: half(digests[other]),
            },
        )
    unasked = {"registry": [[has(SERVED)]], "asked": 0, "ran": 0}
    suite.two_not_built("two-builder-none", "names no daemon", params={"arm64-builder": ""}, **unasked)
    addresses = (
        "192.168.0.175:1234",
        "tcp://",
        "tcp://192.168.0.175:1234/x",
        "unix:///run/buildkit.sock",
        "tcp://192.168.0.175",
        "tcp://192.168.0.175:",
        "tcp://192.168.0.175:12a4",
        "tcp://:1234",
    )
    for number, address in enumerate(addresses):
        suite.two_not_built(
            f"two-builder-that-is-not-{number}",
            "is not a daemon's address",
            params={"arm64-builder": address},
            **unasked,
        )
    for missing in ("ca.crt", "tls.crt", "tls.key"):
        suite.two_not_built(
            f"two-without-{missing}",
            f"holds no {missing}",
            files=[file for file in ("ca.crt", "tls.crt", "tls.key") if file != missing],
            **unasked,
        )

    suite.index_served("index-after-two-served")
    tag = f"the registry has {suite.two_passed['image']}:{COMMIT} at {SERVED} as"
    suite.index_refused(
        "index-served-one-image",
        f"{tag} one image, not an index of linux/amd64 and linux/arm64",
        regctl=suite.regctl_answers(kinds={SERVED: OCI_IMAGE}),
        left={"served": SERVED},
        archive=False,
        called=1,
    )
    for number, listed in enumerate(
        (
            f"linux/amd64 {AMD64}\n",
            f"linux/arm64 {ARM64}\nlinux/amd64 {AMD64}\n",
            f"linux/amd64 {AMD64}\nlinux/arm64 {ARM64}\nunknown/unknown {OTHER}\n",
            f"linux/amd64 {AMD64}\nlinux/arm64 not-a-digest\n",
            f"linux/amd64 {AMD64}\nlinux/arm64 \n",
            f"linux/amd64 \nlinux/arm64 {ARM64}\n",
        )
    ):
        suite.index_refused(
            f"index-served-another-index-{number}",
            f"{tag} an index listing '",
            regctl=suite.regctl_answers(served_listed=listed),
            left={"served": SERVED},
            archive=False,
            called=2,
        )
    in_the_served = f", in the index the registry has under {suite.two_passed['image']}:{COMMIT} at {SERVED}; a commit's image"
    suite.index_refused(
        "index-served-entry-of-the-other-platform",
        f"the linux/arm64 half at {ARM64} is an image for 'linux/amd64'{in_the_served}",
        regctl=suite.regctl_answers(configs={ARM64: "linux/amd64"}),
        left={"served": SERVED},
        archive=False,
        called=6,
    )
    suite.index_refused(
        "index-served-amd64-entry-of-the-other-platform",
        f"the linux/amd64 half at {AMD64} is an image for 'linux/arm64'{in_the_served}",
        regctl=suite.regctl_answers(configs={AMD64: "linux/arm64"}),
        left={"served": SERVED},
        archive=False,
        called=4,
    )
    suite.index_refused(
        "index-served-entry-that-is-an-index",
        f"the linux/arm64 half at {ARM64} is an index, not one image{in_the_served}",
        regctl=suite.regctl_answers(kinds={ARM64: OCI_INDEX}),
        left={"served": SERVED},
        archive=False,
        called=5,
    )
    suite.index_pushes("index-after-two-absent")
    suite.index_refused(
        "index-half-of-the-other-platform",
        f"the linux/arm64 half at {ARM64} is an image for 'linux/amd64'",
        regctl=suite.regctl_answers(configs={ARM64: "linux/amd64"}),
        called=5,
    )
    suite.index_refused(
        "index-half-that-is-an-index",
        f"the linux/amd64 half at {AMD64} is an index, not one image",
        regctl=suite.regctl_answers(kinds={AMD64: OCI_INDEX}),
        called=2,
    )
    after_the_push = {"called": 7, "pushed": True}
    suite.index_refused(
        "index-another-served",
        f"as {INDEXED} and the registry serves '{OTHER}'",
        regctl=suite.regctl_answers(served=OTHER),
        **after_the_push,
    )
    suite.index_refused(
        "index-none-served",
        f"as {INDEXED} and the registry serves nothing under it",
        regctl=suite.regctl_answers(served=None),
        **after_the_push,
    )
    suite.index_refused(
        "index-pushed-with-no-digest",
        "reported no digest",
        regctl=suite.regctl_answers(pushed=""),
        called=6,
        pushed=True,
    )
    for number, listed in enumerate(
        (
            f"linux/amd64 {AMD64}\n",
            f"linux/amd64 {ARM64}\nlinux/arm64 {AMD64}\n",
            f"linux/amd64 {AMD64}\nlinux/arm64 {ARM64}\nlinux/riscv64 {OTHER}\n",
        )
    ):
        suite.index_refused(
            f"index-lists-other-than-the-halves-{number}",
            "lists 'linux/amd64",
            regctl=suite.regctl_answers(listed=listed),
            called=8,
            pushed=True,
        )
    suite.index_refused("index-no-arm64-digest", "left no digest of the linux/arm64 half", left={"amd64": AMD64})
    suite.index_refused("index-no-amd64-digest", "left no digest of the linux/amd64 half", left={"arm64": ARM64})
    suite.index_refused("index-not-a-digest", "which is not a digest", left={"amd64": AMD64[:-1], "arm64": ARM64})
    suite.index_refused("index-no-archive", "left no linux/arm64 archive", archive=False)
    suite.index_refused("index-import-fails", "", regctl=suite.regctl_answers(imported=3), called=1)

    if FAILURES:
        raise SystemExit(f"release-build: {len(FAILURES)} failed: {', '.join(FAILURES)}")


if __name__ == "__main__":
    main()

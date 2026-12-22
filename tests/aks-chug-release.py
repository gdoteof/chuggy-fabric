#!/usr/bin/env python3
"""Run the orchestrator's `release` step over this tree and hold what it
pushes.

    aks-chug-release.py <repository root> [<directory of the shell and tools to run it with>]

The script and the manifests are the two ConfigMaps cluster/aks/chug-build/
renders, so a file missing from either is missing here. `kubectl` is the real
one. `flux` is stood in for, by a program that keeps the directory it was told
to push, and `date`, so that a tag can tie with the version.

A RELEASE IS THIS TREE'S LAYERS AT ONE IMAGE. Each of the three directories
pushed renders what cluster/aks/<layer>/ does, but for its workload's image,
which is chug/server at the digest given with the registry left a setting, and
the annotation chug.chug.gy/commit, the commit given, on the workload alone.

WHAT IS REFUSED PUSHES NOTHING AND ANSWERS NO VERSION: a digest or a commit
that is not one, a missing tag list, a layer that runs a second image or none,
and a version already there that is not below this one's, compared as numbers.
Tags that are no version, and lower ones, are not refused.

WHAT THIS CANNOT SEE: the registry, and Flux's choice of the artifact.
"""

import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
TOOLS = sys.argv[2] if len(sys.argv) > 2 else ""
LAYERS = ("chug-migrate", "chug-effects", "chug-api")
COMMIT = "12345678" * 5
DIGEST = "sha256:" + "a" * 64
NOW = 1800000000
RELEASE = "registry.invalid/chug/release"
FLUX = """#!/bin/sh
set -eu
[ "$1 $2" = "push artifact" ]
echo "$3" > "$KEPT/name"
shift 3
while [ $# -gt 0 ]; do
  case $1 in
    --path) cp -R "$2" "$KEPT/artifact"; shift ;;
    --revision) echo "$2" > "$KEPT/revision"; shift ;;
  esac
  shift
done
"""

failures = []


def kustomize(path):
    text = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return [d for d in yaml.safe_load_all(text) if d]


MAPS = {d["metadata"]["name"]: d for d in kustomize(ROOT / "cluster/aks/chug-build") if d["kind"] == "ConfigMap"}
SCRIPT = MAPS["chug-build-scripts"]["data"]["release.sh"]
MANIFESTS = MAPS["chug-release-manifests"]["data"]
if MAPS["chug-release-manifests"]["metadata"].get("annotations") != {
    "kustomize.toolkit.fluxcd.io/substitute": "disabled"
}:
    failures.append("Flux substitutes settings into chug-release-manifests, which the layer applying a release does")


def run(digest=DIGEST, commit=COMMIT, tags="", manifests=MANIFESTS):
    """What the step pushed, by layer, and what it answered; or neither."""
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        for made in ("bin", "manifests", "kept"):
            (work / made).mkdir()
        for name, text in (("flux", FLUX), ("date", f"#!/bin/sh\necho {NOW}\n")):
            (work / "bin" / name).write_text(text)
            (work / "bin" / name).chmod(0o755)
        for name, text in manifests.items():
            (work / "manifests" / name).write_text(text)
        (work / "release.sh").write_text(SCRIPT)
        (work / "digest").write_text(digest)
        if tags is not None:
            (work / "tags").write_text(tags)
        result = subprocess.run(
            [f"{TOOLS}/sh" if TOOLS else "/bin/sh", str(work / "release.sh")],
            capture_output=True, text=True,
            env={
                "PATH": ":".join(filter(None, [str(work / "bin"), TOOLS, os.environ["PATH"]])),
                "HOME": directory, "KEPT": str(work / "kept"), "MANIFESTS": str(work / "manifests"),
                "WORK": str(work / "release"), "TAGS": str(work / "tags"), "COMMIT": commit,
                "DIGEST_FILE": str(work / "digest"), "RELEASE": RELEASE, "RESULT_VERSION": str(work / "version"),
            },
        )
        kept = {p.name: p for p in (work / "kept").iterdir()}
        version = (work / "version").read_text() if (work / "version").exists() else None
        if result.returncode != 0:
            return result.stderr.strip(), bool(kept or version), None
        pushed = {p.name: kustomize(p) for p in kept["artifact"].iterdir()}
        return (kept["name"].read_text().strip(), kept["revision"].read_text().strip(), version), True, pushed


answered, _, pushed = run(tags=f"1.0.0\nlatest\n{NOW - 1}.0.0\n99999999999\n")
if pushed is None:
    failures.append(f"a release of this tree is refused: {answered}")
else:
    version = f"{NOW}.0.0"
    wanted = (f"oci://{RELEASE}:{version}", f"main@sha1:{COMMIT}", version)
    if answered != wanted:
        failures.append(f"a release is pushed and answered as {answered}, not {wanted}")
    if sorted(pushed) != sorted(LAYERS):
        failures.append(f"a release carries {sorted(pushed)}, not {sorted(LAYERS)}")
    for layer in LAYERS:
        expected = copy.deepcopy(kustomize(ROOT / "cluster/aks" / layer))
        for document in expected:
            if document["kind"] in ("Deployment", "Job"):
                document["metadata"].setdefault("annotations", {})["chug.chug.gy/commit"] = COMMIT
                document["spec"]["template"]["spec"]["containers"][0]["image"] = (
                    "${REGISTRY_LOGIN_SERVER}/chug/server@" + DIGEST
                )
        if pushed.get(layer) != expected:
            failures.append(f"a release's {layer} is {json.dumps(pushed.get(layer))}, not {json.dumps(expected)}")

api = MANIFESTS["chug-api.yaml"]
init = api.replace("      containers:\n", "      initContainers:\n        - { name: first, image: other }\n      containers:\n", 1)
no_workload = "apiVersion: v1\nkind: ConfigMap\nmetadata: { name: chug-api, namespace: chug }\n"
for case, given in {
    "a digest that is not one": {"digest": "sha256:abc"},
    "a digest with no algorithm": {"digest": "a" * 64},
    "no digest": {"digest": ""},
    "a short commit": {"commit": COMMIT[:8]},
    "a branch": {"commit": "main"},
    "no tag list": {"tags": None},
    "a version that ties": {"tags": f"{NOW}.0.0\n"},
    "a later version": {"tags": f"1.0.0\n{NOW + 1}.0.0\n"},
    "a version with more digits": {"tags": f"{NOW}0.0.0\n"},
    "a later version with a v": {"tags": f"v{NOW + 1}.0.0\n"},
    "a second image": {"manifests": {**MANIFESTS, "chug-api.yaml": init}},
    "a layer that runs nothing": {"manifests": {**MANIFESTS, "chug-api.yaml": no_workload}},
    "a missing layer": {"manifests": {k: v for k, v in MANIFESTS.items() if k != "chug-api.yaml"}},
}.items():
    answered, left, pushed = run(**given)
    if pushed is not None:
        failures.append(f"{case} is not refused")
    elif left:
        failures.append(f"{case} is refused, and left a push or a version")

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print("AKS chug release: the three layers at one image, and each refusal, held")

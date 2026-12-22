"""Render an AKS layer as kustomize-controller would, a release's included.

    spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")

A layer that reads `fabric` is the directory its path names. A layer that
reads the OCIRepository `chuggy-release` reads an artifact that is not in git:
the fabric's `cluster/<directory>` beside `release/<directory>/kustomization.yaml`,
the overlay cluster/aks/build-system/publish.sh writes. So the artifact is
made here by that script, run over this tree with the environment the
`publish-chuggy-release` Pipeline in cluster/aks/build-system/publish.yaml
gives it, a stand-in digest and commit, and a stand-in `flux` that pushes
nothing. The script refuses a tree it would not publish, and so does this.

A layer that reads `chug-release` applies `./<layer>` of the artifact the
orchestrator's build makes (cluster/aks/chug-build/release.sh), made here in
the same way, over the three layers' manifests.

`${REGISTRY_LOGIN_SERVER}` in the Pipeline's names is a setting the script
refuses as a name, so it runs under STAND_IN_REGISTRY and the overlay is
given `${REGISTRY_LOGIN_SERVER}` back, as the layers render unsubstituted.

Then the layer's own `images` and `patches` are merged into the overlay as
kustomize-controller v1.6.1, the one this cluster runs, merges them: an image
entry of the layer replaces the overlay's entry of the same name whole, its
digest with it, and is appended otherwise; the layer's patches follow the
overlay's.
"""

import functools
import json
import os
import subprocess
import tempfile
from pathlib import Path

import yaml

FABRIC = {"kind": "GitRepository", "name": "fabric"}
RELEASE = {"kind": "OCIRepository", "name": "chuggy-release"}
CHUG_RELEASE = {"kind": "OCIRepository", "name": "chug-release"}
CHUG_LAYERS = ("chug-migrate", "chug-effects", "chug-api")
RELEASE_DIRECTORIES = ("chuggy", "chuggy-migrate")
PIPELINE = "publish-chuggy-release"
PIPELINE_TASK = "publish"
REGISTRY_SETTING = "${REGISTRY_LOGIN_SERVER}"
STAND_IN_REGISTRY = "registry-login-server.invalid"
# A digest and a commit no build makes, so a render that carried them is a
# render of this stand-in.
DIGEST = "sha256:" + "1" * 64
COMMIT = "abcdef01"
FULL_COMMIT = COMMIT + "2" * 32
MIGRATE_JOB = f"chuggy-migrate-{COMMIT}-registry"
FLUX = """#!/bin/sh
case $1 in
  push) echo '{"digest":"sha256:%s"}' ;;
  tag) ;;
  *) echo "stand-in flux: not a call this helper answers: $*" >&2; exit 1 ;;
esac
""" % ("3" * 64)


class Unrenderable(Exception):
    pass


def kustomize(path):
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise Unrenderable(f"{path} does not render: {result.stderr.strip()}")
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def publish_parameters(root):
    """The `publish` task's params in the Pipeline, by name."""
    documents = yaml.safe_load_all((Path(root) / "cluster/aks/build-system/publish.yaml").read_text())
    pipelines = [d for d in documents if d and d.get("kind") == "Pipeline" and d["metadata"]["name"] == PIPELINE]
    if len(pipelines) != 1:
        raise Unrenderable(f"cluster/aks/build-system/publish.yaml declares {len(pipelines)} Pipelines {PIPELINE}")
    tasks = [t for t in pipelines[0]["spec"]["tasks"] if t["name"] == PIPELINE_TASK]
    if len(tasks) != 1:
        raise Unrenderable(f"Pipeline {PIPELINE} has {len(tasks)} tasks {PIPELINE_TASK}")
    return {param["name"]: param["value"] for param in tasks[0]["params"]}


_artifacts = []


@functools.cache
def artifact(root):
    """The artifact publish.sh makes of ROOT's release directories."""
    root = Path(root).resolve()
    params = publish_parameters(root)

    def named(param):
        value = params.get(param)
        if not isinstance(value, str) or "$(" in value:
            raise Unrenderable(f"Pipeline {PIPELINE} gives {PIPELINE_TASK} {param} {value!r}, not a name")
        return value.replace(REGISTRY_SETTING, STAND_IN_REGISTRY)

    work = tempfile.TemporaryDirectory()
    _artifacts.append(work)
    programs = Path(work.name, "programs")
    programs.mkdir()
    (programs / "flux").write_text(FLUX)
    (programs / "flux").chmod(0o755)
    Path(work.name, "tags").write_text("")
    environment = {
        "PATH": f"{programs}:{os.environ.get('PATH', '')}",
        "HOME": work.name,
        "SOURCE": str(root),
        "WORK": str(Path(work.name, "release")),
        "TAGS": str(Path(work.name, "tags")),
        "CHUGGY_URL": "https://github.com/kasofsk/chuggy",
        "CHUGGY_COMMIT": FULL_COMMIT,
        "API_IMAGE": named("api-image"),
        "API_DIGEST": DIGEST,
        "API_PULL": named("api-pull"),
        "CONSOLE_IMAGE": named("console-image"),
        "CONSOLE_DIGEST": DIGEST,
        "CONSOLE_PULL": named("console-pull"),
        "RELEASE": named("release"),
        "RESULT_VERSION": str(Path(work.name, "version")),
        "RESULT_DIGEST": str(Path(work.name, "digest")),
    }
    Path(environment["WORK"]).mkdir()
    result = subprocess.run(
        ["/bin/sh", str(root / "cluster/aks/build-system/publish.sh")],
        env=environment,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise Unrenderable(f"cluster/aks/build-system/publish.sh does not publish this tree: {result.stderr.strip()}")
    return Path(environment["WORK"], "artifact")


@functools.cache
def chug_artifact(root):
    """The artifact release.sh makes of ROOT's three chug layers."""
    aks = Path(root).resolve() / "cluster" / "aks"
    held = tempfile.TemporaryDirectory()
    _artifacts.append(held)
    work = Path(held.name)
    for made in ("programs", "manifests"):
        (work / made).mkdir()
    (work / "programs" / "flux").write_text(FLUX)
    (work / "programs" / "flux").chmod(0o755)
    for layer in CHUG_LAYERS:
        (work / "manifests" / f"{layer}.yaml").write_text((aks / layer / f"{layer}.yaml").read_text())
    (work / "tags").write_text("")
    (work / "digest").write_text(DIGEST)
    result = subprocess.run(
        ["/bin/sh", str(aks / "chug-build" / "release.sh")],
        env={
            "PATH": f"{work / 'programs'}:{os.environ.get('PATH', '')}",
            "HOME": held.name,
            "MANIFESTS": str(work / "manifests"),
            "WORK": str(work / "release"),
            "TAGS": str(work / "tags"),
            "COMMIT": FULL_COMMIT,
            "DIGEST_FILE": str(work / "digest"),
            "RELEASE": f"{STAND_IN_REGISTRY}/chug/release",
            "RESULT_VERSION": str(work / "version"),
        },
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise Unrenderable(f"cluster/aks/chug-build/release.sh does not release this tree: {result.stderr.strip()}")
    return work / "release"


def publish_overlay(root, directory):
    """What publish.sh wrote for DIRECTORY, with the registry a setting again."""
    text = (artifact(root) / "release" / directory / "kustomization.yaml").read_text()
    return yaml.safe_load(text.replace(STAND_IN_REGISTRY, REGISTRY_SETTING))


def merged(overlay, spec):
    """OVERLAY with the layer's `images` and `patches` merged in as
    kustomize-controller v1.6.1 does."""
    images = [dict(image) for image in overlay.get("images") or []]
    for image in spec.get("images") or []:
        entry = {field: image[field] for field in ("name", "newName", "newTag", "digest") if image.get(field)}
        index = next((i for i, existing in enumerate(images) if existing["name"] == image["name"]), None)
        if index is None:
            images.append(entry)
        else:
            images[index] = entry
    patches = list(overlay.get("patches") or []) + [
        {key: value for key, value in patch.items() if key in ("patch", "target")}
        for patch in spec.get("patches") or []
    ]
    return {**overlay, "images": images, "patches": patches}


def render(root, layer):
    """The documents LAYER applies, before substitution."""
    spec = layer.get("spec") or {}
    source = spec.get("sourceRef")
    path = spec.get("path", "")
    if source == FABRIC:
        return kustomize(Path(root) / path)
    if source == CHUG_RELEASE:
        directory = path.removeprefix("./")
        if directory not in CHUG_LAYERS or directory != layer["metadata"].get("name"):
            raise Unrenderable(f"layer {layer['metadata'].get('name')} applies {path} of chug-release, not its own")
        held = chug_artifact(root) / directory
        overlay = merged(yaml.safe_load((held / "kustomization.yaml").read_text()), spec)
        with tempfile.TemporaryDirectory() as tree:
            Path(tree, f"{directory}.yaml").write_text((held / f"{directory}.yaml").read_text())
            Path(tree, "kustomization.yaml").write_text(json.dumps(overlay))
            return kustomize(tree)
    if source != RELEASE:
        raise Unrenderable(f"layer {layer['metadata'].get('name')} reads {source}, not fabric or a release")
    directory = path.removeprefix("./release/")
    if path != f"./release/{directory}" or directory not in RELEASE_DIRECTORIES:
        raise Unrenderable(f"layer {layer['metadata'].get('name')} applies {path}, not a release directory")
    overlay = merged(publish_overlay(root, directory), spec)
    with tempfile.TemporaryDirectory() as tree:
        os.symlink(artifact(root) / "cluster", Path(tree, "cluster"))
        Path(tree, "release", directory).mkdir(parents=True)
        Path(tree, "release", directory, "kustomization.yaml").write_text(json.dumps(overlay))
        return kustomize(Path(tree, "release", directory))

"""Render an AKS layer as kustomize-controller would, a release's included.

    spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")

A layer that reads `fabric` is the directory its path names. A layer that
reads the OCIRepository `chuggy-release` reads an artifact that is not in git:
the fabric's `cluster/<directory>` beside `release/<directory>/kustomization.yaml`,
the overlay cluster/aks/build-system/publish.sh writes. So it is rendered
here from the copy in git under a stand-in for that overlay, carrying what
publish.sh's does: both images at a digest, the source-commit annotation
on every Deployment, CronJob and Job, and the migration Job's name. Then the
layer's own `images` and `patches` are merged into it as Flux merges them: an
image entry of the same name has the fields the layer sets replaced and keeps
the rest, a digest among them, and the layer's patches follow the overlay's.

WHAT THIS CANNOT SEE: a release's real overlay, which a publish writes; this
holds the layer to the one publish.sh's text describes.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

import yaml

FABRIC = {"kind": "GitRepository", "name": "fabric"}
RELEASE = {"kind": "OCIRepository", "name": "chuggy-release"}
RELEASE_DIRECTORIES = ("chuggy", "chuggy-migrate")
API_IMAGE = "registry.chuggy.internal/chuggy/api"
CONSOLE_IMAGE = "registry.chuggy.internal/chuggy/web"
# A digest and a commit no build makes, so a render that carried them is a
# render of this stand-in.
DIGEST = "sha256:" + "1" * 64
COMMIT = "abcdef01"
MIGRATE_JOB = f"chuggy-migrate-{COMMIT}-registry"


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


def publish_overlay(directory):
    """What publish.sh's `overlay` writes for DIRECTORY."""
    overlay = {
        "apiVersion": "kustomize.config.k8s.io/v1beta1",
        "kind": "Kustomization",
        "resources": [f"../../cluster/{directory}"],
        "images": [
            {"name": API_IMAGE, "digest": DIGEST},
            {"name": CONSOLE_IMAGE, "digest": DIGEST},
        ],
        "patches": [
            {
                "target": {"kind": "(Deployment|CronJob|Job)"},
                "patch": json.dumps(
                    [{"op": "add", "path": "/metadata/annotations/fabric.chuggy.dev~1source-commit", "value": COMMIT}]
                ),
            }
        ],
    }
    if directory == "chuggy-migrate":
        overlay["patches"].append(
            {
                "target": {"kind": "Job"},
                "patch": json.dumps([{"op": "replace", "path": "/metadata/name", "value": MIGRATE_JOB}]),
            }
        )
    return overlay


def merged(overlay, spec):
    """OVERLAY with the layer's `images` and `patches` merged in as Flux does."""
    images = [dict(image) for image in overlay.get("images") or []]
    for image in spec.get("images") or []:
        found = next((existing for existing in images if existing["name"] == image["name"]), None)
        if found is None:
            images.append(dict(image))
            continue
        if image.get("newName"):
            found["newName"] = image["newName"]
        if image.get("newTag") or image.get("digest"):
            found.pop("newTag", None)
            found.pop("digest", None)
            for field in ("newTag", "digest"):
                if image.get(field):
                    found[field] = image[field]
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
    if source != RELEASE:
        raise Unrenderable(f"layer {layer['metadata'].get('name')} reads {source}, neither fabric nor chuggy-release")
    directory = path.removeprefix("./release/")
    if path != f"./release/{directory}" or directory not in RELEASE_DIRECTORIES:
        raise Unrenderable(f"layer {layer['metadata'].get('name')} applies {path}, not a release directory")
    with tempfile.TemporaryDirectory() as artifact:
        os.symlink(Path(root, "cluster").resolve(), Path(artifact, "cluster"))
        Path(artifact, "release", directory).mkdir(parents=True)
        Path(artifact, "release", directory, "kustomization.yaml").write_text(
            json.dumps(merged(publish_overlay(directory), spec))
        )
        return kustomize(Path(artifact, "release", directory))

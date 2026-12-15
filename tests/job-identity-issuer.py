#!/usr/bin/env python3
"""Refuse an AKS render on which the worker plane would not start as the job
identity issuer, or would not be reached at its address, and a gtr render that
names it at all, read off `kubectl kustomize` output and never off the files.

    job-identity-issuer.py <repository root>

THE TWO VARIABLES ARE READ AS CHUGGY READS THEM, because the plane refuses to
start on either one breaking a rule, and the plane it would have replaced keeps
serving while the layer waits. kasofsk/chuggy's `deploy/rig/images/README.md`
states them and `src/interpreter/jobIdentityIssuerSettings.ts` holds them, which
no check here can run:

- `CHUG_WORKER_PLANE_IDENTITY_ISSUER` and `CHUG_WORKER_PLANE_IDENTITY_KEY_FILES`
  are named together or not at all;
- the issuer is `https`, carries no credentials, port, query or fragment, does
  not end in `/`, has only path segments of letters, digits, `.`, `_` and `-`,
  reads back as written, and leaves room for a tenant in an issuer of at most
  255 characters;
- the key files are a JSON list of 1 to 16 paths, each 1 to 4096 long.

THE ISSUER IS https://oidc.chug.gy, AND NO OTHER. A tenant writes its issuer,
this and `/<tenant>`, into a cloud trust policy, so the address is permanent:
a change here breaks every trust policy that names it.

EACH KEY FILE IS A FILE ITS POD HAS, OF `chuggy-identity-keys`. The plane reads
each once as it starts and refuses to start on one it cannot read, so a path no
mount serves is a plane that never comes ready. It is where the one read-only
mount standing over it puts one key of that Secret, its mode one the
container's user reads, and each names a different key `key-<n>` of it, in
whatever order the README's rotation has them.

THE ADDRESS REACHES THE PLANE, AND ONLY ITS TWO DOCUMENTS REACH IT FROM
OUTSIDE. An Ingress serves the issuer's host at every path to the plane's
Service, the port its container listens on: Ingress paths are prefixes, and a
tenant comes before the document. So the tunnel narrows it: its rules for the
host pass a tenant's `/.well-known/openid-configuration` and `/jwks` to Traefik
and answer every other path 404, each expression read as cloudflared reads it,
anywhere in the request's path without its query. tests/aks-entry-point.py
holds those rules' shape beside every other host's.

gtr's RENDER NAMES NONE OF IT: neither variable, nor the Secret, nor the host.
gtr holds no key, so a plane there told to sign would never start.

WHAT THIS CANNOT SEE: that the vault holds a key the plane can sign with; that
the release running reads the variables, which one from before chuggy's issuer
ignores; that DNS routes the host to the tunnel; and what Cloudflare's zone
puts in front of it (README.md, "The job identity issuer").
"""

import importlib.util
import json
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
CONTROL = "chuggy"
PLANE = "chuggy-worker-plane"
ISSUER_VARIABLE = "CHUG_WORKER_PLANE_IDENTITY_ISSUER"
KEY_FILES_VARIABLE = "CHUG_WORKER_PLANE_IDENTITY_KEY_FILES"
ISSUER = "https://oidc.chug.gy"
HOST = "oidc.chug.gy"
SECRET = "chuggy-identity-keys"
TRAEFIK = "http://traefik.kube-system.svc.cluster.local:80"
# The directories gtr's Flux applies, its Flux Kustomizations among them,
# whose patches are strings this reads as well.
GTR = ["flux", "apps", "build-system", "chug-gy", "chuggy", "chuggy-migrate", "headlamp", "track-record"]

# chuggy's rules.
ISSUER_CHARS_MAX = 255
KEY_FILES_MAX = 16
KEY_FILE_CHARS_MAX = 4_096
SAFE_NAME = re.compile(r"[A-Za-z0-9._-]+")
# What a Secret volume's files are when it names no mode.
DEFAULT_MODE = 0o644

# What the tunnel passes and refuses, for any tenant chuggy accepts.
PASSED = [
    "/vteng/.well-known/openid-configuration",
    "/vteng/jwks",
    "/a.b_c-9/jwks",
]
REFUSED = [
    "/",
    "/jwks",
    "/.well-known/openid-configuration",
    "/vteng",
    "/vteng/",
    "/vteng/jwks/",
    "/vteng/jwksx",
    "/vteng/x/jwks",
    "/vteng/.well-known/openid-configurationx",
    "/vteng/.well-knownXopenid-configuration",
    "/health/live",
    "/health/ready",
    "/v1/attempts",
    "/v1/vteng/jwks",
    "/x/vteng/jwks",
]

failures = []


def refuse(message):
    failures.append(message)


def kustomize(path):
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        refuse(f"{path} does not render: {result.stderr.strip()}")
        return []
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(key)
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def chars(text):
    """A string's length as JavaScript counts it, which is in UTF-16 units."""
    return len(text.encode("utf-16-le")) // 2


def issuer_refusal(text):
    """Why chuggy refuses TEXT as an issuer base URL, or None."""
    try:
        url = urllib.parse.urlsplit(text)
        port = url.port
    except ValueError:
        return "is not a URL"
    if url.scheme != "https" or not url.hostname:
        return "is not https"
    if url.username is not None or url.password is not None:
        return "carries credentials"
    if port is not None or url.netloc.endswith(":"):
        return "carries a port"
    if "?" in text:
        return "carries a query"
    if "#" in text:
        return "carries a fragment"
    if text.endswith("/"):
        return "ends in a slash"
    path = "" if url.path in ("", "/") else url.path
    if any(not SAFE_NAME.fullmatch(segment) for segment in path.split("/")[1:]):
        return "has a path segment that is not letters, digits, '.', '_' and '-'"
    if f"https://{url.hostname}{path}" != text:
        return "is not written as it reads back"
    if chars(f"{text}/t") > ISSUER_CHARS_MAX:
        return "leaves no room for a tenant in an issuer"
    return None


def literal(container, variable):
    found = [entry for entry in container.get("env") or [] if entry.get("name") == variable]
    if len(found) != 1:
        refuse(f"{PLANE} is given {variable} {len(found)} times, wanted once")
        return None
    value = found[0].get("value")
    if not isinstance(value, str):
        refuse(f"{PLANE} takes {variable} from somewhere other than a literal, so this cannot read it")
        return None
    return value


def key_file(pod, container, path):
    """The Secret and key the plane's container has at PATH, held to what makes
    it a file the plane reads."""
    if not path.startswith("/"):
        refuse(f"{KEY_FILES_VARIABLE} names {path!r}, which is not an absolute path")
        return None
    mounts = [
        mount
        for mount in container.get("volumeMounts") or []
        if path == mount["mountPath"].rstrip("/") or path.startswith(mount["mountPath"].rstrip("/") + "/")
    ]
    if len(mounts) != 1:
        refuse(f"{len(mounts)} of {PLANE}'s volume mounts stand over {path}, wanted one")
        return None
    (mount,) = mounts
    if not mount.get("readOnly"):
        refuse(f"{PLANE} mounts {mount['mountPath']}, which holds a signing key, writable")
    if "subPath" in mount or "subPathExpr" in mount:
        refuse(f"{PLANE} mounts {mount['mountPath']} by a subPath")
    volumes = [volume for volume in pod.get("volumes") or [] if volume.get("name") == mount["name"]]
    if len(volumes) != 1 or "secret" not in volumes[0]:
        refuse(f"{PLANE} reads {path} from the volume {mount['name']}, which is not one Secret")
        return None
    secret = volumes[0]["secret"]
    rest = path[len(mount["mountPath"].rstrip("/")) + 1:]
    items = secret.get("items", [{"key": rest, "path": rest}] if rest and "/" not in rest else [])
    found = [item for item in items if item.get("path") == rest]
    if len(found) != 1:
        refuse(f"{PLANE} is told to read {path}, and {len(found)} keys of {secret.get('secretName')} are put there")
        return None
    (item,) = found
    mode = item.get("mode", secret.get("defaultMode", DEFAULT_MODE))
    security = pod.get("securityContext") or {}
    user = (container.get("securityContext") or {}).get("runAsUser", security.get("runAsUser"))
    if not (mode & 0o004 or ("fsGroup" in security and mode & 0o040) or user == 0):
        refuse(f"{PLANE} is given {path} with the mode {mode:04o}, which its user {user} does not read")
    return secret.get("secretName"), item.get("key")


# --- AKS --------------------------------------------------------------------

_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

layers = [
    document
    for document in yaml.safe_load_all((ROOT / "cluster" / "aks" / "flux" / "chuggy.yaml").read_text())
    if document and document.get("kind") == "Kustomization" and document["metadata"]["name"] == CONTROL
]
documents = []
if len(layers) != 1:
    refuse(f"cluster/aks/flux/chuggy.yaml declares {len(layers)} layers {CONTROL}, wanted one")
else:
    try:
        documents = release_layer.render(ROOT, layers[0])
    except release_layer.Unrenderable as error:
        refuse(str(error))

planes = [
    document
    for document in documents
    if document.get("kind") == "Deployment"
    and document["metadata"]["name"] == PLANE
    and document["metadata"].get("namespace") == CONTROL
]
if len(planes) != 1:
    refuse(f"AKS's {CONTROL} layer renders {len(planes)} Deployments {CONTROL}/{PLANE}, wanted one")
else:
    pod = planes[0]["spec"]["template"]["spec"]
    containers = pod.get("containers") or []
    if len(containers) != 1:
        refuse(f"{PLANE} declares {len(containers)} containers, wanted one")
    else:
        (container,) = containers
        issuer = literal(container, ISSUER_VARIABLE)
        if issuer is not None:
            why = issuer_refusal(issuer)
            if why:
                refuse(f"{ISSUER_VARIABLE} {why}: {issuer!r}")
            if issuer != ISSUER:
                refuse(f"{ISSUER_VARIABLE} is {issuer!r}, and the issuer tenants trust is {ISSUER}")
        encoded = literal(container, KEY_FILES_VARIABLE)
        if encoded is not None:
            try:
                files = json.loads(encoded)
            except ValueError as error:
                refuse(f"{KEY_FILES_VARIABLE} is not JSON: {error}")
                files = []
            if (
                not isinstance(files, list)
                or not 1 <= len(files) <= KEY_FILES_MAX
                or not all(isinstance(f, str) and 1 <= chars(f) <= KEY_FILE_CHARS_MAX for f in files)
            ):
                refuse(f"{KEY_FILES_VARIABLE} is not a JSON list of 1 to {KEY_FILES_MAX} file paths: {encoded!r}")
                files = []
            keys = [key_file(pod, container, path) for path in files]
            for found in keys:
                if found is not None and (found[0] != SECRET or not re.fullmatch(r"key-[1-9][0-9]*", found[1] or "")):
                    refuse(f"{KEY_FILES_VARIABLE} names {found[0]}/{found[1]}, not a key `key-<n>` of {SECRET}")
            if len(set(keys)) != len(keys):
                refuse(f"{KEY_FILES_VARIABLE} names one key twice: {keys}")

        ports = {
            port.get("name"): port.get("containerPort") for port in container.get("ports") or []
        }

        # The Ingress serving the issuer's host sends every path of it to the
        # plane's Service, at the port the plane listens on.
        services = {
            d["metadata"]["name"]: d for d in documents if d.get("kind") == "Service" and d["metadata"].get("namespace") == CONTROL
        }
        served = [
            (ingress["metadata"]["name"], rule)
            for ingress in documents
            if ingress.get("kind") == "Ingress"
            for rule in (ingress.get("spec") or {}).get("rules") or []
            if rule.get("host") == HOST
        ]
        if len(served) != 1:
            refuse(f"{len(served)} Ingress rules of AKS's {CONTROL} layer serve {HOST}, wanted one")
        else:
            paths = ((served[0][1].get("http") or {}).get("paths")) or []
            backend = ((paths[0].get("backend") or {}).get("service") or {}) if len(paths) == 1 else {}
            service = services.get(backend.get("name")) or {}
            port = next(
                (p for p in (service.get("spec") or {}).get("ports") or [] if p.get("port") == (backend.get("port") or {}).get("number")),
                {},
            )
            target = port.get("targetPort")
            if (
                len(paths) != 1
                or (paths[0].get("path"), paths[0].get("pathType")) != ("/", "Prefix")
                or backend.get("name") != PLANE
                or (service.get("spec") or {}).get("selector") != planes[0]["spec"]["selector"]["matchLabels"]
                or ports.get(target, target) not in ports.values()
            ):
                refuse(f"Ingress {served[0][0]} does not send every path of {HOST} to {PLANE}'s port")

aks_strings = [text for document in documents for text in strings(document)]
if not any(HOST in text for text in aks_strings):
    refuse(f"AKS's {CONTROL} layer does not name {HOST}")

# The tunnel passes a tenant's two documents and answers the rest 404, each
# path read as cloudflared reads it: an unanchored search of the path.
tunnel = [
    yaml.safe_load(d["data"]["config.yaml"])
    for d in kustomize(ROOT / "cluster" / "aks" / "tunnel")
    if d.get("kind") == "ConfigMap" and "config.yaml" in (d.get("data") or {})
]
rules = [rule for rule in (tunnel[0].get("ingress") or []) if rule.get("hostname") == HOST] if len(tunnel) == 1 else []
if not rules or rules[-1] != {"hostname": HOST, "service": "http_status:404"}:
    refuse(f"the tunnel does not answer the rest of {HOST} 404")
else:
    passing = rules[:-1]
    for rule in passing:
        if rule.get("service") != TRAEFIK or "originRequest" in rule or not isinstance(rule.get("path"), str):
            refuse(f"the tunnel routes {HOST} otherwise than a path to Traefik as itself: {rule}")
            passing = []

    def passed(path):
        return any(re.search(rule["path"], path) for rule in passing)

    for path in PASSED:
        if not passed(path):
            refuse(f"the tunnel does not pass {HOST}{path}")
    for path in REFUSED:
        if passed(path):
            refuse(f"the tunnel passes {HOST}{path}, which is not a tenant's discovery document or key set")

# --- gtr --------------------------------------------------------------------

for directory in GTR:
    for document in kustomize(ROOT / "cluster" / directory):
        for text in strings(document):
            for name in (ISSUER_VARIABLE, KEY_FILES_VARIABLE, SECRET, HOST):
                if name in text:
                    kind = document.get("kind")
                    refuse(f"gtr's {directory} renders {kind} {document['metadata'].get('name')} naming {name}")

if failures:
    for failure in failures:
        print(f"job-identity-issuer: {failure}", file=sys.stderr)
    sys.exit(1)

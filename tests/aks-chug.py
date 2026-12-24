#!/usr/bin/env python3
"""Refuse an orchestrator workload that reads its configuration from anywhere
but its Secret, that could run its effects twice or drop its API's requests
in a deploy, or that could reach what its pods must not, read off what
`kubectl kustomize` renders from the layers cluster/aks/chug/, chug-migrate/,
chug-effects/ and chug-api/ and from cluster/aks/flux/, with
cluster/aks/secrets/chug.yaml and infra/azure/chug.tf.

    aks-chug.py <repository root> <helm>

ITS LAYERS, IN ORDER. `chug-migrate` waits on `chug`, `chug-effects` on
`chug-migrate` and `chug-api` on `chug-effects`; each of the three waits for
what it applies, for 30, 20 and 15 minutes, and tries again after one. `chug`
does not wait: its claim binds only when a pod of a later layer mounts it. Each
applies its directory of the newest release, `chug-release`'s. Only the
Job's layer is `force`d. `chug-effects` alone is patched, in its
replicas, to 0 or 1.

WHAT A RELEASE IS MADE FROM is what is rendered here: this repository's
manifests. That a release runs them, all at the one digest its build made, is
tests/aks-chug-release.py's.

ONE IMAGE, chug/server, at one full commit, which the release writes over: every
container's and init container's, in every layer, is
${REGISTRY_LOGIN_SERVER}/chug/server:<40 hex digits>, and all the same.

THEIR CONFIGURATION IS THEIR SECRET'S, READ-ONLY. Each pod's one Secret
volume, but for the effects' key below, is `chug-server`, of which it mounts one key as server.json: `chug-api` the key `api.json`, `chug-effects` and `chug-migrate`
the key `effects.json`. Every container mounts it read-only at /etc/chug, and
none reads a Secret by env. That Secret is the ClusterExternalSecret
`chug-server`'s, of the vault's `chug-server-config`, into `chug` alone; its
template, run in helm, writes `api.json` with `effects` false and `effects.json`
without `effects`, and both otherwise the vault's. chug.tf declares that vault
secret and leaves it out of `chug_reads`, so the server's identity does not
read it.

THE EFFECTS' EVENTS. `chug-effects` alone mounts `chug-events-key`, read-only at
/etc/chug-events, and optional, so the process starts without it. One
NetworkPolicy, on its pods alone, reaches the identity service's pods at 8080,
and no other names a pod outside the resolver's.

THEIR IDENTITY, AND NO API TOKEN. Each pod runs as the ServiceAccount `chug`,
annotated with CHUG_CLIENT_ID, and is labelled for workload identity, and
neither a pod nor an account mounts an API token.

HOW EACH IS REPLACED. `chug-effects` is one replica, by Recreate; `chug-api`
rolls, one more and none unavailable, and sleeps before it stops. Each is
given its own time to stop and probed at /healthz. The Job `chug-migrate`
runs `migrate --config`, and the two Deployments `serve --config`. The layer
`chug` runs nothing.

ITS DATA ON A RETAINED ZRS DISK. The claim `chug-data` is ReadWriteOnce, of
managed-csi-zrs-retain, mounted at /var/lib/chuggy by `chug-effects`, and by
neither of the others, whose directory is their pod's own. Flux prunes neither the claim nor the namespace.

NO METADATA. No NetworkPolicy admits 169.254.0.0/16 or 168.63.129.16.

ITS RELEASES ARE THE BUILD'S. The one object outside `chug` is the layer
`chug`'s OCIRepository flux-system/chug-release, of chug/release in the shared
registry, at its highest version. Each other layer's kustomization is its one
manifest and nothing else, since that file is all a release carries of it.

NOTHING OF app.chug.gy. Nothing rendered names it.

ITS HOST. The one Ingress serves chug.chug.gy, once, every path of it to the
Service `chug`'s port `http`, and nothing else. The one Service selects
`chug-api`'s pods, and no other layer's. That it asks the door first is tests/aks-door.py's.

Each rule on the layers, the Secret and the host is run over broken copies
too, each of which it must refuse.

WHAT THIS CANNOT SEE: that the image's commit has been built, that the vault
secret holds a configuration the server accepts, that the server starts, and
that a roll drops no request.
"""

import copy
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT, HELM = Path(sys.argv[1]).resolve(), sys.argv[2]
AKS = ROOT / "cluster" / "aks"
NAMESPACE = "chug"
SECRET = "chug-server"
VAULT_SECRET = "chug-server-config"
CONFIG = "/etc/chug/server.json"
IMAGE = re.compile(r"^\$\{REGISTRY_LOGIN_SERVER\}/chug/server:[0-9a-f]{40}$")
CONFIG_MOUNT = {"name": "config", "mountPath": "/etc/chug", "readOnly": True}
EVENTS_MOUNT = {"name": "events-key", "mountPath": "/etc/chug-events", "readOnly": True}
EVENTS_KEY = {
    "secret": {
        "secretName": "chug-events-key", "optional": True, "defaultMode": 0o444,
        "items": [{"key": "key.json", "path": "key.json"}],
    }
}
EVENTS_EGRESS = {
    "podSelector": {"matchLabels": {"app": "chug-effects"}},
    "policyTypes": ["Egress"],
    "egress": [{
        "to": [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "identity"}},
            "podSelector": {"matchLabels": {"app": "identity"}},
        }],
        "ports": [{"protocol": "TCP", "port": 8080}],
    }],
}
RESOLVER = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
}
DATA = "/var/lib/chuggy"
CLAIM = {"persistentVolumeClaim": {"claimName": "chug-data"}}
SCRATCH = {"emptyDir": {}}
SERVE, MIGRATE = ["serve", "--config", CONFIG], ["migrate", "--config", CONFIG]
RECREATE = {"type": "Recreate"}
ROLLING = {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}}
POD_SECURITY = {
    "runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000, "fsGroup": 1000,
    "seccompProfile": {"type": "RuntimeDefault"},
}
# Deployment: how long its pod is given to stop.
GRACE = {"chug-effects": 300, "chug-api": 120}
# Layer: its kind, strategy, init containers and containers by name and
# arguments, key of the Secret, and data volume.
WORKLOADS = {
    "chug-migrate": ("Job", None, [], [("migrate", MIGRATE)], "effects.json", SCRATCH),
    "chug-effects": ("Deployment", RECREATE, [], [("chug-effects", SERVE)], "effects.json", CLAIM),
    "chug-api": ("Deployment", ROLLING, [], [("chug-api", SERVE)], "api.json", SCRATCH),
}
# Layer: what it waits on, and for how long it waits for what it applies.
ORDER = {
    "chug-migrate": ("chug", "30m"),
    "chug-effects": ("chug-migrate", "20m"),
    "chug-api": ("chug-effects", "15m"),
}
RELEASE = {
    "apiVersion": "source.toolkit.fluxcd.io/v1",
    "kind": "OCIRepository",
    "metadata": {"name": "chug-release", "namespace": "flux-system"},
    "spec": {
        "interval": "1m",
        "url": "oci://${REGISTRY_LOGIN_SERVER}/chug/release",
        "provider": "azure",
        "ref": {"semver": "*"},
    },
}
UNPRUNED = {"kustomize.toolkit.fluxcd.io/prune": "disabled"}
HOST = "chug.chug.gy"
METADATA = (ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("168.63.129.16/32"))

failures = []


def refuse(message):
    failures.append(message)


def render(directory):
    rendered = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(AKS / directory)],
        capture_output=True,
        text=True,
    )
    if rendered.returncode != 0:
        print(f"cluster/aks/{directory} does not render: {rendered.stderr.strip()}", file=sys.stderr)
        raise SystemExit(1)
    return [d for d in yaml.safe_load_all(rendered.stdout) if d]


def name(document):
    return f"{document['kind']} {document['metadata'].get('namespace')}/{document['metadata']['name']}"


class View:
    """The four layers' documents, Flux's objects and the Secret's mapping."""

    def __init__(self):
        self.rendered = {layer: render(layer) for layer in ("chug", *WORKLOADS)}
        self.kustomizations = {
            layer: yaml.safe_load((AKS / layer / "kustomization.yaml").read_text()) for layer in WORKLOADS
        }
        self.flux = {d["metadata"]["name"]: d["spec"] for d in render("flux") if d["kind"] == "Kustomization"}
        self.external = next(
            (
                d["spec"]
                for d in yaml.safe_load_all((AKS / "secrets" / "chug.yaml").read_text())
                if d and d.get("kind") == "ClusterExternalSecret" and d["metadata"]["name"] == SECRET
            ),
            {},
        )

    def of(self, kind):
        return [d for documents in self.rendered.values() for d in documents if d["kind"] == kind]

    def workload(self, layer):
        kind = WORKLOADS[layer][0]
        return next(d for d in self.rendered[layer] if d["kind"] == kind and d["metadata"]["name"] == layer)

    def pod(self, layer):
        return self.workload(layer)["spec"]["template"]["spec"]


def check_documents(view):
    out = []
    for layer, documents in view.rendered.items():
        for document in documents:
            if document["kind"] == "Namespace":
                if document["metadata"]["name"] != NAMESPACE:
                    out.append(f"{layer} makes the namespace {document['metadata']['name']}, not {NAMESPACE} alone")
            elif document["metadata"].get("namespace") != NAMESPACE and not (layer == "chug" and document == RELEASE):
                out.append(f"{layer} renders {name(document)}, outside {NAMESPACE}")
        held = documents if layer != "chug" else [
            d for d in documents if d["kind"] in ("Deployment", "Job", "CronJob", "StatefulSet", "DaemonSet", "Pod")
        ]
        wanted = [] if layer == "chug" else [(WORKLOADS[layer][0], layer)]
        if [(d["kind"], d["metadata"]["name"]) for d in held] != wanted:
            out.append(f"{layer} renders {[name(d) for d in held]}, not {wanted}")
        if "app.chug.gy" in json.dumps(documents):
            out.append(f"{layer} names app.chug.gy")
    if RELEASE not in view.rendered["chug"]:
        out.append(f"chug does not render {name(RELEASE)} as {RELEASE['spec']}")
    for layer, held in view.kustomizations.items():
        wanted = {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization", "resources": [f"{layer}.yaml"]}
        if held != wanted:
            out.append(f"{layer}'s kustomization is {held}, not {wanted}: a release carries that file alone")
    return out


def check_order(view):
    out = []
    if (view.flux.get("chug") or {}).get("wait") is not False:
        out.append("the layer chug waits for its claim, whose first pod is a layer's that waits on it")
    for layer, (before, timeout) in ORDER.items():
        spec = view.flux.get(layer) or {}
        if spec.get("dependsOn") != [{"name": before}]:
            out.append(f"the layer {layer} waits on {spec.get('dependsOn')}, not {before} alone")
        held = {
            "path": f"./{layer}",
            "sourceRef": {"kind": "OCIRepository", "name": "chug-release"},
            "prune": True,
            "wait": True,
            "timeout": timeout,
            "retryInterval": "1m",
            "postBuild": {"substituteFrom": [{"kind": "ConfigMap", "name": "azure-settings"}]},
        }
        for key, value in held.items():
            if spec.get(key) != value:
                out.append(f"the layer {layer} has {key} {spec.get(key)}, not {value}")
        if bool(spec.get("force")) != (layer == "chug-migrate"):
            out.append(f"the layer {layer} has force {spec.get('force')}: the Job's alone is made again on a change")
        if spec.get("suspend"):
            out.append(f"the layer {layer} is suspended")
        patches = spec.get("patches") or []
        if layer != "chug-effects":
            if patches:
                out.append(f"the layer {layer} is patched")
            continue
        operations = [yaml.safe_load(p.get("patch", "")) for p in patches]
        if (
            [p.get("target") for p in patches] != [{"kind": "Deployment", "name": layer}]
            or operations not in [[[{"op": "replace", "path": "/spec/replicas", "value": n}]] for n in (0, 1)]
        ):
            out.append(f"the layer {layer} is patched by {patches}, not in its replicas alone, to 0 or 1")
    return out


def check_workloads(view):
    out, images = [], set()
    for layer, (kind, strategy, inits, containers, key, data) in WORKLOADS.items():
        spec = view.workload(layer)["spec"]
        template, pod = spec["template"], spec["template"]["spec"]
        everyone = pod.get("initContainers", []) + pod.get("containers", [])
        if kind == "Deployment" and (spec.get("replicas") != 1 or spec.get("strategy") != strategy):
            out.append(f"{layer} runs {spec.get('replicas')} replicas by {spec.get('strategy')}, not one by {strategy}")
        for held, wanted in ((pod.get("initContainers", []), inits), (pod.get("containers", []), containers)):
            if [(c["name"], c.get("args")) for c in held] != wanted:
                out.append(f"{layer} runs {[(c['name'], c.get('args')) for c in held]}, not {wanted}")
        images |= {c.get("image") for c in everyone}

        volumes = {v["name"]: {k: x for k, x in v.items() if k != "name"} for v in pod.get("volumes", [])}
        config = {"secret": {"secretName": SECRET, "defaultMode": 0o444, "items": [{"key": key, "path": "server.json"}]}}
        secrets = {n: v for n, v in volumes.items() if "secret" in v or "projected" in v}
        wanted = {"config": config, **({"events-key": EVENTS_KEY} if layer == "chug-effects" else {})}
        if secrets != wanted:
            out.append(f"{layer}'s Secret volumes are {secrets}, not {wanted} alone")
        if volumes.get("data") != data or [
            n for n, v in volumes.items() if "persistentVolumeClaim" in v
        ] != (["data"] if data == CLAIM else []):
            out.append(f"{layer}'s data is {volumes.get('data')}, not {data}")
        for container in everyone:
            where = f"{layer}'s container {container['name']}"
            mounts = container.get("volumeMounts", [])
            if "command" in container:
                out.append(f"{where} replaces the image's entrypoint")
            if [m for m in mounts if m["name"] == "config"] != [CONFIG_MOUNT]:
                out.append(f"{where} does not mount the configuration read-only at /etc/chug alone")
            if [m for m in mounts if m["name"] == "events-key"] != ([EVENTS_MOUNT] if layer == "chug-effects" else []):
                out.append(f"{where} does not mount the events' key as the effects alone do, read-only")
            if [m["mountPath"] for m in mounts if m["name"] == "data"] != [DATA]:
                out.append(f"{where} does not mount its data at {DATA}")
            if any("valueFrom" in e for e in container.get("env", [])) or container.get("envFrom"):
                out.append(f"{where} reads its environment from elsewhere: a Secret is its file alone")
            security = container.get("securityContext") or {}
            if (
                security.get("readOnlyRootFilesystem") is not True
                or security.get("allowPrivilegeEscalation") is not False
                or security.get("capabilities") != {"drop": ["ALL"]}
            ):
                out.append(f"{where} runs with {security}: a writable root, an escalation or a capability")

        if kind == "Deployment":
            if pod.get("terminationGracePeriodSeconds") != GRACE[layer]:
                out.append(f"{layer} is given {pod.get('terminationGracePeriodSeconds')} seconds to stop, not {GRACE[layer]}")
            ports = pod["containers"][0].get("ports")
            if ports != [{"name": "http", "containerPort": 48080}]:
                out.append(f"{layer} declares the ports {ports}, not http at 48080, which the NetworkPolicy admits")
            for probe in ("startupProbe", "readinessProbe", "livenessProbe"):
                asked = (pod["containers"][0].get(probe) or {}).get("httpGet")
                if asked != {"path": "/healthz", "port": "http"}:
                    out.append(f"{layer}'s {probe} asks {asked}, not /healthz")
        if pod.get("securityContext") != POD_SECURITY:
            out.append(f"{layer}'s pod runs with {pod.get('securityContext')}, not {POD_SECURITY}")
        if pod.get("serviceAccountName") != "chug":
            out.append(f"{layer} runs as {pod.get('serviceAccountName')}, not the ServiceAccount chug")
        if (template["metadata"].get("labels") or {}).get("azure.workload.identity/use") != "true":
            out.append(f"{layer}'s pod is not labelled for workload identity")
        if pod.get("automountServiceAccountToken") is not False:
            out.append(f"{layer}'s pod mounts an API token")
    if len(images) != 1 or not all(IMAGE.match(i or "") for i in images):
        out.append(f"the manifests name the images {sorted(map(str, images))}, not one chug/server at a full commit")
    if not (view.pod("chug-api")["containers"][0].get("lifecycle") or {}).get("preStop"):
        out.append("chug-api stops at once, while Traefik still sends it requests")
    accounts = {d["metadata"]["name"]: d for d in view.of("ServiceAccount")}
    account = accounts.get("chug") or {}
    if (account.get("metadata") or {}).get("annotations") != {"azure.workload.identity/client-id": "${CHUG_CLIENT_ID}"}:
        out.append("the ServiceAccount chug is not annotated with CHUG_CLIENT_ID alone")
    if any(a.get("automountServiceAccountToken") is not False for a in accounts.values()):
        out.append("a ServiceAccount in the layer mounts an API token")
    return out


def check_data(view):
    out = []
    claims = {d["metadata"]["name"]: d for d in view.of("PersistentVolumeClaim")}
    claim = (claims.get("chug-data") or {}).get("spec") or {}
    if (list(claims), claim.get("storageClassName"), claim.get("accessModes")) != (
        ["chug-data"], "managed-csi-zrs-retain", ["ReadWriteOnce"]
    ):
        out.append(f"the layers' claims are {claims}, not chug-data alone, ReadWriteOnce, of managed-csi-zrs-retain")
    for document in view.of("Namespace") + list(claims.values()):
        if not UNPRUNED.items() <= (document["metadata"].get("annotations") or {}).items():
            out.append(f"Flux prunes {document['kind']} {document['metadata']['name']} when its manifest goes")
    return out


# --- the Secret, and its template run -----------------------------------------

# What a template that drops, renames or reorders would lose: `effects` as the
# vault holds it, a null, a false, an empty list, and text a quote or a brace
# ends.
SAMPLES = [
    {
        "effects": effects,
        "listen": {"host": "0.0.0.0", "port": 48080},
        "forge": {"plainGit": False, "directory": "/var/lib/chuggy/forge"},
        "issuers": [{"issuer": "https://issuer.invalid/a?b=<c>&d", "audience": ["one", "two"]}],
        "projects": [],
        "nothing": None,
        "text": "a \"quote\", a {{ brace }} and a \\ backslash\nand é",
    }
    for effects in (False, True)
] + [{"listen": {"port": 1}}]


def helm(texts, sample):
    with tempfile.TemporaryDirectory() as work:
        chart = Path(work, "chart")
        (chart / "templates").mkdir(parents=True)
        (chart / "Chart.yaml").write_text("apiVersion: v2\nname: chug-server\nversion: 0.0.1\n")
        # External Secrets gives a template the mapped keys as `.`; here they
        # are a dict.
        for number, text in enumerate(texts):
            (chart / "templates" / f"{number}.txt").write_text(
                '{{- with dict "config" .Values.config -}}' + text + "{{- end -}}"
            )
        Path(work, "config.json").write_text(sample)
        env = {"PATH": os.environ.get("PATH", ""), "HOME": work}
        env |= {f"HELM_{v}_HOME": str(Path(work, v)) for v in ("CACHE", "CONFIG", "DATA")}
        result = subprocess.run(
            [HELM, "template", "chug", str(chart), "--set-file", f"config={work}/config.json"],
            capture_output=True, text=True, env=env,
        )
    if result.returncode != 0:
        return None
    parts = re.split(r"^---\n# Source: chug-server/templates/(\d+)\.txt\n", result.stdout, flags=re.M)
    return {int(n): text for n, text in zip(parts[1::2], parts[2::2])}


def check_secret(view):
    out = []
    external = view.external.get("externalSecretSpec") or {}
    target = external.get("target") or {}
    template = target.get("template") or {}
    if (
        target.get("name") != SECRET
        or external.get("data") != [{"secretKey": "config", "remoteRef": {"key": VAULT_SECRET}}]
        or view.external.get("namespaceSelectors") != [{"matchLabels": {"kubernetes.io/metadata.name": NAMESPACE}}]
    ):
        out.append(f"cluster/aks/secrets/chug.yaml does not map {VAULT_SECRET} alone into {SECRET}, in {NAMESPACE} alone")
    texts = template.get("data") or {}
    if (template.get("engineVersion"), template.get("mergePolicy"), sorted(texts)) != (
        "v2", "Merge", ["api.json", "effects.json"]
    ):
        out.append(f"{SECRET}'s template does not add api.json and effects.json alone to the key it maps")
        return out
    for sample in SAMPLES:
        written = helm([texts["api.json"], texts["effects.json"]], json.dumps(sample))
        rest = {k: v for k, v in sample.items() if k != "effects"}
        for number, key, wanted in ((0, "api.json", {**rest, "effects": False}), (1, "effects.json", rest)):
            try:
                found = json.loads((written or {})[number])
            except (KeyError, ValueError) as error:
                out.append(f"{SECRET}'s template writes no JSON into {key}: {error!r}")
                continue
            if found != wanted:
                out.append(f"{SECRET}'s template writes {found} into {key} of {sample}, not {wanted}")
    if helm([texts["api.json"]], "{ not json") is not None or helm([texts["effects.json"]], "{ not json") is not None:
        out.append(f"{SECRET}'s template writes something of a value that is not JSON")
    return out


def check_grant():
    chug_tf = (ROOT / "infra" / "azure" / "chug.tf").read_text()
    secrets = re.search(r"chug_secrets = toset\(\[(.*?)\]\)", chug_tf, re.S)
    reads = re.search(r"chug_reads\s*=\s*setsubtract\(local\.chug_secrets, \[([^\]]*)\]\)", chug_tf)
    if not secrets or f'"{VAULT_SECRET}"' not in secrets.group(1):
        refuse(f"infra/azure/chug.tf does not declare {VAULT_SECRET}")
    if not reads or f'"{VAULT_SECRET}"' not in reads.group(1):
        refuse(f"infra/azure/chug.tf does not leave {VAULT_SECRET} out of chug_reads: the server's identity would read it")


# --- egress -------------------------------------------------------------------


def check_egress(view):
    out = []
    policies = view.of("NetworkPolicy")
    for network in METADATA:
        for policy in policies:
            for rule in policy["spec"].get("egress", []):
                for peer in rule.get("to", []):
                    block = peer.get("ipBlock")
                    if not block:
                        continue
                    # Two CIDR blocks either nest or are apart, so what the
                    # block admits of the metadata range is the narrower.
                    cidr = ipaddress.ip_network(block["cidr"])
                    if not cidr.overlaps(network):
                        continue
                    admitted = network if network.subnet_of(cidr) else cidr
                    excepted = [ipaddress.ip_network(e) for e in block.get("except", [])]
                    if not any(admitted.subnet_of(e) for e in excepted):
                        out.append(f"{name(policy)} admits {network} through {block['cidr']}")
    if not any("Egress" in p["spec"].get("policyTypes", []) and p["spec"].get("podSelector") == {} for p in policies):
        out.append("no NetworkPolicy limits every pod's egress in the layers")
    reaching = [
        p["spec"] for p in policies
        if any("ipBlock" not in peer and peer != RESOLVER
               for rule in p["spec"].get("egress", []) for peer in rule.get("to") or [{}])
    ]
    if reaching != [EVENTS_EGRESS]:
        out.append(f"the NetworkPolicies reach pods by {reaching}, not {EVENTS_EGRESS} alone")
    return out


# --- its host -----------------------------------------------------------------


def check_host(view):
    """What the Ingresses serve, where it is not HOST alone, whole, to the
    Service `chug`, and what the Services select."""
    out, served = [], []
    for ingress in view.of("Ingress"):
        if "defaultBackend" in ingress["spec"]:
            served.append((None, None, None, ingress["spec"]["defaultBackend"]))
        for rule in ingress["spec"].get("rules") or []:
            for path in (rule.get("http") or {}).get("paths") or [{}]:
                served.append((rule.get("host"), path.get("path"), path.get("pathType"), path.get("backend")))
    if served != [(HOST, "/", "Prefix", {"service": {"name": "chug", "port": {"name": "http"}}})]:
        out.append(f"the Ingresses serve {served}, not {HOST} alone, whole to the Service chug")
    selected = [(d["metadata"]["name"], d["spec"].get("selector")) for d in view.of("Service")]
    if selected != [("chug", {"app": "chug-api"})]:
        out.append(f"the Services select {selected}, not chug-api alone")
    for layer in WORKLOADS:
        labels = view.workload(layer)["spec"]["template"]["metadata"].get("labels") or {}
        for service, selector in selected:
            if (selector or {}).items() <= labels.items() and layer != "chug-api":
                out.append(f"the Service {service} sends {layer}'s pods traffic")
            if layer == "chug-api" and not (selector or {}).items() <= labels.items():
                out.append(f"the Service {service} sends {layer}'s pods none")
    return out


def ingress(view):
    return view.of("Ingress")[0]


def container(view, layer):
    return view.pod(layer)["containers"][0]


def volume(view, layer, wanted):
    return next(v for v in view.pod(layer)["volumes"] if v["name"] == wanted)


def template_data(view):
    return view.external["externalSecretSpec"]["target"]["template"]["data"]


def set_volume(layer, source):
    def change(view):
        held = volume(view, layer, "data")
        held.clear()
        held.update(name="data", **source)
    return change


def set_key(layer, key):
    return lambda v: volume(v, layer, "config")["secret"]["items"][0].update(key=key)


def policy(view):
    return next(d for d in view.of("NetworkPolicy") if d["metadata"]["name"] == "chug-effects-reaches-identity")


def relabel(layer, to):
    def change(view):
        spec = view.workload(layer)["spec"]
        spec["selector"]["matchLabels"]["app"] = to
        spec["template"]["metadata"]["labels"]["app"] = to
    return change


CHECKS = [check_documents, check_order, check_workloads, check_data, check_secret, check_egress, check_host]
BACKEND = {"service": {"name": "chug", "port": {"name": "http"}}}
BROKEN = [
    ("the API's pods labelled so the Service misses them", check_host, relabel("chug-api", "chug")),
    ("the effects' pods labelled as the API's", check_host, relabel("chug-effects", "chug-api")),
    ("the server back in the layer chug", check_documents,
     lambda v: v.rendered["chug"].append(copy.deepcopy(v.workload("chug-api")))),
    ("another registry's releases", check_documents,
     lambda v: next(d for d in v.of("OCIRepository"))["spec"].update(url="oci://ghcr.io/chug/release")),
    ("no source of releases", check_documents,
     lambda v: v.rendered["chug"].remove(next(d for d in v.of("OCIRepository")))),
    ("a manifest a release would not carry", check_documents,
     lambda v: v.kustomizations["chug-api"]["resources"].append("more.yaml")),
    ("the API with no readiness probe", check_workloads, lambda v: container(v, "chug-api").pop("readinessProbe")),
    ("the API given the default time to stop", check_workloads,
     lambda v: v.pod("chug-api").pop("terminationGracePeriodSeconds")),
    ("the effects given the default time to stop", check_workloads,
     lambda v: v.pod("chug-effects").pop("terminationGracePeriodSeconds")),
    ("the claim read by the Job, beside its data", check_workloads,
     lambda v: v.pod("chug-migrate")["volumes"].append(
         {"name": "more", "persistentVolumeClaim": {"claimName": "chug-data", "readOnly": True}})),
    ("the layer chug waiting for its claim", check_order, lambda v: v.flux["chug"].update(wait=True)),
    ("the API on another port", check_workloads,
     lambda v: container(v, "chug-api")["ports"][0].update(containerPort=8080)),
    ("a pod with no security context", check_workloads, lambda v: v.pod("chug-api").pop("securityContext")),
    ("a second Deployment beside the effects", check_documents,
     lambda v: v.rendered["chug-effects"].append(dict(copy.deepcopy(v.workload("chug-api"))))),
    ("a layer that applies this repository's", check_order,
     lambda v: v.flux["chug-api"].update(
         sourceRef={"kind": "GitRepository", "name": "fabric"}, path="./cluster/aks/chug-api")),
    ("a layer that applies another's directory", check_order,
     lambda v: v.flux["chug-api"].update(path="./chug-effects")),
    ("the effects not waiting on the migrations", check_order,
     lambda v: v.flux["chug-effects"].update(dependsOn=[{"name": "chug"}])),
    ("the API not waiting on the effects", check_order, lambda v: v.flux["chug-api"].pop("dependsOn")),
    ("the effects' layer not waiting for its pod", check_order, lambda v: v.flux["chug-effects"].update(wait=False)),
    ("a shorter wait for the migrations", check_order, lambda v: v.flux["chug-migrate"].update(timeout="3m")),
    ("a Job never made again", check_order, lambda v: v.flux["chug-migrate"].pop("force")),
    ("two effects processes, by the patch", check_order,
     lambda v: v.flux["chug-effects"]["patches"][0].update(
         patch="- {op: replace, path: /spec/replicas, value: 2}")),
    ("the effects' strategy, by the patch", check_order,
     lambda v: v.flux["chug-effects"]["patches"][0].update(
         patch="- {op: replace, path: /spec/strategy, value: {type: RollingUpdate}}")),
    ("the effects rolled", check_workloads, lambda v: v.workload("chug-effects")["spec"].update(strategy=ROLLING)),
    ("the API recreated", check_workloads, lambda v: v.workload("chug-api")["spec"].update(strategy=RECREATE)),
    ("the API rolled with one unavailable", check_workloads,
     lambda v: v.workload("chug-api")["spec"]["strategy"]["rollingUpdate"].update(maxUnavailable=1)),
    ("the API stopped at once", check_workloads, lambda v: container(v, "chug-api").pop("lifecycle")),
    ("the API with the effects' configuration", check_workloads, set_key("chug-api", "effects.json")),
    ("the effects with the API's configuration", check_workloads, set_key("chug-effects", "api.json")),
    ("the effects with the vault's configuration", check_workloads, set_key("chug-effects", "config")),
    ("the API with the events' key", check_workloads,
     lambda v: v.pod("chug-api")["volumes"].append({"name": "events-key", **EVENTS_KEY})),
    ("the effects waiting for the events' key", check_workloads,
     lambda v: volume(v, "chug-effects", "events-key")["secret"].pop("optional")),
    ("the events' key not mounted", check_workloads,
     lambda v: container(v, "chug-effects")["volumeMounts"].remove(EVENTS_MOUNT)),
    ("every pod reaching the identity service", check_egress, lambda v: policy(v)["spec"].update(podSelector={})),
    ("no way to the identity service", check_egress, lambda v: v.rendered["chug"].remove(policy(v))),
    ("the effects reaching every pod of identity", check_egress,
     lambda v: policy(v)["spec"]["egress"][0]["to"][0].pop("podSelector")),
    ("the API on the claim", check_workloads, set_volume("chug-api", CLAIM)),
    ("the Job on the claim", check_workloads, set_volume("chug-migrate", CLAIM)),
    ("the effects off the claim", check_workloads, set_volume("chug-effects", SCRATCH)),
    ("another image in one layer", check_workloads,
     lambda v: container(v, "chug-api").update(image="${REGISTRY_LOGIN_SERVER}/chug/server:" + "1" * 40)),
    ("a Job that serves", check_workloads, lambda v: container(v, "chug-migrate").update(args=SERVE)),
    ("another account", check_workloads, lambda v: v.pod("chug-effects").update(serviceAccountName="default")),
    ("an API token", check_workloads, lambda v: v.pod("chug-api").pop("automountServiceAccountToken")),
    ("no workload identity", check_workloads,
     lambda v: v.workload("chug-api")["spec"]["template"]["metadata"]["labels"].pop("azure.workload.identity/use")),
    ("a prunable claim", check_data, lambda v: v.of("PersistentVolumeClaim")[0]["metadata"].pop("annotations")),
    ("a prunable namespace", check_data, lambda v: v.of("Namespace")[0]["metadata"].pop("annotations")),
    ("the API's effects as the vault has them", check_secret,
     lambda v: template_data(v).update({"api.json": '{{ index . "config" }}'})),
    ("the effects' as the vault has them", check_secret,
     lambda v: template_data(v).update({"effects.json": '{{ index . "config" }}'})),
    ("the API's effects merged, which drops the false", check_secret,
     lambda v: template_data(v).update({"api.json":
         '{{ merge (dict "effects" false) (index . "config" | mustFromJson) | toJson }}'})),
    ("a template that takes what is not JSON", check_secret,
     lambda v: template_data(v).update({"effects.json":
         template_data(v)["effects.json"].replace("mustFromJson", "fromJson")})),
    ("a third key", check_secret, lambda v: template_data(v).update(other='{{ index . "config" }}')),
    ("a second host", check_host, lambda v: ingress(v)["spec"]["rules"].append(
        dict(ingress(v)["spec"]["rules"][0], host="next.chug.gy"))),
    ("a second Ingress", check_host, lambda v: v.rendered["chug"].append(
        dict(copy.deepcopy(ingress(v)), metadata={"name": "chug-next", "namespace": "chug"}))),
    ("no chug.chug.gy", check_host, lambda v: v.rendered["chug"].remove(ingress(v))),
    ("every other host, by a default backend", check_host,
     lambda v: ingress(v)["spec"].update(defaultBackend=BACKEND)),
    ("chug.chug.gy to another Service", check_host,
     lambda v: ingress(v)["spec"]["rules"][0]["http"]["paths"][0]["backend"]["service"].update(name="other")),
    ("traffic to the effects", check_host, lambda v: v.of("Service")[0]["spec"]["selector"].update(app="chug-effects")),
]

view = View()
for check in CHECKS:
    failures += check(view)
check_grant()
if not failures:
    for breakage, check, change in BROKEN:
        copied = copy.deepcopy(view)
        change(copied)
        if not check(copied):
            refuse(f"the broken copy `{breakage}` is not refused")

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS chug: {', '.join(WORKLOADS)}, their order, configuration, identity, data, egress and hosts, held")

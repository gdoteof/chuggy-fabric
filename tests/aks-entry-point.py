#!/usr/bin/env python3
"""Refuse an AKS entry point that does not render, or renders what AKS cannot
run, read off `kubectl kustomize` output and never off the files.

    aks-entry-point.py <repository root> <tofu output -json sample>

THE ROOT APPLIES cluster/aks/flux/, AND EVERY LAYER IN IT SUBSTITUTES FROM
`azure-settings`. cluster/aks/bootstrap.yaml's root has to name that
directory, or the layers declared there are not what the cluster runs. A
layer that does not substitute applies `${REGISTRY_LOGIN_SERVER}` as written,
an image no registry holds; one whose ConfigMap is optional applies it
substituted empty. Every layer reads `fabric`, at a directory under
cluster/aks/, and renders.

SUBSTITUTION TOUCHES WHAT IT IS MEANT TO AND NOTHING ELSE. Flux replaces
`${NAME}` with the setting, `${NAME}` it has no setting for with nothing, and
`$$` with `$`, in every string of every object a layer renders that does not
opt out with `kustomize.toolkit.fluxcd.io/substitute: disabled`. So in every
other object each `${` has to name a variable cluster/aks/settings.py
renders, and no `$$` may appear: a Grafana dashboard's `${datasource}` or a
script's `${1}` reused from cluster/apps would be emptied without an error.

THE SETTINGS ARE ONE LIST. settings.py's SETTINGS and the table in README.md
under "The AKS cluster" name the same variables from the same outputs, and the
script renders a ConfigMap of exactly those from the sample, and refuses an
output missing, sensitive or empty, and input that is not `tofu output -json`.

NOTHING RENDERED NAMES WHAT AKS DOES NOT HAVE: an image field naming
`registry.chuggy.internal`, which only k3s's registries.yaml resolves, or a
claim on `local-path` or `chuggy-retained`, which only k3s and gtr's static
volumes provide, a chart's values among the claims. That is held of every layer, and of the components tried over
directories gtr applies: ../cluster/aks/components/registry and azure-disk over
track-record, chug-gy and headlamp, and azure-disk-retained over apps, whose
claims are all retained (its one StatefulSet is PostgreSQL's, which moves to
Azure's, and is not read). The retained claims lose their volume's name, and the
static volumes are not rendered.

THE SERVICES GTR RUNS RUN HERE AS THE TICKET FOR THEM SAYS. `ory`,
`monitoring`, `headlamp`, `chug-gy`, `track-record` and `chuggy-git` claim on
`managed-csi-zrs` alone, a StandardSSD_ZRS disk bound in the zone of its first
pod. chuggy-git's pod, whose image is amd64 alone, is held to amd64. Hydra, Kratos, Keto,
the self-service UI, Prometheus, Alertmanager, Loki and Headlamp run two
replicas required one per zone, each Ory Deployment with a disruption budget.
Grafana, one replica on a disk only one node attaches, is replaced by Recreate.
Ory's generated configuration is gtr's, byte for byte, and its pods run as
`default` in `ory`, which mounts no token, and do not ask for one. Loki stores to the
container `loki` by a federated token, as the service account `loki` that
Terraform federates and annotated with LOKI_CLIENT_ID, from pods labelled for
the webhook. The spend check runs likewise as `spend-check` in `milestone`,
annotated with SPEND_CHECK_CLIENT_ID, and is given SUBSCRIPTION_ID,
LOGS_INGESTION_ENDPOINT and SPEND_CHECK_RULE_ID. Alloy
tolerates the build pools' taint. Headlamp's binding names
users as AKS's JWT authenticator does, `aks:jwt:` first, or it grants no one.

TRAEFIK AND CLOUDFLARED ARE WHERE THE MANIFESTS EXPECT THEM, AND THE TUNNEL
ROUTES WHAT AN INGRESS SERVES. Every host the tunnel names goes to Traefik and
is a host some layer's Ingress names, chug.gy's four among them, and every
other host is answered 404. Traefik is
released as `traefik` into `kube-system` with the IngressClass `traefik`,
which is what the reused Ingresses and NetworkPolicies name. cloudflared runs
at least two replicas that may not share a node, and a disruption budget keeps
one.

NO KEY HAS WHITESPACE IN IT, OR IS NOT A STRING. No field, label, annotation
or data key of any kind does, so a key that does is YAML read otherwise than
written: in a flow mapping, `{ description: An image, with no tag. }` is a
description and a key `with no tag.`, which kustomize renders and the API
server's schema refuses, the whole layer with it. A HelmRelease's values are
the chart's and not read. tests/aks-flow-mappings.py refuses such an entry in
the files themselves, one word or several.

WHAT THIS CANNOT SEE: the Traefik chart's render, which is helm-controller's;
that AKS accepts any of it, which is a server-side dry run against the
cluster; and that gtr's render is unchanged, which tests/gtr-render-unchanged.sh
compares between two commits.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
SAMPLE = Path(sys.argv[2]).resolve()
AKS = ROOT / "cluster" / "aks"
SETTINGS_CONFIGMAP = "azure-settings"
SOURCE = {"kind": "GitRepository", "name": "fabric"}
DISABLED = "kustomize.toolkit.fluxcd.io/substitute"
K3S_CLASSES = {"local-path", "chuggy-retained"}
K3S_REGISTRY = "registry.chuggy.internal/"

failures = []


def refuse(message):
    failures.append(message)


def kustomize(path):
    result = subprocess.run(
        # As kustomize-controller builds: a layer may name a file anywhere in
        # the source, as cluster/aks/ory/ names gtr's under cluster/apps/.
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        refuse(f"{path} does not render: {result.stderr.strip()}")
        return []
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def overlay(resources, components):
    """Render a kustomization over directories of the tree, which kustomize
    reads only by relative paths."""
    with tempfile.TemporaryDirectory() as directory:
        relative = lambda path: os.path.relpath(path, directory)
        Path(directory, "kustomization.yaml").write_text(
            json.dumps(
                {
                    "apiVersion": "kustomize.config.k8s.io/v1beta1",
                    "kind": "Kustomization",
                    "resources": [relative(path) for path in resources],
                    "components": [relative(path) for path in components],
                }
            )
        )
        return kustomize(directory)


def name(document):
    metadata = document.get("metadata") or {}
    return f"{document.get('kind')} {metadata.get('namespace', '')}/{metadata.get('name')}"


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


def images(value):
    """Every value of a field named `image`, which is what kustomize's images
    transformer rewrites."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "image" and isinstance(item, str):
                yield item
            else:
                yield from images(item)
    elif isinstance(value, list):
        for item in value:
            yield from images(item)


def claim_classes(document):
    """Every class a claim names, a chart's values among them: kube-prometheus-
    stack's `storageClassName` and Loki's and Grafana's `storageClass`."""
    if isinstance(document, dict):
        for key, item in document.items():
            if key in ("storageClassName", "storageClass") and isinstance(item, str):
                yield item
            else:
                yield from claim_classes(item)
    elif isinstance(document, list):
        for item in document:
            yield from claim_classes(item)


def substitutes(document):
    annotations = (document.get("metadata") or {}).get("annotations") or {}
    return annotations.get(DISABLED) != "disabled"


def held_for_aks(where, documents, variables):
    for document in documents:
        if substitutes(document):
            for text in strings(document):
                if "$$" in text:
                    refuse(f"{where}: {name(document)} carries `$$`, which Flux makes `$`")
                for found in re.finditer(r"\$\{([^}]*)\}?", text):
                    if found.group(0)[-1:] != "}" or found.group(1) not in variables:
                        refuse(
                            f"{where}: {name(document)} carries `{found.group(0)}`, "
                            "which is not a setting and Flux would substitute"
                        )
        for image in images(document):
            if image.startswith(K3S_REGISTRY):
                refuse(f"{where}: {name(document)} names the image {image}")
        for storage_class in claim_classes(document):
            if storage_class in K3S_CLASSES:
                refuse(f"{where}: {name(document)} claims on `{storage_class}`")


def substituted(documents, settings):
    """The documents as Flux applies them, once held_for_aks has found every
    `${` a setting's."""
    text = json.dumps(documents)
    for variable, value in settings.items():
        text = text.replace("${" + variable + "}", value)
    return json.loads(text)


# --- the settings -----------------------------------------------------------

sys.dont_write_bytecode = True
sys.path.insert(0, str(AKS))
import settings  # noqa: E402

SETTINGS = settings.SETTINGS

readme = (ROOT / "README.md").read_text()
section = re.search(r"^## The AKS cluster\n(.*?)(?=^## )", readme, re.M | re.S)
if not section:
    refuse("README.md has no section `## The AKS cluster`")
    table = {}
else:
    table = dict(re.findall(r"^\| `([A-Z][A-Z0-9_]*)` \| `([a-z0-9_]+)` \|", section.group(1), re.M))
if table != SETTINGS:
    refuse(f"README.md's settings table is {table}, settings.py's SETTINGS is {SETTINGS}")


def run_settings(stdin):
    return subprocess.run(
        [sys.executable, str(AKS / "settings.py")], input=stdin, capture_output=True, text=True
    )


sample = json.loads(SAMPLE.read_text())
rendered = run_settings(json.dumps(sample))
configmap = {}
if rendered.returncode != 0:
    refuse(f"settings.py refused the sample: {rendered.stderr.strip()}")
else:
    configmap = yaml.safe_load(rendered.stdout)
    if (configmap.get("kind"), configmap["metadata"]) != (
        "ConfigMap",
        {"name": SETTINGS_CONFIGMAP, "namespace": "flux-system"},
    ):
        refuse(f"settings.py renders {name(configmap)}, not ConfigMap flux-system/{SETTINGS_CONFIGMAP}")
    expected = {variable: sample[output]["value"] for variable, output in SETTINGS.items()}
    if configmap.get("data") != expected:
        refuse(f"settings.py renders {configmap.get('data')}, not {expected}")
values = (configmap or {}).get("data") or {}

for output in SETTINGS.values():
    for case, entry in (
        ("missing", None),
        ("sensitive", {**sample[output], "sensitive": True}),
        ("empty", {**sample[output], "value": ""}),
    ):
        broken = {key: value for key, value in sample.items() if key != output}
        if entry is not None:
            broken[output] = entry
        if run_settings(json.dumps(broken)).returncode != 1:
            refuse(f"settings.py does not refuse `{output}` {case}")
if run_settings("not json").returncode != 2:
    refuse("settings.py does not report input that is not JSON as could-not-run")

# --- the Flux install -------------------------------------------------------

STRICT = "--feature-gates=StrictPostBuildSubstitutions=true"


def key(document):
    metadata = document.get("metadata") or {}
    return (document.get("kind"), metadata.get("namespace"), metadata.get("name"))


installed = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor=LoadRestrictionsNone", str(AKS / "flux-system")],
    capture_output=True,
    text=True,
)
if installed.returncode != 0:
    refuse(f"cluster/aks/flux-system does not render: {installed.stderr.strip()}")
else:
    aks_install = {key(d): d for d in yaml.safe_load_all(installed.stdout) if d}
    vendored = {
        key(d): d
        for d in yaml.safe_load_all((ROOT / "cluster" / "flux-system" / "gotk-components.yaml").read_text())
        if d
    }
    if set(aks_install) != set(vendored):
        refuse("cluster/aks/flux-system does not render the objects gtr's Flux install holds, and only them")
    controller = ("Deployment", "flux-system", "kustomize-controller")

    def without_args(document):
        document = json.loads(json.dumps(document))
        for container in (((document.get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers") or []:
            container.pop("args", None)
        return document

    for object_key in set(aks_install) & set(vendored):
        if without_args(aks_install[object_key]) != without_args(vendored[object_key]):
            refuse(f"cluster/aks/flux-system changes {object_key}, not only kustomize-controller's arguments")
    containers = ((((aks_install.get(controller) or {}).get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers") or [{}]
    args = containers[0].get("args") or []
    vendored_args = ((((vendored.get(controller) or {}).get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers", [{}])[0].get("args") or []
    if STRICT not in args:
        refuse("AKS's kustomize-controller runs without strict post-build substitution")
    if [a for a in args if a != STRICT] != vendored_args:
        refuse("cluster/aks/flux-system changes kustomize-controller's arguments beyond strict substitution")

# --- the root and the layers ------------------------------------------------

bootstrap = [document for document in yaml.safe_load_all((AKS / "bootstrap.yaml").read_text()) if document]
roots = [d for d in bootstrap if d.get("kind") == "Kustomization"]
if len(roots) != 1 or (roots[0].get("spec") or {}).get("path") != "./cluster/aks/flux":
    refuse("bootstrap.yaml does not declare one root Kustomization at ./cluster/aks/flux")
if not any(d.get("kind") == "GitRepository" and d["metadata"].get("name") == "fabric" for d in bootstrap):
    refuse("bootstrap.yaml declares no GitRepository `fabric`")

layers = kustomize(AKS / "flux")
if not layers:
    refuse("cluster/aks/flux renders no layer")
documents = {}
for layer in layers:
    if (layer.get("apiVersion"), layer.get("kind")) != ("kustomize.toolkit.fluxcd.io/v1", "Kustomization"):
        refuse(f"cluster/aks/flux renders {name(layer)}, which is not a layer")
        continue
    spec = layer.get("spec") or {}
    if layer["metadata"].get("namespace") != "flux-system":
        refuse(f"{name(layer)} is not in flux-system")
    if spec.get("sourceRef") != SOURCE:
        refuse(f"{name(layer)} reads {spec.get('sourceRef')}, not GitRepository fabric")
    if (spec.get("postBuild") or {}).get("substituteFrom") != [
        {"kind": "ConfigMap", "name": SETTINGS_CONFIGMAP}
    ]:
        refuse(f"{name(layer)} does not substitute from ConfigMap {SETTINGS_CONFIGMAP}, and only it, required")
    path = spec.get("path", "")
    if not path.startswith("./cluster/aks/"):
        refuse(f"{name(layer)} applies {path}, which is not under cluster/aks/")
        continue
    documents[layer["metadata"]["name"]] = kustomize(ROOT / path)

for layer, rendered_layer in documents.items():
    held_for_aks(f"layer {layer}", rendered_layer, SETTINGS)


def spaced_keys(value, path):
    """Each key under VALUE with whitespace in it, or that is not a string,
    by its path."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if not isinstance(key, str) or any(c.isspace() for c in key):
                yield f"{path}.{key!r}"
            yield from spaced_keys(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            yield from spaced_keys(inner, f"{path}[{i}]")


for layer, rendered_layer in documents.items():
    for document in rendered_layer:
        # A chart's values are the chart's to name, a Grafana dashboard's
        # `Value #A` among them.
        held = {k: v for k, v in document.items() if k != "spec"}
        spec = document.get("spec")
        if isinstance(spec, dict):
            held["spec"] = {k: v for k, v in spec.items() if not (document.get("kind") == "HelmRelease" and k == "values")}
        for key in spaced_keys(held, ""):
            refuse(f"layer {layer}: {name(document)} has the key {key}, which no Kubernetes field, label or data key is")

everything = [document for rendered_layer in documents.values() for document in rendered_layer]


def one(kind, namespace, object_name):
    found = [
        d
        for d in everything
        if d.get("kind") == kind
        and d["metadata"].get("name") == object_name
        and d["metadata"].get("namespace") == namespace
    ]
    if len(found) != 1:
        refuse(f"the AKS layers render {len(found)} {kind} {namespace}/{object_name}, not one")
        return {}
    return found[0]


traefik = (one("HelmRelease", "flux-system", "traefik").get("spec")) or {}
if (traefik.get("releaseName"), traefik.get("targetNamespace")) != ("traefik", "kube-system"):
    refuse("Traefik is not released as `traefik` into kube-system, where the NetworkPolicies admit it")
if ((traefik.get("values") or {}).get("ingressClass") or {}).get("name") != "traefik":
    refuse("Traefik's IngressClass is not `traefik`, which the Ingresses name")
if (((traefik.get("values") or {}).get("service") or {}).get("spec") or {}).get("type") != "ClusterIP":
    refuse("Traefik's Service is not ClusterIP: nothing comes in through Azure's load balancer")

retain = one("StorageClass", None, "managed-csi-retain")
if (retain.get("provisioner"), retain.get("reclaimPolicy")) != ("disk.csi.azure.com", "Retain"):
    refuse("managed-csi-retain is not an Azure Disk that is retained")

cloudflared = (one("Deployment", "cloudflared", "cloudflared").get("spec")) or {}
labels = ((cloudflared.get("template") or {}).get("metadata") or {}).get("labels")
if (cloudflared.get("replicas") or 0) < 2:
    refuse("cloudflared runs fewer than two replicas")
terms = (
    ((((cloudflared.get("template") or {}).get("spec") or {}).get("affinity") or {}).get("podAntiAffinity") or {})
    .get("requiredDuringSchedulingIgnoredDuringExecution")
    or []
)
if not any(
    term.get("topologyKey") == "kubernetes.io/hostname"
    and (term.get("labelSelector") or {}).get("matchLabels") == labels
    for term in terms
):
    refuse("cloudflared's replicas are not required onto different nodes")
budget = (one("PodDisruptionBudget", "cloudflared", "cloudflared").get("spec")) or {}
if budget.get("minAvailable") != 1 or (budget.get("selector") or {}).get("matchLabels") != labels:
    refuse("no disruption budget keeps one cloudflared")

zrs = one("StorageClass", None, "managed-csi-zrs")
if (
    zrs.get("provisioner"),
    (zrs.get("parameters") or {}).get("skuName"),
    zrs.get("volumeBindingMode"),
) != ("disk.csi.azure.com", "StandardSSD_ZRS", "WaitForFirstConsumer"):
    refuse("managed-csi-zrs is not a StandardSSD_ZRS Azure Disk bound where its first pod is")
for layer in ("ory", "monitoring", "headlamp", "chug-gy", "track-record", "chuggy-git"):
    for document in documents.get(layer, []):
        for storage_class in claim_classes(document):
            if storage_class != "managed-csi-zrs":
                refuse(f"layer {layer}: {name(document)} claims on `{storage_class}`, not managed-csi-zrs")


def values_of(namespace, release):
    return (one("HelmRelease", namespace, release).get("spec") or {}).get("values") or {}


def dig(value, *keys):
    for key in keys:
        value = (value or {}).get(key)
    return value


def spread(where, spec):
    """At least two replicas, required one per zone."""
    if (spec.get("replicas") or spec.get("replicaCount") or 0) < 2:
        refuse(f"{where} runs fewer than two replicas")
    if not any(
        constraint.get("topologyKey") == "topology.kubernetes.io/zone"
        and constraint.get("whenUnsatisfiable") == "DoNotSchedule"
        and constraint.get("labelSelector")
        for constraint in spec.get("topologySpreadConstraints") or []
    ):
        refuse(f"{where} is not spread across zones")


for deployment in ("hydra", "kratos", "keto", "ory-ui"):
    spec = one("Deployment", "ory", deployment).get("spec") or {}
    spread(f"Deployment ory/{deployment}", {**spec, **(dig(spec, "template", "spec") or {})})
    selector = dig(one("PodDisruptionBudget", "ory", deployment), "spec", "selector", "matchLabels")
    if not selector or selector != dig(spec, "selector", "matchLabels"):
        refuse(f"no disruption budget holds Deployment ory/{deployment}")
stack = values_of("monitoring", "kube-prometheus-stack")
spread("Prometheus", dig(stack, "prometheus", "prometheusSpec") or {})
spread("Alertmanager", dig(stack, "alertmanager", "alertmanagerSpec") or {})
# A rolling update's new pod, on another node, waits on the disk the old pod
# holds attached, and the old pod waits on it to be Ready.
if dig(stack, "grafana", "deploymentStrategy", "type") != "Recreate":
    refuse("Grafana, one replica on a ReadWriteOnce disk, is not replaced by Recreate")
headlamp = values_of("headlamp", "headlamp")
spread("Headlamp", headlamp)

# Hydra and Kratos face the internet, and nothing in `ory` speaks to the API
# server: the account they all run as mounts no token, and no pod asks for one.
if one("ServiceAccount", "ory", "default").get("automountServiceAccountToken") is not False:
    refuse("ServiceAccount ory/default mounts a token")
for document in documents.get("ory", []):
    pod = dig(document, "spec", "template", "spec")
    if document.get("kind") in ("Deployment", "StatefulSet", "DaemonSet", "Job") and pod is not None:
        if pod.get("serviceAccountName", "default") != "default" or pod.get("automountServiceAccountToken"):
            refuse(f"layer ory: {name(document)} runs as another account, or mounts a token")

# The same generators over the same files as gtr's: AKS runs gtr's Ory.
gtr_ory = {
    d["metadata"]["name"]: d.get("data")
    for d in kustomize(ROOT / "cluster" / "apps")
    if d.get("kind") == "ConfigMap" and d["metadata"].get("namespace") == "ory"
}
for document in documents.get("ory", []):
    if document.get("kind") == "ConfigMap":
        if gtr_ory.get(document["metadata"]["name"]) != document.get("data"):
            refuse(f"layer ory: {name(document)} is not gtr's")

# Loki writes the Blob container as the identity Terraform federates with the
# service account `loki` in `monitoring`, and nothing else names that subject.
loki = values_of("monitoring", "loki")
storage = dig(loki, "loki", "storage") or {}
if (
    storage.get("type"),
    dig(storage, "azure", "accountName"),
    dig(storage, "azure", "useFederatedToken"),
    set((storage.get("bucketNames") or {}).values()),
) != ("azure", "${STORAGE_ACCOUNT_NAME}", True, {"loki"}):
    refuse("Loki does not store to the container `loki` by its federated token")
if (dig(loki, "serviceAccount", "name"), dig(loki, "serviceAccount", "annotations")) != (
    "loki",
    {"azure.workload.identity/client-id": "${LOKI_CLIENT_ID}"},
):
    refuse("Loki's service account is not `loki`, annotated with LOKI_CLIENT_ID")
if dig(loki, "singleBinary", "podLabels", "azure.workload.identity/use") != "true":
    refuse("Loki's pods are not labelled for workload identity")
spread("Loki", dig(loki, "singleBinary") or {})

# The spend check reads cost as the identity Terraform federates with the
# service account `spend-check` in `milestone`, from pods labelled for the
# webhook, reads the subscription SUBSCRIPTION_ID names, and sends its records
# by the rule SPEND_CHECK_RULE_ID through LOGS_INGESTION_ENDPOINT.
account = one("ServiceAccount", "milestone", "spend-check")
if dig(account, "metadata", "annotations") != {"azure.workload.identity/client-id": "${SPEND_CHECK_CLIENT_ID}"}:
    refuse("ServiceAccount milestone/spend-check is not annotated with SPEND_CHECK_CLIENT_ID alone")
pod = dig(one("CronJob", "milestone", "spend-check"), "spec", "jobTemplate", "spec", "template") or {}
if dig(pod, "spec", "serviceAccountName") != "spend-check":
    refuse("the spend check does not run as the service account spend-check")
if dig(pod, "metadata", "labels", "azure.workload.identity/use") != "true":
    refuse("the spend check's pods are not labelled for workload identity")
for variable in ("SUBSCRIPTION_ID", "LOGS_INGESTION_ENDPOINT", "SPEND_CHECK_RULE_ID"):
    if not any(
        {"name": variable, "value": "${" + variable + "}"} in (container.get("env") or [])
        for container in dig(pod, "spec", "containers") or []
    ):
        refuse(f"the spend check is not given {variable}")

# Alloy on every node, the build pools' under their taint too.
builder = {"key": "chuggy.dev/node-role", "value": "builder", "effect": "NoSchedule"}
if not any(
    toleration.get("key") in (None, builder["key"])
    and toleration.get("effect") in (None, builder["effect"])
    and (toleration.get("operator") == "Exists" or toleration.get("value") == builder["value"])
    for toleration in dig(values_of("monitoring", "alloy"), "controller", "tolerations") or []
):
    refuse("Alloy does not tolerate the build pools' taint")

# AKS's JWT authenticator names every user `aks:jwt:...`; a binding to any
# other name grants no one.
for subject in dig(one("ClusterRoleBinding", None, "chuggy-company-view"), "subjects") or []:
    if not subject.get("name", "").startswith("aks:jwt:chuggy:"):
        refuse(f"chuggy-company-view binds {subject.get('name')}, whom AKS never names")

# The tunnel forwards every host it names to Traefik, which routes it by an
# Ingress: a host no layer's Ingress names is answered 404 by Traefik, and a
# host the tunnel does not name by the tunnel.
TRAEFIK = "http://traefik.kube-system.svc.cluster.local:80"
routes = [
    yaml.safe_load(d["data"]["config.yaml"])
    for d in documents.get("tunnel", [])
    if d.get("kind") == "ConfigMap" and "config.yaml" in (d.get("data") or {})
]
rules = (routes[0].get("ingress") or []) if len(routes) == 1 else []
if not rules or rules[-1] != {"service": "http_status:404"}:
    refuse("the tunnel's routes do not end in one answering every other host 404")
routed = {rule.get("hostname"): rule.get("service") for rule in rules[:-1]}
hosts = {
    rule.get("host"): d["metadata"].get("namespace")
    for d in everything
    if d.get("kind") == "Ingress"
    for rule in (d.get("spec") or {}).get("rules") or []
}
for host, service in routed.items():
    if service != TRAEFIK:
        refuse(f"the tunnel sends {host} to {service}, not Traefik")
    if host not in hosts:
        refuse(f"the tunnel routes {host}, which no layer's Ingress names")
for host in ("chug.gy", "www.chug.gy", "track-record.chug.gy", "sirdocalot.chug.gy"):
    if host not in routed:
        refuse(f"the tunnel does not route {host}")

# The git service's image is amd64 alone, so its pod is held to amd64, which
# the core pool is not.
git = dig(one("Deployment", "chuggy-git", "git"), "spec", "template", "spec") or {}
if dig(git, "nodeSelector", "kubernetes.io/arch") != "amd64":
    refuse("chuggy-git's pod, an amd64 image, is not held to amd64 nodes")

# --- the components over directories gtr applies ----------------------------

components = AKS / "components"
cluster = ROOT / "cluster"
tried = {
    "registry and azure-disk over track-record, chug-gy and headlamp": overlay(
        [cluster / "track-record", cluster / "chug-gy", cluster / "headlamp"],
        [components / "registry", components / "azure-disk"],
    ),
    "azure-disk-retained over apps": overlay(
        [cluster / "apps"], [components / "azure-disk-retained"]
    ),
}
for where, rendered_overlay in tried.items():
    for document in rendered_overlay:
        for image in images(document):
            if image.startswith(K3S_REGISTRY):
                refuse(f"{where}: {name(document)} names the image {image}")
        # Claims, and not a StatefulSet's templates: the one StatefulSet
        # under cluster/apps is PostgreSQL's, which AKS does not run.
        if document.get("kind") == "PersistentVolumeClaim":
            for storage_class in claim_classes(document):
                if storage_class in K3S_CLASSES:
                    refuse(f"{where}: {name(document)} claims on `{storage_class}`")

reused = substituted(tried["registry and azure-disk over track-record, chug-gy and headlamp"], values)
moved = [image for document in reused for image in images(document) if "chug-gy/" in image or "track-record/" in image]
login = values.get("REGISTRY_LOGIN_SERVER", "")
if not moved or not all(image.startswith(login + "/") and "@sha256:" in image for image in moved):
    refuse(f"the reused images are not named under {login!r} at their digests: {moved}")

retained = tried["azure-disk-retained over apps"]
claims = [d for d in retained if d.get("kind") == "PersistentVolumeClaim"]
if not claims:
    refuse("azure-disk-retained over apps renders no claim")
for claim in claims:
    spec = claim.get("spec") or {}
    if spec.get("storageClassName") != "managed-csi-retain" or "volumeName" in spec:
        refuse(f"azure-disk-retained leaves {name(claim)} at {spec.get('storageClassName')}, {spec.get('volumeName')}")
for volume in (d for d in retained if d.get("kind") == "PersistentVolume"):
    refuse(f"azure-disk-retained renders {name(volume)}, a static volume on a host directory")

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(f"AKS entry point: {len(documents)} layers, {len(SETTINGS)} settings, held")

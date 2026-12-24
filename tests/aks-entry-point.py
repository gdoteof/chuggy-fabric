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
cluster/aks/, and renders, but the orchestrator's three, which read
`chug-release`, and `chuggy` and `chuggy-migrate`, which read the
OCIRepository `chuggy-release` at its `release/` directories and render as
tests/aks-release-layer.py builds a release.

SUBSTITUTION TOUCHES WHAT IT IS MEANT TO AND NOTHING ELSE. Flux replaces
`${NAME}` with the setting, `${NAME}` it has no setting for with nothing, and
`$$` with `$`, in every string of every object a layer renders that does not
opt out with `kustomize.toolkit.fluxcd.io/substitute: disabled`. So in every
other object each `${` has to name a variable cluster/aks/settings.py
renders, and no `$$` may appear: a Grafana dashboard's `${datasource}` or a
script's `${1}` reused from cluster/apps would be emptied without an error.

THE SETTINGS ARE ONE LIST. settings.py's SETTINGS and the table in README.md
under "The AKS cluster" name the same variables from the same outputs, each
output an `output` block of infra/azure, and the script renders a ConfigMap of
exactly those from the sample, and refuses an output missing, sensitive or
empty, and input that is not `tofu output -json`.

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
pod. chuggy-git's pod, a standing one, neither tolerates the worker pool's
taint nor selects its nodes by `chuggy.dev/node-role`, its namespace
enforces `restricted`, and it runs chuggy-git/server at a fabric commit, built
from a Dockerfile whose base is named by digest. Hydra, Kratos, Keto, the self-service UI, Prometheus, Alertmanager, Loki and Headlamp run two
replicas required one per zone, each of Ory's four servers with a disruption
budget. Grafana, one replica on a disk only one node attaches, is replaced by
Recreate. Ory's generated configuration is gtr's, byte for byte, but for the
welcome page, gtr's with the console's host made app.chug.gy, Google's mapper,
AKS's alone (tests/aks-kratos-providers.py), and the chug CLI's client,
the orchestrator's and its test people, AKS's alone (tests/aks-hydra-client.py,
tests/aks-hydra-events-client.py and tests/aks-test-people.py). Every server in `ory` runs
as `default`, which mounts no token, and does not ask for one.

THE HOSTING API IS LET NOTHING IN. It alone holds the hosting Cloudflare
account's key, so `chuggy-hosting` runs exactly one pod workload, the
Deployment `api`, whose one container, `api`, and no initContainer runs
chuggy-hosting/api by a commit's tag and a digest. Its pod neither tolerates
the worker pool's taint nor is placed by its role, and its namespace enforces
`restricted`. Nothing routes to it: no Ingress is in the namespace, a policy
selecting every pod there isolates them for ingress, and no policy there
admits anything. Each egress rule there names its ports and its peers, and is
one of three: 53 alone to kube-dns; TCP 443 alone to address blocks that
except 10.0.0.0/8, 172.16.0.0/12 and 192.168.0.0/16; or TCP 5432 alone to
address blocks. An operator reaches it through `kubectl port-forward`, which
NetworkPolicy does not see.

KRATOS'S COURIER IS ONE, AND ALONE HOLDS THE RELAY. Exactly one `ory`
Deployment runs `courier watch`: one replica, replaced by Recreate, because
two couriers send each message twice; the server's image at its digest, on
the server's --config file from the same generated ConfigMap; given exactly
the variables the courier needs, the server's three as the server reads them
and COURIER_SMTP_CONNECTION_URI as a required reference to the `kratos`
Secret's `courier-smtp-connection-uri`; publishing no port, and selected by
no `ory` Service, budget or other workload. No other `ory` container is given
that variable, none as a literal, and no `ory` object carries an SMTP URI.
Every route Traefik takes for id.chug.gy/self-service/verification goes to
`kratos-public` through a RateLimit Middleware keyed on Cf-Connecting-Ip, ten
an hour with a burst of ten: Kratos mails a code for each request there, and
through the tunnel every request's source is cloudflared's. So is every route
for /self-service/login and /self-service/registration there, sixty an hour
with a burst of sixty each, where a code is guessed; the three share no
Middleware, and /self-service/methods/oidc, where a provider sends a browser
back, passes through none. Loki stores to the container `loki` by a federated
token, as the service account `loki` that Terraform federates and annotated
with LOKI_CLIENT_ID, from pods labelled for the webhook. The spend check runs
likewise as `spend-check` in `milestone`, annotated with SPEND_CHECK_CLIENT_ID,
and is given SUBSCRIPTION_ID, LOGS_INGESTION_ENDPOINT and SPEND_CHECK_RULE_ID.
Alloy tolerates the build pools' taint. Headlamp's binding names users as AKS's
JWT authenticator does, `aks:jwt:` first, or it grants no one.

GRAFANA ADMITS WHOM GTR'S DOES, AND WHOM HEADLAMP DOES. tests/grafana-sign-in.py
holds who signs in on gtr's render of cluster/apps/monitoring.yaml, the file
this release is built from, and nothing here changes a setting it holds or an
arm that hands Grafana a variable. Headlamp's binding names, by Kratos
identity id, the people Grafana's sign-in admits.

CHUGGY RUNS HERE AS GTR RUNS IT, ON chug.gy. Every literal value a
container of the release layers is given is gtr's, read off gtr's release
rendered under the same stand-in, with gtr's hosts made chug.gy's (HOSTS
below) and its database the Azure server's over TLS; the scheduler is given
the worker pool's node selector besides, the pool plane gtr's audience as a
former one, the worker plane the job identity issuer's two variables, and the
migration does not dump. The API, the access plane, the scheduler, the pool
plane and the worker plane are each given SpiceDB as the sole access
authority, values and all: `<prefix>ACCESS_AUTHORITY=spicedb`, its role's
endpoint and the key file, and no `<prefix>ACCESS_SHADOW`, beside gtr's Keto
URLs, which go unread; where gtr's pod mounts nothing, its volumes and mounts are gtr's with
SpiceDB's key after them, so a list gtr adds, which the patch would replace,
is refused.
Every image field of the two layers naming chuggy's api or console image
names it under `${REGISTRY_LOGIN_SERVER}` at the release's digest, and some
field names each: an `images` entry in a layer that dropped the digest would
have them pull a tag no publish pushes.
The pool plane, the console and the scheduler run two copies required one
per zone, each with a disruption budget; the api, the ticket service, the
finalizer and the worker plane run one each, mounting `chuggy-artifacts`, a
ReadWriteOnce claim on a zone-redundant class that is retained, and are
required onto one node, which is all one disk attaches to. Nothing
claims ReadWriteMany. Hydra and Kratos are told every value gtr's files give
them that names a host, made chug.gy's, by the variable Ory reads for its
path, a list with AKS's own after gtr's (AKS_ONLY below), and Kratos's
session cookie is chug.gy's. Kratos answers the origins https://app.chug.gy
and https://chug.chug.gy and no other. Hydra lets a refresh token be used
again for 30s, so two refreshes at once do not end a sign-in. No Ingress on
AKS names a vteng.io host.

THE CORE POOL KEEPS chuggy AND ORY AHEAD OF WHAT WATCHES THEM. The four on
one disk are ranked alike by gtr's own `chuggy-durable`; every other
Deployment of the `chuggy`, `ory` and `door` layers by `chuggy-serving`,
below it, which preempts; Alloy by `chuggy-logs`, which preempts nothing
and ranks no lower than `chuggy-serving`. All three rank above zero and
below the system classes, `platform` declares them and no other, and none
is a default. No other workload, and no other chart's values, names a class.

TRAEFIK AND CLOUDFLARED ARE WHERE THE MANIFESTS EXPECT THEM, AND THE TUNNEL
ROUTES WHAT AN INGRESS SERVES. The tunnel routes exactly the hosts the
Ingresses name, chug.gy's four among them, each to Traefik, and answers every
other host 404. It routes as well the vteng.io names and paths
cutover/hosts.py keeps serving, each sent as its chug.gy name: a path alone,
anchored, and the rest of its name 404. One chug.gy name, the job identity
issuer's, is routed at anchored paths alone, as itself, and the rest of it
404. Traefik is
released as `traefik` into `kube-system` with the IngressClass `traefik`,
which is what the reused Ingresses and NetworkPolicies name. cloudflared and
cloudflared-company, the connectors of the two tunnels, each run at least two
replicas that their own labels keep off a shared node, and a disruption budget
selecting those labels keeps one of each. Their pod templates differ only in
the `app` label's value and the token's Secret, so an image or a probe changed
in one is changed in the other.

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

import importlib.util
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

# From the tree, not beside this file: a check runs this file alone.
_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)
_spec = importlib.util.spec_from_file_location("grafana_sign_in", ROOT / "tests" / "grafana-sign-in.py")
grafana_sign_in = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grafana_sign_in)

# gtr's hosts and AKS's, longest first where one contains another.
HOSTS = [
    ("https://chuggy-pool.vteng.io", "https://pool.chug.gy"),
    ("https://chuggy-worker.vteng.io", "https://worker.chug.gy"),
    ("chuggy-registry.vteng.io", "registry.chug.gy"),
    ("https://chuggy.vteng.io", "https://app.chug.gy"),
    ("https://auth.vteng.io", "https://auth.chug.gy"),
    ("https://mcp.vteng.io", "https://mcp.chug.gy"),
    ("https://id.vteng.io", "https://id.chug.gy"),
    ("id.vteng.io", "id.chug.gy"),
]
GTR_POSTGRES = "postgres.chuggy.svc.cluster.local"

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

declared = {
    name
    for path in sorted((ROOT / "infra" / "azure").glob("*.tf"))
    for name in re.findall(r'^output "([^"]+)" \{', path.read_text(), re.M)
}
undeclared = sorted(set(SETTINGS.values()) - declared)
if undeclared:
    refuse(f"settings.py's SETTINGS reads outputs infra/azure does not declare: {', '.join(undeclared)}")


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
    if (spec.get("postBuild") or {}).get("substituteFrom") != [
        {"kind": "ConfigMap", "name": SETTINGS_CONFIGMAP}
    ]:
        refuse(f"{name(layer)} does not substitute from ConfigMap {SETTINGS_CONFIGMAP}, and only it, required")
    path = spec.get("path", "")
    if spec.get("sourceRef") == release_layer.RELEASE:
        if layer["metadata"]["name"] not in release_layer.RELEASE_DIRECTORIES:
            refuse(f"{name(layer)} reads chuggy's release, which only `chuggy` and `chuggy-migrate` do")
            continue
    elif spec.get("sourceRef") == release_layer.CHUG_RELEASE:
        if layer["metadata"]["name"] not in release_layer.CHUG_LAYERS:
            refuse(f"{name(layer)} reads the orchestrator's release, which only {release_layer.CHUG_LAYERS} do")
            continue
    elif spec.get("sourceRef") != SOURCE:
        refuse(f"{name(layer)} reads {spec.get('sourceRef')}, not GitRepository fabric")
        continue
    elif not path.startswith("./cluster/aks/"):
        refuse(f"{name(layer)} applies {path}, which is not under cluster/aks/")
        continue
    try:
        documents[layer["metadata"]["name"]] = release_layer.render(ROOT, layer)
    except release_layer.Unrenderable as error:
        refuse(str(error))
        documents[layer["metadata"]["name"]] = []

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

CLOUDFLARED = {"cloudflared": "cloudflared-tunnel", "cloudflared-company": "cloudflared-tunnel-company"}
connectors = {}
for connector in CLOUDFLARED:
    deployment = one("Deployment", "cloudflared", connector)
    connectors[connector] = deployment
    spec = deployment.get("spec") or {}
    labels = ((spec.get("template") or {}).get("metadata") or {}).get("labels")
    if labels != {"app": connector}:
        refuse(f"{connector}'s pods are not labelled `app: {connector}`")
    if (spec.get("selector") or {}).get("matchLabels") != labels:
        refuse(f"{connector} does not select its own pods' labels")
    if (spec.get("replicas") or 0) < 2:
        refuse(f"{connector} runs fewer than two replicas")
    terms = (
        ((((spec.get("template") or {}).get("spec") or {}).get("affinity") or {}).get("podAntiAffinity") or {})
        .get("requiredDuringSchedulingIgnoredDuringExecution")
        or []
    )
    if not any(
        term.get("topologyKey") == "kubernetes.io/hostname"
        and (term.get("labelSelector") or {}).get("matchLabels") == labels
        for term in terms
    ):
        refuse(f"{connector}'s replicas are not required onto different nodes")
    budget = (one("PodDisruptionBudget", "cloudflared", connector).get("spec")) or {}
    if budget.get("minAvailable") != 1 or (budget.get("selector") or {}).get("matchLabels") != labels:
        refuse(f"no disruption budget keeps one {connector}")


def connector_template(connector, deployment):
    """The pod template with the `app` label's value, wherever it appears, and
    the token's Secret name put back to placeholders, which is all the two
    connectors may differ in."""

    def normalise(value):
        if isinstance(value, dict):
            return {
                key: (
                    "<app>"
                    if key == "app" and item == connector
                    else "<token>"
                    if key == "name" and item == CLOUDFLARED[connector] and "key" in value
                    else normalise(item)
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [normalise(item) for item in value]
        return value

    return normalise((deployment.get("spec") or {}).get("template"))


if connectors and len({json.dumps(connector_template(c, d), sort_keys=True) for c, d in connectors.items()}) != 1:
    refuse("cloudflared's and cloudflared-company's pod templates differ in more than the `app` label and the token's Secret")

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
    # The chug CLI's client, the orchestrator's and its test people are AKS's
    # alone, and tests/aks-hydra-client.py's, tests/aks-hydra-events-client.py's
    # and tests/aks-test-people.py's.
    if document.get("kind") == "ConfigMap" and not document["metadata"]["name"].startswith(("hydra-client-chug-", "kratos-test-people-")):
        gtr_data = dict(gtr_ory.get(document["metadata"]["name"]) or {})
        aks_data = dict(document.get("data") or {})
        for generated in ("ory-ui-views-", "kratos-config-"):
            if document["metadata"]["name"].startswith(generated):
                # Named for its content, which differs from gtr's by the page or the mapper below.
                (gtr_data,) = [v for k, v in gtr_ory.items() if k.startswith(generated)] or [{}]
                gtr_data = dict(gtr_data)
        if document["metadata"]["name"].startswith("kratos-config-"):
            aks_data.pop("oidc.google.jsonnet", None)
        # The page Hydra's logout ends on sends a browser to the console.
        if "welcome.hbs" in gtr_data:
            gtr_data["welcome.hbs"] = gtr_data["welcome.hbs"].replace("https://chuggy.vteng.io/", "https://app.chug.gy/")
        if gtr_data != aks_data:
            refuse(f"layer ory: {name(document)} is not gtr's")

def pod_spec(document):
    if document.get("kind") == "CronJob":
        return dig(document, "spec", "jobTemplate", "spec", "template", "spec") or {}
    return dig(document, "spec", "template", "spec") or {}


# Kratos's courier: one, alone, sending as the server's document says, and the
# one container in `ory` holding the relay's URI.
SMTP_URI = "COURIER_SMTP_CONNECTION_URI"
COURIER_ENV = {
    "SQA_OPT_OUT",
    "DSN",
    "SECRETS_CIPHER",
    "SELFSERVICE_METHODS_OIDC_CONFIG_PROVIDERS_0_CLIENT_SECRET",
    SMTP_URI,
}
SMTP_URI_REF = {"name": "kratos", "key": "courier-smtp-connection-uri"}


def selects_labels(document, labels):
    """Whether DOCUMENT's selector takes pods labelled LABELS: a Service's map,
    or a label selector of matchLabels and `In` expressions. An empty or
    absent one is read as taking none, as a Service's selects nothing."""
    selector = dig(document, "spec", "selector") or {}
    if document.get("kind") == "Service":
        selector = {"matchLabels": selector}
    match = selector.get("matchLabels") or {}
    expressions = selector.get("matchExpressions") or []
    if not match and not expressions:
        return False
    return all(labels.get(k) == v for k, v in match.items()) and all(
        e.get("operator") == "In" and labels.get(e.get("key")) in (e.get("values") or [])
        for e in expressions
    )


def config_source(pod, container):
    """Where a container's --config file is read from: the directory, the
    ConfigMap mounted whole there, and whether the volume renames its keys."""
    path = str((container.get("args") or [""])[-1])
    parent = path.rsplit("/", 1)[0]
    mounts = [m for m in container.get("volumeMounts") or [] if m.get("mountPath") == parent and not m.get("subPath")]
    if len(mounts) != 1:
        return None
    volumes = [v for v in pod.get("volumes") or [] if v.get("name") == mounts[0].get("name")]
    source = (volumes[0].get("configMap") or {}) if len(volumes) == 1 else {}
    return (parent, source.get("name"), "items" in source)


ory_workloads = [
    document
    for document in documents.get("ory", [])
    if document.get("kind") in ("Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob")
]
server = one("Deployment", "ory", "kratos")
server_pod = pod_spec(server)
server_container = next((c for c in server_pod.get("containers") or [] if c.get("name") == "kratos"), {})
server_args = server_container.get("args") or []
server_env = {e.get("name"): e for e in server_container.get("env") or []}
couriers = [
    document
    for document in ory_workloads
    if any((c.get("args") or [])[:2] == ["courier", "watch"] for c in pod_spec(document).get("containers") or [])
]
if len(couriers) != 1:
    refuse(f"layer ory runs {len(couriers)} Deployments of `courier watch`, not one: two send each message twice")
for courier in couriers[:1]:
    where = f"layer ory: {name(courier)}"
    spec = courier.get("spec") or {}
    pod = pod_spec(courier)
    labels = dig(spec, "template", "metadata", "labels") or {}
    if courier.get("kind") != "Deployment":
        refuse(f"{where} runs the courier, which is a Deployment")
    if spec.get("replicas") != 1:
        refuse(f"{where} runs {spec.get('replicas')} replicas, not one: Kratos's courier reads its queue with no lock")
    if dig(spec, "strategy", "type") != "Recreate":
        refuse(f"{where} is not replaced by Recreate, and a rolling update runs two couriers at once")
    for document in documents.get("ory", []):
        if document.get("kind") == "Service" and selects_labels(document, labels):
            refuse(f"{where}'s pods are selected by {name(document)}, and the courier serves nothing")
        if document.get("kind") == "PodDisruptionBudget" and selects_labels(document, labels):
            refuse(f"{where}'s pods are counted by {name(document)}, another workload's budget")
        if document is not courier and document in ory_workloads and selects_labels(document, labels):
            refuse(f"{where}'s pods are selected by {name(document)}, which counts them as its own")
    boxes = pod.get("containers") or []
    if len(boxes) != 1 or pod.get("initContainers"):
        refuse(f"{where} runs {len(boxes)} containers and {len(pod.get('initContainers') or [])} init containers, not the courier alone")
    box = boxes[0] if boxes else {}
    if not server_container.get("image") or box.get("image") != server_container.get("image") or "@sha256:" not in str(box.get("image")):
        refuse(f"{where} runs {box.get('image')}, not the Kratos server's image at its digest, {server_container.get('image')}")
    if "command" in box or box.get("args") != ["courier", "watch"] + server_args[1:] or server_args[:2] != ["serve", "--config"]:
        refuse(f"{where} is not started as `courier watch` on the server's --config file and nothing more: {box.get('args')}")
    mine, theirs = config_source(pod, box), config_source(server_pod, server_container)
    if mine is None or mine != theirs or mine[2] or not str(mine[1]).startswith("kratos-config-"):
        refuse(f"{where} does not read its --config file from the server's generated ConfigMap at the server's path: {mine}, not {theirs}")
    names = [e.get("name") for e in box.get("env") or []]
    if sorted(names) != sorted(COURIER_ENV) or box.get("envFrom"):
        refuse(f"{where} is given {sorted(names)}{' and envFrom' if box.get('envFrom') else ''}, not exactly {sorted(COURIER_ENV)}")
    for item in box.get("env") or []:
        if item.get("name") in COURIER_ENV - {SMTP_URI, "SQA_OPT_OUT"} and item != server_env.get(item.get("name")):
            refuse(f"{where} is not given {item.get('name')} as the Kratos server reads it")
        if item.get("name") == SMTP_URI:
            reference = dig(item, "valueFrom", "secretKeyRef") or {}
            if "value" in item or {k: reference.get(k) for k in ("name", "key")} != SMTP_URI_REF:
                refuse(f"{where} is not given {SMTP_URI} from Secret {SMTP_URI_REF['name']}, key {SMTP_URI_REF['key']}")
            if reference.get("optional") is not None and reference.get("optional") is not False:
                refuse(f"{where}'s {SMTP_URI} is optional, and a courier without it starts and sends nothing")
    if any(box.get("ports") or []):
        refuse(f"{where} publishes ports, and the courier listens on nothing")

# Only the courier holds the relay's URI, and nothing holds it written out.
for document in documents.get("ory", []):
    pod = pod_spec(document) if document in ory_workloads else {}
    for box in (pod.get("containers") or []) + (pod.get("initContainers") or []):
        for item in box.get("env") or []:
            if str(item.get("name", "")).upper() != SMTP_URI:
                continue
            if len(couriers) == 1 and document is not couriers[0]:
                refuse(f"layer ory: {name(document)}'s {box.get('name')} is given {SMTP_URI}, which only the courier holds")
            if "value" in item:
                refuse(f"layer ory: {name(document)} gives {SMTP_URI} as a literal, a credential in Git")
    if any(re.match(r"smtps?://", text) for text in strings(document)):
        refuse(f"layer ory: {name(document)} carries an SMTP URI, whose password is the relay's token")

# Kratos's endpoints that mail a code or take a guess at one are rate limited
# at Traefik, per address as Cloudflare names it, which no client chooses: each
# path, its requests an hour, and what goes unlimited where it is not.
KRATOS_HOST = "id.chug.gy"
LIMITED = {
    "/self-service/verification": (10, "the endpoint mails whoever is named to it"),
    "/self-service/login": (60, "codes are guessed there, five to a flow and any number of flows"),
    "/self-service/registration": (60, "codes are guessed there, five to a flow and any number of flows"),
}
UNLIMITED = "/self-service/methods/oidc"
rate_limits = {
    f"{d['metadata'].get('namespace')}-{d['metadata']['name']}@kubernetescrd": dig(d, "spec", "rateLimit")
    for d in everything
    if d.get("kind") == "Middleware"
    and str(d.get("apiVersion", "")).startswith("traefik.io/")
    and dig(d, "spec", "rateLimit") is not None
}


def kratos_routes(wanted_path):
    """Each Ingress path Traefik takes for WANTED_PATH at Kratos's host or for a
    path beneath it, with the rate limits it passes through."""
    covering, within = [], []
    for document in everything:
        if document.get("kind") != "Ingress":
            continue
        annotation = dig(document, "metadata", "annotations", "traefik.ingress.kubernetes.io/router.middlewares") or ""
        limits = [named.strip() for named in annotation.split(",") if named.strip() in rate_limits]
        for rule in dig(document, "spec", "rules") or []:
            if rule.get("host") != KRATOS_HOST:
                continue
            for entry in dig(rule, "http", "paths") or []:
                path = entry.get("path") or "/"
                route = (f"{name(document)}'s {KRATOS_HOST}{path}", path, entry, limits)
                if path == wanted_path or path.startswith(wanted_path + "/"):
                    within.append(route)
                elif entry.get("pathType") == "Prefix" and (wanted_path + "/").startswith(path.rstrip("/") + "/"):
                    covering.append(route)
    exact = any(path == wanted_path and entry.get("pathType") == "Prefix" for _, path, entry, _ in within)
    # Traefik takes the longest, so a covering path answers only where no
    # Ingress takes the whole of this one.
    return within + ([] if exact else sorted(covering, key=lambda route: len(route[1]))[-1:])


passed = {}
for wanted_path, (hourly, unlimited) in LIMITED.items():
    routes = kratos_routes(wanted_path)
    if not routes:
        refuse(f"no Ingress routes {KRATOS_HOST}{wanted_path}, where Kratos takes a code back")
    for where, _, entry, limits in routes:
        backend = dig(entry, "backend", "service") or {}
        if backend.get("name") != "kratos-public" or dig(backend, "port", "number") != 4433:
            refuse(f"{where} goes to {backend}, not Service kratos-public on 4433")
        if len(limits) != 1:
            refuse(f"{where} passes through {len(limits)} RateLimit Middlewares, not one, and {unlimited}")
        for limit in limits:
            if passed.setdefault(limit, wanted_path) != wanted_path:
                refuse(f"{where} shares {limit} with {passed[limit]}, and one spends the other's requests")
            given = dict(rate_limits[limit])
            criterion = given.pop("sourceCriterion", None) or {}
            if given != {"average": hourly, "period": "1h", "burst": hourly}:
                refuse(f"{where}'s rate limit is {given}, not {hourly} an hour with a burst of {hourly}")
            if set(criterion) != {"requestHeaderName"} or str(criterion["requestHeaderName"]).lower() != "cf-connecting-ip":
                refuse(f"{where}'s rate limit is not keyed on Cf-Connecting-Ip alone, and every request through the tunnel shares cloudflared's address: {criterion}")
for where, _, _, limits in kratos_routes(UNLIMITED):
    if limits:
        refuse(f"{where} is rate limited, and a provider sends every browser that signs in back to {UNLIMITED}")

# --- chuggy on chug.gy -------------------------------------------------------


def aks(value):
    """VALUE as AKS gives it where gtr gives VALUE: chug.gy's hosts, and the
    Azure server over TLS for gtr's PostgreSQL pod."""
    for old, new in HOSTS:
        value = value.replace(old, new)

    def azure(found):
        url = found.group(0).replace(GTR_POSTGRES, "${POSTGRES_HOST}")
        return url + ("&" if "?" in url else "?") + "sslmode=require"

    value = re.sub(r"postgres://[^\s\"]*@" + re.escape(GTR_POSTGRES) + r"[^\s\"]*", azure, value)
    return value.replace("-h " + GTR_POSTGRES, "-h ${POSTGRES_HOST}")


def gtr_release(directory):
    """gtr's release of DIRECTORY, under the stand-in the AKS layers render
    under, and with no layer's patch."""
    layer = {
        "metadata": {"name": directory},
        "spec": {"sourceRef": release_layer.RELEASE, "path": f"./release/{directory}"},
    }
    try:
        return release_layer.render(ROOT, layer)
    except release_layer.Unrenderable as error:
        refuse(str(error))
        return []


RELEASE_IMAGES = ("chuggy/api", "chuggy/web")
for repository in RELEASE_IMAGES:
    wanted = "${REGISTRY_LOGIN_SERVER}/" + repository + "@" + release_layer.DIGEST
    named = [
        image
        for directory in release_layer.RELEASE_DIRECTORIES
        for document in documents.get(directory, [])
        for image in images(document)
        if re.search(r"(^|/)" + re.escape(repository) + r"([@:]|$)", image)
    ]
    if not named:
        refuse(f"no image field of the release layers names {repository}")
    for image in sorted(set(named) - {wanted}):
        refuse(f"the release layers run {image}, not {wanted}")

def served_names():
    """cutover/hosts.py's SERVED: the vteng.io names AKS goes on serving."""
    spec = importlib.util.spec_from_file_location("served_hosts", ROOT / "cutover" / "hosts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SERVED


WORKER_NODE_SELECTOR = ("CHUG_SCHEDULER_WORKER_NODE_SELECTOR", {"chuggy.dev/node-role": "worker"})
# The pool plane also accepts a token for gtr's audience, which a runner or
# chat host registered on gtr goes on asking for through the cutover's bridge
# (cutover/README.md, "Switch", step 5), and names such a caller's images
# under gtr's public registry host, the one its registration presents its
# token to. A release that predates them ignores the variables.
FORMER_AUDIENCES = "CHUG_POOL_PLANE_OIDC_FORMER_AUDIENCES"
FORMER_IMAGE_HOSTS = "CHUG_POOL_PLANE_FORMER_IMAGE_HOSTS"
# The worker plane is the job identity issuer here and not on gtr, which holds
# no key: tests/job-identity-issuer.py holds the two to chuggy's rules.
IDENTITY_ISSUER = ("CHUG_WORKER_PLANE_IDENTITY_ISSUER", "CHUG_WORKER_PLANE_IDENTITY_KEY_FILES")
# SpiceDB is the access authority, with no shadow, in five processes
# here and in none on gtr: each Deployment -> (its prefix, the Service it
# calls, the Secret its key is in).
# tests/spicedb.py holds each to its role.
SPICEDB_CALLERS = {
    "chuggy-api": ("CHUG_API_", "spicedb", "spicedb-write"),
    "chuggy-access-plane": ("CHUG_ACCESS_PLANE_", "spicedb", "spicedb-write"),
    "chuggy-scheduler": ("CHUG_SCHEDULER_", "spicedb-read", "spicedb-read"),
    "chuggy-pool-plane": ("CHUG_POOL_PLANE_", "spicedb-read", "spicedb-read"),
    "chuggy-worker-plane": ("CHUG_WORKER_PLANE_", "spicedb-read", "spicedb-read"),
}
SPICEDB_KEY_MOUNT = {"name": "spicedb-key", "mountPath": "/var/run/chuggy/spicedb", "readOnly": True}


def spicedb_authority(deployment):
    """The variables AKS adds to make SpiceDB DEPLOYMENT's sole access
    authority, by name, with values: no ACCESS_SHADOW among them."""
    prefix, service, _ = SPICEDB_CALLERS[deployment]
    return {
        f"{prefix}ACCESS_AUTHORITY": "spicedb",
        f"{prefix}SPICEDB_ENDPOINT": f"{service}.spicedb.svc.cluster.local:50051",
        f"{prefix}SPICEDB_KEY_FILE": f"{SPICEDB_KEY_MOUNT['mountPath']}/key",
    }


def spicedb_key_volume(deployment):
    return {
        "name": SPICEDB_KEY_MOUNT["name"],
        "secret": {
            "secretName": SPICEDB_CALLERS[deployment][2],
            "defaultMode": 0o444,
            "items": [{"key": "key", "path": "key"}],
        },
    }


for directory in release_layer.RELEASE_DIRECTORIES:
    gtr_workloads = {
        (d["kind"], d["metadata"]["name"]): d
        for d in gtr_release(directory)
        if d.get("kind") in ("Deployment", "CronJob", "Job")
    }
    aks_workloads = {
        (d["kind"], d["metadata"]["name"]): d
        for d in documents.get(directory, [])
        if d.get("kind") in ("Deployment", "CronJob", "Job")
    }
    if set(gtr_workloads) != set(aks_workloads):
        refuse(f"layer {directory} runs {sorted(aks_workloads)}, not gtr's {sorted(gtr_workloads)}")
    for workload, gtr_document in gtr_workloads.items():
        aks_pod = pod_spec(aks_workloads.get(workload) or {})
        for field in ("initContainers", "containers"):
            ours = {c["name"]: c for c in aks_pod.get(field) or []}
            for container in pod_spec(gtr_document).get(field) or []:
                where = f"layer {directory}: {workload[0]} {workload[1]}'s {container['name']}"
                # The migration's dump is of gtr's PostgreSQL pod.
                if (directory, field, container["name"]) == ("chuggy-migrate", "initContainers", "dump"):
                    if container["name"] in ours:
                        refuse(f"{where} dumps, on a server whose backups are Azure's")
                    continue
                mine = ours.get(container["name"])
                if mine is None:
                    refuse(f"{where} is not run")
                    continue
                wanted = [
                    {**e, "value": aks(e["value"])} if "value" in e else e for e in container.get("env") or []
                ]
                given = list(mine.get("env") or [])
                if workload == ("Deployment", "chuggy-scheduler") and field == "containers":
                    added = [e for e in given if e.get("name") == WORKER_NODE_SELECTOR[0]]
                    if len(added) != 1 or json.loads(added[0].get("value") or "null") != WORKER_NODE_SELECTOR[1]:
                        refuse(f"{where} is not given {WORKER_NODE_SELECTOR[0]} {json.dumps(WORKER_NODE_SELECTOR[1])}")
                    given = [e for e in given if e.get("name") != WORKER_NODE_SELECTOR[0]]
                if workload == ("Deployment", "chuggy-pool-plane") and field == "containers":
                    # What a registration made on gtr holds is what gtr's
                    # API answered it: its audience and its registry host.
                    gtr_api = {
                        e["name"]: e.get("value")
                        for d in gtr_release("chuggy")
                        if d.get("kind") == "Deployment" and d["metadata"]["name"] == "chuggy-api"
                        for e in pod_spec(d)["containers"][0].get("env") or []
                    }
                    registry = gtr_api.get("CHUG_API_POOL_REGISTRY_HOST")
                    if registry not in served_names():
                        refuse(f"gtr's pool registry host {registry} is not one AKS serves (cutover/hosts.py SERVED)")
                    for variable, value in (
                        (FORMER_AUDIENCES, gtr_api.get("CHUG_API_OIDC_AUDIENCE")),
                        (FORMER_IMAGE_HOSTS, json.dumps({"registry.chuggy.internal": registry}, separators=(",", ":"))),
                    ):
                        named = [e for e in given if e.get("name") == variable]
                        if len(named) != 1 or (json.loads(named[0].get("value") or "null")
                                               if variable == FORMER_IMAGE_HOSTS else named[0].get("value")) != (
                                json.loads(value) if variable == FORMER_IMAGE_HOSTS else value):
                            refuse(f"{where} is not given {variable} for what gtr's API registered: {value}")
                        given = [e for e in given if e.get("name") != variable]
                if workload == ("Deployment", "chuggy-worker-plane") and field == "containers":
                    for variable in IDENTITY_ISSUER:
                        if len([e for e in given if e.get("name") == variable]) != 1:
                            refuse(f"{where} is not given {variable} once")
                    given = [e for e in given if e.get("name") not in IDENTITY_ISSUER]
                if workload[0] == "Deployment" and workload[1] in SPICEDB_CALLERS and field == "containers":
                    authority = spicedb_authority(workload[1])
                    for variable, value in authority.items():
                        if [e for e in given if e.get("name") == variable] != [{"name": variable, "value": value}]:
                            refuse(f"{where} is not given {variable} {value} once")
                    given = [e for e in given if e.get("name") not in authority]
                if given != wanted:
                    differ = [w.get("name") for w, g in zip(wanted, given) if w != g] or "its order or length"
                    refuse(f"{where}'s environment is not gtr's on chug.gy: {differ}")
                if [aks(a) for a in container.get("command") or []] != (mine.get("command") or []):
                    refuse(f"{where}'s command is not gtr's on the Azure server")

# Where gtr's pod has no volumes, the AKS patch makes the list rather than
# appending to it, so a list gtr adds later would be replaced: each pod a
# patch of the layer makes either list on has volumes and mounts that are
# gtr's with SpiceDB's key after them, and is one of the five.
CREATED_LISTS = ("/spec/template/spec/volumes", "/spec/template/spec/containers/0/volumeMounts")
created = set()
for layer in layers:
    if layer["metadata"]["name"] != "chuggy":
        continue
    for patch in (layer.get("spec") or {}).get("patches") or []:
        target = patch.get("target") or {}
        for operation in yaml.safe_load(patch.get("patch") or "[]") or []:
            if operation.get("op") == "add" and operation.get("path") in CREATED_LISTS:
                if target.get("kind") != "Deployment" or target.get("name") not in SPICEDB_CALLERS:
                    refuse(f"layer chuggy makes {operation['path']} on {target}, which is not one of SpiceDB's callers")
                else:
                    created.add(target["name"])
for deployment in sorted(created):
    gtr_pod = pod_spec(next(
        (d for d in gtr_release("chuggy") if d.get("kind") == "Deployment" and d["metadata"]["name"] == deployment), {}
    ))
    aks_pod = pod_spec(one("Deployment", "chuggy", deployment))
    gtr_container = (gtr_pod.get("containers") or [{}])[0]
    aks_container = (aks_pod.get("containers") or [{}])[0]
    where = f"layer chuggy: Deployment {deployment}"
    if (aks_pod.get("volumes") or []) != (gtr_pod.get("volumes") or []) + [spicedb_key_volume(deployment)]:
        refuse(f"{where}'s volumes are not gtr's and the SpiceDB key's after them")
    if (aks_container.get("volumeMounts") or []) != (gtr_container.get("volumeMounts") or []) + [SPICEDB_KEY_MOUNT]:
        refuse(f"{where}'s {aks_container.get('name')} mounts are not gtr's and the SpiceDB key's after them")

configs = {d["metadata"]["name"]: d for d in documents.get("chuggy", []) if d.get("kind") == "ConfigMap"}
gtr_configs = {d["metadata"]["name"]: d for d in gtr_release("chuggy") if d.get("kind") == "ConfigMap"}
for config_name, gtr_config in gtr_configs.items():
    wanted = {k: aks(v) for k, v in (gtr_config.get("data") or {}).items()}
    if config_name == "chuggy-ui-config":
        # The invite cookie is chug.gy's, where gtr's is vteng.io's, so
        # Kratos at id.chug.gy reads what the console at app.chug.gy sets.
        console = json.loads(wanted.get("config.json") or "{}")
        given = json.loads((configs.get(config_name, {}).get("data") or {}).get("config.json") or "{}")
        if given.get("inviteCookieDomain") != "chug.gy":
            refuse("the console's invite cookie is not set for chug.gy, where Kratos reads it")
        given["inviteCookieDomain"] = console.get("inviteCookieDomain")
        if given != console:
            refuse("layer chuggy: the console's config.json is not gtr's on chug.gy")
        continue
    if (configs.get(config_name) or {}).get("data") != wanted:
        refuse(f"layer chuggy: ConfigMap {config_name} is not gtr's on chug.gy")
for document in documents.get("chuggy-migrate", []):
    if document.get("kind") == "ConfigMap" and document["metadata"]["name"].startswith("chuggy-dump-script"):
        refuse("layer chuggy-migrate applies the dump's script, with no dump to run it")

for deployment in ("chuggy-pool-plane", "chuggy-ui", "chuggy-scheduler"):
    spec = one("Deployment", "chuggy", deployment).get("spec") or {}
    spread(f"Deployment chuggy/{deployment}", {**spec, **(dig(spec, "template", "spec") or {})})
    selector = dig(one("PodDisruptionBudget", "chuggy", deployment), "spec", "selector", "matchLabels")
    if not selector or selector != dig(spec, "selector", "matchLabels"):
        refuse(f"no disruption budget holds Deployment chuggy/{deployment}")
for deployment in ("chuggy-api", "chuggy-ticket-service", "chuggy-finalizer", "chuggy-worker-plane"):
    spec = one("Deployment", "chuggy", deployment).get("spec") or {}
    claims = {
        dig(volume, "persistentVolumeClaim", "claimName")
        for volume in dig(spec, "template", "spec", "volumes") or []
    }
    if spec.get("replicas", 1) != 1 or "chuggy-artifacts" not in claims:
        refuse(f"Deployment chuggy/{deployment} is not one copy mounting chuggy-artifacts")
    # One disk attaches to one node, so the four are required onto one, each
    # matching the term itself so that the first is placed at all.
    terms = dig(spec, "template", "spec", "affinity", "podAffinity", "requiredDuringSchedulingIgnoredDuringExecution") or []
    together = {"chuggy-api", "chuggy-ticket-service", "chuggy-finalizer", "chuggy-worker-plane"}
    if not any(
        term.get("topologyKey") == "kubernetes.io/hostname"
        and (term.get("labelSelector") or {}).get("matchExpressions")
        == [{"key": "app", "operator": "In", "values": sorted(together, key=["chuggy-api", "chuggy-ticket-service", "chuggy-finalizer", "chuggy-worker-plane"].index)}]
        and dig(spec, "template", "metadata", "labels", "app") in together
        for term in terms
    ):
        refuse(f"Deployment chuggy/{deployment} is not required onto the node the other three share the disk on")
artifacts = one("PersistentVolumeClaim", "chuggy", "chuggy-artifacts").get("spec") or {}
artifacts_class = one("StorageClass", None, artifacts.get("storageClassName"))
if (
    artifacts.get("accessModes"),
    artifacts_class.get("provisioner"),
    (artifacts_class.get("parameters") or {}).get("skuName"),
    artifacts_class.get("reclaimPolicy"),
) != (["ReadWriteOnce"], "disk.csi.azure.com", "StandardSSD_ZRS", "Retain"):
    refuse("chuggy-artifacts is not a ReadWriteOnce claim on a zone-redundant Azure Disk that is retained")
for document in everything:
    if "ReadWriteMany" in json.dumps(document.get("spec") if document.get("kind") != "HelmRelease" else None):
        refuse(f"{name(document)} claims ReadWriteMany, which no AKS volume here serves")

# What the core pool keeps when it runs short. The four on one disk rank
# highest, alike, by gtr's own `chuggy-durable`; every other Deployment of
# chuggy's, Ory's and the door's by `chuggy-serving` below it; Alloy by
# `chuggy-logs`, which preempts nothing and which `chuggy-serving` cannot preempt. `platform`
# declares all three and no other, none is a default, and nothing else a
# layer renders, a chart's values included, names a class.
DURABLE, SERVING, LOGS = "chuggy-durable", "chuggy-serving", "chuggy-logs"
SYSTEM_PRIORITY = 1_000_000_000
FOUR = {"chuggy-api", "chuggy-ticket-service", "chuggy-finalizer", "chuggy-worker-plane"}
PODS = ("Pod", "Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob")


def priority_class_names(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "priorityClassName" and inner:
                yield inner
            else:
                yield from priority_class_names(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from priority_class_names(inner)


def wanted_class(layer, document):
    if document.get("kind") != "Deployment" or layer not in ("chuggy", "ory", "door"):
        return None
    if layer == "chuggy" and document["metadata"]["name"] in FOUR:
        return DURABLE
    return SERVING


classes = {d["metadata"]["name"]: d for d in everything if d.get("kind") == "PriorityClass"}
declared = {d["metadata"]["name"] for d in documents.get("platform", []) if d.get("kind") == "PriorityClass"}
if set(classes) != {DURABLE, SERVING, LOGS} or declared != set(classes):
    refuse(f"the AKS layers declare the priority classes {sorted(classes)}, `platform` {sorted(declared)}, "
           f"not {DURABLE}, {SERVING} and {LOGS} in `platform`")
for document in classes.values():
    if document.get("globalDefault"):
        refuse(f"PriorityClass {document['metadata']['name']} is every unnamed pod's")
durable, serving, logs = (classes.get(n) or {} for n in (DURABLE, SERVING, LOGS))
value = lambda document: document.get("value") or 0
preempts = lambda document: document.get("preemptionPolicy", "PreemptLowerPriority") == "PreemptLowerPriority"
if not 0 < value(serving) <= value(logs) < value(durable) < SYSTEM_PRIORITY:
    refuse(f"the classes do not rank {SERVING}, then {LOGS} or alike, then {DURABLE}, above zero and below the system's")
if not (preempts(durable) and preempts(serving)) or logs.get("preemptionPolicy") != "Never":
    refuse(f"{DURABLE} and {SERVING} do not preempt, or {LOGS} does")
gtr_durable = [
    d
    for d in kustomize(ROOT / "cluster" / "apps")
    if d.get("kind") == "PriorityClass" and d["metadata"]["name"] == DURABLE
]
if [durable] != gtr_durable:
    refuse(f"{DURABLE} on AKS is not gtr's")
for layer, rendered_layer in documents.items():
    for document in rendered_layer:
        if document.get("kind") == "HelmRelease":
            chart_values = dig(document, "spec", "values") or {}
            named = sorted(priority_class_names(chart_values))
            if (layer, document["metadata"]["name"]) == ("monitoring", "alloy"):
                if named != [LOGS] or dig(chart_values, "controller", "priorityClassName") != LOGS:
                    refuse(f"layer {layer}: Alloy's pods are not ranked by {LOGS}")
            elif named:
                refuse(f"layer {layer}: {name(document)}'s values name the priority classes {named}")
            continue
        if document.get("kind") not in PODS:
            continue
        pod = (document.get("spec") or {}) if document["kind"] == "Pod" else pod_spec(document)
        named, wanted = pod.get("priorityClassName"), wanted_class(layer, document)
        if named != wanted:
            refuse(f"layer {layer}: {name(document)} is ranked by the priority class {named}, not {wanted}")

# Ory on chug.gy: each value gtr's Hydra and Kratos files give that names a host
# is told again by the variable Ory reads for that path, made chug.gy's. A
# list may carry, after gtr's, what AKS alone runs: the door's products, which
# a sign-in the door starts returns to (cluster/aks/door/).
AKS_ONLY = {"SELFSERVICE_ALLOWED_RETURN_URLS": ["https://chug.chug.gy", "https://identity.chug.gy"]}


def config_urls(value, path=()):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from config_urls(inner, path + (key,))
    elif isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        if any("vteng.io" in v for v in value):
            yield path, value
    elif isinstance(value, str) and "vteng.io" in value:
        yield path, value


for deployment, config in (("hydra", "hydra.yaml"), ("kratos", "kratos.yaml")):
    environment = {
        e["name"]: e.get("value")
        for c in dig(one("Deployment", "ory", deployment), "spec", "template", "spec", "containers") or []
        if c["name"] == deployment
        for e in c.get("env") or []
    }
    for path, value in config_urls(yaml.safe_load((ROOT / "cluster" / "apps" / "ory" / config).read_text())):
        variable = "_".join(path).upper()
        told = environment.get(variable)
        if isinstance(value, list):
            told = json.loads(told) if told else None
            wanted = [aks(v) for v in value] + AKS_ONLY.get(variable, [])
        else:
            wanted = aks(value)
        if told != wanted:
            refuse(f"Deployment ory/{deployment} is told {variable}={told!r}, not {wanted!r}")
hydra_environment = {
    e["name"]: e.get("value")
    for c in dig(one("Deployment", "ory", "hydra"), "spec", "template", "spec", "containers") or []
    if c["name"] == "hydra"
    for e in c.get("env") or []
}
if hydra_environment.get("OAUTH2_GRANT_REFRESH_TOKEN_ROTATION_GRACE_PERIOD") != "30s":
    refuse("Hydra does not let a refresh token be used again for 30s, so two refreshes at once end the sign-in")
kratos_environment = {
    e["name"]: e.get("value")
    for c in dig(one("Deployment", "ory", "kratos"), "spec", "template", "spec", "containers") or []
    for e in c.get("env") or []
}
if kratos_environment.get("SESSION_COOKIE_DOMAIN") != "chug.gy":
    refuse("Kratos's session cookie is not chug.gy's, so app.chug.gy does not read a sign-in at id.chug.gy")
if (kratos_environment.get("SERVE_PUBLIC_CORS_ENABLED"), json.loads(kratos_environment.get("SERVE_PUBLIC_CORS_ALLOWED_ORIGINS") or "[]")) != (
    "true",
    ["https://app.chug.gy", "https://chug.chug.gy"],
):
    refuse("Kratos does not answer exactly two origins, https://app.chug.gy and https://chug.chug.gy")
ui_environment = {
    e["name"]: e.get("value")
    for c in dig(one("Deployment", "ory", "ory-ui"), "spec", "template", "spec", "containers") or []
    for e in c.get("env") or []
}
if ui_environment.get("KRATOS_BROWSER_URL") != "https://id.chug.gy":
    refuse("the sign-in pages send a browser to a Kratos other than id.chug.gy")
headlamp_environment = {e["name"]: e.get("value") for e in headlamp.get("env") or []}
if (headlamp_environment.get("OIDC_ISSUER_URL"), headlamp_environment.get("OIDC_CALLBACK_URL")) != (
    "https://auth.chug.gy",
    "https://headlamp.chug.gy/oidc-callback",
):
    refuse("Headlamp does not sign in at auth.chug.gy and back to headlamp.chug.gy")
site_environment = {
    e["name"]: e.get("value")
    for c in dig(one("Deployment", "chug-gy", "chug-gy"), "spec", "template", "spec", "containers") or []
    for e in c.get("env") or []
}
if site_environment.get("CHUG_SITE_OIDC_ISSUER") != "https://auth.chug.gy":
    refuse("the chug.gy site does not sign in at auth.chug.gy, this cluster's Hydra")
grafana_ini = dig(stack, "grafana", "grafana.ini") or {}
if (dig(grafana_ini, "server", "root_url"), dig(grafana_ini, "auth.generic_oauth", "auth_url")) != (
    "https://grafana.chug.gy",
    "https://auth.chug.gy/oauth2/auth",
):
    refuse("Grafana is not grafana.chug.gy signing in at auth.chug.gy")
gtr_grafana = next(
    dig(document, "spec", "values", "grafana") or {}
    for document in yaml.safe_load_all((ROOT / "cluster" / "apps" / "monitoring.yaml").read_text())
    if document
    and document.get("kind") == "HelmRelease"
    and document["metadata"]["name"] == grafana_sign_in.RELEASE
)
for section, key in grafana_sign_in.HELD:
    if dig(grafana_ini, section, key) != dig(gtr_grafana, "grafana.ini", section, key):
        refuse(f"Grafana's grafana.ini [{section}] {key} is not gtr's, which tests/grafana-sign-in.py holds")
for arm in grafana_sign_in.NAMED + grafana_sign_in.WHOLE:
    if dig(stack, "grafana", arm) != gtr_grafana.get(arm):
        refuse(f"Grafana's {arm} is not gtr's, which tests/grafana-sign-in.py holds")

# Every public host an Ingress serves is chug.gy's and routed by the tunnel to
# Traefik, which routes it by that Ingress; the tunnel routes nothing an
# Ingress does not serve, and answers every other host 404.
TRAEFIK = "http://traefik.kube-system.svc.cluster.local:80"
ingress_hosts = set()
for document in everything:
    hosts = []
    if document.get("kind") == "Ingress":
        hosts = [rule.get("host") for rule in dig(document, "spec", "rules") or []]
    elif document.get("kind") == "HelmRelease" and dig(document, "spec", "values", "ingress", "enabled"):
        hosts = dig(document, "spec", "values", "ingress", "hosts") or []
    for host in hosts:
        if not isinstance(host, str) or not (host == "chug.gy" or host.endswith(".chug.gy")):
            refuse(f"{name(document)} serves {host!r}, not a chug.gy host")
        ingress_hosts.add(host)
grafana_hosts = dig(stack, "grafana", "ingress", "hosts") or []
ingress_hosts.update(grafana_hosts)
if grafana_hosts != ["grafana.chug.gy"]:
    refuse(f"Grafana serves {grafana_hosts}, not grafana.chug.gy")
routes = [
    yaml.safe_load(d["data"]["config.yaml"])
    for d in documents.get("tunnel", [])
    if d.get("kind") == "ConfigMap" and "config.yaml" in (d.get("data") or {})
]
rules = (routes[0].get("ingress") or []) if len(routes) == 1 else []
if not rules or rules[-1] != {"service": "http_status:404"}:
    refuse("the tunnel's routes do not end in one answering every other host 404")
# gtr's names the cutover keeps serving here (cutover/hosts.py, SERVED) are
# routed too, each sent as the chug.gy name whose Ingress serves it; every
# other route is an Ingress's own name, sent as itself.
_spec = importlib.util.spec_from_file_location("cutover_hosts", ROOT / "cutover" / "hosts.py")
cutover_hosts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cutover_hosts)
SERVED_AS = {old: cutover_hosts.MOVED[old] for old in cutover_hosts.SERVED}
# And the paths of a redirected name it serves here (SERVED_PATHS): that
# name's rules are one for each path, anchored at both ends and sent as its
# chug.gy name, then one answering the rest of the name 404, and no other
# rule names it. cloudflared takes the first rule that matches, and finds a
# path's expression anywhere in the request's path unless it is anchored.
for old, paths in cutover_hosts.SERVED_PATHS.items():
    new = cutover_hosts.MOVED[old]
    wanted = [
        {"hostname": old, "path": "^" + re.escape(path) + "$", "service": TRAEFIK,
         "originRequest": {"httpHostHeader": new}}
        for path in paths
    ] + [{"hostname": old, "service": "http_status:404"}]
    if [rule for rule in rules if rule.get("hostname") == old] != wanted:
        refuse(f"the tunnel does not serve gtr's {old} at {paths} alone, as {new}, and answer the rest 404")
    if new not in ingress_hosts:
        refuse(f"the tunnel sends gtr's {old} as {new}, which no Ingress serves")
# A chug.gy name of which some paths alone are public, as the job identity
# issuer's: its rules are one for each path, anchored at both ends and sent to
# Traefik as itself, then one answering the rest of the name 404, and its
# Ingress serves it. tests/job-identity-issuer.py holds which paths.
PATHS_ALONE = {"oidc.chug.gy"}
for host in sorted(PATHS_ALONE):
    mine = [rule for rule in rules if rule.get("hostname") == host]
    if (
        len(mine) < 2
        or mine[-1] != {"hostname": host, "service": "http_status:404"}
        or any(
            set(rule) != {"hostname", "path", "service"}
            or rule["service"] != TRAEFIK
            or not (str(rule["path"]).startswith("^") and str(rule["path"]).endswith("$"))
            for rule in mine[:-1]
        )
    ):
        refuse(f"the tunnel does not serve {host} at anchored paths alone, as itself, and answer the rest 404")
by_host = [
    rule
    for rule in rules[:-1]
    if rule.get("hostname") not in cutover_hosts.SERVED_PATHS and rule.get("hostname") not in PATHS_ALONE
]
routed = {rule.get("hostname"): rule.get("service") for rule in by_host}
for rule in by_host:
    host, origin = rule.get("hostname"), rule.get("originRequest")
    if "path" in rule:
        refuse(f"the tunnel routes part of {host} alone: {rule['path']}")
    if rule.get("service") != TRAEFIK:
        refuse(f"the tunnel sends {host} to {rule.get('service')}, not Traefik")
    if host in SERVED_AS:
        if origin != {"httpHostHeader": SERVED_AS[host]} or SERVED_AS[host] not in ingress_hosts:
            refuse(f"the tunnel does not send gtr's {host} as {SERVED_AS[host]}, an Ingress's host")
    elif origin is not None:
        refuse(f"the tunnel changes how it sends {host}: {origin}")
if (set(routed) - set(SERVED_AS)) | PATHS_ALONE != ingress_hosts or not set(SERVED_AS) <= set(routed):
    refuse(f"the tunnel routes {sorted(routed)}, the Ingresses serve {sorted(ingress_hosts)}"
           f" and the cutover keeps {sorted(SERVED_AS)}")
for host in ("chug.gy", "www.chug.gy", "track-record.chug.gy", "sirdocalot.chug.gy"):
    if host not in routed:
        refuse(f"the tunnel does not route {host}")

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
# Grafana's sign-in admits the same people, by the ids after that prefix.
company_view = dig(one("ClusterRoleBinding", None, "chuggy-company-view"), "subjects") or []
for subject in company_view:
    if not subject.get("name", "").startswith("aks:jwt:chuggy:"):
        refuse(f"chuggy-company-view binds {subject.get('name')}, whom AKS never names")
admitted = grafana_sign_in.EXPRESSION.fullmatch(
    str(dig(grafana_ini, grafana_sign_in.OAUTH, "groups_attribute_path"))
)
if not admitted or set(json.loads(admitted["ids"])) != {
    subject.get("name", "").removeprefix("aks:jwt:chuggy:") for subject in company_view
}:
    refuse("chuggy-company-view does not name the people Grafana's sign-in admits")

# The git service is a standing pod, so it runs on the core pool: the worker
# pool holds code agents wrote, alone, and scales to none between runs, which
# a standing pod there would prevent. Its pod neither tolerates that pool's
# taint nor selects its nodes, and its namespace enforces `restricted`.
WORKER_ROLE = "chuggy.dev/node-role"
git = dig(one("Deployment", "chuggy-git", "git"), "spec", "template", "spec") or {}
for toleration in git.get("tolerations") or []:
    if toleration.get("key") in (WORKER_ROLE, None):
        refuse(f"chuggy-git's pod tolerates {toleration}, which admits it to the worker pool")
placement = json.dumps({k: git.get(k) for k in ("nodeSelector", "affinity", "nodeName")})
if WORKER_ROLE in placement:
    refuse(f"chuggy-git's pod is placed by {WORKER_ROLE}, the worker pool's")
if dig(one("Namespace", None, "chuggy-git"), "metadata", "labels", "pod-security.kubernetes.io/enforce") != "restricted":
    refuse("chuggy-git does not enforce the restricted pod security standard")
# Its image is the one the build system builds from ./Dockerfile there, at a
# fabric commit, on a base named by digest.
GIT_IMAGE = re.compile(r"\$\{REGISTRY_LOGIN_SERVER\}/chuggy-git/server:[0-9a-f]{40}")
git_images = {c.get("image") for c in (git.get("containers") or []) + (git.get("initContainers") or [])}
if not git_images or any(not GIT_IMAGE.fullmatch(image or "") for image in git_images):
    refuse(f"chuggy-git runs {sorted(map(str, git_images))}, not chuggy-git/server at a fabric commit")
for line in (AKS / "chuggy-git" / "Dockerfile").read_text().splitlines():
    if line.upper().startswith("FROM ") and not re.search(r"@sha256:[0-9a-f]{64}(\s|$)", line):
        refuse(f"chuggy-git's Dockerfile builds on {line[5:].strip()}, not a digest")

# The Hosting API holds the hosting account's key, so it is let nothing in.
HOSTING = "chuggy-hosting"
POD_KINDS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob"}
hosting_workloads = sorted(
    name(d) for d in everything if d.get("kind") in POD_KINDS and d["metadata"].get("namespace") == HOSTING
)
if hosting_workloads != [f"Deployment {HOSTING}/api"]:
    refuse(f"{HOSTING} runs {hosting_workloads}, not the Deployment api alone")
hosting = pod_spec(one("Deployment", HOSTING, "api"))
hosting_containers = [c.get("name") for c in hosting.get("containers") or []]
if hosting_containers != ["api"]:
    refuse(f"{HOSTING}'s api runs the containers {hosting_containers}, not api alone")
if hosting.get("initContainers"):
    refuse(f"{HOSTING}'s api runs the initContainers {[c.get('name') for c in hosting['initContainers']]}")
HOSTING_IMAGE = re.compile(r"\$\{REGISTRY_LOGIN_SERVER\}/chuggy-hosting/api:[0-9a-f]{40}@sha256:[0-9a-f]{64}")
for container in (hosting.get("containers") or []) + (hosting.get("initContainers") or []):
    if not HOSTING_IMAGE.fullmatch(str(container.get("image"))):
        refuse(f"{HOSTING}'s {container.get('name')} runs {container.get('image')}, not chuggy-hosting/api by tag and digest")
for toleration in hosting.get("tolerations") or []:
    if toleration.get("key") in (WORKER_ROLE, None):
        refuse(f"{HOSTING}'s pod tolerates {toleration}, which admits it to the worker pool")
if WORKER_ROLE in json.dumps({k: hosting.get(k) for k in ("nodeSelector", "affinity", "nodeName")}):
    refuse(f"{HOSTING}'s pod is placed by {WORKER_ROLE}, the worker pool's")
hosting_enforces = dig(one("Namespace", None, HOSTING), "metadata", "labels", "pod-security.kubernetes.io/enforce")
if hosting_enforces != "restricted":
    refuse(f"{HOSTING} enforces {hosting_enforces!r}, not the restricted pod security standard")
for ingress in (d for d in everything if d.get("kind") == "Ingress" and d["metadata"].get("namespace") == HOSTING):
    refuse(f"{name(ingress)} routes into {HOSTING}")
hosting_policies = [
    d for d in everything if d.get("kind") == "NetworkPolicy" and d["metadata"].get("namespace") == HOSTING
]
if not any(
    (d.get("spec") or {}).get("podSelector") == {} and "Ingress" in ((d.get("spec") or {}).get("policyTypes") or [])
    for d in hosting_policies
):
    refuse(f"no NetworkPolicy in {HOSTING} isolates every pod there for ingress")
PRIVATE = {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"}
KUBE_DNS = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
}


def egress_allowed(rule):
    ports, peers = rule.get("ports") or [], rule.get("to") or []
    if not ports or not peers:
        return False
    only = lambda port, protocols: all(
        p.get("port") == port and "endPort" not in p and p.get("protocol", "TCP") in protocols for p in ports
    )
    if only(53, {"UDP", "TCP"}) and all(peer == KUBE_DNS for peer in peers):
        return True
    blocks = all(set(peer) == {"ipBlock"} for peer in peers)
    if only(443, {"TCP"}) and blocks and all(PRIVATE <= set(peer["ipBlock"].get("except") or []) for peer in peers):
        return True
    return only(5432, {"TCP"}) and blocks


for policy in hosting_policies:
    spec = policy.get("spec") or {}
    for rule in spec.get("ingress") or []:
        refuse(f"{name(policy)} admits {rule}")
    for rule in spec.get("egress") or []:
        if not egress_allowed(rule):
            refuse(f"{name(policy)} lets out {rule}, which is not 53 to kube-dns, 443 to public addresses or 5432")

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

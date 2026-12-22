#!/usr/bin/env python3
"""Refuse an AKS registry front that could write, serve without the pool
plane's authorization, or serve or read more than runners pull, read off
`kubectl kustomize` output and never off the files.

    aks-registry-public.py <repository root>

THE FRONT IS A PULL-THROUGH CACHE OVER THE CONTAINER REGISTRY
(cluster/aks/registry-public/registry-public.yaml's header), so gtr's
registry-public.py, whose helpers this reuses, cannot read it as it reads
gtr's: there is no volume of the registry's to hold read-only. What keeps it
safe is spread over objects that each read correctly while another is wrong,
and each is held:

- Every Ingress in `chuggy-registry` puts every request to the pool plane's
  /registry/authorize first, without trusting the client's forwarded headers,
  routes registry.chug.gy and never gtr's host, and routes `/v2/` and the
  repositories runners pull, each as `/v2/<repository>/`, and no other path.
- Those repositories are read off chuggy's render: each one the scheduler's
  and the pool plane's settings name under the internal host, which is what
  an assignment, its runtime or a chat host's image can be. README.md's row
  for the front names the same, since it is what the operator grants.
- Every pod an Ingress reaches is a Distribution whose configuration proxies
  `https://${REGISTRY_LOGIN_SERVER}` with the credential helper it mounts and
  no credential of its own, is read-only and refuses deletion, and keeps its
  cache on an emptyDir and claims no volume. Its environment cannot override
  the file, and the helper is told the same host.
- It runs as `registry-public`, the account Terraform federates, annotated
  with REGISTRY_FRONT_CLIENT_ID, labelled for the webhook, mounting no API
  token; and no other pod runs in the namespace, since anything that could
  would run as that account.
- Traefik alone reaches it, by gtr's NetworkPolicy, and gtr's Middleware is
  the one it names, both object for object; the namespace denies the rest,
  and no egress reaches the instance metadata service or Azure's host
  address.
- The tunnel routes the front's host.
- The helper, run against a stand-in `wget`, answers a credential for the
  registry alone, refuses another host before sending anything, refuses an
  answer with no token, and puts no token on a command line.

- `infra/azure/registry-front.json`, the grant Terraform reads for the
  front's identity, is its account and a read of exactly the repositories the
  README's row names, and nothing else: no write, no other key.
- `infra/azure/registry.tf` uses that file as the front's only entry, maps
  `read` to Container Registry Repository Reader and `write` to Writer, and
  makes every grant to the workload identities (the build system's and the
  front's) through one local and one role assignment, held whole as
  `terraform fmt` writes them: their condition, their principal, and the
  precondition that stops a plan granting the front more than that file's
  reads. A grant built any other way (an expression, a second entry, a role
  swapped, a condition loosened) is refused rather than parsed.
- Nothing else in `infra/azure` names the front's identity but its client-id
  output, nothing reaches the workload identities but by name or through the
  two loops that make them and their grants, and no override or `.tf.json` file sits beside `registry.tf` to
  change it unseen.

WHAT THIS CANNOT SEE: that the grant Terraform applied is the one in
these files, and that the role's condition holds it to them; that the pool plane
answers as gtr's does; and what AKS accepts, which is a server-side dry run.
"""

import importlib.util
import ipaddress
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

root = Path(sys.argv[1]) if len(sys.argv) == 2 else None
if root is None:
    raise SystemExit("usage: aks-registry-public.py <repository root>")

# From the tree, not beside this file: a check runs this file alone.
spec = importlib.util.spec_from_file_location("registry_public", root / "tests/registry-public.py")
gtr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gtr)

NAMESPACE = gtr.NAMESPACE
HOST = "registry.chug.gy"
PRODUCTION = gtr.HOST
LAYER = root / "cluster/aks/registry-public"
UPSTREAM = "${REGISTRY_LOGIN_SERVER}"
ACCOUNT = "registry-public"
CLIENT_ID = "${REGISTRY_FRONT_CLIENT_ID}"
INTERNAL = "registry.chuggy.internal"
NEVER = [ipaddress.ip_address("169.254.169.254"), ipaddress.ip_address("168.63.129.16")]


def refuse(message):
    raise SystemExit(f"aks-registry-public: {message}")


def render(path):
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        refuse(f"{path} does not render: {result.stderr.strip()}")
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def in_namespace(documents, kind):
    return [d for d in documents if d.get("kind") == kind and d["metadata"].get("namespace") == NAMESPACE]


# --- the repositories runners pull ------------------------------------------

def pulled():
    """Each repository chuggy's scheduler and pool plane hand off the cluster."""
    found = set()
    pattern = re.compile(rf"{re.escape(INTERNAL)}/([a-z0-9][a-z0-9/._-]*)@sha256:")
    for document in render(root / "cluster/chuggy"):
        if document.get("kind") != "Deployment" or document["metadata"]["name"] not in (
            "chuggy-scheduler",
            "chuggy-pool-plane",
        ):
            continue
        for container in document["spec"]["template"]["spec"]["containers"]:
            for variable in container.get("env") or []:
                found.update(pattern.findall(variable.get("value") or ""))
    if "chuggy/worker" not in found or "chuggy/chat" not in found:
        refuse(f"chuggy's render names {sorted(found)}, without the worker or chat image: the reading is wrong")
    return found


REPOSITORIES = pulled()

readme = (root / "README.md").read_text()
rows = [line for line in readme.splitlines() if line.startswith(f"| `{NAMESPACE}/{ACCOUNT}` |")]
if len(rows) != 1:
    refuse(f"README.md has {len(rows)} rows for `{NAMESPACE}/{ACCOUNT}`, not one")
listed = set(re.findall(r"`([a-z0-9][a-z0-9/._-]*)`", rows[0].split("|")[3]))
if listed != REPOSITORIES:
    refuse(f"README.md grants the front {sorted(listed)}, and runners pull {sorted(REPOSITORIES)}")

front = json.loads((root / "infra/azure/registry-front.json").read_text())
if not isinstance(front, dict) or set(front) != {"account", "read"}:
    refuse("infra/azure/registry-front.json holds more or less than the front's account and its reads")
if front["account"] != f"{NAMESPACE}/{ACCOUNT}":
    refuse(f"infra/azure/registry-front.json's grant is for {front['account']}, not {NAMESPACE}/{ACCOUNT}")
granted = front["read"]
if not isinstance(granted, list) or not all(isinstance(r, str) for r in granted) or len(set(granted)) != len(granted):
    refuse("infra/azure/registry-front.json's reads are not a list of distinct repository names")
if set(granted) != REPOSITORIES:
    refuse(f"infra/azure/registry-front.json lets the front read {sorted(granted)}, and runners pull {sorted(REPOSITORIES)}")
if "registry-front" in json.loads((root / "infra/azure/registry-pushes.json").read_text()):
    refuse("infra/azure/registry-pushes.json has an entry for the front, beside registry-front.json")

# Every grant to the workload identities, the front's among them, is made by
# this local and this resource, held whole: which identity gets which role on which repositories,
# by whole name or by prefix, under which condition, and the preconditions
# that stop a plan granting the front more than registry-front.json's reads.
# A change to either is a change to this test.
GRANTS = (
    '  registry_grants = merge([\n'
    '    for identity, lists in local.registry_access : {\n'
    '      for access in ["read", "write"] : "${identity}-${access}" => {\n'
    '        identity     = identity\n'
    '        access       = access\n'
    '        repositories = lists[access]\n'
    '        source       = lookup(lists, "source", "registry-pushes.json")\n'
    '      } if length(lookup(lists, access, [])) > 0\n'
    '    }\n'
    '  ]...)\n'
)
ASSIGNMENT = (
    'resource "azurerm_role_assignment" "registry_repositories" {\n'
    '  for_each = local.registry_grants\n'
    '\n'
    '  scope                = azurerm_container_registry.main.id\n'
    '  role_definition_name = local.registry_roles[each.value.access]\n'
    '  principal_id         = azurerm_user_assigned_identity.workload[each.value.identity].principal_id\n'
    '  principal_type       = "ServicePrincipal"\n'
    '  description          = "${each.value.access} on ${join(", ", each.value.repositories)} (${each.value.source})"\n'
    '\n'
    '  condition_version = "2.0"\n'
    '  condition = join("\\n", [\n'
    '    "(",\n'
    '    " (",\n'
    '    join("\\n  AND\\n", [for action in sort(data.azurerm_role_definition.registry[each.value.access].permissions[0].data_actions) : "  !(ActionMatches{\'${action}\'})"]),\n'
    '    " )",\n'
    '    " OR",\n'
    '    " (",\n'
    '    join("\\n  OR\\n", [\n'
    '      for repository in each.value.repositories :\n'
    '      endswith(repository, "/")\n'
    '      ? "  @Request[Microsoft.ContainerRegistry/registries/repositories:name] StringStartsWithIgnoreCase \'${repository}\'"\n'
    '      : "  @Request[Microsoft.ContainerRegistry/registries/repositories:name] StringEqualsIgnoreCase \'${repository}\'"\n'
    '    ]),\n'
    '    " )",\n'
    '    ")",\n'
    '  ])\n'
    '\n'
    '  lifecycle {\n'
    '    # The grants name, beside each identity, the account it is federated\n'
    "    # with: a grant whose identity is not that account's, the build's and the\n"
    "    # publisher's swapped, stops the plan rather than letting a build write a\n"
    '    # release.\n'
    '    precondition {\n'
    '      condition     = local.registry_access[each.value.identity].account == "${local.workload_identities[each.value.identity].namespace}/${local.workload_identities[each.value.identity].service_account}"\n'
    '      error_message = "The grants name ${local.registry_access[each.value.identity].account} for ${each.value.identity}, which is federated with ${local.workload_identities[each.value.identity].namespace}/${local.workload_identities[each.value.identity].service_account}."\n'
    '    }\n'
    '\n'
    "    # The front serves the internet. Its grant is registry-front.json's\n"
    '    # reads and nothing more: no write, and no repository matched by prefix.\n'
    '    precondition {\n'
    '      condition = each.value.identity != "registry-front" || (\n'
    '        each.value.access == "read"\n'
    '        && toset(each.value.repositories) == toset(local.registry_front.read)\n'
    '        && alltrue([for repository in each.value.repositories : !endswith(repository, "/")])\n'
    '      )\n'
    '      error_message = "The front\'s grant is ${each.value.access} on ${join(", ", each.value.repositories)}; it may only read registry-front.json\'s repositories, each by its whole name."\n'
    '    }\n'
    '\n'
    '    precondition {\n'
    '      condition     = length(data.azurerm_role_definition.registry[each.value.access].permissions[0].actions) == 0\n'
    '      error_message = "${local.registry_roles[each.value.access]} grants control-plane actions, which a repository condition does not reach."\n'
    '    }\n'
    '  }\n'
    '}\n'
)

terraform = (root / "infra/azure/registry.tf").read_text()
everywhere = "\n".join(path.read_text() for path in sorted((root / "infra/azure").glob("*.tf")))
EXACT = [
    '  registry_front  = jsondecode(file("${path.module}/registry-front.json"))\n',
    "  registry_access = merge(local.registry_pushes, {\n"
    '    registry-front = merge(local.registry_front, { source = "registry.tf" })\n'
    "  })\n",
    "  registry_roles = {\n"
    '    read  = "Container Registry Repository Reader"\n'
    '    write = "Container Registry Repository Writer"\n'
    "  }\n",
    GRANTS,
    ASSIGNMENT,
]
for text in EXACT:
    if terraform.count(text) != 1:
        refuse(f"infra/azure/registry.tf does not hold, once, {text.strip().splitlines()[0]!r} as this test expects it")
azure = root / "infra/azure"
overriding = sorted(
    path.name for path in azure.iterdir()
    if path.name.endswith(".tf.json") or path.name == "override.tf" or path.name.endswith("_override.tf")
)
if overriding:
    refuse(f"infra/azure has {overriding}, which Terraform reads beside or over registry.tf and this test does not")
front_identity = 'azurerm_user_assigned_identity.workload["registry-front"]'
if everywhere.count(front_identity) != 1:
    refuse(f"infra/azure names {front_identity} {everywhere.count(front_identity)} times; once is outputs.tf's client id, and a grant to it goes through registry.tf's for_each alone")
# A grant that loops over every workload identity reaches the front without
# naming it. So the identities are reached by name everywhere, but in the two
# places that loop over them by design: the federated credentials, and the
# grants above, held whole.
LOOPED = {
    "azurerm_user_assigned_identity.workload[each.key].id",
    "azurerm_user_assigned_identity.workload[each.value.identity].principal_id",
}
for reference in re.findall(r"azurerm_user_assigned_identity\.workload\b[^\s,)}]*", everywhere):
    if not re.fullmatch(r'azurerm_user_assigned_identity\.workload\["[a-z0-9-]+"\]\.[a-z_]+', reference) and reference not in LOOPED:
        refuse(f"infra/azure reaches the workload identities as {reference}, not one by name; a grant made that way reaches the front unseen")
for reference in LOOPED:
    if everywhere.count(reference) != 1:
        refuse(f"infra/azure has {reference} {everywhere.count(reference)} times, not once")
looping = len(re.findall(r"^\s*for_each\s*=\s*local\.workload_identities\s*$", everywhere, re.M))
if looping != 2 or "local.workload_identities :" in everywhere or "values(local.workload_identities" in everywhere or "keys(local.workload_identities" in everywhere:
    refuse("infra/azure loops over local.workload_identities somewhere but the identities and their federated credentials")
for name, text, where in [
    ("registry_front", everywhere, "infra/azure"),
    ("registry_access", everywhere, "infra/azure"),
    ("registry_roles", everywhere, "infra/azure"),
    # identities.tf names the identity `registry-front` too; a second grant
    # entry, which would override the first in the merge, is in this file.
    ("registry-front", terraform, "infra/azure/registry.tf"),
]:
    assigned = len(re.findall(rf'^\s*"?{re.escape(name)}"?\s*[=:]', text, re.M))
    if assigned != 1:
        refuse(f"{where} assigns {name} {assigned} times, not once")

# --- the routes -------------------------------------------------------------

documents = render(LAYER)
ingresses = in_namespace(documents, "Ingress")
if not ingresses:
    refuse(f"no Ingress in {NAMESPACE}")
wanted = {("/v2/", "Exact")} | {(f"/v2/{repository}/", "Prefix") for repository in REPOSITORIES}
reached = {}
declared = gtr.pods(documents)
for ingress in ingresses:
    name = ingress["metadata"]["name"]
    gtr.authorized(documents, ingress)
    if "defaultBackend" in ingress["spec"]:
        refuse(f"Ingress {name} has a default backend, which routes every path")
    for rule in ingress["spec"].get("rules") or []:
        if rule.get("host") != HOST:
            refuse(f"Ingress {name} routes {rule.get('host')!r}, not {HOST}")
        paths = {(p.get("path"), p.get("pathType")) for p in (rule.get("http") or {}).get("paths") or []}
        if paths != wanted:
            refuse(f"Ingress {name} routes {sorted(paths)}, not {sorted(wanted)}")
    for service_name in gtr.backends(ingress):
        selector = gtr.named(documents, "Service", service_name)["spec"].get("selector") or {}
        selected = [pod for pod in declared if gtr.selects(selector, pod[1])]
        if not selected:
            refuse(f"Service {service_name} selects no pod this gate can read")
        reached.update((pod[0], pod) for pod in selected)
if PRODUCTION == HOST:
    refuse("the front's host is gtr's")

others = [pod[0] for pod in declared if pod[0] not in reached]
if others:
    refuse(f"{others} run in {NAMESPACE}, where anything may run as {ACCOUNT}")

# --- the pod ----------------------------------------------------------------

account = gtr.named(documents, "ServiceAccount", ACCOUNT)
if (account["metadata"].get("annotations") or {}).get("azure.workload.identity/client-id") != CLIENT_ID:
    refuse(f"ServiceAccount {ACCOUNT} is not annotated with {CLIENT_ID}")
if account.get("automountServiceAccountToken") is not False:
    refuse(f"ServiceAccount {ACCOUNT} mounts an API token")

credential_script = (LAYER / "acr-credential.sh").read_text()
for described, labels, pod in reached.values():
    if pod.get("serviceAccountName") != ACCOUNT or pod.get("automountServiceAccountToken") is not False:
        refuse(f"{described} does not run as {ACCOUNT} without an API token")
    if labels.get("azure.workload.identity/use") != "true":
        refuse(f"{described} is not labelled for the workload identity webhook")
    if pod.get("initContainers") or len(pod.get("containers") or []) != 1:
        refuse(f"{described} is not a pod of one container, which is what this gate reads")
    entry = pod["containers"][0]
    configuration = gtr.configuration(documents, described, entry, pod)
    env = {variable["name"]: variable.get("value") for variable in entry.get("env") or []}
    if env.get("UPSTREAM") != UPSTREAM:
        refuse(f"{described} tells its credential helper {env.get('UPSTREAM')!r}, not {UPSTREAM}")

    proxy = configuration.get("proxy") or {}
    if proxy.get("remoteurl") != f"https://{UPSTREAM}":
        refuse(f"{described} proxies {proxy.get('remoteurl')!r}, not https://{UPSTREAM}")
    if proxy.get("username") or proxy.get("password"):
        refuse(f"{described} carries a credential of its own for the registry")
    command = (proxy.get("exec") or {}).get("command") or ""
    mounts = [
        m for m in entry.get("volumeMounts") or []
        if command.startswith(m["mountPath"].rstrip("/") + "/") and not m.get("subPath")
    ]
    volumes = {volume["name"]: volume for volume in pod.get("volumes") or []}
    source = volumes.get(mounts[0]["name"], {}).get("configMap") if len(mounts) == 1 else None
    key = command[len(mounts[0]["mountPath"].rstrip("/")) + 1:] if len(mounts) == 1 else None
    data = (gtr.named(documents, "ConfigMap", source["name"]).get("data") or {}) if source else {}
    if data.get(key) != credential_script:
        refuse(f"{described}'s credential helper {command!r} is not acr-credential.sh from a ConfigMap")
    if not (source.get("defaultMode", 0o644) & stat.S_IXOTH):
        refuse(f"{described} mounts its credential helper without execute permission")

    storage = configuration.get("storage") or {}
    if ((storage.get("maintenance") or {}).get("readonly") or {}).get("enabled") is not True:
        refuse(f"{described} is reachable through the public Ingress and is not read-only")
    if (storage.get("delete") or {}).get("enabled") is not False:
        refuse(f"{described} is reachable through the public Ingress and does not disable delete")
    drivers = set(storage) - {"delete", "maintenance", "cache", "redirect", "tag"}
    if drivers != {"filesystem"}:
        refuse(f"{described} stores in {sorted(drivers)}, not its own filesystem")
    directory = (storage["filesystem"] or {}).get("rootdirectory")
    under = [m for m in entry.get("volumeMounts") or [] if m["mountPath"] == directory]
    if len(under) != 1 or "emptyDir" not in volumes.get(under[0]["name"], {}):
        refuse(f"{described} does not cache under {directory} on an emptyDir")
    for name, volume in volumes.items():
        if not ({"configMap", "emptyDir"} & set(volume)):
            refuse(f"{described} has the volume {name!r}, which holds more than a cache")

# --- the network ------------------------------------------------------------

policies = in_namespace(documents, "NetworkPolicy")
if not any(
    p["spec"].get("podSelector") == {} and set(p["spec"].get("policyTypes") or []) == {"Ingress", "Egress"}
    and not p["spec"].get("ingress") and not p["spec"].get("egress")
    for p in policies
):
    refuse(f"{NAMESPACE} has no NetworkPolicy denying every pod's ingress and egress")

gtr_documents = render(root / "cluster/apps")
for kind, name in (("NetworkPolicy", "registry-public-admits-traefik"), ("Middleware", "pool-plane-authorizes-pulls")):
    if gtr.named(documents, kind, name)["spec"] != gtr.named(gtr_documents, kind, name)["spec"]:
        refuse(f"{kind} {NAMESPACE}/{name} is not gtr's")
admitted = [p["metadata"]["name"] for p in policies if p["spec"].get("ingress")]
if admitted != ["registry-public-admits-traefik"]:
    refuse(f"{admitted} admit ingress in {NAMESPACE}, where Traefik alone is admitted")

for policy in policies:
    for rule in policy["spec"].get("egress") or []:
        if not rule.get("to"):
            refuse(f"NetworkPolicy {policy['metadata']['name']} allows egress to everywhere")
        for peer in rule["to"]:
            block = peer.get("ipBlock")
            if not block:
                continue
            network = ipaddress.ip_network(block["cidr"])
            excepted = [ipaddress.ip_network(e) for e in block.get("except") or []]
            for address in NEVER:
                if address in network and not any(address in e for e in excepted):
                    refuse(f"NetworkPolicy {policy['metadata']['name']} allows egress to {address}")

# --- the tunnel ---------------------------------------------------------------

tunnel = [d for d in render(root / "cluster/aks/tunnel") if d.get("kind") == "ConfigMap"]
routes = [yaml.safe_load(d["data"]["config.yaml"]) for d in tunnel if "config.yaml" in (d.get("data") or {})]
if len(routes) != 1 or HOST not in {rule.get("hostname") for rule in routes[0].get("ingress") or []}:
    refuse(f"the AKS tunnel does not route {HOST}")

# --- the credential helper ----------------------------------------------------

STAND_IN = """#!/bin/sh
# wget, as acr-credential.sh calls it: -q -T 30 -O FILE --post-file=FILE URL.
printf '%s\\n' "$*" >> "$LOG/argv"
out= post= url=
for argument; do
  case $argument in
    --post-file=*) post=${argument#--post-file=} ;;
    https://*) url=$argument ;;
  esac
done
while [ $# -gt 0 ]; do [ "$1" = -O ] && out=$2; shift; done
cat "$post" >> "$LOG/bodies"; echo >> "$LOG/bodies"
case $url in
  https://login.example/tenant/oauth2/v2.0/token) echo '{"access_token" : "entra.access-token"}' > "$out" ;;
  https://acr.example/oauth2/exchange) printf '%s\\n' "$EXCHANGE" > "$out" ;;
  *) exit 8 ;;
esac
"""


def helper(host, exchange='{"refresh_token":"acr.refresh-token"}'):
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        (scratch / "bin").mkdir()
        wget = scratch / "bin/wget"
        wget.write_text(STAND_IN)
        wget.chmod(0o755)
        (scratch / "federated").write_text("federated.token\n")
        env = {
            "PATH": f"{scratch / 'bin'}:{os.environ['PATH']}",
            "LOG": str(scratch),
            "TMPDIR": str(scratch),
            "EXCHANGE": exchange,
            "UPSTREAM": "acr.example",
            "AZURE_CLIENT_ID": "client",
            "AZURE_TENANT_ID": "tenant",
            "AZURE_FEDERATED_TOKEN_FILE": str(scratch / "federated"),
            "AZURE_AUTHORITY_HOST": "https://login.example/",
        }
        result = subprocess.run(
            ["sh", str(LAYER / "acr-credential.sh"), "get"],
            input=host, capture_output=True, text=True, env=env,
        )
        read = lambda name: (scratch / name).read_text() if (scratch / name).exists() else ""
        return result, read("argv"), read("bodies")


result, argv, bodies = helper("acr.example")
answer = '{"ServerURL":"acr.example","Username":"00000000-0000-0000-0000-000000000000","Secret":"acr.refresh-token"}\n'
if result.returncode != 0 or result.stdout != answer:
    refuse(f"the credential helper answered {result.stdout!r} ({result.returncode}): {result.stderr.strip()}")
if "client_assertion=federated.token" not in bodies or "access_token=entra.access-token" not in bodies:
    refuse("the credential helper did not exchange the federated token, then Entra's, in the request bodies")
if any(token in argv for token in ("federated.token", "entra.access-token", "acr.refresh-token")):
    refuse("the credential helper put a token on wget's command line")

result, argv, _ = helper("elsewhere.example")
if result.returncode == 0 or result.stdout or argv:
    refuse("the credential helper answered for a host that is not the registry, or asked anything first")

result, _, _ = helper("acr.example", exchange='{"error":"denied"}')
if result.returncode == 0 or result.stdout:
    refuse("the credential helper answered when the registry gave it no refresh token")

print(
    f"AKS registry front: {', '.join(sorted(reached))} behind {HOST} proxies the Container Registry "
    f"read-only, authorized, for {', '.join(sorted(REPOSITORIES))}"
)

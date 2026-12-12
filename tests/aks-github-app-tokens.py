#!/usr/bin/env python3
"""Refuse an AKS token minter that does not mint what gtr's host mints, or that
can write more than it mints, read off `kubectl kustomize` output.

usage: aks-github-app-tokens.py HOST_APPS_AND_TOKENS REPOSITORY_ROOT

gtr's host mints four tokens (hosts/gtr, `chuggy.githubAppTokens`), which
tests/contract-publish-token.py, runner-release-token.py and
worker-admit-token.py hold to the pods that mount them. On AKS the
`github-app-token-minter` layer mints them, and a token that differs from the
host's in any of the following is one those pods were not held against.

WHAT IS HELD, OF THE MINTER'S tokens.json AS ITS LAYER RENDERS IT:

- it mints the host's entries, by the host's names, and no other;
- each is the same App, installation, repository and permissions as the
  host's, under the same Secret name and the key `token`, and is minted from
  that App's key in the Key Vault, `chuggy-github-app-<App>-private-key`;
- the three release tokens go into `chuggy-publish`, where chuggy's publish
  steps run apart from every build, and the admit token into `chuggy-admit`,
  as on gtr; nothing goes into `chuggy-build`, and the worker App mints
  nothing;
- the script refreshes each well inside the hour GitHub gives a token, and
  signs the App's JWT for the time the host does.

AND OF WHAT IT MAY WRITE:

- the ClusterRole bound to `minter` creates Secrets and patches the four
  names, nothing else, and nothing else is bound to `minter`;
- the admission policy holding the minter is bound to deny, matches the
  minter's writes to Secrets, and allows the four (namespace, name) pairs of
  tokens.json and no other, an Opaque Secret carrying `token`, labelled, and an
  update only of a labelled one;
- the minter runs as `minter` in `github-app-token-minter`, by the workload
  identity TOKEN_MINTER_CLIENT_ID names, mounts no Secret, and is the only pod
  there;
- README.md's table under "GitHub App tokens" is tokens.json.

WHAT THIS CANNOT SEE: whether the CEL means what it says, which the API
server decides; whether an App is installed where its installation says;
and the Key Vault grants, which an operator makes.
"""

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

LAYER = "github-app-token-minter"
NAMESPACE = "github-app-token-minter"
ACCOUNT = "minter"
USER = f"system:serviceaccount:{NAMESPACE}:{ACCOUNT}"
POLICY = "github-app-token-minter-writes-its-tokens"
CONFIG = "tokens.json"
SCRIPT = "minter.py"
LABEL = "chuggy.dev/managed-by"
# Where a token the host delivers into a namespace goes on AKS.
MOVED = {"chuggy-build": "chuggy-publish", "chuggy-admit": "chuggy-admit"}
BUILD = "chuggy-build"
# The host's refresh timer and JWT, modules/github-app-token.nix.
HOUR = 3600
JWT_SECONDS = 540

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
        raise SystemExit(f"aks-github-app-tokens: {path} does not render: {result.stderr.strip()}")
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def of(documents, kind, name=None, namespace=None):
    return [
        d
        for d in documents
        if d.get("kind") == kind
        and (name is None or d["metadata"].get("name") == name)
        and (namespace is None or d["metadata"].get("namespace") == namespace)
    ]


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: aks-github-app-tokens.py HOST_APPS_AND_TOKENS REPOSITORY_ROOT")
    host = json.load(open(sys.argv[1], encoding="utf-8"))
    root = Path(sys.argv[2]).resolve()
    host_apps, host_tokens = host["apps"], host["tokens"]

    layers = {d["metadata"]["name"]: d for d in kustomize(root / "cluster" / "aks" / "flux")}
    if LAYER not in layers:
        raise SystemExit(f"aks-github-app-tokens: cluster/aks/flux declares no layer `{LAYER}`")
    rendered = kustomize(root / layers[LAYER]["spec"]["path"])
    # `chuggy` and `chuggy-migrate` read chuggy's release, rendered as
    # tests/aks-release-layer.py builds one.
    spec = importlib.util.spec_from_file_location("aks_release_layer", root / "tests" / "aks-release-layer.py")
    release_layer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release_layer)
    try:
        everything = [d for layer in layers.values() for d in release_layer.render(root, layer)]
    except release_layer.Unrenderable as error:
        raise SystemExit(f"aks-github-app-tokens: {error}")

    configmaps = [d for d in of(rendered, "ConfigMap", namespace=NAMESPACE) if CONFIG in (d.get("data") or {})]
    if len(configmaps) != 1 or SCRIPT not in configmaps[0]["data"]:
        raise SystemExit(f"aks-github-app-tokens: the layer renders no one ConfigMap carrying {CONFIG} and {SCRIPT}")
    configmap = configmaps[0]
    config = json.loads(configmap["data"][CONFIG])
    apps, tokens = config["apps"], config["tokens"]

    tokens_are_the_hosts(host_apps, host_tokens, apps, tokens)
    script_refreshes_in_time(configmap["data"][SCRIPT])
    pairs = {f"{t['namespace']}/{t['secretName']}" for t in tokens.values()}
    rights_are_the_least(everything, {t["secretName"] for t in tokens.values()})
    policy_holds_the_minter(rendered, pairs)
    pod_is_the_minter(everything, configmap["metadata"]["name"])
    readme_is_the_list(root / "README.md", apps, tokens)

    for failure in failures:
        print(f"aks-github-app-tokens: {failure}", file=sys.stderr)
    if failures:
        sys.exit(1)
    print(f"aks-github-app-tokens: {len(tokens)} tokens from {len(apps)} Apps, held to the host's")


def tokens_are_the_hosts(host_apps, host_tokens, apps, tokens):
    if set(tokens) != set(host_tokens):
        refuse(f"the minter mints {sorted(tokens)}, and the host {sorted(host_tokens)}")
    by_id = {app["appId"]: name for name, app in host_apps.items()}
    if len(by_id) != len(host_apps):
        refuse("two of the host's Apps share an id")
    for name, app in apps.items():
        if host_apps.get(name, {}).get("appId") != app["appId"]:
            refuse(f"the minter's App {name} is {app['appId']}, and the host's is {host_apps.get(name, {}).get('appId')}")
        if app["keyVaultSecret"] != f"chuggy-github-app-{name}-private-key":
            refuse(f"the minter reads the {name} App's key from {app['keyVaultSecret']}")
    if "worker" in {t["app"] for t in tokens.values()}:
        refuse("the minter mints as the worker App, which no host token is minted as")
    if set(apps) != {t["app"] for t in tokens.values()}:
        refuse(f"the minter reads the keys of {sorted(apps)}, and mints as {sorted({t['app'] for t in tokens.values()})}")

    for name in sorted(set(tokens) & set(host_tokens)):
        ours, theirs = tokens[name], host_tokens[name]
        where = f"token {name}"
        if by_id.get(theirs["appId"]) != ours["app"] or apps.get(ours["app"], {}).get("appId") != theirs["appId"]:
            refuse(f"{where} is minted as the {ours['app']} App, and the host mints it as {by_id.get(theirs['appId'])}")
        if theirs["privateKeyFile"] != host_apps.get(ours["app"], {}).get("privateKeyFile"):
            refuse(f"{where} is minted on the host from a key file not its App's")
        for field in ("installationId", "repository", "secretName"):
            if ours[field] != theirs[field]:
                refuse(f"{where} has {field} {ours[field]}, and the host's {theirs[field]}")
        permissions = {"contents": theirs["permission"], **theirs["extraPermissions"]}
        if ours["permissions"] != permissions:
            refuse(f"{where} asks for {ours['permissions']}, and the host for {permissions}")
        if theirs["secretFormat"] != "token":
            refuse(f"{where} is written by the host as {theirs['secretFormat']}, and the minter writes `token`")
        if len(theirs["namespaces"]) != 1 or MOVED.get(theirs["namespaces"][0]) != ours["namespace"]:
            refuse(f"{where} goes into {ours['namespace']}, and the host's into {theirs['namespaces']}, which on AKS is {[MOVED.get(n) for n in theirs['namespaces']]}")
    for name, token in tokens.items():
        if token["namespace"] == BUILD:
            refuse(f"token {name} goes into {BUILD}, where a build runs whatever commit it was given")
        if token["app"] == "admit" and token["namespace"] != "chuggy-admit":
            refuse(f"token {name}, the admit App's, goes into {token['namespace']}")
        if token["app"] == "portal" and token["namespace"] != "chuggy-publish":
            refuse(f"token {name}, the portal App's, goes into {token['namespace']}")


def script_refreshes_in_time(text):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory, SCRIPT)
        path.write_text(text)
        spec = importlib.util.spec_from_file_location("minter", path)
        minter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(minter)
    if not 0 < minter.REFRESH_SECONDS <= HOUR // 2:
        refuse(f"the minter refreshes a token every {minter.REFRESH_SECONDS}s, and a token lives {HOUR}s")
    if not 0 < minter.RETRY_SECONDS < minter.REFRESH_SECONDS:
        refuse(f"the minter retries after {minter.RETRY_SECONDS}s, not sooner than it refreshes")
    if (minter.JWT_SECONDS, minter.JWT_BACKDATE_SECONDS) != (JWT_SECONDS, 60):
        refuse("the minter signs its JWT for another time than the host's")
    if minter.LABELS != {LABEL: "github-app-token"} or minter.KEY != "token":
        refuse("the minter writes another label or key than the host")


def rights_are_the_least(everything, names):
    subject = {"kind": "ServiceAccount", "name": ACCOUNT, "namespace": NAMESPACE}
    bindings = [
        d
        for d in everything
        if d.get("kind") in ("RoleBinding", "ClusterRoleBinding")
        and any({k: s.get(k) for k in subject} == subject for s in d.get("subjects") or [])
    ]
    if [(d["kind"], d["roleRef"]) for d in bindings] != [
        ("ClusterRoleBinding", {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": LAYER})
    ]:
        refuse(f"`minter` is bound to {[(d['kind'], d['roleRef'].get('name')) for d in bindings]}, not ClusterRole {LAYER} alone")
    roles = of(everything, "ClusterRole", LAYER)
    if len(roles) != 1:
        refuse(f"the AKS layers render {len(roles)} ClusterRoles {LAYER}")
        return
    if roles[0].get("aggregationRule"):
        refuse(f"ClusterRole {LAYER} aggregates other roles")
    rules = sorted(
        (tuple(r.get("apiGroups") or []), tuple(r.get("resources") or []), tuple(sorted(r.get("verbs") or [])), tuple(sorted(r.get("resourceNames") or [])))
        for r in roles[0].get("rules") or []
    )
    expected = sorted([(("",), ("secrets",), ("create",), ()), (("",), ("secrets",), ("patch",), tuple(sorted(names)))])
    if rules != expected:
        refuse(f"ClusterRole {LAYER} grants {rules}, not create on Secrets and patch on {sorted(names)}")


def policy_holds_the_minter(rendered, pairs):
    policies = of(rendered, "ValidatingAdmissionPolicy", POLICY)
    bindings = of(rendered, "ValidatingAdmissionPolicyBinding", POLICY)
    if len(policies) != 1 or len(bindings) != 1:
        refuse(f"the layer renders {len(policies)} ValidatingAdmissionPolicy and {len(bindings)} bindings {POLICY}, not one each")
        return
    binding = bindings[0]["spec"]
    if binding != {"policyName": POLICY, "validationActions": ["Deny"]}:
        refuse(f"the binding of {POLICY} is {binding}, not Deny for every request it matches")
    spec = policies[0]["spec"]
    if spec.get("failurePolicy") != "Fail" or spec.get("paramKind"):
        refuse(f"{POLICY} does not fail closed, or reads a parameter")
    rules = (spec.get("matchConstraints") or {}).get("resourceRules") or []
    if not any(
        r.get("apiGroups") == [""] and r.get("resources") == ["secrets"] and {"CREATE", "UPDATE"} <= set(r.get("operations") or [])
        for r in rules
    ) or set(spec.get("matchConstraints") or {}) != {"resourceRules"}:
        refuse(f"{POLICY} does not match every creation and update of a Secret")
    conditions = [c.get("expression", "").strip() for c in spec.get("matchConditions") or []]
    if conditions != [f'request.userInfo.username == "{USER}"']:
        refuse(f"{POLICY} matches {conditions}, not the minter's requests")
    expressions = [" ".join(v.get("expression", "").split()) for v in spec.get("validations") or []]
    allowed = [set(re.findall(r'"([a-z0-9-]+/[a-z0-9-]+)"', e)) for e in expressions if "request.namespace" in e]
    if allowed != [pairs]:
        refuse(f"{POLICY} allows {allowed}, and the minter writes {sorted(pairs)}")
    for needed, what in (
        ('object.type == "Opaque"', "an Opaque Secret"),
        ('object.data.all(key, key == "token")', "`token` alone"),
        (f'object.metadata.labels["{LABEL}"] == "github-app-token"', "the host's label"),
        (f'oldObject.metadata.labels["{LABEL}"] == "github-app-token"', "an update only of a labelled Secret"),
    ):
        if not any(needed in e for e in expressions):
            refuse(f"{POLICY} does not hold the minter to {what}")


def pod_is_the_minter(everything, configmap):
    accounts = of(everything, "ServiceAccount", ACCOUNT, NAMESPACE)
    if len(accounts) != 1 or accounts[0]["metadata"].get("annotations") != {
        "azure.workload.identity/client-id": "${TOKEN_MINTER_CLIENT_ID}"
    }:
        refuse(f"ServiceAccount {NAMESPACE}/{ACCOUNT} is not annotated with TOKEN_MINTER_CLIENT_ID alone")
    workloads = [
        d
        for d in everything
        if d["metadata"].get("namespace") == NAMESPACE
        and d.get("kind") in ("Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Pod", "ReplicaSet")
    ]
    if [(d["kind"], d["metadata"]["name"]) for d in workloads] != [("Deployment", ACCOUNT)]:
        refuse(f"{NAMESPACE} runs {[(d['kind'], d['metadata']['name']) for d in workloads]}, not the Deployment {ACCOUNT} alone")
        return
    template = workloads[0]["spec"]["template"]
    pod = template["spec"]
    if pod.get("serviceAccountName") != ACCOUNT:
        refuse(f"the minter runs as {pod.get('serviceAccountName')}, not {ACCOUNT}")
    if (template["metadata"].get("labels") or {}).get("azure.workload.identity/use") != "true":
        refuse("the minter's pod is not labelled for workload identity")
    if workloads[0]["spec"].get("replicas") != 1:
        refuse("the minter runs other than one replica")
    if any("secret" in v or "projected" in v for v in pod.get("volumes") or []):
        refuse("the minter mounts a Secret, and its keys are the Key Vault's alone")
    if [v.get("configMap", {}).get("name") for v in pod.get("volumes") or []] != [configmap]:
        refuse(f"the minter does not mount {configmap}, its script and list, alone")
    (container,) = pod["containers"]
    env = {e["name"]: e.get("value") for e in container.get("env") or []}
    if env.get("KEY_VAULT_URI") != "${KEY_VAULT_URI}" or any("valueFrom" in e for e in container.get("env") or []):
        refuse("the minter is not given KEY_VAULT_URI, or reads its environment from elsewhere")
    if container.get("command", [])[-1:] != [f"/opt/github-app-token-minter/{SCRIPT}"]:
        refuse(f"the minter does not run {SCRIPT} as its layer renders it")


def readme_is_the_list(readme, apps, tokens):
    section = re.search(r"^### GitHub App tokens\n(.*?)(?=^#)", readme.read_text(), re.M | re.S)
    if not section:
        refuse("README.md has no section `### GitHub App tokens`")
        return
    rows = set()
    for line in section.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| `") and len(cells) == 5:
            rows.add(tuple(cells))
    expected = {
        (
            f"`{t['secretName']}`",
            f"`{t['namespace']}`",
            f"`{apps[t['app']]['keyVaultSecret']}`",
            f"`{t['repository']}`",
            ", ".join(f"`{k}: {v}`" for k, v in t["permissions"].items()),
        )
        for t in tokens.values()
    }
    if rows != expected:
        refuse(f"README.md's table under GitHub App tokens is {sorted(rows)}, and tokens.json {sorted(expected)}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""List every subject the cluster's RBAC lets get, list or watch a Secret, by
namespace, and refuse any that cluster/aks/secret-readers.json does not allow.

    kubectl get clusterroles,clusterrolebindings,roles,rolebindings -A -o json |
      python3 tests/aks-secret-readers.py cluster/aks/secret-readers.json

or with the JSON as a second argument. Exit 0 when every reader is allowed, 1
when one is not, 2 when the input or the allowlist cannot be read. It needs
python3 and nothing else, so an operator runs it where kubectl is.

A SUBJECT READS SECRETS IN A NAMESPACE when a RoleBinding there, or a
ClusterRoleBinding anywhere, binds it to a role with a rule whose API groups
hold "" or "*", whose resources hold `secrets` or "*", and whose verbs hold
get, list, watch or "*". A ClusterRoleBinding is every namespace, written "*".
A rule naming `resourceNames` reads only those Secrets, and is still a reader:
the allowlist says where, and the listing says which.

THE ALLOWLIST NAMES A SUBJECT AND THE NAMESPACES IT MAY READ IN, "*" for every
namespace, and why. A ServiceAccount is `ServiceAccount:<namespace>/<name>`, a
user `User:<name>`, a group `Group:<name>`. An entry allows exactly what it
names: a cluster-wide reader is refused unless its entry says "*". An entry
whose subject AKS creates and binds says `"installedBy": "AKS"`, and
tests/aks-secrets.py refuses a layer that creates or binds that subject.

WHAT THIS CANNOT SEE: Azure RBAC, which AKS checks before Kubernetes RBAC and
which is where a person's access to this cluster is granted; who may create a
pod that mounts a Secret, or impersonate a reader, or bind a role, each of
which reads a Secret by another road; and a role whose rules an aggregation
has not yet filled in, which the API server's copy, the one listed, has.
"""

import json
import sys
from collections import defaultdict

READS = {"get", "list", "watch", "*"}
EVERYWHERE = "*"


def unreadable(message):
    print(f"cannot run: {message}", file=sys.stderr)
    raise SystemExit(2)


def load(path, what):
    try:
        with (sys.stdin if path is None else open(path)) as source:
            return json.load(source)
    except (OSError, ValueError) as error:
        unreadable(f"{what} is not readable JSON: {error}")


def reading(rules):
    """None when no rule reads Secrets; else the Secrets' names, or None in
    the set for every Secret."""
    names = set()
    found = False
    for rule in rules or []:
        if not set(rule.get("apiGroups") or []) & {"", "*"}:
            continue
        if not set(rule.get("resources") or []) & {"secrets", "*"}:
            continue
        if not set(rule.get("verbs") or []) & READS:
            continue
        found = True
        names.update(rule.get("resourceNames") or [None])
    return names if found else None


def subject_key(subject, binding_namespace):
    kind = subject.get("kind")
    if kind == "ServiceAccount":
        return f"ServiceAccount:{subject.get('namespace') or binding_namespace}/{subject.get('name')}"
    return f"{kind}:{subject.get('name')}"


def readers(items):
    """{subject: {namespace: {(binding, names)}}}"""
    cluster_roles = {}
    roles = {}
    for item in items:
        metadata = item.get("metadata") or {}
        if item.get("kind") == "ClusterRole":
            cluster_roles[metadata.get("name")] = reading(item.get("rules"))
        elif item.get("kind") == "Role":
            roles[(metadata.get("namespace"), metadata.get("name"))] = reading(item.get("rules"))

    found = defaultdict(lambda: defaultdict(set))
    for item in items:
        kind = item.get("kind")
        if kind not in ("ClusterRoleBinding", "RoleBinding"):
            continue
        metadata = item.get("metadata") or {}
        namespace = metadata.get("namespace") if kind == "RoleBinding" else EVERYWHERE
        ref = item.get("roleRef") or {}
        if ref.get("kind") == "ClusterRole":
            names = cluster_roles.get(ref.get("name"))
        elif kind == "RoleBinding" and ref.get("kind") == "Role":
            names = roles.get((namespace, ref.get("name")))
        else:
            names = None
        if names is None:
            continue
        shown = "every Secret" if None in names else ", ".join(sorted(names))
        binding = f"{kind} {metadata.get('namespace') + '/' if kind == 'RoleBinding' else ''}{metadata.get('name')}"
        for subject in item.get("subjects") or []:
            found[subject_key(subject, metadata.get("namespace"))][namespace].add(f"{binding} -> {ref.get('kind')} {ref.get('name')} ({shown})")
    return found


def allowed(allowlist):
    entries = allowlist.get("readers") if isinstance(allowlist, dict) else None
    if not isinstance(entries, list):
        unreadable("the allowlist has no `readers` list")
    allow = {}
    for entry in entries:
        subject = entry.get("subject") if isinstance(entry, dict) else None
        namespaces = entry.get("namespaces") if isinstance(entry, dict) else None
        if (
            not isinstance(subject, str)
            or not isinstance(namespaces, list)
            or not namespaces
            or not all(isinstance(n, str) and n for n in namespaces)
            or not str(entry.get("why") or "").strip()
        ):
            unreadable(f"the allowlist entry {entry!r} is not a subject, its namespaces and why")
        if entry.get("installedBy", "AKS") != "AKS":
            unreadable(f"the allowlist entry for {subject} says installedBy {entry.get('installedBy')!r}, and only AKS is known")
        if subject in allow:
            unreadable(f"the allowlist names {subject} twice")
        allow[subject] = set(namespaces)
    return allow


def main(argv):
    if len(argv) not in (2, 3):
        unreadable("usage: aks-secret-readers.py <allowlist.json> [rbac.json]")
    allow = allowed(load(argv[1], argv[1]))
    listing = load(argv[2] if len(argv) == 3 else None, "the RBAC listing")
    items = listing.get("items") if isinstance(listing, dict) else None
    if not isinstance(items, list) or not any(i.get("kind") == "ClusterRoleBinding" for i in items):
        unreadable("the RBAC listing holds no ClusterRoleBinding, so it is not a cluster's")

    refused = []
    for subject, namespaces in sorted(readers(items).items()):
        permitted = allow.get(subject, set())
        for namespace, via in sorted(namespaces.items()):
            ok = EVERYWHERE in permitted or namespace in permitted
            print(f"{'  ' if ok else '! '}{subject} reads Secrets in {namespace}")
            for line in sorted(via):
                print(f"      via {line}")
            if not ok:
                refused.append(f"{subject} reads Secrets in {namespace}, which the allowlist does not allow")
    for line in refused:
        print(line, file=sys.stderr)
    if refused:
        return 1
    print("Secret readers: every one allowed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

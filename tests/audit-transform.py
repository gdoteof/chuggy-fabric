#!/usr/bin/env python3
"""Hold the Kubernetes audit log's filter to the rows it may drop.

    audit-transform.py <repository root>

infra/azure/monitoring.tf's transformation decides which rows of
AKSAuditAdmin are never stored. Its KQL is held to one shape, two patterns
each under its verb, and the patterns are run here over sample rows: a dry-run
patch and a lease's update are dropped. A write that only carries their text
in another parameter is kept. So is a `dryRun=All` the API server may not
honour: any other verb's, and one in a query padded past the parameters it
reads. It does not run KQL.
"""

import re
import sys
from pathlib import Path

SHAPE = re.compile(
    r'source \| where case\( '
    r'Verb == "patch", iif\(RequestUri matches regex @"(?P<dry_run>[^"]+)", false, true\), '
    r'Verb == "update", iif\(RequestUri matches regex @"(?P<lease>[^"]+)", false, true\), '
    r'true\)'
)

LEASE = "/apis/coordination.k8s.io/v1/namespaces/kube-system/leases/cilium"
SECRET = "/api/v1/namespaces/chuggy/secrets/key"

# Enough parameters that the API server reads the whole query as empty.
PADDING = "&" * 10000

DROPPED = [
    ("patch", "/apis/scheduling.k8s.io/v1/priorityclasses/chuggy-logs"
              "?dryRun=All&fieldManager=kustomize-controller&force=true"),
    ("patch", SECRET + "?dryRun=All"),
    ("patch", SECRET + "?fieldManager=x&dryRun=All"),
    ("update", LEASE),
    ("update", LEASE + "?timeout=5s"),
]

KEPT = [
    ("", ""),
    ("update", ""),
    ("", LEASE),
    ("", SECRET + "?dryRun=All"),
    ("create", "/api/v1/namespaces/chuggy/secrets?dryRun=All"),
    ("create", "/api/v1/namespaces/chuggy/serviceaccounts/api/token?dryRun=All"),
    ("update", SECRET + "?dryRun=All"),
    ("delete", SECRET + "?dryRun=All"),
    ("deletecollection", "/api/v1/namespaces/chuggy/secrets?dryRun=All"),
    ("patch", SECRET + "?fieldManager=kustomize-controller&force=true"),
    ("patch", SECRET + "?fieldManager=dryRun=All"),
    ("patch", SECRET + "?fieldManager=x?dryRun=All"),
    ("patch", SECRET + "?fieldManager=x%26dryRun=All"),
    ("patch", SECRET + "?" + PADDING + "dryRun=All"),
    ("patch", SECRET + "?dryRun=All" + PADDING),
    ("patch", SECRET + "?" + PADDING + "dryRun=All" + PADDING),
    ("patch", SECRET + "?dryRun=Allx"),
    ("patch", SECRET + "?dryrun=all"),
    ("patch", SECRET + "?xdryRun=All"),
    ("update", SECRET + "/dryRun=All"),
    ("update", SECRET + "?fieldManager=" + LEASE),
    ("create", "/apis/coordination.k8s.io/v1/namespaces/kube-system/leases"),
    ("delete", LEASE),
    ("patch", LEASE),
    ("Update", LEASE),
    ("update", LEASE + "/status"),
    ("update", "/apis/example.com/v1/namespaces/kube-system/leases/cilium"),
]


def main(root):
    text = (Path(root) / "infra/azure/monitoring.tf").read_text()
    queries = re.findall(r"transform_kql\s*=\s*<<-KQL\n(.*?)\n\s*KQL\n", text, re.S)
    if len(queries) != 1 or text.count("transform_kql") != 1:
        return ["monitoring.tf does not hold exactly one transform_kql heredoc"]
    shape = SHAPE.fullmatch(" ".join(queries[0].split()))
    if not shape:
        return ["the transformation is not the shape this check reads"]
    dry_run, lease = re.compile(shape["dry_run"]), re.compile(shape["lease"])

    def dropped(verb, uri):
        pattern = {"patch": dry_run, "update": lease}.get(verb)
        return bool(pattern and pattern.search(uri))

    return [f"kept, and should be dropped: {row!s:.200}" for row in DROPPED if not dropped(*row)] + [
        f"dropped, and should be kept: {row!s:.200}" for row in KEPT if dropped(*row)]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: audit-transform.py <repository root>")
    found = main(sys.argv[1])
    for finding in found:
        print(f"audit-transform: {finding}", file=sys.stderr)
    sys.exit(1 if found else 0)

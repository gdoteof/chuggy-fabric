#!/usr/bin/env python3
"""Refuse a Terraform layer that would take a provider or a CLI nobody chose.

    terraform-pins.py <repository root>

A LAYER IS A DIRECTORY UNDER infra/ WITH TERRAFORM FILES, and each has a
versions.tf and a .terraform.lock.hcl. Nothing else under infra/ may change
what a layer requires: a `.tf.json` file, an override file (`override.tf`,
`*_override.tf`), a `module` block, and a `terraform` block, `required_version`
or `required_providers` in any other .tf file are refused, even in a comment,
but for backend.tf, which is comments and a `terraform` block holding one
`backend` of plain settings alone.
Every resource and data source belongs to a provider versions.tf requires, so
none is installed implicitly.

versions.tf IS ONE SHAPE, the one `terraform fmt` writes for one CLI range and
one exact version of each provider, and nothing else: no comment, no duplicate
key, no other block. Anything that reads differently to Terraform than to this
check is a different shape, and refused.

THE LOCK HOLDS EXACTLY THOSE PROVIDERS, at their full addresses, at those
versions, each with its release hashes, so `terraform init -upgrade` cannot
move one, and an upgrade is a change to both files in one pull request.

THE CLI HAS A CEILING. `required_version` is `>= A.B, <= X.Y.Z`, so an honest
newer Terraform refuses to run here until a change moves the ceiling.

What this cannot see is a lock that gains hashes at an unchanged version, as
`terraform init` without `-lockfile=readonly` writes when the registry's
checksums list more: that shows in the lock's diff.
"""

import re
import sys
from pathlib import Path

DEFAULT_HOST = "registry.terraform.io"
BUILTIN = {"terraform"}  # terraform_data, from terraform.io/builtin/terraform
VERSION = r"\d+\.\d+\.\d+"
ENTRY = rf'''    (\w+) = \{{
      source  = "([a-z0-9.-]+(?:/[a-z0-9_-]+){{1,2}})"
      version = "= ({VERSION})"
    \}}
'''
VERSIONS_TF = re.compile(
    rf'''terraform \{{
  required_version = ">= \d+\.\d+(?:\.\d+)?, <= {VERSION}"

  required_providers \{{
((?:{ENTRY})+)  \}}
\}}
'''
)
BACKEND_TF = re.compile(
    r'''(?:#[^\n]*\n)*terraform \{
  backend "\w+" \{
(?:    \w+ += [^\n{}]*\n)+  \}
\}
'''
)
LOCK_BLOCK = re.compile(r'^provider "([^"]+)" \{\n(.*?)^\}\n', re.S | re.M)

root = Path(sys.argv[1])
infra = root / "infra"
failures = []


def refuse(message):
    failures.append(message)


def address(source):
    parts = source.split("/")
    return "/".join([DEFAULT_HOST, *parts]) if len(parts) == 2 else source


def terraform_files(directory):
    return [p for p in directory.rglob("*") if p.is_file() and ".terraform" not in p.parts and (p.name.endswith(".tf") or p.name.endswith(".tf.json"))]


for path in terraform_files(infra):
    if path.name.endswith(".tf.json") or path.name == "override.tf" or path.name.endswith("_override.tf"):
        refuse(f"{path.relative_to(root)}: Terraform reads it over versions.tf")

layers = sorted({p.parent for p in terraform_files(infra)})
if not layers:
    refuse("no Terraform layer under infra/")

for layer_dir in layers:
    layer = str(layer_dir.relative_to(root))
    versions_tf = layer_dir / "versions.tf"
    lock_file = layer_dir / ".terraform.lock.hcl"
    if not versions_tf.is_file() or not lock_file.is_file():
        refuse(f"{layer}: no versions.tf or .terraform.lock.hcl")
        continue

    shape = VERSIONS_TF.fullmatch(versions_tf.read_text())
    if not shape:
        refuse(f"{layer}: versions.tf is not one CLI range and one exact version of each provider, as terraform fmt writes them")
        continue
    required = {}
    for name, source, version in re.findall(ENTRY, shape.group(1)):
        if name in {n for n, _ in required.values()} or address(source) in required:
            refuse(f"{layer}: versions.tf names {name} or {source} twice")
        required[address(source)] = (name, version)
    names = {name for name, _ in required.values()}

    for tf in sorted(layer_dir.glob("*.tf")):
        if tf.name == "versions.tf":
            continue
        text = tf.read_text()
        if tf.name == "backend.tf":
            if not BACKEND_TF.fullmatch(text):
                refuse(f"{layer}: backend.tf is not comments and one backend of plain settings")
            continue
        if re.search(r"\brequired_(version|providers)\b|^\s*(terraform|module)\b", text, re.M):
            refuse(f"{layer}: {tf.name} has a terraform or module block, or says what the layer requires")
        for kind, prefix in re.findall(r'^\s*(resource|data)\s+"([a-z0-9]+)_', text, re.M):
            if prefix not in names | BUILTIN:
                refuse(f"{layer}: {tf.name} has a {kind} of {prefix}, which versions.tf does not require")

    lock = lock_file.read_text()
    blocks = LOCK_BLOCK.findall(lock)
    if len(blocks) != len(re.findall(r"\bprovider\b", lock)):
        refuse(f"{layer}: the lock has a provider block this check cannot read")
    locked = {}
    for full, body in blocks:
        versions = re.findall(r'^  version\s+= "([^"]+)"$', body, re.M)
        locked[full] = versions[0] if len(versions) == 1 else None
        if not re.search(r'"zh:[0-9a-f]{64}"', body):
            refuse(f"{layer}: the lock holds {full} without its release hashes")

    for full, (_, version) in required.items():
        if full not in locked:
            refuse(f"{layer}: the lock does not hold {full}")
        elif locked[full] != version:
            refuse(f"{layer}: {full} is pinned to {version} and locked at {locked[full]}")
    for full in locked.keys() - required.keys():
        refuse(f"{layer}: the lock holds {full}, which versions.tf does not require")

for failure in failures:
    print(f"terraform pins: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
listed = ", ".join(str(layer.relative_to(root)) for layer in layers)
print(f"terraform pins: {listed} take one version of each provider and a CLI with a ceiling")

#!/usr/bin/env python3
"""Put Terraform 1.17.2 at $TOOLS_DIR/terraform.

    TOOLS_DIR=... python3 fetch-terraform.py

From HashiCorp's release archive for this machine's architecture, by a SHA-256
pinned here for each architecture the cluster's nodes run. A download whose
hash differs is refused and leaves nothing in $TOOLS_DIR, and an architecture
with no pin is refused. The archive is written inside $TOOLS_DIR and nowhere
else, since the root filesystem is read-only, and only its `terraform` member
is taken. Python's standard library alone, because the step's image has no curl
and no unzip. The address and the pins are this file's: nothing in the
environment moves either.

THE PINS' EVIDENCE. infra/azure/README.md ("Versions are exact") asks of a new
Terraform binary a record outside HashiCorp's publishing path, with a time
GitHub recorded before 2026-12-05. Each of these holds both hashes below:

  - pull request 4588 of upciti/wakemeops, merged 2026-11-11,
    blueprints/devops/terraform/ops2deb.lock.yml;
  - pull request 148 of theohbrothers/docker-terraform, merged 2026-11-12,
    variants/1.17.2/Dockerfile.

A new version moves under the same rule and stays inside infra/azure/versions.tf's
`required_version`. tests/azure-apply-steps.py holds it there.

Exit 0 with terraform in place, 1 on a refusal.
"""

import hashlib
import os
import platform
import sys
from pathlib import Path
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

VERSION = "1.17.2"
ADDRESS = "https://releases.hashicorp.com/terraform/{version}/terraform_{version}_linux_{arch}.zip"
PINS = {
    "amd64": "e6f16b2f0b137ee5729caa8c4e79a3bae4ee261acd198a1fcfa8584a6296605b",
    "arm64": "858e08c181a76b6b223e8c767a8e983922eebe2d062db949a2de66ce040c368c",
}
ARCHITECTURES = {"x86_64": "amd64", "aarch64": "arm64"}


class Refused(Exception):
    pass


def architecture(machine):
    """The release's name for a machine, or Refused where none is pinned."""
    arch = ARCHITECTURES.get(machine)
    if arch not in PINS:
        raise Refused(f"no Terraform build is pinned for {machine}")
    return arch


def install(tools, address, sha256):
    """Download the archive at `address` into `tools`, refuse it unless its
    SHA-256 is `sha256`, and put its `terraform` member at tools/terraform,
    executable. On any failure nothing this wrote is left."""
    archive = tools / "terraform.zip"
    target = tools / "terraform"
    try:
        digest = hashlib.sha256()
        with urlopen(address) as response, archive.open("wb") as out:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != sha256:
            raise Refused(f"{address} has SHA-256 {digest.hexdigest()}, not {sha256}")
        with ZipFile(archive) as zipped, zipped.open("terraform") as member, target.open("wb") as out:
            while chunk := member.read(1 << 20):
                out.write(chunk)
        target.chmod(0o755)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        archive.unlink(missing_ok=True)
    return target


def main():
    tools = os.environ.get("TOOLS_DIR")
    if not tools:
        print("fetch-terraform: TOOLS_DIR is unset or empty", file=sys.stderr)
        return 1
    try:
        arch = architecture(platform.machine())
        target = install(Path(tools), ADDRESS.format(version=VERSION, arch=arch), PINS[arch])
    except (Refused, OSError, KeyError, BadZipFile) as error:
        print(f"fetch-terraform: {error}", file=sys.stderr)
        return 1
    print(f"fetch-terraform: Terraform {VERSION} for linux_{arch} is at {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

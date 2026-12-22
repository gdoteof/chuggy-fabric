#!/bin/sh
# The orchestrator's image, built natively for linux/arm64 into an archive.
#
# The `build` step of `build-chug` runs this, after fetch.sh. It leaves
# WORK/image.tar, an OCI layout of the one image, and WORK/metadata.json,
# BuildKit's report of its digest, which `image.sh push` pushes. This step
# holds no credential and pushes nothing (build.yaml).
#
# ONE PLATFORM, linux/arm64, BUILT ON aarch64 OR NOT AT ALL: the cluster's
# nodes are Arm, and a node of another architecture would build under
# emulation or build the wrong platform.
#
# THE DOCKERFILE IS THE REPOSITORY'S, at its root, given AZURE=yes, with which
# chuggy-ai/chuggy's Dockerfile installs the server's Azure Key Vault support.
#
# NO CACHE IS IMPORTED OR EXPORTED. BuildKit's state is this pod's emptyDir,
# so a build starts from nothing a previous build wrote.
set -eu

refuse() {
  echo "build: $*" >&2
  exit 1
}

: "${SOURCE:?}" "${WORK:?}"

machine=$(uname -m)
[ "$machine" = aarch64 ] || refuse "this node is $machine, and the image is built for linux/arm64 on aarch64 alone"
[ -f "$SOURCE/Dockerfile" ] || refuse "Dockerfile is not a file of the commit"

mkdir -p "$WORK"
buildctl-daemonless.sh build \
  --frontend=dockerfile.v0 \
  --opt filename=Dockerfile \
  --opt platform=linux/arm64 \
  --opt build-arg:AZURE=yes \
  --local "context=$SOURCE" \
  --local "dockerfile=$SOURCE" \
  --output "type=oci,dest=$WORK/image.tar" \
  --metadata-file "$WORK/metadata.json" \
  --progress=plain
echo "build: built the linux/arm64 image on $machine"

#!/bin/sh
# One platform's half of an image, built natively, into an archive.
#
# The `build` step of `build-half` runs this, in a pod the run places on the
# builder pool of PLATFORM, after fetch.sh. It leaves WORK/image.tar, an OCI
# layout of the one image, and WORK/metadata.json, BuildKit's report of its
# digest; `image.sh push`, the next step, pushes them. build.yaml says why
# this step has no credential and pushes nothing.
#
# NATIVE OR NOTHING. A node of another architecture would build this half
# under emulation, or build the wrong platform and label it this one. The
# placement says which pool; this refuses to run anywhere else, and the push
# holds what it built to the platform.
#
# NO CACHE IS IMPORTED OR EXPORTED. BuildKit's state is this pod's emptyDir,
# so a build starts from nothing a previous build wrote and leaves nothing a
# later one reads.
set -eu

refuse() {
  echo "build: $*" >&2
  exit 1
}

: "${PLATFORM:?}" "${SOURCE:?}" "${CONTEXT:?}" "${DOCKERFILE:?}" "${WORK:?}"
TARGET=${TARGET:-}

case $PLATFORM in
  amd64) native=x86_64 ;;
  arm64) native=aarch64 ;;
  *) refuse "PLATFORM is '$PLATFORM', not amd64 or arm64" ;;
esac
machine=$(uname -m)
[ "$machine" = "$native" ] || refuse "this node is $machine, and the linux/$PLATFORM half is built on $native alone"

[ -d "$SOURCE/$CONTEXT" ] || refuse "$CONTEXT is not a directory of the commit"
[ -f "$SOURCE/$DOCKERFILE" ] || refuse "$DOCKERFILE is not a file of the commit"

mkdir -p "$WORK"
set -- \
  --frontend=dockerfile.v0 \
  --opt "filename=$(basename "$DOCKERFILE")" \
  --opt "platform=linux/$PLATFORM" \
  --local "context=$SOURCE/$CONTEXT" \
  --local "dockerfile=$(dirname "$SOURCE/$DOCKERFILE")" \
  --output "type=oci,dest=$WORK/image.tar" \
  --metadata-file "$WORK/metadata.json" \
  --progress=plain
[ -z "$TARGET" ] || set -- "$@" --opt "target=$TARGET"
buildctl-daemonless.sh build "$@"
echo "build: built the linux/$PLATFORM half on $machine"

#!/bin/sh
# One release of the orchestrator as one OCI artifact: a directory for each of
# the layers chug-migrate, chug-effects and chug-api, holding that layer's
# manifest as MANIFESTS carries it and an overlay that writes in what this
# build made. Flux's `chug-release` (../chug/release.yaml) takes the highest
# version, and a layer that reads it applies `./<layer>`.
#
# THE OVERLAY WRITES THE IMAGE AND THE COMMIT, AND NO NAME. The image is the
# digest the `tag` step answered. The Job keeps its name: its layer is
# `force`d, so a new image makes it again. A render that does not run the one
# image once is refused.
#
# ${REGISTRY_LOGIN_SERVER} STAYS A SETTING in the manifests and the image, for
# the layer that applies the release to fill in.
#
# THE VERSION IS THE CLOCK, `<seconds>.0.0`, AND MUST BE THE HIGHEST. The
# source takes the highest semantic version, so a tag that is one and is not
# below this one's fails the build: this release would never be selected.
set -eu

refuse() {
  echo "release: $*" >&2
  exit 1
}

: "${MANIFESTS:?}" "${WORK:?}" "${TAGS:?}" "${COMMIT:?}" "${DIGEST_FILE:?}" "${RELEASE:?}" "${RESULT_VERSION:?}"

hex() {
  case $1 in
    *[!0-9a-f]*) return 1 ;;
  esac
  [ "${#1}" -eq "$2" ]
}

hex "$COMMIT" 40 || refuse "$COMMIT is not a full commit hash"
digest=$(cat "$DIGEST_FILE")
case $digest in
  sha256:*) ;;
  *) refuse "$digest is not an image digest" ;;
esac
hex "${digest#sha256:}" 64 || refuse "$digest is not an image digest"
[ -f "$TAGS" ] || refuse "the step before listed no tags of $RELEASE in $TAGS"

# shellcheck disable=SC2016
image='${REGISTRY_LOGIN_SERVER}/chug/server@'$digest
rm -rf "$WORK"
for layer in chug-migrate chug-effects chug-api; do
  mkdir -p "$WORK/$layer"
  cp "$MANIFESTS/$layer.yaml" "$WORK/$layer/$layer.yaml"
  cat > "$WORK/$layer/kustomization.yaml" <<EOF
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - $layer.yaml
patches:
  - target:
      kind: (Deployment|Job)
    patch: |-
      - op: replace
        path: /spec/template/spec/containers/0/image
        value: $image
      - op: add
        path: /metadata/annotations/chug.chug.gy~1commit
        value: "$COMMIT"
EOF
  rendered=$(kubectl kustomize "$WORK/$layer")
  images=$(printf '%s\n' "$rendered" | sed -n 's/^ *\(- \)\{0,1\}image: //p')
  [ "$images" = "$image" ] || refuse "$layer runs the images $(echo $images), not $image alone"
done

seconds=$(date +%s)
version=$seconds.0.0
ahead=$(awk -v seconds="$seconds" '
  /^v?[0-9]+\.[0-9]+\.[0-9]+/ {
    major = $0
    sub(/^v/, "", major)
    sub(/\..*/, "", major)
    if (major + 0 >= seconds + 0) print
  }' "$TAGS")
[ -z "$ahead" ] || refuse "version $version is not above every version $RELEASE holds: $(echo $ahead)"

flux push artifact "oci://$RELEASE:$version" \
  --path "$WORK" \
  --source https://github.com/chuggy-ai/chuggy \
  --revision "main@sha1:$COMMIT" \
  --reproducible
echo "release: $RELEASE:$version runs $COMMIT at $digest"
printf '%s' "$version" > "$RESULT_VERSION"

#!/bin/sh
# What every step with a registry credential does to an image, by its first
# argument. build.yaml and publish.yaml say which step runs which. Each runs
# regctl, as the identity acr-login.sh signed this pod in as, and none runs
# anything a commit wrote.
#
#   served   whether IMAGE:COMMIT is there, as RESULT_SERVED `yes` or `no`
#   push     the half build-half.sh left in WORK, pushed under its digest
#   index    IMAGE:COMMIT written once, from the halves' digests
#   publish  STAGING:COMMIT copied to IMAGE:COMMIT, by its digest
#   tags     every tag of IMAGE, one a line, into TAGS, for publish.sh
#
# AN IMAGE IS THE SHAPE PLATFORMS SAYS, or it is refused. One platform is one
# image whose configuration is for it; `amd64 arm64` is an index listing
# linux/amd64 and then linux/arm64 and nothing else, each entry one image of
# its own platform. A tag that is there in another shape is never built or
# copied over: a commit's image is built once, and published once.
#
# THE TAG IS WRITTEN ONCE, AND LAST. A half is pushed under its digest and no
# tag, and held to its platform there. `index` writes IMAGE:COMMIT only once
# every half is held, so the tag never names one half alone or a half of the
# wrong platform; a run that fails before it leaves a commit the next run
# builds. A tag `index` finds already written is the answer, held to the shape,
# and nothing is written.
#
# A DIGEST A HALF REPORTS IS TRUSTED NO FURTHER THAN ITS REPOSITORY. It comes
# from the pod that ran the commit's Dockerfile, which could have written it.
# What `index` takes from it is an image already in IMAGE, the staging
# repository of this one image, of the half's platform: what the commit's
# code could have built there anyway.
#
# PUBLISH TAKES WHAT THE STAGING TAG NAMES, NOT WHAT A BUILD REPORTED. The tag
# STAGING:COMMIT is written by `index` alone, as the build identity, in a run
# admission held to the commit its source held; publish reads it itself and
# copies the digest it names. IMAGE:COMMIT that is there at another digest is
# refused, not overwritten.
set -eu

mode=${1:-}

refuse() {
  echo "image $mode: $*" >&2
  exit 1
}

: "${IMAGE:?}" "${HOME:?}"
case $IMAGE in
  */*) ;;
  *) refuse "$IMAGE names no repository under a registry" ;;
esac
case $IMAGE in
  *[!a-z0-9./_-]*) refuse "$IMAGE is not a registry and a repository" ;;
esac

commit() {
  case $COMMIT in
    *[!0-9a-f]*) refuse "$COMMIT is not a commit hash" ;;
  esac
  [ "${#COMMIT}" -eq 40 ] || refuse "$COMMIT is not a full commit hash"
}

platforms() {
  case $PLATFORMS in
    amd64 | arm64 | 'amd64 arm64') ;;
    *) refuse "PLATFORMS is '$PLATFORMS', not amd64, arm64 or 'amd64 arm64'" ;;
  esac
}

digest_of() {
  printf '%s' "$1" | grep -Eqx 'sha256:[0-9a-f]{64}' || refuse "$2 is '$1', which is not a digest"
}

# Each entry of an index, as its platform and its digest, one a line.
listing='{{ range .Manifests }}{{ .Platform.OS }}/{{ .Platform.Architecture }} {{ .Digest }}{{ println }}{{ end }}'

# Whether the manifest REF names is one image or an index, or its media type
# when it is neither.
kind() {
  type=$(regctl manifest get "$1" --format '{{ .GetDescriptor.MediaType }}')
  case $type in
    application/vnd.oci.image.manifest.v1+json | application/vnd.docker.distribution.manifest.v2+json) echo 'one image' ;;
    application/vnd.oci.image.index.v1+json | application/vnd.docker.distribution.manifest.list.v2+json) echo 'an index' ;;
    *) echo "$type" ;;
  esac
}

# REPOSITORY@DIGEST held to being one image for linux/PLATFORM, or refused
# with WHY appended.
one_image() {
  what=$(kind "$1@$2")
  [ "$what" = 'one image' ] || refuse "the linux/$3 image at $1@$2 is $what, not one image$4"
  config=$(regctl image config "$1@$2" --format '{{ .OS }}/{{ .Architecture }}')
  [ "$config" = "linux/$3" ] || refuse "the linux/$3 image at $1@$2 is an image for '$config'$4"
}

# REPOSITORY@DIGEST held to the shape PLATFORMS says, or refused with WHY.
shaped() {
  case $PLATFORMS in
    *' '*)
      what=$(kind "$1@$2")
      [ "$what" = 'an index' ] || refuse "$1@$2 is $what, not an index of linux/amd64 and linux/arm64$3"
      listed=$(regctl manifest get "$1@$2" --format "$listing")
      amd64=$(printf '%s\n' "$listed" | sed -n '1s/^linux\/amd64 \(sha256:[0-9a-f]\{64\}\)$/\1/p')
      arm64=$(printf '%s\n' "$listed" | sed -n '2s/^linux\/arm64 \(sha256:[0-9a-f]\{64\}\)$/\1/p')
      [ -n "$amd64" ] && [ -n "$arm64" ] &&
        [ "$listed" = "$(printf 'linux/amd64 %s\nlinux/arm64 %s' "$amd64" "$arm64")" ] ||
        refuse "$1@$2 is an index listing '$listed', not linux/amd64 and linux/arm64$3"
      one_image "$1" "$amd64" amd64 "$3"
      one_image "$1" "$arm64" arm64 "$3"
      ;;
    *) one_image "$1" "$2" "$PLATFORMS" "$3" ;;
  esac
}

# The digest REF is served at, or nothing when the registry has no such tag.
# Any other failure to ask is a refusal, not an absent tag.
served_at() {
  if answer=$(regctl manifest head "$1" 2> "$HOME/stderr"); then
    digest_of "$answer" "the digest the registry serves $1 at"
    printf '%s' "$answer"
    return 0
  fi
  answer=$(cat "$HOME/stderr")
  case $answer in
    *'not found'* | *MANIFEST_UNKNOWN* | *NAME_UNKNOWN*) return 0 ;;
  esac
  refuse "the registry did not say whether it has $1: $answer"
}

case $mode in
  served)
    : "${COMMIT:?}" "${PLATFORMS:?}" "${RESULT_SERVED:?}"
    commit
    platforms
    served=$(served_at "$IMAGE:$COMMIT")
    if [ -z "$served" ]; then
      echo "image served: the registry has no $IMAGE:$COMMIT, and it is built"
      printf no > "$RESULT_SERVED"
      exit 0
    fi
    shaped "$IMAGE" "$served" "; a commit's image is built once, so $IMAGE:$COMMIT stays as it is"
    echo "image served: the registry has $IMAGE:$COMMIT at $served, and nothing is built"
    printf yes > "$RESULT_SERVED"
    ;;

  push)
    : "${PLATFORM:?}" "${WORK:?}" "${RESULT_DIGEST:?}"
    case $PLATFORM in
      amd64 | arm64) ;;
      *) refuse "PLATFORM is '$PLATFORM', not amd64 or arm64" ;;
    esac
    [ -f "$WORK/image.tar" ] && [ ! -L "$WORK/image.tar" ] || refuse "build-half.sh left no archive in $WORK"
    [ -f "$WORK/metadata.json" ] && [ ! -L "$WORK/metadata.json" ] || refuse "build-half.sh left no metadata in $WORK"
    built=$(sed -n 's/.*"containerimage\.digest": *"\(sha256:[0-9a-f]\{64\}\)".*/\1/p' "$WORK/metadata.json" | head -n 1)
    digest_of "$built" "the digest BuildKit reported for the linux/$PLATFORM half"
    # Under the digest, which the registry holds the manifest to, and no tag.
    regctl image import "$IMAGE@$built" "$WORK/image.tar"
    one_image "$IMAGE" "$built" "$PLATFORM" ""
    echo "image push: the linux/$PLATFORM half is $IMAGE@$built"
    printf '%s' "$built" > "$RESULT_DIGEST"
    ;;

  index)
    : "${COMMIT:?}" "${PLATFORMS:?}" "${RESULT_DIGEST:?}"
    commit
    platforms
    served=$(served_at "$IMAGE:$COMMIT")
    if [ -n "$served" ]; then
      shaped "$IMAGE" "$served" "; a commit's image is built once, so $IMAGE:$COMMIT stays as it is"
      echo "image index: the registry has $IMAGE:$COMMIT at $served, and nothing is written"
      printf '%s' "$served" > "$RESULT_DIGEST"
      exit 0
    fi
    set --
    for platform in $PLATFORMS; do
      case $platform in
        amd64) half=${AMD64:-} ;;
        arm64) half=${ARM64:-} ;;
      esac
      digest_of "$half" "the digest the linux/$platform half reported"
      one_image "$IMAGE" "$half" "$platform" ""
      set -- "$@" --ref "$IMAGE@$half"
    done
    case $PLATFORMS in
      *' '*)
        pushed=$(regctl index create "$IMAGE:$COMMIT" "$@" --format '{{ .Manifest.GetDescriptor.Digest }}')
        ;;
      *)
        regctl image copy "$IMAGE@$half" "$IMAGE:$COMMIT"
        pushed=$half
        ;;
    esac
    served=$(served_at "$IMAGE:$COMMIT")
    [ "$served" = "$pushed" ] ||
      refuse "wrote $IMAGE:$COMMIT as '$pushed' and the registry serves '$served' under it"
    shaped "$IMAGE" "$served" ""
    echo "image index: wrote $IMAGE:$COMMIT at $served"
    printf '%s' "$served" > "$RESULT_DIGEST"
    ;;

  publish)
    : "${STAGING:?}" "${COMMIT:?}" "${PLATFORMS:?}" "${RESULT_DIGEST:?}"
    commit
    platforms
    case $STAGING in
      */staging/*) ;;
      *) refuse "$STAGING is not a repository under staging/" ;;
    esac
    [ "${STAGING%%/*}" = "${IMAGE%%/*}" ] || refuse "$STAGING and $IMAGE are in two registries"
    staged=$(served_at "$STAGING:$COMMIT")
    [ -n "$staged" ] || refuse "the registry has no $STAGING:$COMMIT: nothing of that commit was built"
    shaped "$STAGING" "$staged" ", as $STAGING:$COMMIT"
    published=$(served_at "$IMAGE:$COMMIT")
    if [ -n "$published" ]; then
      [ "$published" = "$staged" ] ||
        refuse "the registry has $IMAGE:$COMMIT at $published, not $staged; a commit's image is published once"
      echo "image publish: $IMAGE:$COMMIT is already $staged"
    else
      regctl image copy "$STAGING@$staged" "$IMAGE:$COMMIT"
      published=$(served_at "$IMAGE:$COMMIT")
      [ "$published" = "$staged" ] ||
        refuse "copied $STAGING@$staged to $IMAGE:$COMMIT, and the registry serves '$published' under it"
      echo "image publish: copied $STAGING:$COMMIT to $IMAGE:$COMMIT at $staged"
    fi
    printf '%s' "$staged" > "$RESULT_DIGEST"
    ;;

  tags)
    : "${TAGS:?}"
    # regctl follows the registry's pages to the end, or fails. A
    # repository the registry does not have yet has no tags.
    if regctl tag ls "$IMAGE" > "$TAGS" 2> "$HOME/stderr"; then
      :
    else
      listed=$(cat "$HOME/stderr")
      case $listed in
        *'not found'* | *NAME_UNKNOWN*) : > "$TAGS" ;;
        *) refuse "the registry did not list the tags of $IMAGE: $listed" ;;
      esac
    fi
    echo "image tags: $IMAGE has $(grep -c . "$TAGS" || true) tags"
    ;;

  *) refuse "the first argument is served, push, index, publish or tags" ;;
esac

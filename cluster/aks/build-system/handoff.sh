#!/bin/sh
# A release's handoff between its two namespaces, by its first argument: what
# the prepare step of a stage Task in `chuggy-build` left, carried to the
# release step of a publish Task in `chuggy-publish` as one OCI artifact.
#
#   stage  DIRECTORY, archived, pushed as ARTIFACT:COMMIT once
#   pull   ARTIFACT:COMMIT, unpacked into DIRECTORY
#
# WHY IT CROSSES THE REGISTRY. contract-prepare.sh and runner-prepare.sh run a
# commit's `npm ci`, so they run in `chuggy-build`; contract-release.mjs and
# runner-release.mjs hold a GitHub token, which is in `chuggy-publish` alone.
# The registry is what both reach, each as its own identity: the builder
# writes under `staging/`, the publisher only reads there.
#
# WRITTEN ONCE. A tag that is there is the handoff of that commit, and a stage
# run again leaves it. The release a handoff names is the one its prepare
# chose when it ran.
#
# WHAT IS UNPACKED IS DATA. The archive was written by a step that ran the
# commit's code, so `pull` takes its entries only as regular files and
# directories under DIRECTORY, by relative names without `..`, owned by this
# step's user; a link, a device, or a name that leaves DIRECTORY is refused
# before anything is written. The release scripts then read it as gtr's read
# their handoff.
set -eu

mode=${1:-}

refuse() {
  echo "handoff $mode: $*" >&2
  exit 1
}

: "${ARTIFACT:?}" "${COMMIT:?}" "${DIRECTORY:?}" "${WORK:?}"
case $COMMIT in
  *[!0-9a-f]*) refuse "$COMMIT is not a commit hash" ;;
esac
[ "${#COMMIT}" -eq 40 ] || refuse "$COMMIT is not a full commit hash"
case $ARTIFACT in
  */staging/*) ;;
  *) refuse "$ARTIFACT is not a repository under staging/" ;;
esac
case $ARTIFACT in
  *[!a-z0-9./_-]*) refuse "$ARTIFACT is not a registry and a repository" ;;
esac

# Whether ARTIFACT:COMMIT is there. Any failure to ask but an absent tag is a
# refusal.
staged() {
  if regctl manifest head "$ARTIFACT:$COMMIT" > /dev/null 2> "$WORK/stderr"; then
    return 0
  fi
  answer=$(cat "$WORK/stderr")
  case $answer in
    *'not found'* | *MANIFEST_UNKNOWN* | *NAME_UNKNOWN*) return 1 ;;
  esac
  refuse "the registry did not say whether it has $ARTIFACT:$COMMIT: $answer"
}

mkdir -p "$WORK"
case $mode in
  stage)
    if staged; then
      echo "handoff stage: $ARTIFACT:$COMMIT is there, and is left as it is"
      exit 0
    fi
    [ -d "$DIRECTORY" ] && [ ! -L "$DIRECTORY" ] || refuse "the prepare step left no directory $DIRECTORY"
    tar -C "$DIRECTORY" -cf "$WORK/handoff.tar" .
    regctl artifact put \
      --artifact-type application/vnd.chuggy.handoff.v1 \
      --file "$WORK/handoff.tar" \
      --file-media-type application/vnd.oci.image.layer.v1.tar \
      "$ARTIFACT:$COMMIT"
    echo "handoff stage: pushed $ARTIFACT:$COMMIT"
    ;;

  pull)
    staged || refuse "the registry has no $ARTIFACT:$COMMIT: that commit was not staged"
    regctl artifact get "$ARTIFACT:$COMMIT" > "$WORK/handoff.tar"
    # Names first, each of a few characters and none of them `..`, so that
    # the listing of types below has one word a name and nothing to hide in.
    tar -tf "$WORK/handoff.tar" > "$WORK/names"
    awk '
      !/^[A-Za-z0-9._+\/-]+$/ || /^\// || /(^|\/)\.\.(\/|$)/ { print "an entry named " $0; bad = 1 }
      END { exit bad }
    ' "$WORK/names" >&2 || refuse "$ARTIFACT:$COMMIT names an entry outside its directory, or by a name this does not unpack"
    tar -tvf "$WORK/handoff.tar" > "$WORK/listing"
    awk '
      { type = substr($1, 1, 1) }
      type != "-" && type != "d" { print "an entry that is not a file or a directory: " $0; bad = 1 }
      END { exit bad }
    ' "$WORK/listing" >&2 || refuse "$ARTIFACT:$COMMIT is not a directory of regular files"
    mkdir -p "$DIRECTORY"
    tar -x -o -f "$WORK/handoff.tar" -C "$DIRECTORY"
    echo "handoff pull: unpacked $ARTIFACT:$COMMIT"
    ;;

  *) refuse "the first argument is stage or pull" ;;
esac

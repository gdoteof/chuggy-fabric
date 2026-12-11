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
set -euf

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

# The archive's entries as its headers name them, one a line: a verdict, the
# blocks of data after the header, and the name, each byte of it outside
# [A-Za-z0-9._+/-] as `?`. The verdict is `file`, `dir`, `long` for a GNU long
# name the next header takes, `empty` for a header tar skips, `name` for a
# name that leaves the directory and `type` for anything else.
#
# THE HEADERS AND NOT `tar -t`. BusyBox tar strips a name's leading `/` and
# everything up to its last `../`, in a listing as in an extraction, and says
# so on stderr alone: `../escape` lists and unpacks as `escape`, so a check
# of its listing never sees a name that leaves the directory. Every header is
# read, to the archive's end and past a block of zeroes, which BusyBox skips
# and reads on after.
#
# A SIZE AS BUSYBOX READS IT, OR NONE. BusyBox reads a size's octal digits
# after any spaces and stops at the first space or NUL; a size read on past
# it, `0` NUL `777`, would put the next header where BusyBox does not, and
# the header between unpacked unread. So a size is spaces, octal digits, and
# then spaces and NULs alone, or the entry is refused.
header='
BEGIN {
  for (i = 0; i < 256; i++) code[sprintf("%02x", i)] = i
  for (i = 33; i < 127; i++) { c = sprintf("%c", i); if (c ~ /^[A-Za-z0-9._+\/-]$/) char[i] = c }
}
{ for (i = 1; i <= NF; i++) byte[n++] = $i }
function text(from, count,   s, i) {
  s = ""
  for (i = from; i < from + count && byte[i] != "00"; i++)
    s = s ((code[byte[i]] in char) ? char[code[byte[i]]] : "?")
  return s
}
function outside(name) {
  return name !~ /^[A-Za-z0-9._+\/-]+$/ || name ~ /^\// || name ~ /(^|\/)\.\.(\/|$)/
}
END {
  if (size != "") { print text(0, size); exit }
  name = text(0, 100); prefix = text(345, 155); type = byte[156]
  if (name == "" && prefix == "" && long == "") { print "empty 0 -"; exit }
  size_ = 0; ended = 0; digits = 0
  for (i = 124; i < 136; i++) {
    if (!ended && byte[i] ~ /^3[0-7]$/) { size_ = size_ * 8 + code[byte[i]] - 48; digits = 1; continue }
    if (byte[i] == "20" && !digits) continue
    if (byte[i] == "00" || byte[i] == "20") { ended = 1; continue }
    print "type 0 a-size-that-is-not-octal"; exit
  }
  blocks = int((size_ + 511) / 512)
  full = long != "" ? long : (prefix != "" ? prefix "/" name : name)
  if (type == "4c") { verdict = size_ > 4096 ? "type" : "long"; print verdict, blocks, size_; exit }
  if (outside(name) || (prefix != "" && outside(prefix)) || (long != "" && outside(long)) || outside(full))
    verdict = "name"
  else if ((type == "30" || type == "00") || (type == "35" && size_ == 0))
    verdict = type == "35" ? "dir" : "file"
  else
    verdict = "type"
  print verdict, blocks, full
}'
entries() {
  bytes=$(wc -c < "$1")
  at=0
  long=
  while [ "$at" -lt $((bytes / 512)) ]; do
    set -- "$1" $(dd if="$1" bs=512 skip="$at" count=1 2> /dev/null | od -An -v -tx1 | awk -v long="$long" "$header")
    at=$((at + 1))
    if [ "$2" = long ]; then
      long=$(dd if="$1" bs=512 skip="$at" count="$3" 2> /dev/null | od -An -v -tx1 | awk -v size="$4" "$header")
      [ -n "$long" ] || long='?'
    else
      long=
      echo "$2 $3 $4"
    fi
    at=$((at + $3))
  done
  [ $((bytes % 512)) -eq 0 ] || echo "type 0 an-archive-of-a-part-block"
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
    entries "$WORK/handoff.tar" > "$WORK/entries"
    awk '$1 == "name" { print "an entry named " $3; bad = 1 } END { exit bad }' "$WORK/entries" >&2 ||
      refuse "$ARTIFACT:$COMMIT names an entry outside its directory, or by a name this does not unpack"
    awk '$1 == "type" { print "an entry that is not a file or a directory: " $3; bad = 1 } END { exit bad }' "$WORK/entries" >&2 ||
      refuse "$ARTIFACT:$COMMIT is not a directory of regular files"
    mkdir -p "$DIRECTORY"
    tar -x -o -f "$WORK/handoff.tar" -C "$DIRECTORY"
    echo "handoff pull: unpacked $ARTIFACT:$COMMIT"
    ;;

  *) refuse "the first argument is stage or pull" ;;
esac

#!/bin/sh
# The commit a branch names now, fetched by its hash.
#
# The first step of the nightly plan runs this (plan.yaml). It asks URL once
# which commit BRANCH names, has fetch.sh, beside it, fetch that hash into
# DIRECTORY, and then writes the hash to COMMIT_FILE, which record.py reads.
#
# THE BRANCH IS READ ONCE, so the plan and its record are of one commit, and a
# merge during the plan is the next night's.
#
# ANYTHING BUT ONE COMMIT IS REFUSED: a remote that answers no ref, two, or
# another than was asked, or a hash that is not forty lowercase hex digits,
# fetches nothing. COMMIT_FILE is written only once the fetch has succeeded.
#
# NO CREDENTIAL, as in fetch.sh: the repository is public.
set -eu

refuse() {
  echo "head: $*" >&2
  exit 1
}

: "${URL:?}" "${BRANCH:?}" "${DIRECTORY:?}" "${COMMIT_FILE:?}"

case $BRANCH in
  -* | *[!A-Za-z0-9._/-]*) refuse "'$BRANCH' is not a branch this reads" ;;
esac

ref="refs/heads/$BRANCH"
tab=$(printf '\t')
answer=$(git ls-remote "$URL" "$ref")
commit=${answer%"$tab$ref"}
[ "$commit" != "$answer" ] || refuse "$URL does not answer $ref: '$answer'"
# A second line's newline is no hex digit either.
case $commit in
  *[!0-9a-f]*) refuse "$URL answers something other than one lowercase hash for $ref: '$answer'" ;;
esac
[ "${#commit}" -eq 40 ] || refuse "$URL answers '$commit' for $ref, not a full commit hash"

COMMIT=$commit sh "$(dirname "$0")/fetch.sh"
printf '%s\n' "$commit" >"$COMMIT_FILE"

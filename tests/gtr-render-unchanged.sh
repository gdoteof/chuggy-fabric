#!/usr/bin/env bash
# Whether what gtr's Flux applies is byte for byte the same at two commits.
#
#   tests/gtr-render-unchanged.sh <base> [<commit>, HEAD if not given]
#
# What that is, read at each commit rather than listed here:
#
#   - what k3s applies before Flux reads git: the vendored install, and the
#     sources and root modules/flux.nix generates from hosts/gtr's options,
#     compared as files, since rendering the second needs Nix;
#   - the render of cluster/flux/, which the root applies, and the render of
#     every directory a layer in it names, `./release/<name>` read as
#     cluster/<name>, the copy a release overlays;
#   - the files `fabric-release` keeps, cluster/chuggy-migrate/ and
#     cluster/chuggy/, whose digest the release trigger compares, so a byte
#     moved there starts a release.
#
# NOT A FLAKE CHECK, because it compares two commits and a check sees one tree.
# It needs git, and `kubectl kustomize` or `kustomize build`.
#
# Exit 0 when every render and file is the same, 1 when one differs, 2 when it
# could not run. Exit 2 is not a pass.
set -o errexit -o nounset -o pipefail

[ $# -ge 1 ] && [ $# -le 2 ] ||
  { echo "usage: $0 <base> [<commit>]" >&2; exit 2; }
base=$1
commit=${2:-HEAD}

if command -v kubectl >/dev/null 2>&1; then
  render() { kubectl kustomize "$1"; }
elif command -v kustomize >/dev/null 2>&1; then
  render() { kustomize build "$1"; }
else
  echo "cannot run: neither kubectl nor kustomize is on PATH" >&2
  exit 2
fi

root=$(git rev-parse --show-toplevel) ||
  { echo "cannot run: not in a git repository" >&2; exit 2; }
for revision in "$base" "$commit"; do
  git -C "$root" rev-parse --verify --quiet "$revision^{commit}" >/dev/null ||
    { echo "cannot run: $revision is not a commit" >&2; exit 2; }
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# One file a render, named for the directory rendered, in $work/<label>/out.
renders() {
  local label=$1 revision=$2 tree=$work/$1/tree out=$work/$1/out path directory
  mkdir -p "$tree" "$out"
  git -C "$root" archive "$revision" | tar -x -C "$tree"
  render "$tree/cluster/flux" > "$out/cluster-flux.yaml" ||
    { echo "cannot run: cluster/flux does not render at $revision" >&2; exit 2; }
  # A layer's path is the only `path:` two spaces into a Kustomization's spec.
  sed -n 's/^  path: //p' "$out/cluster-flux.yaml" | sort -u > "$out/paths"
  [ -s "$out/paths" ] ||
    { echo "cannot run: cluster/flux names no layer at $revision" >&2; exit 2; }
  while read -r path; do
    case $path in
      ./release/*) directory=cluster/${path#./release/} ;;
      ./*) directory=${path#./} ;;
      *) echo "cannot run: a layer at $revision names $path" >&2; exit 2 ;;
    esac
    render "$tree/$directory" > "$out/${directory//\//-}.yaml" ||
      { echo "cannot run: $directory does not render at $revision" >&2; exit 2; }
  done < "$out/paths"
}

renders base "$base"
renders commit "$commit"

status=0
(cd "$work/base/out" && ls) > "$work/base.list"
(cd "$work/commit/out" && ls) > "$work/commit.list"
if ! cmp -s "$work/base.list" "$work/commit.list"; then
  echo "differs: the layers rendered are not the same" >&2
  diff "$work/base.list" "$work/commit.list" >&2 || true
  status=1
fi
while read -r file; do
  [ -e "$work/commit/out/$file" ] || continue
  if cmp -s "$work/base/out/$file" "$work/commit/out/$file"; then
    echo "same: $file"
  else
    echo "differs: $file" >&2
    status=1
  fi
done < "$work/base.list"

for path in cluster/flux-system modules/flux.nix hosts/gtr cluster/chuggy-migrate cluster/chuggy; do
  if git -C "$root" diff --quiet "$base" "$commit" -- "$path"; then
    echo "same: $path"
  else
    echo "differs: $path" >&2
    status=1
  fi
done

exit $status

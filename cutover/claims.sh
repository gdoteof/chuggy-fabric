#!/usr/bin/env bash
# Copy a volume's files from a claim on gtr to the claim of the same name on
# AKS, and prove the copy whole; or empty a claim (cutover/README.md, "Data:
# volumes").
#
#     claims.sh copy  <from-context> <to-context> <namespace> <claim> --stage <directory> [--uid <n>] [--from-uid <n>] [--apply]
#     claims.sh empty <context> <namespace> <claim> [--uid <n>] [--apply]
#
# Each side gets a pod, `claim-copy`, mounting the claim: read-only on the
# side copied from, as --from-uid (default --uid), so nothing there is changed
# or chowned; and as --uid (default 65532) on the side written, with it as the
# fsGroup, so every file written is that user's, the user each server runs as
# on AKS. A claim another pod mounts is refused: its server is to be scaled to
# nothing first. The claim copied to must be empty but for `lost+found`.
#
# The copy is one tar, written from the source pod into <directory> on this
# machine (`$DIR`: it holds the claim's every file), then sent from there to
# the target pod, and deleted once the copy is proven. Staged, the source's
# stream drains at the speed of this machine's disk rather than of the
# upload: an exec whose command exits while its last bytes wait behind a slow
# reader can lose them. Then each side lists every path, and the sha256 of
# every file, and the two lists must be the same; that comparison, not tar's
# exit, is the proof, since a tar cut at a member's boundary extracts without
# error. Both pods are deleted at the end, whatever happened.
#
# EMPTY deletes everything on the claim but `lost+found`, which the
# rehearsal's copy left and the cutover's copy refuses.
#
# Without --apply each prints what it would run and runs nothing.
set -o errexit -o nounset -o pipefail

IMAGE=busybox:1.37
POD=claim-copy

usage() { sed -n 's/^#     //p' "$0" >&2; exit 2; }
refuse() { echo "claims.sh: $*" >&2; exit 1; }

[ $# -ge 1 ] || usage
mode=$1
shift
positional=() uid=65532 from_uid= apply= stage=
while [ $# -gt 0 ]; do
  case $1 in
    --uid) uid=${2:?}; shift 2 ;;
    --from-uid) from_uid=${2:?}; shift 2 ;;
    --stage) stage=${2:?}; shift 2 ;;
    --apply) apply=1; shift ;;
    -*) usage ;;
    *) positional+=("$1"); shift ;;
  esac
done
case $mode in
  copy) [ ${#positional[@]} = 4 ] && [ -n "$stage" ] || usage
        from=${positional[0]} to=${positional[1]} ns=${positional[2]} claim=${positional[3]} ;;
  empty) [ ${#positional[@]} = 3 ] || usage
         to=${positional[0]} ns=${positional[1]} claim=${positional[2]} from= ;;
  *) usage ;;
esac
[[ $uid =~ ^[0-9]+$ ]] && [[ ${from_uid:-0} =~ ^[0-9]+$ ]] || usage
from_uid=${from_uid:-$uid}

step() {
  printf '+ %s\n' "$1"
  [ -z "$apply" ] || eval "$1"
}
q() { printf '%q' "$1"; }

# The pod's spec: <uid> <read-only> <fsGroup or empty>.
overrides() {
  local group=
  [ -z "$3" ] || group=",\"fsGroup\":$3"
  printf '%s' "{\"spec\":{\"automountServiceAccountToken\":false,\"enableServiceLinks\":false,\"restartPolicy\":\"Never\",
 \"securityContext\":{\"runAsNonRoot\":true,\"runAsUser\":$1,\"runAsGroup\":$1$group,
   \"seccompProfile\":{\"type\":\"RuntimeDefault\"}},
 \"containers\":[{\"name\":\"$POD\",\"image\":\"$IMAGE\",\"command\":[\"sleep\",\"14400\"],
   \"securityContext\":{\"allowPrivilegeEscalation\":false,\"readOnlyRootFilesystem\":true,
     \"capabilities\":{\"drop\":[\"ALL\"]}},
   \"volumeMounts\":[{\"name\":\"claim\",\"mountPath\":\"/claim\",\"readOnly\":$2}]}],
 \"volumes\":[{\"name\":\"claim\",\"persistentVolumeClaim\":{\"claimName\":\"$claim\",\"readOnly\":$2}}]}}"
}

k() { printf 'kubectl --context %s -n %s' "$(q "$1")" "$(q "$ns")"; }

# Refuse a claim another pod mounts.
unmounted() {
  local users
  users=$(eval "$(k "$1") get pods -o jsonpath='{range .items[*]}{.metadata.name}{\" \"}{range .spec.volumes[*]}{.persistentVolumeClaim.claimName}{\" \"}{end}{\"\\n\"}{end}'" |
    awk -v claim="$claim" -v pod="$POD" '$1 != pod { for (i = 2; i <= NF; i++) if ($i == claim) print $1 }')
  [ -z "$users" ] || refuse "$1: $ns/$claim is mounted by $(echo $users): scale its server to nothing first"
}

start() { # <context> <uid> <read-only> <fsGroup>
  step "$(k "$1") run $POD --restart=Never --image=$IMAGE --overrides=$(q "$(overrides "$2" "$3" "$4")")"
  step "$(k "$1") wait --for=condition=Ready pod/$POD --timeout=10m"
}

pods=()
cleanup() {
  for context in "${pods[@]}"; do
    eval "$(k "$context") delete pod $POD --wait=false" >/dev/null 2>&1 || true
  done
}
[ -z "$apply" ] || trap cleanup EXIT

# Hashed in batches xargs keeps small: busybox's `find -exec {} +` makes one
# command line past the limit for a claim of many files (chuggy-artifacts,
# 707259 at the rehearsal) and skips those it could not run, and pipefail
# makes any such failure the listing's.
listing='set -o pipefail && cd /claim && find . -path ./lost+found -prune -o -print | sed "s/^/path /" | sort && find . -path ./lost+found -prune -o -type f -print0 | xargs -0 -r -n 256 sha256sum | sort -k 2 && sleep 5'
contents="find /claim -mindepth 1 -maxdepth 1 ! -name lost+found"

[ -n "$apply" ] || echo "# dry run: --apply runs it"
staged="$stage/$ns.$claim.tar"
if [ -n "$apply" ] && [ "$mode" = copy ]; then
  [ -d "$stage" ] || refuse "--stage $stage is not a directory"
  [ ! -e "$staged" ] || refuse "$staged is already there: an earlier copy's; delete it first"
fi
if [ -n "$apply" ]; then
  unmounted "$to"
  [ -z "$from" ] || unmounted "$from"
fi

if [ "$mode" = empty ]; then
  pods=("$to")
  start "$to" "$uid" false "$uid"
  step "$(k "$to") exec $POD -- sh -c '$contents -exec rm -rf {} +'"
  if [ -n "$apply" ]; then
    left=$(eval "$(k "$to") exec $POD -- $contents")
    [ -z "$left" ] || refuse "$to: $ns/$claim still holds $left"
  fi
  echo "# $to: $ns/$claim is empty"
  exit 0
fi

pods=("$from" "$to")
start "$from" "$from_uid" true ""
start "$to" "$uid" false "$uid"
if [ -n "$apply" ]; then
  held=$(eval "$(k "$to") exec $POD -- $contents")
  [ -z "$held" ] || refuse "$to: $ns/$claim is not empty: $(echo "$held" | head -n 5 | tr '\n' ' ')(claims.sh empty)"
fi
# The sender is also held open after tar: an exec whose command exits as its
# last bytes are sent can lose them (at the rehearsal, track-record-data
# arrived 0.7 MB short, as `tar: short read`, by both of kubectl's
# transports), and held open it arrived whole each time.
step "$(k "$from") exec $POD -- sh -c 'tar -C /claim -cf - --exclude=./lost+found . && sleep 5' >$(q "$staged")"
# kubectl only logs a failed write to its stdout, a full disk say, and exits
# with the remote command's 0; a tar cut short is caught here, before the
# upload, by the two zero blocks every whole archive ends with.
step "[ \$((\$(stat -c %s $(q "$staged")) % 512)) = 0 ] && [ -z \"\$(tail -c 1024 $(q "$staged") | tr -d '\\000')\" ] || { echo 'claims.sh: the staged tar is cut short: no end-of-archive' >&2; exit 1; }"
step "$(k "$to") exec -i $POD -- tar -C /claim -xf - <$(q "$staged")"
work=$(mktemp -d)
step "$(k "$from") exec $POD -- sh -c '$listing' >$work/from"
step "$(k "$to") exec $POD -- sh -c '$listing' >$work/to"
step "diff $work/from $work/to || { echo 'claims.sh: the copy differs from its source' >&2; exit 1; }"
if [ -n "$apply" ]; then
  echo "# $ns/$claim: $(grep -c '^path ' "$work/from") paths, $(grep -cv '^path ' "$work/from") files by sha256, the same on both"
fi
step "rm $(q "$staged")"
rm -rf "$work"

#!/usr/bin/env bash
# The company account's backup bucket, made once by an operator, and the
# backups already made copied into it (README.md, "The backup bucket").
#
#     backup-bucket.sh make|copy|tidy
#
#   make  Through the company account's token administrator
#         (cloudflare-token-admin-company), makes one token: Workers R2
#         Storage Write on the company account. With it, makes the bucket
#         chuggy-postgres-backups in eastern North America unless the account
#         has it already, and puts its lock and lifecycle from
#         cluster/aks/postgres-backup/r2/. It then refuses unless the bucket
#         is in `enam` and each rule set reads back as its file: the same rule
#         IDs, and each rule read back holding every key of the file's, at
#         every depth, with an equal value of the same type.
#   copy  Through the Chuggy account's administrator (cloudflare-token-admin),
#         makes a token of Workers R2 Storage Bucket Item Read on that
#         account's chuggy-postgres-backups, and through the company's one of
#         Item Write on the company's. R2 honours a new token some seconds
#         after the API calls it active, so before it lists, copy waits up to
#         three minutes until R2 lists both buckets with the two tokens.
#         rclone, in the image backup.yaml runs, lists the old bucket's
#         postgres/, copies it with --immutable, checks every object by its
#         bytes (`check --one-way --download`; a large object's hash is
#         rclone's own metadata, which copy carries over), and lists it again,
#         refusing if the listing changed, so nothing added meanwhile is left
#         behind.
#   tidy  Deletes every token in either account whose name begins
#         `backup-bucket.sh `: one an earlier run could not delete.
#
# Each token it makes is named `backup-bucket.sh <purpose> <UTC second>-<pid>`,
# expires an hour on, is admitted from this machine's IPv4 address alone and
# holds one allow policy. Its name is recorded before it is asked for and its
# ID as soon as an answer carries one, and on exit, whatever the path, each is
# deleted by its ID and then looked up by its name and deleted again; one left
# is named, and the exit is 1.
#
# No token value or secret key is in an argument, a file or the output: a
# header goes to curl on its standard input, the two secret keys to rclone's
# container on its standard input, and the answers stay in this shell.
# Request bodies are written to a directory of $XDG_RUNTIME_DIR, removed on
# exit. Every request goes over IPv4, which the tokens' filter admits.
#
# Needs Linux, `az` signed in as for this directory (README.md, "Running it"),
# curl, jq, python3, docker and GNU coreutils. tests/backup-bucket.py runs it
# against fakes.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
bucket=chuggy-postgres-backups
api=https://api.cloudflare.com/client/v4

usage() {
  echo "usage: $0 make|copy|tidy" >&2
  exit 2
}
[ $# -eq 1 ] || usage
case $1 in
  make | copy | tidy) command=$1 ;;
  *) usage ;;
esac

refuse() {
  echo "backup-bucket.sh: $*" >&2
  exit 1
}

# One setting from production.tfvars, a quoted string, exactly once.
setting() {
  local values
  values=$(sed -n "s/^$1[[:space:]]*=[[:space:]]*\"\([^\"]*\)\"[[:space:]]*\$/\1/p" \
    "$here/environments/production.tfvars")
  [ -n "$values" ] && [ "$(printf '%s\n' "$values" | wc -l)" -eq 1 ] ||
    refuse "environments/production.tfvars does not set $1 once"
  printf '%s\n' "$values"
}
key_vault=$(setting key_vault)
account_name=$(setting account_name)
rules=$root/cluster/aks/postgres-backup/r2
lock=$rules/lock.json
lifecycle=$rules/lifecycle.json
image=$(sed -n 's/^[[:space:]]*image:[[:space:]]*\(rclone\/rclone[:@][^[:space:]]*\)[[:space:]]*$/\1/p' \
  "$root/cluster/aks/postgres-backup/backup.yaml" | sort -u)
[ -n "$image" ] && [ "$(printf '%s\n' "$image" | wc -l)" -eq 1 ] ||
  refuse "backup.yaml does not run exactly one rclone image"

: "${XDG_RUNTIME_DIR:?is not set: the request bodies are written to a tmpfs}"
work=$(mktemp -d -p "$XDG_RUNTIME_DIR" backup-bucket.XXXXXXXX)
chmod 700 "$work"

# What was asked for, as "<account> <name>" and "<account> <ID>", and each
# account's administrator.
names=()
ids=()
declare -A admin=()

# A request to the API as one token: curl's answer on standard output, the
# token on curl's standard input, the body from a file.
request() { # <token> <method> <path> [curl argument...]
  local token=$1 method=$2 path=$3
  shift 3
  printf 'Authorization: Bearer %s\n' "$token" |
    curl -sS -4 --max-time 60 -H @- -X "$method" "$@" "$api$path"
}

# A JSON body for a request, in the work directory.
body() { # <name> <jq program> [jq argument...]
  local file=$work/$1
  shift
  jq -n "$@" >"$file"
  printf '%s\n' "$file"
}

succeeded() {
  printf '%s' "$1" | jq -e '.success == true' >/dev/null 2>&1
}

# Every token in an account, one "<ID> <name>" a line, every page.
tokens() { # <account>
  local page=1 answer more
  while :; do
    answer=$(request "${admin[$1]}" GET "/accounts/$1/tokens?per_page=50&page=$page") || return 1
    succeeded "$answer" || return 1
    printf '%s' "$answer" | jq -r '.result[] | "\(.id) \(.name)"' || return 1
    more=$(printf '%s' "$answer" | jq --argjson page "$page" '
      (.result | length) > 0 and (.result_info.total_pages? // ($page + 1)) > $page') || return 1
    [ "$more" = true ] || return 0
    page=$((page + 1))
  done
}

delete() { # <account> <ID>
  local answer
  answer=$(request "${admin[$1]}" DELETE "/accounts/$1/tokens/$2") &&
    succeeded "$answer"
}

clean_up() {
  local status=$? entry account name id found left=()
  set +e
  for entry in "${ids[@]}"; do
    delete "${entry%% *}" "${entry#* }"
  done
  for entry in "${names[@]}"; do
    account=${entry%% *}
    name=${entry#* }
    if ! found=$(tokens "$account"); then
      left+=("named \`$name\`, whose account's tokens could not be read")
      continue
    fi
    while read -r id; do
      [ -n "$id" ] || continue
      delete "$account" "$id" || left+=("$id, \`$name\`")
    done < <(printf '%s\n' "$found" | NAME="$name" awk 'substr($0, index($0, " ") + 1) == ENVIRON["NAME"] { print $1 }')
  done
  rm -rf "$work"
  if [ ${#left[@]} -gt 0 ]; then
    for entry in "${left[@]}"; do
      echo "backup-bucket.sh: a token was not deleted: $entry" >&2
    done
    echo "backup-bucket.sh: delete it with \`$0 tidy\`" >&2
    exit 1
  fi
  exit "$status"
}
trap clean_up EXIT

# An administrator's value from the Key Vault, kept in `admin` under the ID
# of its one account that is named `$3`, or of its only one, which is set in
# the variable `$1`.
administrator() { # <variable> <secret> [account name]
  local token answer found
  token=$(az keyvault secret show --vault-name "$key_vault" --name "$2" \
    --query value --output tsv)
  [ -n "$token" ] || refuse "the Key Vault's $2 is empty"
  answer=$(request "$token" GET "/accounts?per_page=50")
  succeeded "$answer" || refuse "$2 could not list its accounts"
  found=$(printf '%s' "$answer" | NAME="${3:-}" jq -r '
    [.result[] | select(env.NAME == "" or .name == env.NAME) | .id]
    | if length == 1 then .[0] else empty end')
  [ -n "$found" ] || refuse "$2 does not see exactly one account${3:+ named $3}"
  admin[$found]=$token
  printf -v "$1" '%s' "$found"
}

# The ID of a permission group in an account, by its name and scope.
group() { # <account> <name> <scope>
  local answer found
  answer=$(request "${admin[$1]}" GET "/accounts/$1/tokens/permission_groups" --get \
    --data-urlencode "name=$2" --data-urlencode "scope=$3")
  succeeded "$answer" || refuse "the permission group $2 could not be read"
  found=$(printf '%s' "$answer" | NAME="$2" SCOPE="$3" jq -r '
    [.result[] | select(.name == env.NAME and (.scopes | index(env.SCOPE))) | .id]
    | if length == 1 then .[0] else empty end')
  [ -n "$found" ] || refuse "no one permission group $2 on $3"
  printf '%s\n' "$found"
}

address=$(curl -sS -4 --max-time 60 https://cloudflare.com/cdn-cgi/trace | sed -n 's/^ip=//p')
ADDRESS="$address" python3 -I -c '
import ipaddress, os, sys
try:
    ipaddress.IPv4Address(os.environ["ADDRESS"])
except ValueError:
    sys.exit("backup-bucket.sh: the trace gave no IPv4 address")
'
stamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
expires=$(date -u -d '+1 hour' +%Y-%m-%dT%H:%M:%SZ)

# Makes a token and waits until it is honoured. Sets `token_id` and
# `token_value` rather than printing them.
make_token() { # <account> <purpose> <group> <resource>
  local account=$1 name="backup-bucket.sh $2 $stamp" file answer attempt
  file=$(body "token-$2.json" --arg name "$name" --arg expires "$expires" \
    --arg address "$address/32" --arg group "$3" --arg resource "$4" '{
      name: $name, expires_on: $expires,
      condition: {request_ip: {in: [$address]}},
      policies: [{effect: "allow", permission_groups: [{id: $group}], resources: {($resource): "*"}}]
    }')
  names+=("$account $name")
  answer=$(request "${admin[$account]}" POST "/accounts/$account/tokens" \
    -H 'Content-Type: application/json' --data-binary "@$file") ||
    refuse "the request for the token \`$name\` had no answer"
  token_id=$(printf '%s' "$answer" | jq -r '.result.id? // empty' 2>/dev/null || true)
  [ -z "$token_id" ] || ids+=("$account $token_id")
  succeeded "$answer" || refuse "the token \`$name\` was not made"
  token_value=$(printf '%s' "$answer" | jq -r '.result.value')
  for attempt in $(seq 30); do
    answer=$(request "$token_value" GET "/accounts/$account/tokens/verify") || answer=
    if printf '%s' "$answer" | jq -e '.success == true and .result.status == "active"' >/dev/null 2>&1; then
      return 0
    fi
    [ "$attempt" -eq 30 ] || sleep 2
  done
  refuse "the token \`$name\` was not honoured within a minute"
}

# Refuses unless the rule set read back holds the file's rules: the same IDs, and
# each read-back rule every key of the file's, at every depth, with an equal
# value of the same type.
same_rules() { # <file> <answer> <what>
  READ="$2" python3 -I - "$1" "$3" <<'EOF'
import json
import os
import sys

path, what = sys.argv[1], sys.argv[2]
with open(path) as f:
    wanted = json.load(f)["rules"]
try:
    read = json.loads(os.environ["READ"])["result"]["rules"]
except (ValueError, KeyError, TypeError):
    sys.exit(f"backup-bucket.sh: the {what} read back is not a rule set")


def holds(got, want):
    if type(got) is not type(want):
        return False
    if isinstance(want, dict):
        return all(key in got and holds(got[key], value) for key, value in want.items())
    if isinstance(want, list):
        return len(got) == len(want) and all(map(holds, got, want))
    return got == want


ids = [rule.get("id") for rule in read if isinstance(rule, dict)]
if len(ids) != len(read) or sorted(ids, key=str) != sorted(rule["id"] for rule in wanted) \
        or len(set(ids)) != len(ids):
    sys.exit(f"backup-bucket.sh: the {what} read back has rules {ids}, not its file's")
by_id = {rule["id"]: rule for rule in read}
for rule in wanted:
    if not holds(by_id[rule["id"]], rule):
        sys.exit(f"backup-bucket.sh: the {what} rule {rule['id']} read back is not its file's")
EOF
}

r2() { # <method> <path> [curl argument...]
  local method=$1 path=$2 answer
  shift 2
  answer=$(request "$token_value" "$method" "/accounts/$company/r2/buckets$path" "$@")
  succeeded "$answer" || refuse "$method r2/buckets$path failed"
  printf '%s\n' "$answer"
}

make_bucket() {
  local write answer file
  write=$(group "$company" "Workers R2 Storage Write" com.cloudflare.api.account)
  make_token "$company" make "$write" "com.cloudflare.api.account.$company"
  answer=$(r2 GET "?name_contains=$bucket&per_page=1000")
  if ! printf '%s' "$answer" | B="$bucket" jq -e 'any(.result.buckets[]?; .name == env.B)' >/dev/null; then
    file=$(body bucket.json --arg name "$bucket" '{name: $name, locationHint: "enam"}')
    r2 POST "" -H 'Content-Type: application/json' --data-binary "@$file" >/dev/null
  fi
  r2 PUT "/$bucket/lock" -H 'Content-Type: application/json' --data-binary "@$lock" >/dev/null
  r2 PUT "/$bucket/lifecycle" -H 'Content-Type: application/json' --data-binary "@$lifecycle" >/dev/null
  answer=$(r2 GET "/$bucket")
  printf '%s' "$answer" | jq -e '(.result.location // "" | ascii_downcase) == "enam"' >/dev/null ||
    refuse "$bucket is not in enam"
  answer=$(r2 GET "/$bucket/lock")
  same_rules "$lock" "$answer" lock
  answer=$(r2 GET "/$bucket/lifecycle")
  same_rules "$lifecycle" "$answer" lifecycle
  echo "backup-bucket.sh: $bucket is made in enam, its lock and lifecycle as their files"
}

# rclone in the pods' image, with the remotes `old` and `new`. The secret keys
# go on the container's standard input, read by its shell into the
# environment.
rclone() {
  printf '%s\n%s\n' "$old_secret" "$new_secret" |
    docker run --rm -i --network host \
      -e RCLONE_CONFIG_OLD_TYPE=s3 -e RCLONE_CONFIG_OLD_PROVIDER=Cloudflare \
      -e "RCLONE_CONFIG_OLD_ENDPOINT=https://$chuggy.r2.cloudflarestorage.com" \
      -e "RCLONE_CONFIG_OLD_ACCESS_KEY_ID=$old_id" -e RCLONE_CONFIG_OLD_NO_CHECK_BUCKET=true \
      -e RCLONE_CONFIG_NEW_TYPE=s3 -e RCLONE_CONFIG_NEW_PROVIDER=Cloudflare \
      -e "RCLONE_CONFIG_NEW_ENDPOINT=https://$company.r2.cloudflarestorage.com" \
      -e "RCLONE_CONFIG_NEW_ACCESS_KEY_ID=$new_id" -e RCLONE_CONFIG_NEW_NO_CHECK_BUCKET=true \
      --entrypoint sh "$image" -c '
        read -r RCLONE_CONFIG_OLD_SECRET_ACCESS_KEY
        read -r RCLONE_CONFIG_NEW_SECRET_ACCESS_KEY
        export RCLONE_CONFIG_OLD_SECRET_ACCESS_KEY RCLONE_CONFIG_NEW_SECRET_ACCESS_KEY
        exec rclone --bind 0.0.0.0 "$@"' rclone "$@"
}

copy_backups() {
  local reads writes before after attempt
  reads=$(group "$chuggy" "Workers R2 Storage Bucket Item Read" com.cloudflare.edge.r2.bucket)
  writes=$(group "$company" "Workers R2 Storage Bucket Item Write" com.cloudflare.edge.r2.bucket)
  make_token "$chuggy" read "$reads" "com.cloudflare.edge.r2.bucket.${chuggy}_default_$bucket"
  old_id=$token_id
  old_secret=$(printf '%s' "$token_value" | sha256sum | cut -d' ' -f1)
  make_token "$company" write "$writes" "com.cloudflare.edge.r2.bucket.${company}_default_$bucket"
  new_id=$token_id
  new_secret=$(printf '%s' "$token_value" | sha256sum | cut -d' ' -f1)
  unset token_value

  for attempt in $(seq 90); do
    if rclone lsf -R --files-only --format ps "old:$bucket/postgres/" >/dev/null 2>&1 &&
      rclone lsf -R --files-only --format ps "new:$bucket/postgres/" >/dev/null 2>&1; then
      break
    fi
    [ "$attempt" -lt 90 ] || refuse "R2 did not honour the copy's tokens within three minutes"
    sleep 2
  done

  before=$(rclone lsf -R --files-only --format ps "old:$bucket/postgres/" | LC_ALL=C sort)
  [ -n "$before" ] || refuse "the old bucket holds nothing under postgres/"
  rclone copy --immutable "old:$bucket/postgres/" "new:$bucket/postgres/"
  rclone check --one-way --download "old:$bucket/postgres/" "new:$bucket/postgres/"
  after=$(rclone lsf -R --files-only --format ps "old:$bucket/postgres/" | LC_ALL=C sort)
  [ "$before" = "$after" ] ||
    refuse "the old bucket's postgres/ changed while it was copied: run copy again"
  echo "backup-bucket.sh: $(printf '%s\n' "$before" | wc -l) objects copied and checked by their bytes"
}

case $command in
  make)
    administrator company cloudflare-token-admin-company
    make_bucket
    ;;
  copy)
    administrator chuggy cloudflare-token-admin "$account_name"
    administrator company cloudflare-token-admin-company
    copy_backups
    ;;
  tidy)
    # Each found is recorded as one this run made, and deleted on exit.
    administrator chuggy cloudflare-token-admin "$account_name"
    administrator company cloudflare-token-admin-company
    for account in "$chuggy" "$company"; do
      found=$(tokens "$account") || refuse "the tokens of an account could not be read"
      while read -r id name; do
        case $name in
          "backup-bucket.sh "*) ids+=("$account $id") names+=("$account $name") ;;
        esac
      done < <(printf '%s\n' "$found")
    done
    ;;
esac

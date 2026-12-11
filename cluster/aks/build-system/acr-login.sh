#!/bin/sh
# The registry credential of the pod's workload identity, written where the
# steps after this one that hold a credential read it, and nowhere else.
#
# The first step of every Task here that reads or writes the registry runs
# this. The workload identity webhook gives it the service account's
# federated token, as it gives every step the Task's
# `azure.workload.identity/skip-containers` annotation does not name; a step
# that runs a commit's code is named there, and gets neither the token nor the
# volume this writes into. build.yaml says what else keeps the two apart.
#
# THREE EXCHANGES. The federated token for an Entra access token for the
# registry's audience, as AZURE_CLIENT_ID; that for the registry's refresh
# token, at REGISTRY's /oauth2/exchange; and that refresh token written as a
# docker credential for REGISTRY into CONFIG/config.json, which regctl and
# flux both read. What each identity may push is its role assignments', by
# repository (README.md, "The build system").
#
# NO TOKEN IS AN ARGUMENT, a variable of another process or a line of the log.
# Each request body is a file curl reads, in CONFIG, deleted before this ends,
# and curl is given no `--verbose`. An answer that carries no token is
# refused by its status alone: its body is somebody else's bytes.
set -eu

refuse() {
  echo "acr-login: $*" >&2
  exit 1
}

: "${REGISTRY:?}" "${CONFIG:?}"
: "${AZURE_CLIENT_ID:?the pod has no workload identity}" "${AZURE_TENANT_ID:?the pod has no workload identity}"
: "${AZURE_FEDERATED_TOKEN_FILE:?the pod has no workload identity}" "${AZURE_AUTHORITY_HOST:?the pod has no workload identity}"

case $REGISTRY in
  *[!a-z0-9.-]* | '') refuse "$REGISTRY is not a registry's host name" ;;
esac

umask 077
mkdir -p "$CONFIG"
trap 'rm -f "$CONFIG/request" "$CONFIG/answer"' EXIT

post() {
  status=$(curl --silent --proto '=https' --max-time 30 --retry 3 \
    --output "$CONFIG/answer" --write-out '%{http_code}' \
    --data-binary "@$CONFIG/request" "$1") || refuse "could not reach $1"
  [ "$status" = 200 ] || refuse "$1 answered $status"
}

field() {
  sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p" "$CONFIG/answer"
}

{
  printf 'grant_type=client_credentials&client_id=%s' "$AZURE_CLIENT_ID"
  printf '&scope=https%%3A%%2F%%2Fcontainerregistry.azure.net%%2F.default'
  printf '&client_assertion_type=urn%%3Aietf%%3Aparams%%3Aoauth%%3Aclient-assertion-type%%3Ajwt-bearer'
  printf '&client_assertion='
  tr -d '\n' < "$AZURE_FEDERATED_TOKEN_FILE"
} > "$CONFIG/request"
post "${AZURE_AUTHORITY_HOST%/}/$AZURE_TENANT_ID/oauth2/v2.0/token"
access=$(field access_token)
[ -n "$access" ] || refuse "Entra answered with no access token"

{
  printf 'grant_type=access_token&service=%s&tenant=%s&access_token=' "$REGISTRY" "$AZURE_TENANT_ID"
  printf '%s' "$access"
} > "$CONFIG/request"
post "https://$REGISTRY/oauth2/exchange"
refresh=$(field refresh_token)
[ -n "$refresh" ] || refuse "$REGISTRY answered with no refresh token"

# The user name ACR reads a refresh token under.
auth=$(printf '00000000-0000-0000-0000-000000000000:%s' "$refresh" | base64 | tr -d '\n')
printf '{"auths":{"%s":{"auth":"%s"}}}\n' "$REGISTRY" "$auth" > "$CONFIG/config.json"
echo "acr-login: signed in to $REGISTRY as $AZURE_CLIENT_ID"

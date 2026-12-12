#!/bin/sh
# The front's credential for the Container Registry, as a docker credential
# helper: Distribution runs it as `acr-credential.sh get`, writes the host it
# needs a credential for on standard input, and reads back
# {"ServerURL", "Username", "Secret"}. proxy.yml names it as `proxy.exec`, and
# runs it again once the credential is older than the `lifetime` there.
#
# TWO EXCHANGES, acr-login.sh's in ../build-system without the docker config.
# The pod's federated token for an Entra access token for the registry's
# audience, as AZURE_CLIENT_ID, which the workload identity webhook sets to
# REGISTRY_FRONT_CLIENT_ID; and that for the registry's refresh token, at
# UPSTREAM's /oauth2/exchange. The refresh token, under the user name ACR reads
# one under, is the credential. What it reads is the identity's grant: Container
# Registry Repository Reader on the repositories README.md lists, and nothing
# that writes.
#
# BUSYBOX, because this runs inside the registry image, which carries no curl.
# Its wget verifies the server's certificate (Alpine's ssl_client, unless
# --no-check-certificate) and fails on any status but 2xx, so an answer that
# is not a token is refused by its status, and its body is not printed.
#
# ONLY UPSTREAM. A host on standard input other than the one proxy.yml's
# `remoteurl` names is refused, so the federated token goes to no other.
#
# NO TOKEN IS AN ARGUMENT OR A LINE OF THE LOG. Each request body is a file
# wget reads, under a directory removed before this ends; the credential is
# written to standard output, which Distribution reads, and nowhere else.
set -eu

refuse() {
  echo "acr-credential: $*" >&2
  exit 1
}

[ "${1:-}" = get ] || refuse "answers \`get\` alone, not \`${1:-}\`"
: "${UPSTREAM:?}"
: "${AZURE_CLIENT_ID:?the pod has no workload identity}" "${AZURE_TENANT_ID:?the pod has no workload identity}"
: "${AZURE_FEDERATED_TOKEN_FILE:?the pod has no workload identity}" "${AZURE_AUTHORITY_HOST:?the pod has no workload identity}"

host=$(head -n 1)
host=${host#https://}
host=${host%/}
[ "$host" = "$UPSTREAM" ] || refuse "asked for a credential for $host, which is not $UPSTREAM"
case $UPSTREAM in
  *[!a-z0-9.-]* | '') refuse "$UPSTREAM is not a registry's host name" ;;
esac

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

post() {
  wget -q -T 30 -O "$work/answer" --post-file="$work/request" "$1" ||
    refuse "$1 did not answer with a token"
}

field() {
  sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p" "$work/answer"
}

{
  printf 'grant_type=client_credentials&client_id=%s' "$AZURE_CLIENT_ID"
  printf '&scope=https%%3A%%2F%%2Fcontainerregistry.azure.net%%2F.default'
  printf '&client_assertion_type=urn%%3Aietf%%3Aparams%%3Aoauth%%3Aclient-assertion-type%%3Ajwt-bearer'
  printf '&client_assertion='
  tr -d '\n' < "$AZURE_FEDERATED_TOKEN_FILE"
} > "$work/request"
post "${AZURE_AUTHORITY_HOST%/}/$AZURE_TENANT_ID/oauth2/v2.0/token"
access=$(field access_token)
[ -n "$access" ] || refuse "Entra answered with no access token"

{
  printf 'grant_type=access_token&service=%s&tenant=%s&access_token=' "$UPSTREAM" "$AZURE_TENANT_ID"
  printf '%s' "$access"
} > "$work/request"
post "https://$UPSTREAM/oauth2/exchange"
refresh=$(field refresh_token)
# A JWT, so nothing in it needs escaping in the JSON below.
case $refresh in
  *[!A-Za-z0-9._-]* | '') refuse "$UPSTREAM answered with no refresh token" ;;
esac

printf '{"ServerURL":"%s","Username":"00000000-0000-0000-0000-000000000000","Secret":"%s"}\n' \
  "$UPSTREAM" "$refresh"

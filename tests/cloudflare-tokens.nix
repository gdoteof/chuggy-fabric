# The company Cloudflare account's tokens under infra/cloudflare: none may
# write R2 beyond a bucket's objects, the Postgres backup's token is there and
# refuses a plan while one does, and every token administrator a plan reads is
# one admit-operators.sh admits. OpenTofu evaluates the writers' expression.
# The rules and cases are in cloudflare-tokens.py's header.
{ pkgs }:

pkgs.runCommand "chuggy-cloudflare-tokens" {
  nativeBuildInputs = [ pkgs.python3 pkgs.opentofu ];
} ''
  set -eu
  python3 -I ${./cloudflare-tokens.py} ${../.}
  touch "$out"
''

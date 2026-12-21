# The company Cloudflare account's tokens under infra/cloudflare: none may
# write R2 beyond a bucket's objects, and every token administrator a plan
# reads is one admit-operators.sh admits. The rules and cases are in
# cloudflare-tokens.py's header.
{ pkgs }:

pkgs.runCommand "chuggy-cloudflare-tokens" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  set -eu
  python3 -I ${./cloudflare-tokens.py} ${../.}
  touch "$out"
''

# infra/cloudflare/roll-tokens.py, run against a fake Cloudflare, Key Vault,
# state and cluster, and its tables held to the tree's. The cases, and what they
# cannot show, are in roll-tokens.py's header.
{ pkgs }:

pkgs.runCommand "chuggy-roll-tokens" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  set -eu
  mkdir work
  python3 -I ${./roll-tokens.py} ${../.} "$PWD/work"
  touch "$out"
''

# The credit milestone's spend check, the script its pod runs, over Cost
# Management responses in tests/spend-check/. The cases are spend-check.py's
# header.
{ pkgs }:

pkgs.runCommand "chuggy-spend-check" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  set -eu
  python3 ${./spend-check.py} ${../cluster/aks/milestone/spend-check.py} ${./spend-check}
  touch "$out"
''

# Every flow mapping of the YAML under cluster/aks/ holds a value in each
# entry. What it holds, and why, is aks-flow-mappings.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-flow-mappings" {
  nativeBuildInputs = [ python ];
} ''
  set -eu
  python3 ${./aks-flow-mappings.py} ${../.}
  touch "$out"
''

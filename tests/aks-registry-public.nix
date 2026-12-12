# The AKS registry front, cluster/aks/registry-public/, read off the rendered
# manifests, and its credential helper run against a stand-in wget. What each
# assertion holds and why is in aks-registry-public.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-registry-public" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-registry-public.py} ${../.}
  touch "$out"
''

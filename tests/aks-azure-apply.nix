# The AKS layer a run of infra/azure stands in, cluster/aks/azure-apply/,
# rendered with `kubectl kustomize` beside every other layer the entry point
# declares. What it holds, and why, is aks-azure-apply.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-azure-apply" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-azure-apply.py} ${../.}
  touch "$out"
''

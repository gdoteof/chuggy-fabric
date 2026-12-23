# What starts a build of the orchestrator's, cluster/aks/chug-triggers/,
# rendered with `kubectl kustomize`, held, and run. What it holds, and why, is
# aks-chug-triggers.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-chug-triggers" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  mkdir work
  python3 ${./aks-chug-triggers.py} ${../.} ${pkgs.busybox}/bin "$PWD/work"
  touch "$out"
''

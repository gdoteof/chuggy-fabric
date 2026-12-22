# The `release` step of the orchestrator's build, cluster/aks/chug-build/, run
# over this tree's manifests under BusyBox, which is what the step's image
# has. What it holds, and why, is aks-chug-release.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-chug-release" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-chug-release.py} ${../.} ${pkgs.busybox}/bin
  touch "$out"
''

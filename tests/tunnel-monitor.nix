# Prometheus's scrape of cloudflared on AKS, over every layer cluster/aks/flux/
# declares, rendered as kustomize-controller renders it, chuggy's release
# included. What it holds, and why, is tunnel-monitor.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-tunnel-monitor" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./tunnel-monitor.py} ${../.}
  touch "$out"
''

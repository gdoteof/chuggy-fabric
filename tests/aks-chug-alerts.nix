# The orchestrator's alerts, cluster/aks/chug-alerts/, evaluated by promtool
# and their messages rendered by amtool. What it holds, and why, is
# aks-chug-alerts.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-chug-alerts" {
  nativeBuildInputs = [ pkgs.kubectl python pkgs.prometheus.cli pkgs.prometheus-alertmanager ];
} ''
  set -eu
  mkdir work
  python3 ${./aks-chug-alerts.py} ${../.} "$PWD/work"
  touch "$out"
''

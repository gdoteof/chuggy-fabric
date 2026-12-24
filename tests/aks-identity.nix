# The identity service, cluster/aks/identity/, rendered with every AKS layer by
# `kubectl kustomize`: `serve` sees only the app's URL and alone holds the
# relay's token, the door's pods, Traefik's and the orchestrator's alone are
# let in, /v1/tenants, /v1/invitations and /console alone are routed, one
# client's token opens the stream of events, and Hydra's and Kratos's admin
# ports admit these pods and no others that are not declared. What it holds, and why, is aks-identity.py's
# header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-identity" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-identity.py} ${../.}
  touch "$out"
''

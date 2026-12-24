# Sign-up at id.chug.gy, closed as the live kustomization renders it and open
# as it would with cluster/aks/ory/open-sign-up/ named, which this names in a
# copy. What each has to be is in aks-open-sign-up.py's header.
#
# The two hook bodies are evaluated by go-jsonnet, as kratos-github.nix says
# of the ones it evaluates. No check here runs Kratos.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-open-sign-up" {
  nativeBuildInputs = [ pkgs.kubectl pkgs.go-jsonnet python ];
} ''
  set -eu
  python3 ${./aks-open-sign-up.py} ${../.}
  touch "$out"
''

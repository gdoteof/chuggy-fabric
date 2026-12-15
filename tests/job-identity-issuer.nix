# The job identity issuer on AKS: the worker plane's two variables as chuggy
# reads them, its key files mounted from `chuggy-identity-keys`, its host's
# Ingress and the tunnel's rules for it, and none of it on gtr. What it holds,
# and why, is job-identity-issuer.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-job-identity-issuer" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./job-identity-issuer.py} ${../.}
  touch "$out"
''

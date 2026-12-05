# Hydra's janitor against the server it prunes for, read off the rendered
# manifests: the server's image and the ConfigMap the server mounts as the
# render names it, the serving role's DSN, the token cleanup alone, and a pod
# PostgreSQL admits and no Service selects. The argument is in
# hydra-janitor.py's own header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  rendered = import ./rendered-cluster.nix { inherit pkgs; };
in
pkgs.runCommand "chuggy-hydra-janitor" {
  nativeBuildInputs = [ python ];
} ''
  set -eu
  python3 ${./hydra-janitor.py} ${rendered}/cluster.yaml
  touch "$out"
''

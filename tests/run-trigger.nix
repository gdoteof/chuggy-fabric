# run-trigger.sh, run as the AKS `build-trigger` CronJob runs a line of
# runs/build-triggers, with NO_RETRY, WAIT_FOR_LAYER and NOT_ON set on that
# line, over a line that compares a commit and one that compares inputs. The
# cases are in run-trigger.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  rendered = import ./rendered-aks-build-system.nix { inherit pkgs; };
in
pkgs.runCommand "chuggy-run-trigger" {
  nativeBuildInputs = [ python ];
} ''
  set -eu
  mkdir work
  for line in contract worker; do
    mkdir "work/$line"
    python3 ${./run-trigger.py} ${rendered} ${pkgs.busybox}/bin "$PWD/work/$line" "$line"
  done
  touch "$out"
''

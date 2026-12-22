# plan-trigger.sh, run as the AKS `plan-trigger` CronJob runs it: what starts
# the night's plan-mode run of infra/azure, what holds it, and which runs it
# expires. The cases are in plan-trigger.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  rendered = import ./rendered-aks-build-system.nix { inherit pkgs; };
in
pkgs.runCommand "chuggy-plan-trigger" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  mkdir work
  kubectl kustomize --load-restrictor LoadRestrictionsNone ${../.}/cluster/aks/azure-apply > azure-apply.yaml
  python3 ${./plan-trigger.py} ${../.} ${rendered} azure-apply.yaml ${pkgs.busybox}/bin "$PWD/work"
  touch "$out"
''

# The guard that decides whether a merged plan of infra/azure may be applied,
# cluster/aks/azure-apply/guard.py, over the plans in tests/azure-apply-guard/:
# its two lists pinned and declared in infra/azure, and every rule. The cases
# are azure-apply-guard.py's.
{ pkgs }:

pkgs.runCommand "chuggy-azure-apply-guard" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  set -eu
  python3 -I ${./azure-apply-guard.py} ${../.}
  touch "$out"
''

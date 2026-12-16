# The plan of a ticket's infra/azure, .chug/tasks/plan-azure.sh, its helper and
# the catalog's workloads and plan for it, run by plan-azure.py against a git,
# curl, timeout and Terraform of its own. What it holds and what it cannot show
# are in that file's header.
#
# `dash` because the catalog's command runs under /bin/sh, which is dash in
# the image a job runs in; and git, which the command and the script read both
# commits through.
{ pkgs }:

pkgs.runCommand "chuggy-plan-azure" {
  nativeBuildInputs = [ pkgs.python3 pkgs.git pkgs.dash ];
} ''
  set -eu
  python3 -I ${./plan-azure.py} ${../.}
  touch "$out"
''

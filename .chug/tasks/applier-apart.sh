#!/bin/sh
# What a run applies to production is changed on the plan `azure` alone, and
# never in the same ticket as what applies it.
#
#     sh applier-apart.sh azure|other <main's commit>
#
# Run from a ticket's checkout, at its root. Mode `other` is run by the `ci`
# workload of .chug/configurations/chuggy-fabric.json, which every plan but
# `azure` checks a ticket with; mode `azure` by `ci-azure`, which the plan
# `azure` checks it with, and by plan-azure.sh before it plans anything.
#
# MAIN'S COPY RUNS, NEVER THE TICKET'S. Each workload fetches `origin main` and
# runs this file from main's `.chug/tasks`, as `plan-azure` runs its script: a
# ticket that could change this file could change what it refuses, and then
# the one ticket would judge itself.
#
# THE CHANGE is every path differing between HEAD and its merge base with
# main's commit, by name, with renames not detected, so a rename counts as the
# path it left and the path it took. The merge base, not main's commit, so a
# change main took since the ticket began is not the ticket's, while an
# unlanded ticket it is stacked on is: a ticket stacked on a change to the
# applier is refused until that change lands.
#
# WHAT APPLIES infra/azure, and why each is counted:
#
#   cluster/aks/azure-apply/*   the run itself: its Task and Pipeline, the
#                               guard and every script its steps run, its
#                               admission, grants, source and run file.
#   cluster/build-system/fetch.sh, cluster/build-system/report.sh
#                               steps of the run, carried into `apply-scripts`
#                               from outside its directory.
#   cluster/aks/flux/azure-apply.yaml
#                               the Flux Kustomization that applies the layer.
#   cluster/aks/build-system/run-trigger.sh, cluster/aks/build-system/triggers.sh,
#   cluster/aks/build-system/plan-trigger.sh
#                               what starts a run, from `trigger-scripts`.
#   cluster/aks/build-system/runs/build-triggers
#                               only where its lines naming
#                               RUNS_NAMESPACE=chuggy-apply or
#                               SOURCE=fabric-azure differ, which is the
#                               `apply-azure` line or a new one starting a run
#                               where the applier stands; every other line
#                               starts an image build.
#   .chug/*                     how a ticket is evaluated, what
#                               `approval-azure` shows, and this file.
#
# LEFT OUT: cluster/aks/build-system/kustomization.yaml and triggers.yaml.
# Each changes with every new image, which is often filed with the Azure grant
# it needs, and what either holds for the applier is the files above, which
# are counted themselves. Which files `trigger-scripts` carries is the review's
# to read.
#
# WHAT IT APPLIES is what the source `fabric-azure` keeps
# (cluster/aks/azure-apply/source.yaml): infra/azure/* and
# cluster/aks/settings.py. settings.py is on this side and not the other
# because a merge changing it starts a run and render.sh runs it after the
# apply; guard.py reads it as data, so it is judged and decides nothing.
#
# WHAT EACH MODE REFUSES. `other`: any path of what it applies, which is to be
# filed on the plan `azure`, where it is planned and shown to an approver; that
# refusal is the one reported where both apply. Both modes: a change touching
# both sides at once, which would let one ticket change the guard and what the
# guard judges. Each refusal names its paths.
#
# Exit 0 clean, 1 on a refusal, 2 when it could not run. Exit 2 is not a pass.
# tests/applier-apart.py holds these rules.
set -eu

cannot() {
  echo "cannot run: $*" >&2
  exit 2
}

[ "$#" -eq 2 ] || cannot "usage: applier-apart.sh azure|other <main's commit>"
mode=$1
case $mode in
  azure | other) ;;
  *) cannot "the mode is neither azure nor other: $mode" ;;
esac
command -v git >/dev/null 2>&1 || cannot "git is not on PATH"
head=$(git rev-parse --verify --quiet 'HEAD^{commit}') || cannot "HEAD is not a commit"
main=$(git rev-parse --verify --quiet "$2^{commit}") || cannot "$2 is not a commit here"
base=$(git merge-base "$head" "$main") || cannot "HEAD and $main share no history"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# One path a line. A path holding a newline is split by this, and its first
# piece still starts with the directory it is under, so nothing is missed.
git -c core.quotePath=false diff --no-renames --name-only -z "$base" "$head" >"$work/change" ||
  cannot "git cannot list the change from $base"
tr '\000' '\n' <"$work/change" >"$work/paths"

triggers=cluster/aks/build-system/runs/build-triggers
pattern='(^|[[:space:]])(RUNS_NAMESPACE=chuggy-apply|SOURCE=fabric-azure)([[:space:]]|$)'

# The trigger lines that start a run where the applier stands, at a commit;
# none where the file is absent.
trigger_lines() {
  : >"$2"
  git cat-file -e "$1:$triggers" 2>/dev/null || return 0
  git show "$1:$triggers" >"$work/triggers" || cannot "git cannot read $triggers at $1"
  grep -E "$pattern" "$work/triggers" >"$2" || [ "$?" -eq 1 ] || cannot "grep cannot read $triggers"
}

: >"$work/applies"
: >"$work/applied"
while IFS= read -r path; do
  case $path in
    cluster/aks/azure-apply/* | \
      cluster/build-system/fetch.sh | cluster/build-system/report.sh | \
      cluster/aks/flux/azure-apply.yaml | \
      cluster/aks/build-system/run-trigger.sh | cluster/aks/build-system/triggers.sh | \
      cluster/aks/build-system/plan-trigger.sh | \
      .chug/*)
      printf '%s\n' "$path" >>"$work/applies"
      ;;
    "$triggers")
      trigger_lines "$base" "$work/before"
      trigger_lines "$head" "$work/after"
      cmp -s "$work/before" "$work/after" || printf '%s\n' "$path" >>"$work/applies"
      ;;
    infra/azure/* | cluster/aks/settings.py)
      printf '%s\n' "$path" >>"$work/applied"
      ;;
  esac
done <"$work/paths"

applies=$(wc -l <"$work/applies" | tr -d ' ')
applied=$(wc -l <"$work/applied" | tr -d ' ')

if [ "$mode" = other ] && [ "$applied" -gt 0 ]; then
  echo "applier-apart: this change touches what a run applies to production; file it on the plan azure"
  sed 's/^/  applied: /' "$work/applied"
  exit 1
fi
if [ "$applies" -gt 0 ] && [ "$applied" -gt 0 ]; then
  echo "applier-apart: this change touches both what applies infra/azure and what it applies; land them as two tickets"
  sed 's/^/  applies: /' "$work/applies"
  sed 's/^/  applied: /' "$work/applied"
  exit 1
fi
echo "applier-apart: clean on mode $mode: $applies paths of what applies infra/azure changed, $applied of what it applies"

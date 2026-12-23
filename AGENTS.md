# Agent guide

This repository is the declarative infrastructure for Chuggy's NixOS hosts and
their k3s clusters. Read `README.md` before changing it; it documents the
ownership boundaries, deployment sequence, recovery path, and required checks.

## Architecture

- `hosts/` contains facts specific to a machine. Shared host behaviour and Nix
  options belong in `modules/`.
- Nothing is per repository here: a repository a run works on is bound from the
  console, and every credential an act needs is minted from a GitHub App key by
  the pod performing it. The `github-repository-transition` check refuses a pod
  carrying a per-repository token. There are five exceptions. Two are the
  host-minted release tokens, each `contents: write` for one hour:
  `chuggy-contract-publish-token` (kasofsk/chuggy), mounted in the release
  step of the `publish-worker-contract` Task, and
  `chuggy-runner-release-token-<package>` (kasofsk/chuggy-linux and
  kasofsk/chuggy-darwin), mounted in the release step of the
  `publish-runner-release` Task, and nowhere else. The portal App's key in a
  build namespace, where a commit's `npm ci` runs, would be the wider
  exposure. The check names no suffix of those Secrets and covers only
  `chuggy` and `chuggy-work`, so it does not see them;
  `tests/contract-publish-token.py` and `tests/runner-release-token.py` hold
  them to their repository, namespace and App. The third and fourth are
  read-only deploy keys, each on one repository and mounted only in the
  `fetch` step of its own Task: `chuggy-hosting-source`, on
  chuggy-ai/chuggy-hosting, in `build-half-chuggy-hosting`, and
  `identity-source`, on chuggy-ai/identity, in `build-half-identity`;
  `tests/aks-build-system.py` holds each there. The fifth is `chug-source`, a
  read-only deploy key on chuggy-ai/chuggy, mounted only in the `fetch` step
  of the `build-chug` Task in `chug-build`, where Flux's source-controller reads
  it too, for the GitRepository `chug`; `tests/aks-chug-build.py` and
  `tests/aks-chug-triggers.py` hold it there.
- `cluster/` is Flux-managed Kubernetes state. `main` is live, so merging a
  manifest change is a deployment action.
- `cluster/chuggy-migrate` and `cluster/chuggy` are the exception: Flux applies
  them from a published release and not from `main`, so a change there deploys
  with the next release. Neither names one. The release pipeline writes the
  image digests, the source-commit annotation and the migrate Job's name over a
  copy; one written in git is replaced without a word, and `.chug/tasks/ci.sh`
  refuses it.
- `cluster/aks/chug-migrate`, `cluster/aks/chug-effects` and
  `cluster/aks/chug-api` are exceptions too: Flux applies them from the release
  `chug-build` publishes, so a change there deploys with the next build,
  which the next merge to chuggy-ai/chuggy's `main` starts. The image commit each
  carries is written over by the release.
- Credentials remain outside Git. Commit references, projections, and delivery
  mechanisms, but never private keys or token values.

## GitHub Apps

Two GitHub Apps divide control-plane authority from workload authority:

- **Chuggy Portal** is the control-plane App. The api, the ticket service, the
  finalizer and the importer each mount its private key and mint their own
  repository-scoped tokens from it. A repository ruleset reserves updates to each carried
  repository's protected `main` branch to this App and repository admins -- `Finalizer owns main` on
  gdoteof/chuggy-fabric admits only those two; `chuggy portal + admins own
  main` on kasofsk/chuggy also admits its organization admins -- and a human
  administrator token is intentionally not a substitute for any of them. The
  tokens the host mints from this key for a pod are the contract publish's
  and the runner releases', under Architecture above.
- **Chuggy Worker** is the execution-plane App. The worker plane mounts its key
  and mints an attempt's or a session's credential from it for ticket branches
  and handoff work. It must not receive finalizer authority or
  update a protected `main` branch on any carried repository -- the ruleset
  above is what refuses it if it tries.

`modules/github-app-token.nix` mints short-lived installation tokens from
root-only host key files and projects them into narrowly scoped Kubernetes
Secrets. On AKS, `cluster/aks/github-app-token-minter` mints the same tokens
from keys in the Key Vault that only it reads (README.md, "GitHub App
tokens"). When operating manually, mint the smallest repository and permission
scope needed, never print a token, and do not persist it in the worktree or shell
history.

## Working agreement

- Preserve the split between host configuration and cluster declarations; do
  not patch live objects as a substitute for Git.
- Run focused checks while working and `nix flake check` before handoff. If Nix
  is unavailable, run the portable checks and state exactly which Nix checks CI
  still needs to run.
- Validate Kubernetes changes with a server-side dry run when cluster access is
  available.
- Do not rebuild or switch a host, reconcile Flux, apply manifests, restart
  infrastructure, reset data, or deploy without explicit approval.

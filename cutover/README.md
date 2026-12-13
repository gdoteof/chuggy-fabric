# Cutover: production from gtr to AKS, onto chug.gy

This runbook moves chuggy's production from gtr to the AKS cluster and from
gtr's vteng.io names to chug.gy. It keeps every record. Production is down for
the move, one to two hours (["Downtime"](#downtime)). Nothing in this
directory runs by itself. Each script takes its targets as arguments, prints
what it would do, and acts only with `--apply`. Each is tested
(`tests/cutover-postgres.py` and `tests/cutover-tools.py`, the flake's
`cutover-postgres` and `cutover-tools`).

| Script | Does |
|---|---|
| `postgres.sh` | dumps gtr's six databases, empties AKS's, restores, compares every count |
| `azure-postgres.sh`, `counts.sql` | the part of it that runs beside the Azure server |
| `secrets.sh` | copies into the Key Vault each gtr value that guards moved data |
| `hydra-clients.py` | moves the restored Hydra clients' URLs to chug.gy |
| `principals.sh`, `principals.sql`, `principals-directories.sql` | moves every principal in `chuggy` from gtr's issuer to AKS's, and each member's directory on `chuggy-artifacts` |
| `keto-principals.py` | moves every principal in Keto's relation tuples likewise |
| `images.py`, `copy-images.sh` | list production's image digests, copy them into the Container Registry |
| `claims.sh` | copies a volume from gtr to AKS and compares every file by sha256 |
| `cloudflare.py` | points the names at a tunnel and redirects gtr's, by Cloudflare's API |
| `trigger-once.sh` | runs one line of AKS's suspended triggers, for the first release |
| `aks-psql.sh` | runs SQL against AKS's Postgres as its administrator, from a pod |
| `hosts.py` | the names: gtr's, AKS's, and what each vteng.io name becomes |

Throughout, `gtr` and `aks` are kubectl contexts for the two clusters,
`chuggy-production-kv` is the vault, and `$ACR` is the `azure-settings`
ConfigMap's `REGISTRY_LOGIN_SERVER`. `$DIR` is a new directory on an
encrypted disk of the operator's machine. It will hold every row of
production, so delete it once ["After"](#after) says to. Run from the
repository root, as the operator, with no token on the command line and none
in shell history.

Record the time at every step heading below. The rehearsal's times are this
runbook's downtime figures:

    stamp() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$DIR.times"; }

## Before

Each of these holds before the cutover is scheduled:

1. **AKS's layers are Ready.** These are tickets 1195 (the hosted workers'
   pool), 1196 (chuggy's services and Ory on chug.gy) and 1197 (the site,
   Track Record, sirdocalot and the git service). Check with
   `flux --context aks get kustomizations`. The exceptions are the layers this
   runbook suspends: `chuggy-migrate`, `chuggy`, `ory`, `sirdocalot`,
   `chug-gy`, `track-record` and `chuggy-git`, from the rehearsal until the
   cutover.

   `chug-gy` and `track-record` run the digests gtr's files name, and AKS's
   core nodes are arm64, so each must be built for both platforms
   (["gtr's services on AKS"](../README.md#gtrs-services-on-aks)). A build on
   gtr is amd64 alone, and gtr's `chug-gy-admit` runs until the switch
   commit: if it has admitted one since, build that commit here, copy it into
   gtr's registry and pin it. With `crane` signed in to the registry ("Data:
   images" gives the line), each of the three prints `amd64,arm64`, here and
   again in [Verify](#verify):

       grep -ohE '[a-z-]+/[a-z-]+@sha256:[0-9a-f]{64}' cluster/chug-gy/chug-gy.yaml cluster/track-record/track-record.yaml |
         while read -r ref; do
           printf '%s ' "$ref"
           crane manifest "$ACR/$ref" | jq -r 'if .manifests then [.manifests[].platform.architecture] | join(",") else "NOT AN INDEX" end' || echo "NOT READ"
         done
2. **AKS has built and published its first release** and every image a
   publish line names. AKS's triggers are suspended
   (["The build system"](../README.md#the-build-system)), so the operator
   runs one line at a time with `trigger-once.sh`. It makes a Job from the
   CronJob's own template, as its service account and under its admission,
   and hands `triggers.sh` that one line:

       for line in release worker worker-runtime chat chug-gy chuggy-docs; do
         cutover/trigger-once.sh aks build "$line"            # read what it would create
         cutover/trigger-once.sh aks build "$line" --apply
       done
       # once each build's PipelineRun in chuggy-build has succeeded:
       for line in release worker worker-runtime chat chug-gy chuggy-docs; do
         cutover/trigger-once.sh aks publish "$line" --apply
       done

   Track Record, sirdocalot and the git service are built by hand from their
   run files, as ["The build system"](../README.md#the-build-system) says, and
   published by `trigger-once.sh aks publish track-record|sirdocalot|chuggy-git`.

   **The publish lines `contract`, `chuggy-linux` and `chuggy-darwin` are
   refused.** Each makes a GitHub release, and gtr's triggers make the same
   ones while they run, so running them here would make each release twice.
   They first run on AKS when the switch resumes its triggers. AKS has
   no need of them before then: the contract and the runner packages are
   GitHub's, not the cluster's.

   **AKS's release must be at gtr's chuggy commit or later.** A restored
   database migrates forward but never back. Compare the two
   `fabric.chuggy.dev/source-commit` annotations in a clone of kasofsk/chuggy:

       commit() { kubectl --context "$1" -n chuggy get deploy chuggy-api \
         -o jsonpath='{.metadata.annotations.fabric\.chuggy\.dev/source-commit}'; }
       git -C <a clone of kasofsk/chuggy> merge-base --is-ancestor "$(commit gtr)" "$(commit aks)"

   AKS's annotation is there once its release has been applied, in the
   rehearsal. If gtr takes a later release after that, publish a new one on
   AKS the same way and compare again.

   **For the bridge in [Switch](#switch) step 5, the release also carries
   both chuggy changes that step names**, tickets 1203 and 1204. The second
   merged as `276d11c18db723ddb782b865a9881a822a96e9e3`, after the first:

       git -C <a clone of kasofsk/chuggy> merge-base --is-ancestor 276d11c18db723ddb782b865a9881a822a96e9e3 "$(commit aks)"

   Without both, step 5 says what to do instead.
3. **The 1176 daily off-Azure copy has run.** `kubectl --context aks -n
   postgres-backup get jobs` shows a completed `postgres-backup` run, and
   `recipients.txt` names a key ([Postgres backup](../README.md#postgres-backup)).
4. **The vault holds what AKS reads.** That is every value
   ["Secrets from the Key Vault"](../README.md#secrets-from-the-key-vault)
   maps, including `chuggy-github-app-portal-client-client-secret` and
   `chuggy-recovery-epoch-epoch`, whose names are then added to
   `infra/azure/identities.tf`'s list as that file says. `secrets.sh` later
   writes gtr's value over some of them. `cutover/secrets.sh gtr
   chuggy-production-kv`, without `--apply`, lists which values differ today.
5. **The operator can act on both sides.** That means kubectl and flux
   contexts for both clusters, and an Azure sign-in that can push the
   repositories `copy-images.sh` copies (the operator's own, not a
   workload's). It also means `crane`, `CLOUDFLARE_API_TOKEN` set to the Key Vault's
   `cloudflare-token-cutover` (Zone Read and DNS Write on chug.gy and
   vteng.io, Dynamic URL Redirects Write on vteng.io; infra/cloudflare), and
   admin on both GitHub Apps' settings.
6. **A rehearsal has passed every check in ["Verify"](#verify)** on the
   chug.gy names, then been emptied again
   (["Rehearsal"](#rehearsal)).

## Rehearsal

The rehearsal is the cutover itself, with three differences:

- `cloudflare.py rehearse` replaces `switch`. It routes every chug.gy name,
  the site's (`chug.gy`, `www`) included, to AKS, but leaves every vteng.io
  name where it is and writes no redirect. gtr is frozen, so the site is down
  there anyway.
- No switch commit is made: gtr's triggers keep running.
- At the end gtr is thawed and AKS emptied.

**It freezes gtr for as long as the cutover will.** That is the only way to
take a dump that agrees with itself (`postgres.sh dump` refuses one that
changed while it ran), and it measures the real downtime. Announce it as you
would the cutover.

**While AKS runs on the copy, it acts on GitHub for real.** A ticket AKS
dispatches pushes real branches, and its finalizer can merge to a real
`main`. When gtr is thawed it does not know of these. So freeze when the
console's queue is empty, and file the rehearsal's ticket in a scratch project
whose repository nothing else uses.

Steps: [Freeze](#freeze), every step under [Data](#data), step 2 of
[Switch](#switch) (resume AKS; not step 1, the commit), then:

    cutover/cloudflare.py rehearse --aks-tunnel <chuggy-production UUID> --gtr-tunnel <gtr's UUID> --apply

Then the rest of step 3 of [Switch](#switch), from `rollout restart` on: the
servers start once `auth.chug.gy` resolves. Then step 4, GitHub's settings. Without
`https://id.chug.gy/...` registered on the Chuggy Portal App, GitHub refuses
the sign-in Verify starts. Each value is added beside gtr's, never in place
of it, so it stays through the return and the cutover finds it done.

Then every check in [Verify](#verify) on the chug.gy names, but the closing
redirect check after them, which is the switch's alone. Afterwards, return
in this order:

1. Stop AKS: the AKS half of [Freeze](#freeze), "Stop AKS's clients".
2. Remove the rehearsal's names:

       cutover/cloudflare.py rollback --aks-tunnel <uuid> --gtr-tunnel <uuid> --apply

3. Thaw gtr ([Rollback](#rollback), "Before the switch").
4. **Empty AKS again**, so the cutover's restore lands on nothing, and refuses
   otherwise:

       cutover/postgres.sh empty aks --apply
       cutover/claims.sh empty aks chuggy      chuggy-artifacts  --uid 1000 --apply
       cutover/claims.sh empty aks chuggy-git  git-repos                    --apply
       cutover/claims.sh empty aks chug-gy     chug-gy-data                 --apply
       cutover/claims.sh empty aks track-record track-record-data           --apply

   Then delete `$DIR`. The seven AKS layers and the two CronJobs stay
   suspended until the cutover, whose steps 2 and 3 of [Switch](#switch)
   start them. A release's migration or an Ory migrate on the empty databases
   would make the next restore refuse them.

The rehearsal's `$DIR.times` gives each step's duration, and
["Downtime"](#downtime) is updated from it.

## Freeze

Writes stop on gtr, everywhere at once, and gtr's Postgres stays up for the
dump. This table lists what writes:

| Writer | Writes | Stopped by |
|---|---|---|
| chuggy's services (`chuggy` namespace, 11 Deployments) | the `chuggy` database, `chuggy-artifacts`, the git service | scaling to 0 |
| `chuggy-configuration-importer` (every 2 min) | the `chuggy` database | suspending the CronJob |
| the scheduler's work: attempt and session pods in `chuggy-work` | the git service, ticket branches, the API | the scheduler first, then waiting for its pods to end |
| members' runners and chat hosts | the pool plane and API | nothing to do: they lose the pool plane and retry |
| Ory: `hydra`, `kratos`, `keto`, `ory-ui`; `hydra-janitor` (04:30) | the `hydra`, `kratos` and `keto` databases | scaling to 0; suspending the CronJob |
| Track Record (`track-record`) | `track-record-data` | scaling to 0 |
| the site (`chug-gy`) | `chug-gy-data` | scaling to 0 |
| sirdocalot (`sirdocalot`) | the `sirdocalot` database | suspending its own Flux Kustomization, then scaling to 0 |
| the git service (`chuggy-git`) | `git-repos` | scaling to 0 |

Members see the following from the moment of the freeze:

- Every vteng.io name and `chug.gy` answers with gtr's edge error page, a 404
  or 503 from Traefik for a Service with no ready pod.
- Sign-in fails.
- Runners report the pool unreachable and keep retrying.
- MCP clients fail their calls.
- CI's report to Track Record fails, and that one report is not stored. A run
  that reports in the window leaves no row. No row that exists is lost.

Announce the window beforehand outside chuggy. Nothing in the tree serves a
maintenance page.

    stamp freeze
    # Flux would undo every scale below; suspend the layers that own them. Not
    # build-system: the switch commit reaches gtr through it. `sirdocalot` is
    # not one of cluster/flux's layers but the loop `apps` declares
    # (cluster/apps/sirdocalot-source.yaml), which applies gdoteof/sirdocalot's
    # deploy/ with its `replicas: 1` every 5 minutes; suspending `apps` leaves
    # it running.
    for layer in apps chuggy-migrate chuggy chug-gy track-record sirdocalot; do
      flux --context gtr suspend kustomization "$layer"
    done
    # New placements first, then wait for running attempts to end (bounded:
    # work an attempt had not reported is redone, its ticket and every row are kept).
    kubectl --context gtr -n chuggy scale deploy chuggy-scheduler --replicas=0
    kubectl --context gtr -n chuggy-work get pods -w        # until none, or the bound
    kubectl --context gtr -n chuggy-work delete pods --all
    kubectl --context gtr -n chuggy patch cronjob chuggy-configuration-importer -p '{"spec":{"suspend":true}}'
    kubectl --context gtr -n ory    patch cronjob hydra-janitor                 -p '{"spec":{"suspend":true}}'
    kubectl --context gtr -n chuggy get jobs                # no importer Job still running
    for ns in chuggy ory chug-gy track-record sirdocalot chuggy-git; do
      kubectl --context gtr -n "$ns" scale deploy --all --replicas=0
    done
    flux --context gtr suspend kustomization rig -n chuggy-git   # the git namespace's own loop
    kubectl --context gtr get pods -n chuggy                 # postgres-0 alone
    kubectl --context gtr get pipelineruns -A                # nothing running mid-publish

Scaling `chuggy` with `--all` leaves `postgres-0`, a StatefulSet's. Flux
restores the replicas when the layers resume, but not the two `patch` lines:
neither manifest names `spec.suspend`, and server-side apply leaves a field
its manifest does not name. So every thaw sets `suspend: false` again itself:
[Rollback](#rollback) on gtr, step 3 of [Switch](#switch) on AKS.

**Stop AKS's clients** of the databases and claims the steps below replace,
for the same reason. This is also how the rehearsal ends:

    for layer in chuggy-migrate chuggy ory sirdocalot chug-gy track-record chuggy-git; do
      flux --context aks suspend kustomization "$layer"
    done
    kubectl --context aks -n chuggy patch cronjob chuggy-configuration-importer -p '{"spec":{"suspend":true}}'
    kubectl --context aks -n ory    patch cronjob hydra-janitor                 -p '{"spec":{"suspend":true}}'
    for ns in chuggy ory sirdocalot chug-gy track-record chuggy-git; do
      kubectl --context aks -n "$ns" scale deploy --all --replicas=0
    done
    kubectl --context aks -n chuggy-work delete pods --all

A `patch` on a CronJob that is not there yet (before the first release) fails
harmlessly.

## Data

Every part ends in a check that it arrived whole.

### Data: Postgres

gtr's server holds these six databases, and all six move:

| Database | Why it moves | Restored as |
|---|---|---|
| `chuggy` | every ticket, attempt, user, workspace, pool and runner | `chuggy_owner`, keeping gtr's owners (`chuggy_owner`, `chuggy_boundary_owner`) and every grant the migrations made |
| `hydra` | OAuth2 clients, consents, signing keys | `hydra_owner`, owners and grants kept (`hydra_app`) |
| `kratos` | identities and their GitHub credentials | `kratos_owner`, likewise |
| `keto` | relation tuples | `keto_owner`, likewise |
| `sirdocalot` | sirdocalot's records | `sirdocalot_owner`, owners and grants not kept: gtr's role `sirdocalot` has no counterpart, and the owner owns everything, as on gtr |
| `chuggy_suite_fixtures` | kept, not served: it is records, and dropping it is not this runbook's choice | `chuggy_owner`, made by the restore as `chuggy` is made, CONNECT for `chuggy_owner` and `postgres_backup` |

gtr's `postgres` database is empty and is left. The dump names anything else
it finds as left behind. Roles come from `postgres-setup` (AKS's, with the
vault's passwords), not from the dump. `public` itself, its owner and grants,
are `postgres-setup`'s and are not restored.

    stamp dump
    cutover/postgres.sh dump gtr "$DIR"              # read it
    cutover/postgres.sh dump gtr "$DIR" --apply

For each database it does the following:

1. takes `counts.sql` (every table's rows, every sequence's `last_value` and
   `is_called`);
2. runs `pg_dump -Fc`;
3. takes the counts again, and refuses a difference ("writes are not
   stopped");
4. has gtr's own `pg_restore` read the whole archive.

Last it writes `SHA256SUMS`.

    stamp empty
    cutover/postgres.sh empty aks --apply

This drops the six as their owners, then deletes `postgres-setup`'s three
Jobs. The layer makes them again, and they make five of the databases again,
empty, with their roles and grants. Wait for the three Jobs to complete.

    stamp restore
    cutover/postgres.sh restore aks "$DIR" --apply

This checks `SHA256SUMS` here and again inside the pod, and refuses to start
unless the three Jobs succeeded. Then `azure-postgres.sh` does the rest:

1. It refuses a database that holds anything but its extensions, and a
   kept-owner dump naming a role the server lacks, before touching any.
2. It restores each database in one transaction that stops at the first
   error.
3. It checks the owners: everything in `chuggy` is `chuggy_owner`'s or
   `chuggy_boundary_owner`'s, and everything elsewhere is its owner's.
4. It checks the grants: each Ory `<db>_app` may SELECT, INSERT, UPDATE and
   DELETE every table.
5. It checks that `postgres_backup` may connect to each, so the daily copy
   takes all six.
6. It reads the counts back as each database's owner and compares them with
   gtr's, line for line. gtr's are read as `postgres`, which sees every row.
   An owner does too, of a table whose row-level security is not FORCEd;
   `postgres_backup` would not: it sees no row of `chuggy`'s
   `service_lease`, which has row-level security.

**Whole means** it ends with `every database restored whole`, and
`$DIR/<db>.aks-counts` equals `$DIR/<db>.counts` for all six.

Then let the release migrate the restored `chuggy` forward. A completed
migrate Job from the rehearsal would otherwise stand, unchanged, and never
run on this database:

    kubectl --context aks -n chuggy delete job -l app=chuggy-migrate

`chuggy-migrate` is resumed in [Switch](#switch). Ory's `migrate` init
containers run when Ory resumes below.

### Data: secrets

These are the values that guard stored data. Each must be the value the data
was written under, so each is copied from gtr into the vault, over whatever
the vault holds:

| Vault name | gtr's Secret, key | Why |
|---|---|---|
| `hydra-secrets-system` | `ory/hydra`, `secrets-system` | encrypts the signing keys and client data in `hydra` |
| `hydra-secrets-cookie`, `hydra-secrets-pagination` | `ory/hydra` | Hydra's, beside the restored database |
| `kratos-secrets-default` | `ory/kratos` | signs what Kratos stores |
| `kratos-secrets-cookie` | `ory/kratos` | Kratos's, beside the restored database |
| `kratos-secrets-cipher` | `ory/kratos` | encrypts each identity's stored GitHub tokens |
| `chuggy-recovery-epoch-epoch` | `chuggy/chuggy-recovery-epoch`, `epoch` | the restored `recovery_epoch` row carries it |
| `chuggy-api-idempotency-keying` | `chuggy/chuggy-api`, `idempotency-keying` | stored idempotency keys are HMACs under it |
| `grafana-oauth-client-secret` | `monitoring/grafana-oauth` | the restored Hydra client holds its hash |
| `headlamp-oidc-oidc-client-secret` | `headlamp/headlamp-oidc`, `OIDC_CLIENT_SECRET` | likewise |
| `chug-gy-oidc-client-secret` | `chug-gy/chug-gy-oidc` | likewise |
| `chug-gy-oidc-session-key` | `chug-gy/chug-gy-oidc` | the site's sessions |
| `chug-gy-admin-token` | `chug-gy/chug-gy-admin` | the copied site data and its callers |
| `track-record-chuggy-runners-token`, `track-record-chuggy-token` | `chuggy/…`, `chuggy-work/…` | rows of the copied Track Record database |
| `sirdocalot-agent-key` | `sirdocalot/sirdocalot` | the agents calling sirdocalot hold it |
| `git-credentials-readers`, `git-credentials-writers` | `chuggy-git/git-credentials` | the copied repositories' users |
| `chuggy-git-worker-password`, `chuggy-finalizer-credentials-rig-git` | `chuggy-work/chuggy-git-worker`, `chuggy/chuggy-finalizer-credentials` | writers `writers` names |
| `claude-code-oauth-token`, `anthropic-api-api-key` | `chuggy-work/…` | hosted workers' credentials, which AKS makes none of |

`secrets.sh` holds this list. Each value is piped from kubectl to `az` and
never printed, nor put in a variable, argument or file:

    stamp secrets
    cutover/secrets.sh gtr chuggy-production-kv            # same / differs / absent, for each
    cutover/secrets.sh gtr chuggy-production-kv --apply    # writes each that differs, reads it back

**Whole means** a second run without `--apply` reports every entry `same`. The
vault keeps each value it replaced as an older version, which
[Rollback](#rollback) does not need, since gtr never read the vault.

Then have External Secrets write them now, rather than within its interval.
Restart the two consumers still running, which read theirs at start:

    for ns in ory chuggy chuggy-work monitoring headlamp chug-gy sirdocalot chuggy-git track-record; do
      for es in $(kubectl --context aks -n "$ns" get externalsecret -o name); do
        kubectl --context aks -n "$ns" annotate "$es" force-sync="$(date +%s)" --overwrite
      done
    done
    kubectl --context aks -n monitoring rollout restart deploy -l app.kubernetes.io/name=grafana
    kubectl --context aks -n headlamp   rollout restart deploy headlamp

These gtr values are deliberately not moved, and AKS has no counterpart:

- **The Postgres passwords** (`chuggy-postgres-credentials`, Ory's DSNs) stay
  AKS's own, the vault's. They guard a login, not stored data.
- **`postgres-superuser`** belongs to gtr's server alone.
- **`ory-ui`'s cookie secrets** guard only cookies, and every session ends at
  the issuer's move anyway.
- **The GitHub App keys and both client secrets** are already in the vault
  for the same Apps.
- **The report tokens and gtr's cloudflared token** belong to gtr's tunnel and
  reporters. AKS has its own.
- **`grafana-admin`**: AKS's Grafana is AKS's.
- **`arm64-builder-client` and `fabric-source-auth`** are gtr's build-system
  credentials. AKS builds natively and reads its sources its own way.
- **The minted tokens `chuggy-admit-token`, `chuggy-contract-publish-token`
  and `chuggy-runner-release-token-*`**: AKS's minter mints its own.
- **gtr's R2 credentials**: AKS's backup has its own token.

### Data: Ory's domain

The issuer moves from `https://auth.vteng.io` to `https://auth.chug.gy`, and
Kratos from `id.vteng.io` to `id.chug.gy` (`cluster/aks/ory/aks.yaml`). The
restored clients still name gtr's hosts. Resume Ory, then move them:

    stamp ory
    flux --context aks resume kustomization ory
    kubectl --context aks -n ory rollout status deploy/hydra deploy/kratos deploy/keto
    kubectl --context aks -n ory port-forward --address 127.0.0.1 svc/hydra-admin 4445:4445 &
    cutover/hydra-clients.py --admin http://127.0.0.1:4445            # every change it would make
    cutover/hydra-clients.py --admin http://127.0.0.1:4445 --apply

Every port-forward here names `--address 127.0.0.1`. Without it kubectl
binds whichever of `127.0.0.1` and `[::1]` is free and says nothing of the
other, and the tools, which ask `127.0.0.1`, reach whatever else listens
there: in the rehearsal of 2026-12-13 another Keto held `127.0.0.1:4466`,
and `keto-principals.py` refused it for naming neither issuer. With it, a
taken port fails the forward.

For every client, it rewrites each URL whose host `hosts.py` maps, keeping
scheme, port, path and query. That covers `redirect_uris`,
`post_logout_redirect_uris`, `audience`, `allowed_cors_origins` and the
`*_uri` fields: `chuggy-ui`, `chuggy-claude`, Grafana's, Headlamp's, and every
MCP client a member registered. A vteng.io host it cannot map is refused
before anything changes. Each client is read again just before its patch,
and refused if a field it changes moved since; Hydra's patch takes no `test`
operation. A patch leaves the secret alone.

One exception keeps the bridge for runners and chat hosts
([Switch](#switch), step 5). A client whose `grant_types` is exactly
`client_credentials`, as chuggy mints a runner's, a chat host's and a pool's,
keeps each audience it moves, after the new one: `https://chuggy.vteng.io/api`
stays beside `https://app.chug.gy/api`.

**Whole means** it reads every client back and finds none of gtr's hosts but
those former audiences, and ends saying how many machines keep one.

**If AKS's release lacks ticket 1204** ([Before](#before), item 2), turn the
bridge off here, before DNS lets any old registration ask for a token
([Switch](#switch), step 5):

    cutover/hydra-clients.py --admin http://127.0.0.1:4445 --drop-former-audiences --apply

Then Keto's tuples ([principals](#data-principals), below): chuggy's
roles, and the site's admins, are tuples whose subject is a principal, 46 of
370 on gtr.

    kubectl --context aks -n ory port-forward --address 127.0.0.1 svc/keto-read 4466:4466 &
    kubectl --context aks -n ory port-forward --address 127.0.0.1 svc/keto-write 4467:4467 &
    cutover/keto-principals.py --read http://127.0.0.1:4466 --write http://127.0.0.1:4467          # every change
    cutover/keto-principals.py --read http://127.0.0.1:4466 --write http://127.0.0.1:4467 --apply

Keto stores each string as a UUID it derives, so the tuples move through its
API: each is deleted and inserted again with the new issuer's principal, all
in one transactional PATCH.

**Whole means** it ends `every principal moved`: none names the old issuer,
each moved tuple is there, and the count is unchanged.

What members see after the switch:

- **Everyone signs in again.** Kratos's session cookie moves to `chug.gy`, and
  every token Hydra issued names the old issuer.
- **Identities carry over.** Sign-in is GitHub's alone, through the same
  `chuggy-portal` App. The identity is found by its stored `github:` subject,
  whose credential `kratos-secrets-cipher` (copied above) still decrypts.
- **MCP clients are authorized again.** In Claude, a member removes the
  connector at `https://mcp.vteng.io/mcp` and adds
  `https://mcp.chug.gy/mcp`. Its client record was moved, but the tokens it
  holds name the old issuer and resource.

### Data: images

Only the images production runs or has recorded are copied, and every one at
gtr's digest. That covers what the running workloads name, every image the
scheduler offers (`chuggy/worker-generic` included, which no AKS publish
writes), and every digest a stored assignment pins.

The scheduler that runs after the switch is AKS's release's, not gtr's, and
that release may be the newer ([Before](#before), item 2): its offered list
can name a worker digest admitted after gtr's last release. So AKS's side is
read too: its workloads, and the release its `chuggy-release` source holds
now, which is what resuming `chuggy` applies even when the Deployments the
rehearsal left are older. Sign in to the Container Registry first, without
printing the token; `flux pull` and `crane` both read the login `crane`
writes:

    stamp images
    az acr login --name "${ACR%%.*}" --expose-token --query accessToken -o tsv |
      crane auth login "$ACR" -u 00000000-0000-0000-0000-000000000000 --password-stdin
    kubectl --context gtr get deploy,statefulset,daemonset,cronjob,job,pod -A -o json >"$DIR/gtr-workloads.json"
    kubectl --context aks get deploy,statefulset,daemonset,cronjob,job,pod -A -o json >"$DIR/aks-workloads.json"
    flux --context aks get sources oci chuggy-release      # REVISION <tag>@sha256:<digest>
    rm -rf "$DIR/aks-release" && mkdir "$DIR/aks-release"  # flux pull makes none, and leaves an earlier pull's files
    flux pull artifact "oci://$ACR/chuggy/release:<tag>" --output "$DIR/aks-release"
    pg_restore --file=- "$DIR/chuggy.dump" >"$DIR/chuggy.sql"     # a pg_restore of gtr's major or newer
    cutover/images.py "$DIR/gtr-workloads.json" "$DIR/aks-workloads.json" "$DIR/aks-release" "$DIR/chuggy.sql" >"$DIR/images.txt"

Each source names chuggy's images under gtr's in-cluster
`registry.chuggy.internal`, which is what images.py lists. AKS's own
`chuggy/api` and `chuggy/web` are named under `$ACR`, where its publish put
them, and are not listed. A reference by tag alone is reported on stderr,
since it names no digest; one there is a question to answer before going on.
Each report names its file and, in a workloads list, the object and field,
else the line. Three kinds are expected and answered. The first two are bare
`chuggy/api` or `chuggy/web` with no `:<tag>`:

- in `$DIR/aks-release/release/chuggy/kustomization.yaml` and
  `release/chuggy-migrate/kustomization.yaml`, at the `name:` of an `images:`
  entry, whose `$ACR` name and digest are on the lines below it;
- in `gtr-workloads.json` at `Pod chuggy-build/chuggy-release-*-publish-pod
  .spec.containers.N.env.M.value`, and in `aks-workloads.json` at `Pod
  chuggy-publish/publish-chuggy-release-*-publish-pod[-retryN]
  .spec.containers.N.env.M.value`: the image the manifests name, handed to a
  release's publish without its digest, one line per publish pod kept.

The third is in `chuggy.sql`, in prose: about 170 on 2026-12-13, naming
`chuggy/worker-generic`, `chuggy/worker`, `chug-gy/web` and once
`argus/job-image`, often beside a digest cut short with an ellipsis. Each is
in a row of `draft_brief`, `ticket_definition`, `execution_attempt` (an
invocation's briefing), `execution_result_report`,
`finalization_change_proposal` or `session_turn`: text people and agents
wrote, which pins nothing. To see a report's table, read the nearest `COPY`
line above the line it names.

A tag, another repository, another file, or another table is a question.

Copy from gtr's two registries, by port-forward, into the Container Registry:

    kubectl --context gtr -n chuggy-registry port-forward --address 127.0.0.1 svc/registry 5000:5000 &
    kubectl --context gtr -n chuggy-registry port-forward --address 127.0.0.1 svc/release-registry 5001:5000 &
    cutover/copy-images.sh --to "$ACR" --from 127.0.0.1:5000 --from 127.0.0.1:5001 <"$DIR/images.txt"
    cutover/copy-images.sh --to "$ACR" --from 127.0.0.1:5000 --from 127.0.0.1:5001 --apply <"$DIR/images.txt"

Run it a day before as well, `--apply` included, as late that day as the
operator can: the cutover ran only the dry run beforehand, and copied four
images in the freeze for it. It leaves what is already there, so the freeze
copies only what changed since. Include the digests the database pins:
images.py reads any text for image references, so a read-only dump of
`chuggy`'s rows, taken without stopping anything, stands in for the freeze's.
It goes outside `$DIR`, which the freeze's dump requires empty, and must end
as a whole dump does:

    BEFORE=~/cutover/day-before; mkdir -p "$BEFORE"
    kubectl --context gtr -n chuggy exec postgres-0 -c postgres -- sh -c \
      'pg_dump -U postgres --data-only --dbname=chuggy && sleep 5' >"$BEFORE/chuggy.sql"
    tail -n 8 "$BEFORE/chuggy.sql" | grep -q 'PostgreSQL database dump complete' && echo whole

Then the commands above with `$BEFORE` for `$DIR` throughout, but the
`pg_restore`, since `$BEFORE/chuggy.sql` is already SQL: images.py over both
clusters' workloads, AKS's release and `$BEFORE/chuggy.sql`, and
copy-images.sh from its list. Delete `$BEFORE` afterwards; it holds
production rows. In the rehearsal nothing had been copied beforehand, and
images.py, the copy and the volume copies ran in one 41-minute stretch
([Downtime](#downtime)).

**Whole means** it ends `# N already present, N copied, 1 missing`, and every
copy was read back at its digest. A missing one fails the run after the rest.
The one expected is `chuggy/worker@sha256:000…0c5`, `admitted_worker`'s
`probe-unpullable`: a worker admitted on 2026-10-15 to prove an unpullable
image is withdrawn as `ImageUnpullable`, which no registry has. Any other is a
question.

These are left behind on gtr:

- every tag and digest neither side's workloads, AKS's release nor the
  database name: older builds and `staging/` images;
- gtr's release artifacts under `release/`, since AKS applies its own release,
  already in its registry;
- `chuggy-vm-registry`'s macOS VM images, which are the Mac's virtual
  kubelet's and not AKS's.

### Data: volumes

| Claim | Namespace | Copied | Why |
|---|---|---|---|
| `chuggy-artifacts` (7.3 GB) | `chuggy` | yes, as 1000, the four servers' user | every stored artifact the database points at |
| `git-repos` | `chuggy-git` | yes, as 65532 | `rig.git` and every repository the finalizer pushes to |
| `chug-gy-data` | `chug-gy` | yes, as 65532 | the site's `requests.jsonl` and `events.db` |
| `track-record-data` | `track-record` | yes, as 65532 | `track-record.db`, holding every report and both tokens |
| `chuggy-dumps` | `chuggy` | **no** | gtr's migrate Job's dumps, taken before each migration. AKS's migration takes none (the server's backups and the daily copy stand in), and `$DIR` is this cutover's own. It stays on gtr, which is not kept as a fallback ([After](#after)). |

    stamp claims
    cutover/claims.sh copy gtr aks chuggy       chuggy-artifacts  --stage "$DIR" --uid 1000 --apply
    cutover/claims.sh copy gtr aks chuggy-git   git-repos         --stage "$DIR"            --apply
    cutover/claims.sh copy gtr aks chug-gy      chug-gy-data      --stage "$DIR"            --apply
    cutover/claims.sh copy gtr aks track-record track-record-data --stage "$DIR"            --apply

Each run does the following:

1. It refuses a claim another pod mounts, and a target holding anything but
   `lost+found`.
2. It mounts gtr's side read-only.
3. It writes one tar from gtr's side into `$DIR`, then sends it to AKS's,
   so the files written are the `--uid`'s. Staged, gtr's stream drains at
   disk speed whatever the upload does; the tar is deleted once the copy is
   proven. chuggy-artifacts needs 7.3 GB free there.
4. It lists every path and every file's sha256 on both sides. This, not
   tar's exit, is the proof: a tar cut between two members extracts without
   error.

**Whole means** each ends `files by sha256, the same on both`.

### Data: principals

chuggy names a person or an OAuth client by its issuer and subject,
`<length of issuer>:<issuer><subject>`, for example
`21:https://auth.vteng.io<Kratos identity>` or
`21:https://auth.vteng.iochuggy-selector`. The issuer moves to
`https://auth.chug.gy` ([Ory's domain](#data-orys-domain)), so every member
signing in is `20:https://auth.chug.gy<the same identity>`. To every row
written under the old issuer, that is a stranger: an empty workspace in
chuggy and a refusal at the site's `/admin`. The rehearsal of 2026-12-12
showed exactly this. Every stored principal moves, once, here. Nothing keeps
the old issuer's name.

    stamp principals
    cutover/principals.sh aks --check     # everything, rolled back: the report
    cutover/principals.sh aks --apply

`principals.sql` (its header has the whole of it) runs in one transaction as
`chuggy_owner`. It does the following:

1. It reads every table, and every column of those naming a principal.
2. It moves each principal that is a column's whole value: owners,
   authorities, actors and pools, about 60,000 rows in 27 columns on
   gtr's data of 2026-12-13. It also moves each one inside a thread's system
   prompt.
3. It moves the member partition (`@member-<sha256 of the principal>`) of
   each member whose own sessions are kept in one.
4. It leaves history as written: briefs, reports, transcripts, finished
   invocations, and ticket definitions, whose fields are digested. Each is
   counted in the report.
5. It refuses, before changing anything:
   - a column it has no rule for;
   - both issuers' principals at once;
   - a member partition it cannot account for, one named inside a value it
     has no rule for, and one in a table that digests over the partition (a
     journal's chain, an operation's idempotency keys);
   - a definition naming an approver on a ticket that is not Done or Revoked.

Triggers that refuse updates are held off for the transaction, and the
foreign keys it changes are added again, which checks every row.

Then `principals.sh` renames each member's directory on `chuggy-artifacts`. A
member's own threads keep their transcripts under `<sha256 of tenant>/<sha256
of the member partition>/`, so moving the partition moves where chuggy reads
them; left, a member's thread resumes with no history, and writes its next
batches beside the old ones. On gtr's data that is one member and 8 batches.
`principals-directories.sql` names the renames and every batch's file, from
the database as it stands; `--check` mounts the claim read-only and only
reports. Every batch a member stored must then be a file where chuggy reads
it. This is why principals move after the volumes are copied.

**Whole means** it ends `every principal moved whole`, `committed`, and
`every batch a member stored is where chuggy reads it`. An `--apply` that
stopped part-way is finished by running `--apply` again: the database answers
`already moved`, and the directories left are renamed. A `--check` in
between reports every member batch missing, since it looks for them under
the names the database already holds. On gtr's data the
database took 30 seconds. A second `--check` says `already moved` and
`already renamed`. Keto's tuples moved with Ory, [above](#data-orys-domain).


## Switch

From here AKS serves production. Do it in this order.

**1. One commit stops gtr's triggers and starts AKS's.** It changes:

- `suspend: true` on gtr's 11 CronJobs in `cluster/build-system/*.yaml`;
- `suspend: false` on AKS's two in `cluster/aks/build-system/triggers.yaml`;
- `suspend: false` on the two admit patches in
  `cluster/aks/build-system/kustomization.yaml`;
- the headers there, and the README's "Cutover" note, to say so.

`tests/aks-build-system.py` refuses a tree where both clusters' triggers or
admits run, or neither does. A half-made change cannot merge. The contract
and runner releases are then made once, on AKS. gtr's `build-system` layer
was left running so it applies the commit:

    flux --context gtr get kustomization build-system      # at the commit
    kubectl --context gtr get cronjob -A | grep -c 'True'  # 11 suspended

**2. Resume AKS:**

    stamp resume
    for layer in chuggy-git sirdocalot track-record chug-gy chuggy-migrate chuggy; do
      flux --context aks resume kustomization "$layer"
    done
    kubectl --context aks -n chuggy get jobs -w            # the migrate Job completes

chuggy's servers are not Ready yet, and cannot be until step 3. Each reads
its issuer's discovery document at `https://auth.chug.gy` as it starts, and
that name resolves only once DNS points at AKS. In the rehearsal they failed
with `fetch failed` and the `chuggy` layer stayed unready until the DNS step.

**3. DNS, by API:**

    stamp dns
    cutover/cloudflare.py switch --aks-tunnel <chuggy-production UUID> --gtr-tunnel <gtr's UUID>
    cutover/cloudflare.py switch --aks-tunnel <chuggy-production UUID> --gtr-tunnel <gtr's UUID> --apply

Every chug.gy name, `chug.gy` and `www.chug.gy` included, becomes a proxied
CNAME to `<chuggy-production UUID>.cfargotunnel.com` (the UUID, not the name:
["Ingress"](../README.md#ingress)). It refuses an A/AAAA record or a foreign
CNAME on any of them, and reads each back. It writes the redirect rules
first, so a refused rule changes nothing; if it stops after that, part-way
through the records, run it again: it reads every name afresh and makes what
is left. Then, with `auth.chug.gy` resolving, the servers start:

    kubectl --context aks -n chuggy rollout restart deploy  # those that read discovery at start-up
    kubectl --context aks -n chuggy rollout status deploy --timeout=15m
    flux --context aks reconcile kustomization chuggy       # its 15-minute wait may have run out meanwhile
    flux --context aks get kustomizations                  # every layer Ready
    kubectl --context aks -n chuggy patch cronjob chuggy-configuration-importer -p '{"spec":{"suspend":false}}'
    kubectl --context aks -n ory    patch cronjob hydra-janitor                 -p '{"spec":{"suspend":false}}'

The freeze suspended both CronJobs, and resuming the layers does not start
them again ([Freeze](#freeze)). The importer waits for the migration, so it
reads the schema the release expects.

**Each vteng.io name** is handled as `hosts.py` decides:

| gtr's name | At the switch | Why |
|---|---|---|
| `chuggy.vteng.io` | 308 to `app.chug.gy` | browsers; sessions end anyway |
| `mcp.vteng.io` | 308 to `mcp.chug.gy` | MCP clients are authorized again at the new name anyway |
| `id.vteng.io` | 308 to `id.chug.gy` | browsers mid-sign-in |
| `auth.vteng.io` | 308 to `auth.chug.gy`, but `/oauth2/token`, served by AKS as `auth.chug.gy` until [After](#after) | discovery and old links; every person's token is reissued anyway. A runner or chat host registered on gtr POSTs its client secret to `/oauth2/token`, which a redirect drops (step 5) |
| `grafana.vteng.io` | 308 to `grafana.chug.gy` | browsers |
| `headlamp.vteng.io` | 308 to `headlamp.chug.gy` | browsers |
| `chuggy-pool.vteng.io` | served by AKS as `pool.chug.gy` | runners keep the URL they registered with, and POST |
| `chuggy-worker.vteng.io` | served by AKS as `worker.chug.gy` | harnesses POST to it |
| `chuggy-registry.vteng.io` | served by AKS as `registry.chug.gy` | a `/v2` client does not reliably follow a redirect, and an image reference names the host |
| `track-record.vteng.io` | served by AKS as `track-record.chug.gy` | `ci.sh` in kasofsk/chuggy and chuggy-common POSTs to it |
| `sirdocalot.vteng.io` | served by AKS as `sirdocalot.chug.gy` | agents POST to it |
| `whoami.vteng.io`, `gtr-ip.vteng.io` | unchanged, gtr's | gtr's own |

A redirect is a Single Redirect rule in vteng.io's
`http_request_dynamic_redirect` phase: 308, to `concat("https://<new>",
http.request.uri.path)`, query string kept. 308 keeps a POST's method and
body, but many clients still do not follow it: Docker's and containerd's `/v2`
token dance, and a runner's or `curl`'s POST without `-L`. That is why the
five machine names are served instead. A client that does follow it drops the
`Authorization` header when the redirect crosses to another origin, as Node's
`fetch` does. A runner or chat host sends its client secret in that header to
`auth.vteng.io/oauth2/token`, so that one path is served as well
(`hosts.SERVED_PATHS`).

Five of the redirected names' records stay on gtr's tunnel, so the rule has a
proxied name to answer on. `auth.vteng.io`'s moves to AKS's tunnel, and its
rule excepts the served path:

    (http.host eq "auth.vteng.io" and not http.request.uri.path in {"/oauth2/token"})

AKS's tunnel routes that path alone as `auth.chug.gy`, and answers 404 to any
other path of the name that reaches it. A served name is routed to AKS's
tunnel, which sends it on with its chug.gy name as the Host header
(`cluster/aks/tunnel/config.yaml`), so no Ingress names a vteng.io host. The
served names stay until every client has moved, and the served path until no
registration made before the cutover still polls ([After](#after)).

**4. GitHub's settings**, at
`https://github.com/organizations/kasofsk/settings/apps/chuggy-portal` and
the Chuggy Worker App's page:

- **Kratos's GitHub callback**, on the Chuggy Portal App: add
  `https://id.chug.gy/self-service/methods/oidc/callback/github`. Keep
  `https://id.vteng.io/self-service/methods/oidc/callback/github` until
  [After](#after), so rolling back needs no visit here.
- **The Portal App's other callbacks**: for each callback URL listed on
  `https://chuggy.vteng.io/<path>`, add `https://app.chug.gy/<path>`, the same
  path. The API exchanges a person's code at its public origin,
  `CHUG_API_PUBLIC_ORIGIN`, which AKS sets to `https://app.chug.gy`. Move any
  Setup URL or Homepage URL on a vteng.io host the same way.
- **The webhooks**: if either App's webhook URL names a vteng.io host, set it
  to the same path on that host's chug.gy name (the table above). GitHub does
  not follow a redirect on delivery. Nothing in this tree receives one today,
  so an App whose webhook is inactive is left as it is.

**5. Runners and chat hosts move, at their members' leisure.** A runner or
chat host keeps what its registration answered: the token URL
`https://auth.vteng.io/oauth2/token`, the audience
`https://chuggy.vteng.io/api`, the pool plane `https://chuggy-pool.vteng.io/`
and the registry `chuggy-registry.vteng.io`. A temporary bridge keeps a
registration made on gtr working on AKS:

- AKS serves `chuggy-pool.vteng.io`, `chuggy-registry.vteng.io` and
  `auth.vteng.io/oauth2/token` (step 3).
- Hydra issues it a token for the old audience. `hydra-clients.py` kept that
  audience, after the new one, on every client whose `grant_types` is exactly
  `client_credentials` ([Ory's domain](#data-orys-domain)). The token's
  issuer is `https://auth.chug.gy`, whichever name it was asked at, so it
  names the principal [Data: principals](#data-principals) moved the
  registration to.
- AKS's pool plane, the one server that verifies a runner's or a chat host's
  token, accepts that audience beside its own:
  `CHUG_POOL_PLANE_OIDC_FORMER_AUDIENCES` in `cluster/aks/flux/chuggy.yaml`,
  which kasofsk/chuggy ticket 1203 reads.
- It names that caller's images under `chuggy-registry.vteng.io`, by
  `CHUG_POOL_PLANE_FORMER_IMAGE_HOSTS`, which ticket 1204 reads. A runner or
  chat host presents its token only to the registry its registration named,
  and pulls an image on any other host with none, which the registry front
  refuses. Without this it would poll, and take jobs whose images it cannot
  pull. Both names reach the same front, which asks the pool plane.
- A release without either ticket ignores its variable.

**With both changes in AKS's release** ([Before](#before), item 2), nobody has
to re-register at the switch. **Without both**, the bridge was turned off in
[Ory's domain](#data-orys-domain), before DNS, so a registration made on gtr
is refused a token and takes no job, and every member switches their
machines at the switch, as [After](#after) says. Turning it off later is slower to bite: a token Hydra has already
issued stays good for its 15 minutes, since the pool plane checks it offline.
The immediate lever then is removing both of the pool plane's `FORMER_*`
variables ([After](#after), step 1), which refuses every such token as soon
as the pool plane rolls.

A member moves a machine registered on gtr by switching it in place, as
[After](#after) says: its pool file's four endpoints change, and its
credential, owner and name stay. Registering it again instead makes a second
file and service beside the first, since both are named for the owner's
principal, which the move changed. A new machine registers with its runner
package's own register command, giving `--api https://app.chug.gy` and a token
minted there, and the API answers it with chug.gy's token URL, audience, pool
plane and registry (`CHUG_API_POOL_TOKEN_URL`, `CHUG_API_OIDC_AUDIENCE`,
`CHUG_API_POOL_PLANE_URL`, `CHUG_API_POOL_REGISTRY_HOST`). A machine left on
gtr's endpoints stops when the bridge is removed. The rehearsal checks a newly
registered runner ([Verify](#verify), item 5). It cannot
check the bridge, which needs the vteng.io names; Verify checks that at the
switch.

## Verify

    stamp verify

Every check runs at the chug.gy names, in a fresh browser profile:

1. **Sign in at `https://app.chug.gy`.** You go to `id.chug.gy`, then GitHub,
   then back, signed in as your existing identity, with your existing
   workspaces and their projects. A new identity means the `github:`
   credential was not found, so stop. An empty workspace means the principals
   did not move ([Data: principals](#data-principals)), so stop.
2. **An old ticket opens with its history.** Open one from before the freeze,
   with its attempts, comments and artifacts. An artifact's link tests
   `chuggy-artifacts`.
3. **File and dispatch a new ticket** (in the rehearsal, in the scratch
   project). It is accepted and queued.
4. **A hosted worker runs on `workeramd64`.**
   `kubectl --context aks -n chuggy-work get pods -o wide` shows its pod on a
   `workeramd64` node. The autoscaler adds one from none, and its image came
   from `$ACR`. The attempt pushes its ticket branch through the git service.
5. **A member's runner pulls through `registry.chug.gy` and takes a job.** A
   runner re-registered at `pool.chug.gy` is offered the job and pulls its
   worker image from `registry.chug.gy/...`.
6. **The old data answers:**
   - `https://chug.gy` serves the site, and its admin at `/admin` signs in
     through `auth.chug.gy` and shows the requests from before the freeze;
   - `https://track-record.chug.gy` lists past reports, and a report POSTed
     with the copied token is accepted;
   - `https://sirdocalot.chug.gy` answers with its old records.
7. **The next daily copy includes every restored database.** Run it now
   rather than waiting for 03:17:

       job=postgres-backup-cutover-$(date -u +%Y%m%d%H%M)
       kubectl --context aks -n postgres-backup create job --from=cronjob/postgres-backup "$job"
       kubectl --context aks -n postgres-backup logs -f "job/$job" -c dump

   It prints `dump: <database>, <bytes> bytes` for `chuggy`, `hydra`,
   `kratos`, `keto`, `sirdocalot`, `chuggy_suite_fixtures` and `postgres`,
   and the Job completes. A table `postgres_backup` cannot read fails it,
   naming the table.

8. **The site's and Track Record's images are built for both platforms**,
   in the tree at the switch commit: the check in [Before](#before), item 1.
9. **Both CronJobs the freeze suspended run again:**

       kubectl --context aks -n chuggy get cronjob chuggy-configuration-importer
       kubectl --context aks -n ory    get cronjob hydra-janitor

   Each shows `SUSPEND False`, and the importer a `LAST SCHEDULE` within the
   last few minutes.

Also check that `https://chuggy.vteng.io/x?y=1` answers 308 to
`https://app.chug.gy/x?y=1`, and that `chuggy-registry.vteng.io/v2/` answers
as `registry.chug.gy/v2/` does.

At the switch alone, like that check, also check that **a runner registered
before the cutover keeps working**, through the bridge ([Switch](#switch),
step 5), unless it was turned off in [Ory's domain](#data-orys-domain):

- `auth.vteng.io/oauth2/token` reaches Hydra with its `Authorization` header:

      curl -sS -u bridge-check:none -d grant_type=client_credentials https://auth.vteng.io/oauth2/token

  answers Hydra's `invalid_client`, not a 308: Hydra read the client the
  header names, and has none by that name. Any other path there, such as
  `/.well-known/openid-configuration`, still answers 308.
- It polls: its `personal_runner.last_polled_at` advances past the switch.
  Read it as AKS's Postgres administrator:

      cutover/aks-psql.sh aks <<'SQL'
      SET default_transaction_read_only = on;
      SET ROLE chuggy_owner;
      SELECT client_id, registered_at, last_polled_at FROM personal_runner
       WHERE registered_at < '<stamp dns>' AND last_polled_at > '<stamp dns>';
      SQL

  `<stamp dns>` is the time `$DIR.times` gives `dns`. Each runner registered
  on gtr and left running is listed. An empty list, while such a runner is
  running, means it gets no token: AKS's release lacks ticket 1203, a machine
  client lost its former audience, or `auth.vteng.io/oauth2/token` is
  redirected.
- It takes a job and pulls the job's image, and a chat host registered on gtr
  starts a session. A pull refused for want of a token means the release
  lacks ticket 1204 (step 5). Then turn the bridge off as step 5 says, by
  the pool plane's variables first, and have members switch their machines now
([After](#after)).

## Rollback

**Closed since 2026-12-13**: there is no going back to gtr ([After](#after)).
This is how it would have been done, kept as the record.

gtr is never changed by the move, only stopped. Its database, volumes,
registries and secrets are as the freeze left them, so going back is starting
it again. Each step below returns within minutes.

**Before the switch** (anything under Freeze or Data): stop AKS's clients (the
AKS half of [Freeze](#freeze)), then thaw gtr:

    flux --context gtr resume kustomization rig -n chuggy-git
    for layer in apps chuggy-migrate chuggy chug-gy track-record sirdocalot; do
      flux --context gtr resume kustomization "$layer"   # replicas return
    done
    kubectl --context gtr -n chuggy patch cronjob chuggy-configuration-importer -p '{"spec":{"suspend":false}}'
    kubectl --context gtr -n ory    patch cronjob hydra-janitor                 -p '{"spec":{"suspend":false}}'
    kubectl --context gtr -n chuggy-git  scale deploy --all --replicas=1

Flux does not unsuspend the two CronJobs ([Freeze](#freeze)), hence the
`patch` lines. The git service belongs to no gtr Flux loop (`rig` applies
only a ConfigMap beside it). Scale it to what it ran before the freeze, read
beforehand with `kubectl get deploy`. Nothing written on AKS was seen by
anyone.

**After the switch commit, before DNS:** revert the commit (gtr's triggers
run, AKS's stop), then do the above. Nothing has reached AKS but its own
housekeeping, which gtr redoes.

**After DNS, before members write:** first

    cutover/cloudflare.py rollback --aks-tunnel <uuid> --gtr-tunnel <uuid> --apply

then everything above. It points the site's names, the five served names and
`auth.vteng.io` back at gtr's tunnel, deletes the other chug.gy names and
removes the six redirect rules. Cloudflare's proxied records change within a
minute. GitHub's old callback was kept, so sign-in at `id.vteng.io` works at
once.

**The point after which rolling back loses AKS's writes** is the first write
a member, runner or worker makes to AKS. That moment follows the `--apply` of
`cloudflare.py switch`, and the rehearsal's verify also writes. From then on,
rolling back as above discards every ticket, attempt, sign-in, artifact, push
to `rig.git`, site request and report AKS took. To keep them, carry them back
before thawing gtr. This is not scripted, and has not been rehearsed:

1. Freeze AKS: the AKS half of [Freeze](#freeze).
2. Dump each of the six on AKS, from a pod in `postgres-setup`. Use the pod
   `postgres.sh restore` starts (its dry run prints the `kubectl run`). In it,
   for each database `<db>` and the owner `azure-postgres.sh` restored it as:

       pg_dump -Fc --role=<owner> --dbname=<db> --file=/work/<db>.dump
       psql -XqAt -v ON_ERROR_STOP=1 --dbname=<db> --command='SET ROLE <owner>' \
         --file=/work/counts.sql >/work/<db>.counts

   Copy `counts.sql` into `/work` first, as `postgres.sh` does. Not as
   `postgres_backup`, which cannot dump `chuggy`'s `service_lease`, a table
   under row-level security, and counts none of its rows. Copy both out with
   `kubectl cp`.
3. On gtr, as `postgres`, in `postgres-0`, for each of the six: `DROP
   DATABASE`, `CREATE DATABASE … OWNER` as on gtr, `pg_restore
   --single-transaction --exit-on-error`, and `counts.sql` compared with
   AKS's. Use `--no-owner --role=sirdocalot` for `sirdocalot`, whose
   AKS-side owner gtr lacks.
4. For each claim: `claims.sh empty gtr <ns> <claim>`, then `claims.sh copy aks
   gtr <ns> <claim> --stage <dir> --uid <gtr's user> --from-uid <AKS's user>`.
5. Then roll back as above. The vault's Ory values are gtr's, so gtr reads
   what AKS wrote.

## After

gtr is not kept as a fallback: from 2026-12-13 there is no going back to
it, and nothing below waits on it. What becomes of the box is its operator's
call. The daily copy is the way back now, so rehearse its restore
([Restoring](../README.md#restoring)) soon after the cutover, then:

- **Stop on gtr:**
  - the layers suspended at the freeze stay suspended, and their Deployments
    at 0;
  - gtr's build-system CronJobs stay suspended in git;
  - `chuggy-git` stays at 0, as no Flux loop owns it;
  - its tunnel's routes for the moved names can go from
    `chuggy.tunnel.hostnames` in `hosts/gtr/default.nix` (a host change, by
    its own approval).
- **Then:**
  - remove `https://id.vteng.io/...` and the other vteng.io callbacks from the
    Apps;
  - delete the six redirect rules and the five served names once their
    traffic is gone (Cloudflare's analytics per host), and not before the
    bridge below is removed: its last step runs `cloudflare.py switch`, which
    writes them all again. AKS's tunnel routes for them go with
    `hosts.SERVED`, and `aks-entry-point` follows;
  - delete `$DIR` and `$DIR.times` once the downtime figures are recorded
    ([Downtime](#downtime)).

**Then remove the bridge for runners and chat hosts registered on gtr**
([Switch](#switch), step 5). It is temporary. It keeps an old audience valid
at the pool plane and an issuer path served under a name that otherwise only
redirects. Remove it on 2026-12-18, the date its members were given.

**Members switch their machines in place**, not by registering again. A
machine's pool file holds the four endpoints the bridge serves, and its
client's credential is good on AKS as it stands, since Hydra's database moved
whole. Registering again would also make a second file and service beside
the first: the file and its service are named for the owner's principal,
which the move changed. So the file keeps its name, its credential and its
`owner`, which the core keys the machine's containers and a chat host's
volumes by, and only the endpoints change. On each machine:

    node -e '
    const fs = require("fs"), path = require("path"), home = require("os").homedir();
    const config = process.platform !== "darwin" && process.env.XDG_CONFIG_HOME || path.join(home, ".config");
    const dir = path.join(config, "chuggy/pools");
    const moves = {
      tokenUrl: ["https://auth.vteng.io/oauth2/token", "https://auth.chug.gy/oauth2/token"],
      audience: ["https://chuggy.vteng.io/api", "https://app.chug.gy/api"],
      planeUrl: ["https://chuggy-pool.vteng.io/", "https://pool.chug.gy/"],
      registryHost: ["chuggy-registry.vteng.io", "registry.chug.gy"],
    };
    for (const name of fs.readdirSync(dir).filter((n) => n.endsWith(".json"))) {
      const file = path.join(dir, name), pool = JSON.parse(fs.readFileSync(file, "utf8"));
      let changed = 0;
      for (const [key, [from, to]] of Object.entries(moves))
        if (pool[key] === from) { pool[key] = to; changed++; }
      if (changed) fs.writeFileSync(file, JSON.stringify(pool, null, 2) + "\n");
      const left = Object.keys(moves).filter((key) => String(pool[key]).includes("vteng.io"));
      console.log(left.length ? `still vteng.io in ${left.join(", ")}:` : changed ? "switched" : "nothing to change in", name);
    }'

Then restart what runs it. On Linux:

    systemctl --user restart 'chuggy-linux-*'

On a Mac, whose agents run in `gui/` for a member at the screen and in
`user/` for one who is not:

    for plist in ~/Library/LaunchAgents/chuggy-darwin.*.plist; do
      agent=$(basename "$plist" .plist)
      launchctl kickstart -k "gui/$(id -u)/$agent" 2>/dev/null || launchctl kickstart -k "user/$(id -u)/$agent"
    done

It writes over each file in place, which keeps its mode, and names any of the
four it leaves on vteng.io, which is a question. A restarted chat host ends
the sessions it was running. A personal runner's `doctor --pool <file>` then
ends `plane: https://pool.chug.gy/ answered a poll`, and a chat host's
`status --pool <file>` names its supervisor's image at `registry.chug.gy`: the
pool plane names that host only to a bearer of the new audience. A pool's
`chuggy-linux.service` from 0.1, not named for its file, is restarted by
name.

A switched machine keeps its registration, so the registrations' times no
longer say who is left. Requests to `chuggy-pool.vteng.io` and to
`auth.vteng.io/oauth2/token` in Cloudflare's analytics per host say how many
are, though not whose. A machine still on them at the date stops at step 1
below, its service down for good, and the same commands start it again. If the bridge was turned off in [Ory's domain](#data-orys-domain),
skip step 2. Then, in this order:

1. Remove `CHUG_POOL_PLANE_OIDC_FORMER_AUDIENCES` and
   `CHUG_POOL_PLANE_FORMER_IMAGE_HOSTS` from the pool plane's patch in
   `cluster/aks/flux/chuggy.yaml`, with their paragraph in that file's header,
   and the pool plane's `FORMER_*` checks in `tests/aks-entry-point.py`.
   Merge it, and wait for the pool plane to roll.
2. Drop each machine client's former audience:

       kubectl --context aks -n ory port-forward --address 127.0.0.1 svc/hydra-admin 4445:4445 &
       cutover/hydra-clients.py --admin http://127.0.0.1:4445 --drop-former-audiences          # every change
       cutover/hydra-clients.py --admin http://127.0.0.1:4445 --drop-former-audiences --apply

   It ends `and no machine its former audience`.
3. Remove the served path. On a branch, delete `SERVED_PATHS`' entry in
   `cutover/hosts.py`, and the two `auth.vteng.io` rules in
   `cluster/aks/tunnel/config.yaml` with their comments. From that branch,
   before merging it, rewrite `auth.vteng.io`'s redirect rule without its
   exception, so `/oauth2/token` answers 308 before the tunnel stops routing
   it:

       cutover/cloudflare.py switch --aks-tunnel <chuggy-production UUID> --gtr-tunnel <gtr's UUID>          # the one rule
       cutover/cloudflare.py switch --aks-tunnel <chuggy-production UUID> --gtr-tunnel <gtr's UUID> --apply

   Then merge. The name's record stays on AKS's tunnel, which no longer
   routes it.

Only then can `auth.vteng.io`'s redirect rule go with the other five.

## Downtime

The window runs from `stamp freeze` to the last check in Verify. The
rehearsal of 2026-12-12 and the cutover of 2026-12-13 measured their columns
from `$DIR.times`, each step from its stamp to the next step's; the volumes,
stamped `claims`, ran beside the steps after them. The rehearsal froze
gtr for 1 h 34 min in all. That includes the return, and the investigation
that found the principals ([Data: principals](#data-principals)). The
cutover froze gtr at 02:38:57 and had AKS serving at about 03:26.

| Step | Expected | Rehearsal | Cutover | What it depends on |
|---|---|---|---|---|
| Freeze | 5–20 min | 1 min | 0.8 min | running attempts ending, bounded by the operator; none were running |
| Postgres dump | 5–10 min | 3.5 min | 1.5 min | `chuggy`'s size (1.7 GB); the counts run twice |
| Empty, setup Jobs | 3–5 min | 0.5 min | 2.8 min | the three Jobs |
| Restore | 5–15 min | 5.4 min | 4.1 min | `chuggy`'s size, one transaction each |
| Secrets, External Secrets | 2–5 min | 1.8 min | 2.1 min | |
| Ory, clients, Keto | 2–5 min | 2.1 min | 1.8 min | |
| Images | 1–10 min | within 41 min, with volumes | within 24.5 min, with volumes | only what changed since the day-before copy, which the rehearsal had not made and the cutover had not applied ([Data: images](#data-images)) |
| Volumes | 15–30 min | within 41 min, with images | began at 02:41:24, before the restore, done within the images' 24.5 min | 7.3 GB of artifacts staged on the operator's disk, hashed on both sides. In the rehearsal `chuggy-artifacts` ran beside the restore and the steps after it, for 25 min. Two of the other three were cut short and copied again, which is what led to staging |
| Principals | 1–3 min | not run then | 4.2 min | one transaction over `chuggy` (30 s on a copy), and one member's directory renamed |
| Switch commit, resume, migrate | 10–15 min | 14 min | 2.1 min | Flux's interval; the migration. The rehearsal made no commit, and its servers waited on `auth.chug.gy`. The cutover's commit merged at 03:22:26, inside this step |
| DNS, servers start | 5–10 min | 4 min | about 3 min | Cloudflare's propagation, proxied; the restart and every layer Ready |
| Verify | 15 min | stopped at check 1 | not stamped; check 4 left for later | a worker node from none; the cutover left check 4 for later |
| **Total** | **70–145 min** | 74 min to Verify | 47 min to servers ready, Verify not timed | about 90 min with the principals and a full Verify, if images and volumes again overlap the steps before them |

About 10 of the cutover's 24.5 minutes of images were four images the
day-before copy had listed and not copied.

The rehearsal's 41 minutes run from `stamp images` to `stamp resume`, and
also hold the re-run copies. The two steps are not timed apart.

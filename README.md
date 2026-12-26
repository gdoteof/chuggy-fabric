# chuggy-fabric — k3s nodes for the chuggy fabric

NixOS configuration for repurposed mini PCs acting as the build and run target for
[chuggy](https://github.com/kasofsk/chuggy), so development doesn't need paid cloud
infrastructure.

Each box runs a **single-node k3s cluster**: server and worker on the same
machine, which is the steady state. Cloud spot instances join as agents when work
needs to burst; that isn't built yet, but the pieces that are expensive to
retrofit are in place.

Every dev runs their own independent cluster from this shared config. Hosts differ
only by their own directory.

## Layout

    flake.nix                       one nixosConfiguration per host, and the checks
    flake.lock                      the pin — commit every change to it

    modules/common.nix              identity, access, packages, nix settings
    modules/node-prep.nix           k8s prerequisites, workstation teardown
    modules/wireguard.nix           the mesh, with chuggy.wireguard.* options
    modules/k3s-server.nix          the cluster role, with chuggy.k3s.* options

    modules/chuggy-state.nix        retained host directories, chuggy.state.*
    modules/chuggy-secrets.nix      generated credentials, chuggy.secrets.*
    modules/github-app-token.nix    rotating App tokens, chuggy.githubAppTokens.*
    modules/chuggy-images.nix       bootstrap image delivery, chuggy.images.*
    modules/chuggy-work.nix         what one task may cost, chuggy.work.*
    modules/mini-chuggy.nix         complete co-located single-node role

    modules/cloudflare-tunnel.nix   public ingress, with chuggy.tunnel.* options
    modules/ddns.nix                the mesh endpoint's A record, chuggy.ddns.*
    modules/flux.nix                bootstraps Flux, chuggy.flux.*

    cluster/flux-system/            the vendored Flux install
    cluster/flux/                   what Flux reconciles, one Kustomization
                                    each, and the two sources of a release
    cluster/apps/                   the cluster state the `apps` layer
                                    applies: no part of a chuggy release
    cluster/apps/kustomization.yaml the enumeration of that state, and the
                                    generated ConfigMaps
    cluster/apps/ory/               config documents those ConfigMaps carry --
                                    not manifests, and not in `resources`
    cluster/chuggy-migrate/         a chuggy release's migration Job, and the
                                    dump it takes first
    cluster/chuggy/                 a chuggy release's services; a release is
                                    made over these two, and names itself in
                                    neither
    cluster/track-record/           Track Record, in a layer of its own that
                                    no other layer waits on
    cluster/chug-gy/                chuggy's public site at chug.gy, in a
                                    layer of its own the same way
    cluster/headlamp/               Headlamp at headlamp.vteng.io, the
                                    cluster read-only for the company's
                                    own people, in a layer of its own the
                                    same way
    cluster/aks/                    the AKS cluster's Flux: its entry point,
                                    its own layers, and the components
                                    gtr's directories are reused through
    dashboards/                     what writes the usage, tickets,
                                    ticket timings and runners
                                    dashboards' manifests in
                                    cluster/apps/

    hosts/gtr/default.nix           geoff's Beelink GTR: hostname, radios, mesh, k3s, tunnel
    hosts/gtr/hardware-configuration.nix
    hosts/example/                  a second host that holds nothing of gtr's
    examples/mini-chuggy-node.nix   opt-in self-contained host role

    infra/azure/                    the Azure environment in Terraform: its
                                    network and the AKS cluster, one root
                                    module per cloud
    infra/cloudflare/               the Cloudflare tokens workloads use, and
                                    the roll that puts each in the Azure Key
                                    Vault
    infra/job-identity/             what makes Google Cloud and Anthropic
                                    trust the orchestrator's job identity
                                    tokens
    cutover/                        the runbook and scripts that move
                                    production from gtr to AKS and onto
                                    chug.gy, keeping every record

    tests/state-and-secrets.nix     boots the four chuggy-* modules and checks
                                    what they kept and what they synchronised

    nixos-live/                     the original /etc/nixos, captured verbatim

    docs/bootstrap-and-recovery.md  autonomous bootstrap, Git cutover, and
                                    same-authority recovery runbook

Anything in `modules/` must be true of every node. Anything hardware-specific —
disks, radios, hostname — belongs in `hosts/<name>/`. The Wi-Fi blacklist is the
worked example: `iwlwifi` is correct for the GTR's AX200 and wrong for any box
with a different card, so it lives in the host file.

`nixos-live/` is history, not input. Nothing imports it.

What `cluster/` declares is deliberately less than what the cluster runs.
The `chuggy-git` and `chuggy-work` namespaces were both bootstrapped by hand from
the [chuggy](https://github.com/kasofsk/chuggy) repo as deployment rehearsal
fixtures — transient by intent, so declaring one would have committed Flux to
maintaining state the rehearsal meant to tear down. `chuggy-work` stopped being a
fixture: `cluster/apps/chuggy-work.yaml` declares the namespace, the identity
both kinds of placed pod run as, the Role that lets the scheduler place them, and
one NetworkPolicy per kind of pod — `chuggy-workers` for a ticket's attempt,
`chuggy-sessions` for an agent session, each keyed on that kind's own label. A
pod placed there carrying neither label is selected by neither policy, and a pod
no policy selects is isolated in **neither** direction; the `session-placement`
check holds that against the rendered cluster. `chuggy-git` is still a fixture
and is still undeclared.

That remaining fixture is a **second Flux control loop**, which is why the
[ownership label](#verified) has to be read by value rather than by presence.
`Kustomization/rig` in `chuggy-git` follows an in-cluster git server and
reconciles a ConfigMap beside it every minute, so that object carries
`kustomize.toolkit.fluxcd.io/name: rig` — Flux-managed, and no business of this
repo. What this repo owns carries the name of a layer `cluster/flux/` declares
— `apps`, `build-system`, `chuggy-migrate`, `chuggy`, `track-record`,
`chug-gy` or `headlamp` — in `namespace: flux-system`. Anything else, labelled or not, came from somewhere
that is not this repo.

## Workflow

The box is not the source of truth, and neither is a copy of this directory
sitting on it. Two loops, and keeping them apart is the point.

**Iterating** — fast, no commit needed. Copy the tree over and build there:

    rsync -a --delete --exclude nixos-live --exclude .git \
      ~/claude/chuggy-fabric/ geoff@192.168.0.114:/home/geoff/fabric-test/

    ssh geoff@192.168.0.114 \
      'cd fabric-test && nixos-rebuild build --flake .#gtr'

`build` and `test` are what that copy is for. Delete it when you are done — it is
scratch, not a checkout.

**Checking** — from the workstation, no box involved:

    nix flake check

Builds both hosts; proves that a host omitting a required input is refused and
that the example still warns about what an unedited copy inherits; reads the
firewall script each host builds, for which sources reach 6443 and 8472 and
where those rules sit in the chain; and boots four of the modules —
`chuggy-state`, `chuggy-secrets`, `chuggy-images`, `chuggy-work` — in a VM to
check what they keep. The VM test wants `/dev/kvm`. What it does **not** do is
start k3s or run `iptables`, so it says nothing about the auto-deploy ordering,
the image import or Flux, and nothing about the kernel accepting the rules it
read; those still need a box.

**Landing** — commit, push, and build the commit, not a copy of it:

    sudo nixos-rebuild switch \
      --flake github:gdoteof/chuggy-fabric/<full-commit-sha>#gtr

**Pin the full SHA. Do not use the bare `github:owner/repo` form.** That form
resolves the branch head through a cache with a one-hour TTL (`tarball-ttl`), so
pushing and immediately rebuilding quietly builds the *previous* revision. There
is no error: the build succeeds, activation succeeds, and your change is simply
not there. Adding the first mesh peer hit exactly this — `wg show` listed no
peer, and grepping the new generation found no trace of the key.

The tell is in the output. When Nix really fetches it prints
`unpacking 'github:...'`; when it serves the cache it prints nothing and goes
straight to `building the system configuration`. A pinned SHA sidesteps the
question entirely, and leaves shell history that records exactly what was
deployed — which is the point of building from a commit at all.

The running system then corresponds to a revision you can name, instead of to
whatever happened to be in someone's working tree at the time. Flux already works
this way for the cluster layer; this is the machine layer catching up, and it
means both can be checked against the same commit.

| Command | Effect |
|---|---|
| `nixos-rebuild build` | builds only, no activation |
| `nixos-rebuild test` | activates now, **not** the boot default — reboot undoes it |
| `nixos-rebuild switch` | activates and makes it the boot default |

`test` before `switch`. If a change breaks the network, a power cycle recovers it.

### Never `switch` from the rsync copy

Two reasons, and the second one is quiet:

- Nothing would record what the box is running. Lose the workstation and the
  config is gone — the exact failure this repo exists to prevent.
- **A flake built from a dirty git tree silently omits untracked files.** This
  scratch directory once acquired a stray `.git` with zero commits in it —
  `git init` and `git add`, never committed — which made every build print a
  dirty-tree warning and quietly drop anything unstaged. That time it was
  harmless, because the one untracked file was a cluster manifest the Nix build
  never reads. The next time it is a file a module imports.

Note that `--exclude .git` in the rsync above is what let that stub survive: the
copy's own git state is never overwritten, only its files are.

## The cluster

k3s, chosen over kubeadm because it is a single binary that expects agents to
join over a network and tolerates them vanishing — which is the spot-worker shape.
kubeadm on NixOS fights the FHS assumptions for no benefit here.

Bundled components are left **on**: Traefik (ingress), ServiceLB (LoadBalancer
services), local-path (default StorageClass), CoreDNS, metrics-server. Fastest
path to a usable target, each removable with one flag.

**Know the sharp edge:** a `local-path` PVC is a directory on the node that
created it, so any pod with one is pinned to that node. Correct for the durable
box, wrong for spot agents. Keep stateful work — chuggy's journal above all — on
the durable node using the label below.

The server carries `chuggy.dev/durable=true`. Spot agents will not, so a
`nodeSelector` is enough to pin work that must not evaporate.

**Set the hostname before k3s first starts.** A k8s node name is fixed at
registration, and `networking.hostName` does not take effect on the running system
during `nixos-rebuild switch` — it writes `/etc/hostname`, which systemd only reads
at boot. So k3s registers under the *old* kernel hostname, and the next reboot
registers a *second* node under the new one, leaving a stale `NotReady` entry.

This happened here: the node came up as `nixos` and had to be re-registered as
`gtr`. If you hit it, `hostnamectl set-hostname <name>`, restart k3s, then
`kubectl delete node <old-name>`. Trivial on an empty cluster, unpleasant once
workloads have scheduled.

kubeconfig is written world-readable (`--write-kubeconfig-mode=0644`). That grants
nothing new: `geoff` already has passwordless sudo, so the admin credential is
reachable regardless. Revisit if these boxes ever get a second human user.

### The API is no longer open to everything the box can see

`chuggy.k3s.apiAllowedSources` names the ranges 6443 and 8472/udp are reachable
from. Neither port is in `allowedTCPPorts` any more, because a port in that list
is open on every network the machine has an address on.

The pod range is added to the rule automatically, and taking it out is the
mistake to know about. A pod reaching the `kubernetes` service is DNAT'd to this
node's own address on 6443, so its packets arrive at the host firewall carrying
a **pod** source address — DNAT rewrites the destination, not the source. Leave
that range out and Flux, and everything else in the cluster, loses the API at
the next activation. It presents as a broken cluster, not as a firewall rule.

The rules are `iptables` appended into `nixos-fw`, because the NixOS firewall
has no per-source form of `allowedTCPPorts`. That ties them to the iptables
backend; nixpkgs refuses the configuration outright under nftables rather than
applying nothing, which is the right failure — silently applying nothing would
leave both ports closed and the cluster unreachable.

**It also closes both ports over IPv6**, which is a capability removed and not a
scope narrowed: `allowedTCPPorts` emits `ip46tables` and these are `iptables`,
so no entry in `apiAllowedSources` can readmit an IPv6 client. Nothing here
speaks IPv6 today — the mesh is IPv4, the pod range is IPv4, and the option's
type refuses anything else — but a site whose `kubectl` arrives over IPv6 needs
an `ip6tables` arm, not a longer source list.

None of that is a comment you have to trust. `tests/firewall-rules.nix` reads
the firewall script each host builds and asserts one source-restricted accept
per entry in `apiAllowedSources`, plus the pod range, for each of the two
ports; the two global ports; that nothing else names 6443 or 8472; and that
they all land before `nixos-fw-log-refuse`. Then, because every one of those is
a whitelist that a rule *added* to the chain would pass, it asserts that no
accept trusts a whole interface other than `lo` and that none names a port
outside that set — which is what makes putting `wg0` back on
`trustedInterfaces`, or opening kubelet's 10250 on every interface or on one, a
difference the check reports. It is a `runCommand`,
so it costs an evaluation rather than a VM; what it cannot say is that the
kernel accepts the rules, which is still a live `iptables -S` on the box.

## What an adopting machine has to say

Some inputs have no default that is safe to guess, and a host that omits one
does not evaluate. The refusal is the point: the alternative is a second box
that builds clean and is not actually supported.

| Input | Module | What a guess would cost |
|---|---|---|
| `chuggy.k3s.apiAllowedSources` | `k3s-server.nix` | the safe guess refuses the workstation; the convenient one is every network the box can see |
| `chuggy.state.artifacts.path` | `chuggy-state.nix` | durable data on whichever filesystem happened to have room |
| `chuggy.state.registry.path` | `chuggy-state.nix` | OCI content on an incidental or boot-constrained filesystem |
| `chuggy.state.dumps.path` | `chuggy-state.nix` | database dumps on an incidental filesystem |
| `chuggy.work.worker.cpu`, `.memory`, `.ephemeralStorage` | `chuggy-work.nix` | one task starves the control plane, or cannot finish — neither looks like a missing setting |
| `chuggy.flux.repositoryUrl` | `flux.nix` | Flux installed and following nothing, reporting no error |

`hosts/example/` answers all of them for a machine that is not gtr, and
`nix flake check` builds it. Each refusal has its own check beside it, which is
the half that matters: a module that quietly grew a default would still
evaluate, and the check is what notices.

### What is deliberately not an input

**TLS certificate and key paths.** The design calls for the adopting machine to
supply them and for the module to check the material is there before exposing
ingress. Nothing here would read them: on this rig TLS terminates at the
Cloudflare edge, and a host that turns the tunnel off has no TLS terminator at
all. An option nothing reads is a claim the tree cannot keep, so there is none —
which means a host without the tunnel serves its API in plaintext on its LAN and
mesh, and that is a real gap rather than a deferred one. It is filed as
[#10](https://github.com/gdoteof/chuggy-fabric/issues/10), which names what
would close it: a terminator first, then the validation that gates ingress on
its material. `hosts/example/` warns about it on every rebuild rather than
leaving it to this page.

**What a task may cost is stated but not yet spent.** `chuggy.work.*` refuses a
host that has not decided, and nothing on the machine reads the numbers: worker
admission, requests, limits and the workspace bound are Kubernetes objects, and
Kubernetes objects are cluster state. Carrying them into an object nothing
mounts would look like the work was done.

**Where PostgreSQL keeps its data.** D23 asks for an explicit, configurable host
path behind a static `Retain` volume for the database as well as for artifacts.
`chuggy.state.artifacts.path` is one of the two; there is no option for the
other, because there is nothing yet for it to name — `cluster/apps/postgres.yaml`
claims `local-path`, which is provisioned dynamically, so the directory is k3s's
to choose and it is not this host's to declare. Closing it is a cluster-layer
change first (a PersistentVolume over a named path, and a claim that binds it)
and an option beside `artifacts.path` second; doing the second alone would
declare a directory nothing mounts.

### Retained state

`modules/chuggy-state.nix` creates the directories chuggy's data lives in and
sets their ownership. It does **not** create the PersistentVolume that binds one
into the cluster — that object is cluster state and belongs in `cluster/apps/`.

**The retention is the volume's property, not this module's.** A static PV with
`Retain` over the artifacts path is what makes deleting a claim leave the data
behind; on a host where no such volume has been reconciled, what exists is a
directory with the right owner and nothing mounting it — and reading that as a
durability guarantee is reading one this tree does not give. The volume and
`chuggy.state.artifacts.path` have to name the same path and nothing checks
that they do; a mismatch mounts an empty directory and reports healthy. For the
dumps directory the same pair is checked: `tests/dumps-wiring.nix` holds
`chuggy.state.dumps.path` on gtr to the volume `cluster/apps/chuggy-dumps.yaml`
declares, and `tests/rollout-order.nix` holds the directory's owner to the uid
the migration Job's `dump` container writes as.

**Where the two layers both have an opinion, this one wins.** A
PersistentVolume names a host path; it does not create it and does not set its
mode or owner. `chuggy.state.artifacts.{user,group,mode}` do, and the mode they
supply is `0750`. What preserves that across a rebuild and a reboot is
`systemd-tmpfiles` `d`, which creates a directory when it is absent and adjusts
its mode and owner when it is not — including back over a mode something else
set in between. So a manifest that also states a mode for this directory is
restating the option's answer rather than giving one, and the next rebuild
settles any disagreement without reporting that it did. `d` never touches
contents; `D` would empty it on every boot. `tests/state-and-secrets.nix`
chmods the directory and runs `systemd-tmpfiles --create`, so the reset is
checked rather than described.

**It was `0770`, and the group write bit was a permission nothing held.** The
reason given for it was a second pod identity in the same group writing without
being the owner, and there is no such identity: every pod that mounts this
runs as the owning uid, so the owner bits were doing all the work. A group
write bit granted to a group with no members is not a safeguard against a
second identity arriving — it is a permission waiting for whoever gets that gid
next. `0750` costs nothing today, and a second writer that genuinely needs it
becomes a deliberate change to the option.

**Tightening the mode does not change who can already read it.** The directory
is owned by a numeric uid matching the pods that read and write it, and on a
NixOS host that uid is also the first normal user — here, the human with a
shell, not a dedicated service account. So the *owner* of the artifacts is a
person, and no mode on this directory changes that.

What actually keeps them out is the parent: `chuggy.state.directory` is `0700
root:root`, and path resolution needs execute on every component, so uid 1000
cannot traverse into its own directory without root. It has passwordless sudo,
so the practical answer is that the human can read the artifacts — by being
root, not by owning them. Two consequences worth keeping straight: an adopter
who moves `artifacts.path` out from under `chuggy.state.directory` loses that
gate and is left with only this mode, and a box with a second human user should
move `user` off 1000 rather than rely on either.

### Generated credentials

PostgreSQL role passwords, the API's idempotency keying material and three
report tokens are generated once on the host, under a root-only directory
outside the Nix store, and synchronised into Kubernetes Secrets in the `chuggy`
namespace.

A report token is what a report of a declared action is proved with:
`chuggy-report-flux` holds a key a report is signed under,
`chuggy-report-build` and `chuggy-report-azure` each a bearer one presents,
each under the key `token`. The build's bearer alone is synchronised into
`chuggy-build` as well, where a build's pods run. Everything
below holds for that copy: host state is the one value, each namespace's
Secret is compared with it, and none is written over.

**Nothing overwrites a value** — not the host files, not the Secret keys. A key
already in the cluster is left alone and copied *back* into host state if this
host has no record of it. That asymmetry is not caution for its own sake. A
PostgreSQL password is two facts that have to agree: a string in a Secret, and a
string PostgreSQL was told to accept for a role. Only the first is here. A sync
that wrote a fresh password over the Secret would change one and not the other,
and the running API would be locked out of its own database by a rebuild that
reported success.

**A host whose cluster already holds these has one step to do first.** The
generator runs before the synchronisation and writes every value it does not
find, so on such a host it writes fresh values the cluster has never seen, the
synchronisation reports divergence on each of them — correctly, and for good —
and `chuggy-secrets-sync` fails. Seed host state from the cluster before the
first rebuild, once, for the keys the cluster already has:

    sudo install -d -m 0700 -o root -g root \
      /var/lib/chuggy /var/lib/chuggy/secrets /var/lib/chuggy/secrets/<secret>
    kubectl -n chuggy get secret <secret> -o jsonpath='{.data.<key>}' | base64 -d \
      | sudo install -m 0600 -o root -g root /dev/stdin /var/lib/chuggy/secrets/<secret>/<key>

Name all three directories. `install -d` applies the mode to what it creates,
and given one path it creates the parents with the default 0755 — so seeding
before the first rebuild would otherwise leave `/var/lib/chuggy` and
`.../secrets` world-readable until the rebuild's tmpfiles rules tightened them.

That is the adoption the module would do if the boot order let it reach the
branch; [#12](https://github.com/gdoteof/chuggy-fabric/issues/12) is the
ordering that would make the step unnecessary. Afterwards the synchronisation is
silent about those keys and creates the rest, which is how you know the two
agree.

**The other half is not automatic, and the gap is real.** A password this
generates authenticates nothing until PostgreSQL is told about it, which is what
kasofsk/chuggy's `deploy/rig/postgres/postgres-roles.sql` does. That file is run
by an operator against a running database, not by this module — activation
happens while PostgreSQL is still an unscheduled pod, and re-running it rotates
every role it names. `chuggy-pg-role-env` hands it the values without their
passing through a terminal or an argument list, and carries the `psql` that
reads them:

    systemctl is-active chuggy-secrets-sync    # must say `active`
    kubectl -n chuggy port-forward svc/postgres 55440:5432 &
    forward=$!
    export PGPASSWORD="$(kubectl -n chuggy get secret postgres-superuser \
      -o jsonpath='{.data.password}' | base64 -d)"
    sudo -E chuggy-pg-role-env psql -h 127.0.0.1 -p 55440 -U postgres \
      -d <database> -f deploy/rig/postgres/postgres-roles.sql
    kill $forward

**Check the unit first.** A divergent run exits 3, so `is-active` says `failed`
and `systemctl --failed` lists it; what this hands psql is host state, and on a
key where host and cluster disagree it would set PostgreSQL to a password the
workloads do not have. `journalctl -u chuggy-secrets-sync -b` names the keys.

The status is 3 and not 1 because 1 is what a failed `kubectl` gives: an API
error the unit has to retry, not a disagreement it has to stop on. Divergence
is the only status the unit refuses to restart after, so a transient error on
first boot is retried rather than left as a permanently failed unit with a
Secret the cluster never received. `modules/chuggy-secrets.nix` carries the
whole map in one place.

### GitHub App credentials

`chuggy.githubAppTokens` mints repository-scoped installation tokens into
managed Kubernetes Secrets, one for each entry of `tokens` a host declares.
gtr states the Apps and where their keys are, which `tests/forge-app-key.py`
reads. Of the tokens it declares, three are the portal App's with `contents:
write` into `chuggy-build`: `contract-publish`, for kasofsk/chuggy, for [the worker
contract's release](#the-worker-contracts-release), and
`runner-release-chuggy-linux` and `runner-release-chuggy-darwin`, each for
that repository alone, for [the runner packages'
releases](#the-runner-packages-releases). The keys remain root-only host state
outside this repository and the Nix store.

No pod is handed a repository's credential on a forge but the last step of the
contract publish and of a runner release, and the worker's and the site's
admission CronJobs, which mount `chuggy-admit-token`: the api, the ticket service, the finalizer and the importer
each mount a GitHub App's private key and mint for the act they are performing,
and a work pod's is minted for it by the worker plane. The other exception is
this cluster's own git service, which no App
covers — `chuggy-git-worker` is mounted into work and session pods and named in
the one row of the scheduler's repositories map, and `chuggy-finalizer-credentials`
is the finalizer's for `rig.git`. Both are made by hand. On a host that does
declare a token, verify the refreshers and Secrets after switching — the unit
is named for its entry, and the Secret carries the label the module puts on
everything it manages:

    systemctl list-units --all 'chuggy-github-app-token-*-refresh.service'
    kubectl get secret --all-namespaces -l chuggy.dev/managed-by=github-app-token

**`chuggy-pg-role-env` is on `PATH` only after a `nixos-rebuild switch` carrying
this module.** Before that switch it is in the built system and not on the box's
path — `nixos-rebuild build --flake .#<host>` and run
`./result/sw/bin/chuggy-pg-role-env` instead. `psql` is on that tool's own path
either way and never on the host's.

**Kill the port-forward.** While it is up, anything on this machine reaches
`127.0.0.1:55440` as the PostgreSQL superuser — see the next paragraph for why
no password is in the way. Backgrounding it and walking away is the mistake this
line exists to prevent.

The server is a headless Service and listens on no address this host has, so the
forwarded port is the transport, not a convenience. **`PGPASSWORD` is not what
gets you in over it.** This deployment's `pg_hba.conf` carries
`host all all 127.0.0.1 trust`, and a port-forward arrives at the server from
loopback, so the connection is trusted and the variable is never consulted —
`PGPASSWORD=definitely-wrong` connects just as well. It is set anyway because
the trust line is the deployment's and not this repository's, and a run that
depended on it silently would break when that line goes. `sudo -E` carries it
without its becoming an argument anyone on the box can read; that part works,
and `/etc/sudoers` has `%wheel … NOPASSWD:SETENV: ALL` for it. The database is
the deployment's to name: a role is cluster-wide, the grants at the end of that
file are not.

It creates the login roles the Secret does not yet have and sets the rest to
the values the Secret holds. What tells you it worked is that every role in the
inventory authenticates over the cluster network with the value the Secret
carries — not the run's own output, which reports success for a role that was
already there.

**Rotation is not provided.** Rotating one of these correctly means fencing
writers, changing the role, changing the Secret and restarting whatever holds a
connection, in that order — and the wrong order locks out the process the
rotation was for. Nothing here does any of it, which is why nothing here claims
to. Deleting the host state directory is not a reset either: the cluster and the
database are unaffected by it, so what it produces is a host that generates a
replacement for every value and then disagrees with the cluster about all of
them — recoverable only by seeding host state back, as above.

### Images, the registry, and the order things come up in

The cluster runs a private OCI registry from the upstream `registry:3` image.
Its retained volume holds release images and immutable artifacts; it has no
Ingress or NodePort. Operators reach it through a port-forward:

    kubectl -n chuggy-registry port-forward service/registry 5000:5000

Publishing through that forward needs a client that speaks the registry API
over plain HTTP. `Registry operations` below is the route that runs on the
node, needing no forward and no client configuration. From a host carrying
skopeo or oras, the forward is transport while the repository and digest are
what the registry stores:

    skopeo copy --dest-tls-verify=false \
      docker-archive:api.tar docker://localhost:5000/chuggy/api:<tag>
    oras push --plain-http localhost:5000/artifacts/<name>:<tag> <file>

Workloads name `registry.chuggy.internal`, which ICANN reserves for private
use. Every fabric node maps that logical name to the registry ClusterIP through
k3s; it is not a public DNS record and the registry remains unexposed.

Members' runners and chat hosts outside the cluster pull from
`registry-public` instead: a second Distribution serving the same volume
read-only at `chuggy-registry.vteng.io/v2`, where Traefik puts every request to
the pool plane's `/registry/authorize` first.
`cluster/apps/registry-public.yaml` is the front and `tests/registry-public.py`
holds it read-only; the host is public only once it is also a tunnel hostname
with a CNAME, as `chuggy-ui.yaml`'s "the host, three ways" describes.

The registry cannot contain the image needed to start itself. Its pinned public
image is therefore the bootstrap root, and the air-gap directory remains the
recovery path when that upstream cannot be reached.

k3s imports every archive under `/var/lib/rancher/k3s/agent/images` into
containerd as the agent starts, which is *before* the kubelet can schedule a pod
that references one. That, not a systemd unit, is what makes the ordering hold:

    k3s starts → containerd imports bootstrap archives → k3s applies Flux
      → Flux reconciles cluster/apps → registry starts from its public image
      → chuggy-secrets-sync writes the Secrets → workloads start

`chuggy-import-image <archive.tar>` is for the other case — adding an image to a
node that is already running, where waiting for a k3s restart would restart every
workload on the box. It installs the archive first and imports second, so a
failed import still leaves something the next k3s start retries.

The Secret step is the one that can arrive late: the `chuggy` namespace belongs
to `cluster/apps/`, so on a cold boot it does not exist until Flux has
reconciled once. `chuggy-secrets-sync` waits, reports could-not-run rather than
failure when it gives up, and retries — bounded, so a genuinely broken cluster
ends up in `systemctl --failed` instead of looking busy forever. `chuggy-build`
belongs to `cluster/build-system/` and is waited for the same way, after
everything `chuggy` is owed has been written. The bound is
sized on the *worst case* a cycle can take, not on the wait it contains: a
window the burst cannot fit inside is one systemd resets before the burst is
spent, and a unit whose limit is never tripped restarts for ever in
`activating`, which `systemctl --failed` does not list. That is the failure
the derivation in `modules/chuggy-secrets.nix` exists to prevent, and
`tests/state-and-secrets.nix` asserts the inequality systemd actually uses. A
workload that starts before its Secret exists stays pending and recovers on its
own.

Release workloads use registry digests. Bootstrap archives remain only for the
registry's own public image and for recovery when its retained directory or
upstream is unavailable; ordinary service promotion does not import an archive
into each node.

The registry volume survives pod replacement and claim deletion; it does not
survive loss of the node filesystem. Its `50Gi` capacity is a matching value,
not a quota, because the static local volume is a directory on the root disk.
Garbage collection and root disk usage are operator responsibilities.

#### Registry operations

`deploy/rig/images/build-and-import.sh` in kasofsk/chuggy imports an image
into the node's own containerd and stops -- its header says it deploys nothing.
A release's two images need none of this: [the release
pipeline](#the-release-pipeline) builds and pushes them. This is how an image
built any other way reaches the registry.

The client is containerd's own and the work runs on the node, which is what
recommends it: no forward, no daemon configuration, and the image is already
there. The destination is the registry's Service address:

    kubectl -n chuggy-registry get service registry

`registry.chuggy.internal` cannot be that destination. Its generated
`hosts.toml` gives the mirror `pull` and `resolve` alone, so a push under that
name falls through to the `server =` line no resolver answers. Tag the imported
image with the address above and push that:

    sudo k3s ctr -n k8s.io images tag --force \
      registry.chuggy.internal/chuggy/<name>:<tag> \
      <cluster-ip>:5000/chuggy/<name>:<tag>
    sudo k3s ctr -n k8s.io images push --plain-http \
      <cluster-ip>:5000/chuggy/<name>:<tag>

The address is transport and the second reference a local alias: what the
registry stores is the repository and the digest, and what a manifest names is
`registry.chuggy.internal/chuggy/<name>@<digest>`. That address is a ClusterIP
and does not survive a recreation of the Service, which is why the command that
prints it is written here and no number is.

Read the digest back from the registry, and not from the push or from
`ctr images ls`:

    curl -sI -H 'Accept: application/vnd.oci.image.manifest.v1+json' \
      http://<cluster-ip>:5000/v2/chuggy/<name>/manifests/<tag> \
      | grep -i docker-content-digest

**The push is not what lets this node run the image.** The import already did
that, and `imagePullPolicy: IfNotPresent` never fetches. It is what makes the
digest recoverable: a second node, or this one after its image store is reset,
has only the declaration and the registry to work from.

The same publish and read-back run through a port-forward from a host that
carries skopeo, which no host here does. Use a conflict-free local port; macOS
may already reserve `5000`:

    kubectl -n chuggy-registry port-forward service/registry 5050:5000

The endpoint is intentionally plain HTTP inside the cluster, so a client used
through the port-forward must opt out of TLS explicitly:

    skopeo copy --dest-tls-verify=false \
      docker-archive:web.tar \
      docker://localhost:5050/chuggy/web:<tag>
    skopeo inspect --tls-verify=false \
      docker://localhost:5050/chuggy/web:<tag> --format '{{.Digest}}'

An ordinary pod replacement is the persistence check. Restart the Deployment,
wait for it, read the same reference again -- through a fresh port-forward if
that was the route -- and require the digest the registry answers for it to
remain unchanged:

    kubectl -n chuggy-registry rollout restart deployment/registry
    kubectl -n chuggy-registry rollout status deployment/registry

Delete manifests by digest, never by guessing from a tag. Deletion only removes
the manifest reference; reclaiming its unreferenced blobs requires garbage
collection. Distribution garbage collection is stop-the-world: first stop the
registry, run `registry garbage-collect --delete-untagged` in a one-shot pod
that mounts the same config and PVC, then restore the Deployment. Do not run it
beside a writable registry; a concurrent upload can lose a layer that the mark
phase did not see. `registry-public` never writes and need not be stopped.
Verify every retained release digest again after the registry returns.

Rollback of an image a manifest names by digest changes only that digest. Keep
the previous manifest in the registry, restore that digest in the workload
declaration, and let Flux reconcile it. A release's two images are named by no
manifest in Git, and going back is [another
release](#operating-a-release). Rolling the registry Deployment back cannot recover deleted
content: restore `/var/lib/chuggy/registry` from a filesystem backup, or push
the original archive again and verify its digest before restoring consumers.
Loss of that host directory is the registry disaster boundary.

The registry implementation is shared cluster state: its Deployment, Service,
volume objects, policy and configuration all live under `cluster/apps/`. A new
machine imports the shared NixOS modules and sets
`chuggy.state.registry.path = "/var/lib/chuggy/registry"`, as
`hosts/example/` does; it does not copy the registry into its host module. The
path is also the static PersistentVolume's host path, so keep that mount point
stable even when another disk backs it. A machine that needs a different path
needs a cluster overlay that changes the PersistentVolume with the host option;
changing only the option creates a healthy registry over the wrong directory.

### Where a build runs

`cluster/build-system/` installs pinned Tekton, the [release
pipeline](#the-release-pipeline) and `build-two-platform-image`, which builds
the [worker image's two platforms](#the-worker-images-two-platforms), and
nothing else here builds an image. A run places its pods by the first of these
node properties and tolerates the second:

    chuggy.k3s.nodeLabels = [ "chuggy.dev/node-role=builder" ];
    chuggy.k3s.nodeTaints = [ "chuggy.dev/node-role=builder:NoSchedule" ];

By default that node is a dedicated security boundary: the build step is
rootless BuildKit, and RootlessKit requires unconfined seccomp and AppArmor and
permits privilege escalation for user-namespace setup. A dedicated host can
import `examples/builder-node.nix`; the committed fragment wires both
properties.

A self-contained host instead imports `examples/mini-chuggy-node.nix`. The
`chuggy.mini` role enables k3s, durable state, secrets, images, work, Flux, and
the builder label, but deliberately adds no builder taint: tainting the only
node would exclude the ordinary workloads that make the deployment
self-contained, so a build there shares its node with them. The host must
still state its own storage paths, API source ranges, worker budget, and Flux
repository; start with `hosts/example/`, replace its inert values, and add the
mini example module to that host's `extraModules` in `flake.nix`.

### The release pipeline

A chuggy release is one OCI artifact, and it is all the `chuggy-migrate` and
`chuggy` layers apply. Git names no release: `cluster/chuggy-migrate` and
`cluster/chuggy` are what one is made over, every line there that names one of
its two images carries a digest no image has, and `.chug/tasks/ci.sh` refuses a
release written into them. `cluster/chuggy/chuggy-ticket-service.yaml` argues
that. The trigger below starts each run.

A `PipelineRun` of `chuggy-release` in `chuggy-build` takes two repositories and
two full commit hashes and nothing else. It builds chuggy's API and console
images at the chuggy commit with rootless BuildKit, reusing an image the
registry already serves under that commit's tag, and then publishes one OCI
artifact to `chuggy/release` in the release registry: the fabric commit's
`cluster/chuggy-migrate` and `cluster/chuggy`, and beside them
`release/chuggy-migrate` and `release/chuggy`, two generated kustomize overlays
that write the two digests, the source-commit annotation and the migrate Job's
name. `OCIRepository` `chuggy-release` selects the highest version published,
and the two layers apply those overlays from it: the migration and then the
services, in the order [The chuggy control plane](#the-chuggy-control-plane)
gives. No task pod mounts a ServiceAccount token, and no policy gives one a
route to the API server.

**A release is two commits, this repository's and chuggy's, each the one its
source held when the run was started.** A change under the two directories
therefore reaches the cluster with the next release and not at its merge. A
change there and the chuggy commit that needs it -- a configuration key an
image requires and the image before it refuses -- are one release only when
both have landed before a run starts, and the trigger does not wait for the
second. So each of the two is written to be released without the other, or the
trigger is stopped as below while both land.
`cluster/apps` is no part of a release and is applied at its merge, so a change
there that the running release cannot live under goes in two commits, which
`cluster/flux/chuggy-migrate.yaml` argues.

The release registry is `release-registry` in `chuggy-registry`, a second
Distribution on the registry's volume, under a root of its own. It admits the
pods of the `publish-release` Task and Flux's source-controller. A build pod
does not reach it; `cluster/build-system/release-pipeline.yaml` says what one
can still write.

An operator reaches it from the node, by its Service's address, as
`Registry operations` reaches `registry`:

    kubectl -n chuggy-registry get service release-registry
    curl -s http://<cluster-ip>:5000/v2/chuggy/release/tags/list

A release is taken back by deleting it there. The registry deletes by digest,
which the version's manifest answers with, and every tag of that digest goes
with it:

    curl -sI -H 'Accept: application/vnd.oci.image.manifest.v1+json' \
      http://<cluster-ip>:5000/v2/chuggy/release/manifests/<version> \
      | grep -i docker-content-digest
    curl -s -o /dev/null -w '%{http_code}\n' -X DELETE \
      http://<cluster-ip>:5000/v2/chuggy/release/manifests/<digest>

`202`, and within its interval `chuggy-release` selects the highest version
left and the two layers apply it: taking a release back is a rollout of the
one before it, and [going back](#operating-a-release) says what that cannot
cross. With none left the source keeps the artifact it last held, the layers
stay on it, and it reports that no version matches. The trigger does not
publish the release again while its newest run is the one that published it,
which `trigger.sh` argues.

The `release-trigger` CronJob, in a namespace of its own, is the one part that
reads the API server. Each time it runs it compares what `GitRepository`
`chuggy` and `fabric-release` hold with the newest run and creates at most one,
from `release-run.yaml`. Two admission policies beside it hold what its token
creates to that file, for the address and the commit each source holds. While
either source is missing the second refuses every `PipelineRun`, whoever
creates it and in any namespace, with `no params found for policy binding`.
A person can run that same comparison at any time, as [Operating a
release](#operating-a-release) starts one.

The CronJob is the `build-system` layer's, which puts its `suspend` back to
what Git declares at its next pass. So stopping the trigger for a while starts
by taking the object from the layer:

    kubectl -n chuggy-release-trigger annotate cronjob release-trigger \
      kustomize.toolkit.fluxcd.io/reconcile=disabled
    kubectl -n chuggy-release-trigger patch cronjob release-trigger \
      --type merge -p '{"spec":{"suspend":true}}'

That starts no further Job and stops no run already started. While the
annotation is there the layer applies nothing to the CronJob, and still
prunes around it: a commit that changes `trigger.sh` or `release-run.yaml`
renames their ConfigMap, and an annotated CronJob that is not suspended then
names one that is gone, and fails each minute. Removing the annotation gives
the object back, and at the layer's next pass it is what Git declares:

    kubectl -n chuggy-release-trigger annotate cronjob release-trigger \
      kustomize.toolkit.fluxcd.io/reconcile-

A stop that is to outlast that is a commit: `suspend: true` in
`cluster/build-system/release-trigger.yaml`, and `"suspend": True` in
`TRIGGER_TIMING` in `tests/release-pipeline.py`, which refuses the stop until it
is written there as well.

#### Operating a release

**Starting one.** The trigger starts a run in the minute it reads that the two
sources hold something the newest run did not release. While it is stopped a
person runs its comparison once, and its log says what it started or why it
started nothing:

    kubectl -n chuggy-release-trigger create job --from=cronjob/release-trigger by-hand-1

Then, in the order things happen:

    kubectl -n chuggy-build get pipelineruns
    flux get sources oci chuggy-release
    flux get kustomizations
    kubectl -n chuggy get jobs

The run succeeds; the source holds a new revision; `chuggy-migrate` applies it
and waits for the Job named for chuggy's commit; `chuggy` applies it once that
Job has completed. The **Chuggy releases** dashboard shows the same.

**Cancelling a run.**

    kubectl -n chuggy-build patch pipelinerun <run> --type merge \
      -p '{"spec":{"status":"Cancelled"}}'

It ends failed, having published nothing. The next comparison retries a failed
run once `RETRY_DELAY_SECONDS` in `release-trigger.yaml` have passed, or at
once if the run has been deleted.

**Stopping a published release from applying.**

    flux suspend kustomization chuggy-migrate chuggy

Both, so that neither half of a release is applied without the other. The root
declares no `suspend` on either and leaves the field as `flux` set it; set with
`kubectl`, it is put back at the root's next pass. The source goes on reading
releases, and nothing more is applied or pruned until

    flux resume kustomization chuggy-migrate chuggy

which applies the highest version there is by then. A Job the first layer had
already created runs on.

**Holding the cluster at one release** is a commit: `digest: sha256:<the
artifact's>` added to `ref` in `cluster/flux/sources.yaml`, which the source
reads in preference to the range, and to `SOURCES` in `tests/flux-layers.py`,
which refuses the pin until it is written there as well. The digest is the half
after the `@` of the revision the source holds, and the whole of that revision
while the pin stands:

    kubectl -n flux-system get ocirepository chuggy-release \
      -o jsonpath='{.status.artifact.revision}'

`flux get sources oci` prints the digest cut short, and a digest cut short is
one the source refuses: it goes not ready and reads no release. An earlier
release's digest is the `digest` result of the run that published it:

    kubectl -n chuggy-build get pipelinerun <run> \
      -o jsonpath='{.status.results[?(@.name=="digest")].value}'

Pinned to the release the cluster runs, nothing is applied; pinned to an earlier
one, that release is applied over the later, which is going back to it and
cannot cross what going back cannot. Runs go on publishing while it stands, and
reverting the commit applies the highest.

**Going back** is a revert on chuggy's `main`, and what releases it is a
release like any other: its images are built, the dump is taken, and the Job
runs under the revert's own commit. A revert of a change under the two
directories here is the same. **Back across a migration is not available.** An
image built from before a migration declares a ledger shorter than the
database's, so its Job applies nothing and fails, `chuggy` reports
`DependencyNotReady`, and the services stay on the release they were running
until one whose image declares that migration replaces the Job. The dump taken
before the migration is on the `chuggy-dumps` volume, and nothing restores it.

**A layer inside its wait reads nothing new.** While `chuggy-migrate` waits
for its Job or `chuggy` for a roll, a release published since, a commit to the
layer and a `flux reconcile` are all taken up only when that wait ends: when
the Job or the roll succeeds or fails, or at the layer's `timeout`. A Job whose
pod cannot pull its image does neither, and deleting it does not end the wait.
This does, and each layer then starts from what Git and the source hold:

    kubectl -n flux-system rollout restart deployment kustomize-controller

**A release published while the source is failing is not read within its
interval.** `interval` is how often a source that is ready looks again. One
whose last read failed -- the registry down, the node just started, no version
there -- is asked again by source-controller after a delay that doubles with
each failure, up to its `--max-retry-delay`: fifteen minutes by Flux's default,
and `cluster/flux-system/gotk-components.yaml` sets no other.
`flux get sources oci chuggy-release` says whether it is failing and what it
last read, and this asks at once:

    flux reconcile source oci chuggy-release

**A release registry that holds nothing while the newest run released** -- its
directory lost, or its one release deleted -- is a source that stays not
ready, because the trigger does not publish again what its newest run
published. The layers stay at what they last applied, and on a cluster that has
applied nothing they apply nothing. Delete that run and start the comparison:

    kubectl -n chuggy-build delete pipelinerun <run>

Where `registry` still serves the two images, what the new run publishes is the
release that was lost, byte for byte: the same digest under a higher version.
The layers apply it and change nothing.

**A fresh box has no release until the trigger starts its first.** Until one
is published `chuggy-release` reports that the registry does not know the
repository, and the two layers report `Source artifact not found`. The trigger
starts that run once `build-system` is Ready and `GitRepository` `chuggy` and
`fabric-release` each hold a revision, without which it starts nothing and says
so. The Job of that release migrates the database as soon as it is published,
and nothing waits for [Before any of it runs](#before-any-of-it-runs): a box
that needs any of that done first has the two layers suspended, as above,
until it is. That release is published while the source is failing, so it is
read as the paragraph above describes.

The scripts a pod runs are files beside the manifests — `fetch.sh`, `build.sh`,
`index.sh`, `publish.sh`, `report.sh` and `trigger.sh` — and each argues its own
rules in its header. `tests/release-trigger.nix`, `tests/release-build.nix`,
`tests/release-publish.nix`, `tests/release-report.nix` and
`tests/release-pipeline.nix` run those bytes and hold the manifests.

A run's last task, `report`, tells chuggy how each of the other three ended:
one report a task, to the action of that task's name, as the reporter whose
bearer is the Secret `chuggy-report-build`. Of the two task pods given a
Secret it is the one that runs nothing a commit wrote. The other is
`build-two-platform-image`'s, whose `build` step runs the commit's Dockerfile
for the worker image's amd64 half, beside the client key it drives the Mac's
daemon with for the [arm64 half](#the-worker-images-two-platforms). A report
is no part of a release.
A `report` that fails, or runs past its own bound, leaves its run succeeded,
which `release-pipeline.yaml` argues, and what chuggy answered is a line a
report in that pod's log, which the release dashboard shows on the run's page.

What a release came to on this cluster Flux tells chuggy itself, as the action
`rig`. `cluster/apps/chuggy-rollout-reports.yaml` has notification-controller
post the `chuggy` layer's events and the `chuggy-migrate` layer's errors to the
API, signed with the Secret `chuggy-report-flux`, and chuggy records the last
layer's success, or either's failure, against the chuggy commit the release was
built from. Flux keeps no queue: a report that met an outage is lost, and the
layer says what it came to again at its next pass. A delivery chuggy refused,
or one that did not arrive, is an error in notification-controller's log and,
while the cluster keeps the event, a Warning on its Alert:

    kubectl -n chuggy get events --field-selector involvedObject.kind=Alert

The reporter `fabric-azure`, verified by the bearer in the Secret
`chuggy-report-azure`, may report `plan-azure` and `apply-azure`, the actions
this repository declares in `.chug/actions`. A run of `apply-azure` presents
it, as the action its mode names ("Applying `infra/azure` after a merge").
Chuggy accepts a report only of an action a repository bound to the project
declares, and refuses every declaration of a commit with one file it refuses,
so `tests/declared-actions.py` holds those files to its rules. What that check
cannot see is the rest of the project: an action's name is the project's, and
one another repository bound to it already declares refuses every declaration
of this one.

A trigger that is not suspended and has stopped succeeding fires
`TriggerNotSucceeding`, from `cluster/apps/release-trigger-alert.yaml`, which
`tests/release-alert.nix` evaluates. The rule names no CronJob, so it announces
the [site's image trigger](#the-sites-image) beside the release trigger, under
the `cronjob` label. Like every alert here it is
[found by looking](#alerts-evaluate-and-go-nowhere).

`worker-image-run.yaml` and `worker-runtime-image-run.yaml` are the `TaskRun`s
that build a worker release's two images at a chuggy commit, for [two
platforms](#the-worker-images-two-platforms), and `chat-image-run.yaml` builds
the chat image the same way. Flux applies neither them nor
`release-run.yaml`, and nobody creates them by hand: the [worker image
triggers](#the-worker-images) do.

`track-record-image-run.yaml` is a `TaskRun` of a release's `build-image` Task,
of Track Record's server image at a kasofsk/track-record commit, created the
same way with `@track-record-commit@`. Its `digest` result is what
`cluster/track-record/track-record.yaml` names.
`chug-gy-image-run.yaml` is of the same Task, for the site's image, and is not
created by hand: the [site's image trigger](#the-sites-image) creates it.

#### The site's image

The site at chug.gy is built at every commit to kasofsk/chug.gy's `main`, and
deployed by a pull request here that it opens and merges itself. `cluster/build-system/image-trigger.yaml` is the
release trigger's shape over one source and one Task: GitRepository `chug-gy`
in `cluster/flux/sources.yaml` follows the site's `main`, and each minute the
CronJob `chug-gy-image-trigger` in `chuggy-release-trigger` compares the commit
it holds with the newest `TaskRun` of `build-image` for `chug-gy/web` in
`chuggy-build`. Where they differ it creates one from `chug-gy-image-run.yaml`,
with that commit written in; `image-trigger.sh` argues each decision, and
`tests/image-trigger.nix` runs every line of it. Its token can read that one
source and list, create and delete TaskRuns, and admission holds what it
creates to that file, for that image and that Dockerfile, at the address and
the commit the source holds.

A build is not a deployment. `cluster/chug-gy/chug-gy.yaml` names the image by
digest, and the trigger writes nothing here. The CronJob `chug-gy-admit` in
`chuggy-admit` (`cluster/build-system/chug-gy-admit.yaml`) reads the newest
run of the image that succeeded and, where the `web` container does not
already name its `digest` result, writes it there on a fresh checkout of
`main` and opens and merges that pull request, titled `chug-gy: the site's
image, built at kasofsk/chug.gy <short commit>`; it does the same for the docs'
image and the `docs` init container. It is the worker
admission's shape, below: the same token, the same last step,
`admit-publish.sh`, and its header says what it does not handle.
`tests/chug-gy-admit.nix` runs its read and prepare steps. To read the digests
by hand:

    kubectl -n chuggy-build get taskruns --sort-by=.metadata.creationTimestamp \
      -o custom-columns='NAME:.metadata.name,COMMIT:.spec.params[?(@.name=="commit")].value,DONE:.status.conditions[0].status,DIGEST:.status.results[?(@.name=="digest")].value' \
      | grep chug-gy-image

The trigger is stopped, run by hand and retried as the release trigger is,
under its own names: `cronjob chug-gy-image-trigger` in the commands under
[Operating a release](#operating-a-release), and deleting the newest
`chug-gy-image-*` TaskRun to build a commit again. The trigger keeps the ten
newest runs of the image and deletes the finished ones before them.

The docs the site renders are built into an image of their own,
`chug-gy/docs`, from kasofsk/chuggy-docs' Dockerfile. GitRepository
`chuggy-docs` follows that repository's `main` with an `ignore` that leaves
only what the Dockerfile reads, and the CronJob `chuggy-docs-image-trigger`, in
the same file, under the same ServiceAccount and policies, compares that
source's artifact digest with the one written on the newest run, as the
[worker image triggers](#the-worker-images) do. So a commit that changes the
docs builds one from `chuggy-docs-image-run.yaml`, and a commit that changes
anything else starts nothing. The site's pod runs it as the init container
`docs`, which copies the docs into the volume `CHUG_SITE_DOCS` names, and
`chug-gy-admit` admits a new build of it as it does the site's, titled `chug-gy:
the docs, built at kasofsk/chuggy-docs <short commit>`. The copy the site's own
image bakes in is not read. The trigger is stopped, run by hand and retried as
the site's is, under its own names.

#### The worker images

A worker release is two images built from one chuggy commit by the two-platform
Task: `chuggy/worker`, and `chuggy/worker-runtime`, whose digest is
`CHUG_SCHEDULER_WORKER_RUNTIME` and which carries the shipped core, so it
changes when `images/worker/core.json` does. They are built when the worker's
inputs change and not at every commit: GitRepository `chuggy-worker` in
`cluster/flux/sources.yaml` is `chuggy` with an `ignore` that leaves what
`images/worker/Dockerfile` reads from the build context, and the CronJobs
`worker-image-trigger` and `worker-runtime-image-trigger`
(`cluster/build-system/worker-image-trigger.yaml`) compare that source's artifact
digest with the one written on each image's newest run. The reasoning, and
what admission holds a run to, is in that file's header; `image-trigger.sh` is
the script and `tests/image-trigger.nix` runs it for each.

The CronJob `chat-image-trigger` in the same file builds a third image from
the same inputs, `chuggy/chat`: the Dockerfile's `chat` stage, which is what a
member's chat host runs its sessions in. Its digest is
`CHUG_POOL_PLANE_CHAT_IMAGE` in `cluster/chuggy/chuggy-pool-plane.yaml`, as
`registry.chuggy.internal/chuggy/chat@sha256:<digest>`, and the worker
admission below moves it with the worker of the same inputs.

A build is not an admission. The runs report a `digest` result each, and
`cluster/build-system/admit-worker.sh` turns them into the change to
`cluster/chuggy/chuggy-scheduler.yaml` that offers the worker, points the
session policy at it and moves the runtime, and the change to
`cluster/chuggy/chuggy-pool-plane.yaml` that moves the chat image. The CronJob
`worker-admit` in `chuggy-admit` (`cluster/build-system/worker-admit.yaml`)
runs it unattended on the newest pair once the chat image of the same inputs
is built, holds the result to `tests/session-placement.py`, and
opens and merges the pull request as a GitHub App of its own; the header says
its token is minted on the host (`tokens.worker-admit` in
`hosts/gtr/default.nix`, held to the CronJob by `tests/worker-admit-token.nix`)
into Secret `chuggy-admit-token` in `chuggy-admit`.
`tests/worker-admit.nix` runs its three scripts. To read the digests of the
runs for one inputs digest by hand:

    kubectl -n chuggy-build get taskruns --sort-by=.metadata.creationTimestamp \
      -o custom-columns='NAME:.metadata.name,COMMIT:.spec.params[?(@.name=="commit")].value,DONE:.status.conditions[0].status,DIGEST:.status.results[?(@.name=="digest")].value' \
      | grep -e worker- -e chat-image-

A build is stopped, run by hand and retried as the site's is: delete the newest
`worker-image-*`, `worker-runtime-image-*` and `chat-image-*` TaskRuns to build
the same inputs again, and `kubectl create job --from=cronjob/<trigger>` in
`chuggy-release-trigger`, for each image's trigger, to ask now.

#### The worker contract's release

A ticket that changes chuggy's worker contract lands as a merge, and the
contract is released on GitHub as `worker-contract-v<release>` with the
tarball as its asset: what other repositories install it from, and what a
ticket depending on the change waits for. `just publish-worker-contract` in
chuggy makes that release by hand; this makes it for every commit of chuggy's
`main`.

`cluster/build-system/contract-publish.yaml` holds the Task and its trigger.
The CronJob `contract-publish-trigger` is `image-trigger.sh` over GitRepository
`chuggy` and the Task `publish-worker-contract`, with runs told apart by their
`repository` parameter. A run fetches the commit and the commit of the newest
`worker-contract-v<release>` tag the remote holds. If `src/contract` is the
same tree at both it stops there, which is the usual case and a success.
Otherwise it chooses the release, the minor after that newest one, and runs
chuggy's own `scripts/publish-worker-contract.ts --dry-run --release <release>`,
which refuses what the script refuses and packs the tarball, and a last step
releases it:
`contract-release.mjs` makes a draft at the run's commit, uploads the asset
and publishes, so a release never exists without its asset. A failed run is
tried again after ten minutes; delete the newest `contract-publish-*` TaskRun
to try sooner.

The token is the only credential, and its step runs none of the commit's code.
That step reads the commit's handoff as regular files only, refuses a link and
never puts what a file held in a message, so code that wrote the handoff cannot
make it print the token.
The host mints it from the portal App's key, for kasofsk/chuggy alone and for
an hour, into `chuggy-contract-publish-token` in `chuggy-build`. What holds it
to this Task's pods is RBAC: nobody else can create a pod or a TaskRun in that
namespace. An admission policy refuses a pod that mounts it without the Task's
label, and that is a guard against a typo, since the label is the creator's to
write. The portal App is the
integration the repository's ruleset lets update `main`, so that token could;
`contract-publish.yaml` argues what keeps it from the `npm ci` and the publish
script, and what it does not. `tests/contract-release.nix` runs the last step
against a GitHub that is a file's server, `tests/contract-publish-token.nix`
holds the host's token to the Task that mounts it, `tests/contract-prepare.nix`
runs the step before it and the `gh` it gives the publish script, and the
trigger's decisions are `tests/image-trigger.nix`'s, which runs them for both
CronJobs.

What it does not promise. The release is this repository's to choose: chuggy's
source names the version of its wire, which a change to the contract does not
move, and no label for its package. If `main` moves past two changes to the
contract within one trigger interval, or within the retry delay after a failed
run, they are one release, made at the second. A change to how the pack is
built that leaves `src/contract` as it was is not released. A run made by hand
for a commit older than the newest release would release the older contract
under the newer label.
The trigger starts no run while one is unfinished, so two runs overlap only
when someone makes a Job from the CronJob by hand; they can delete each
other's draft, and the one that lost fails and is retried. A published release
whose tag was deleted is neither repaired nor reported.

#### The runner packages' releases

A ticket that releases kasofsk/chuggy-linux or kasofsk/chuggy-darwin lands as
a merge that moves `package.json`'s version, and the package is released on
GitHub as `v<version>` with `<package>-<version>.tgz` as its asset: what
kasofsk/chuggy's `just pin-runner-release` pins and a runner installs. This
makes that release for every commit of each package's `main`.

`cluster/build-system/runner-release.yaml` holds the Task
`publish-runner-release` and its two CronJobs,
`runner-release-chuggy-linux-trigger` and `runner-release-chuggy-darwin-trigger`,
each `image-trigger.sh` over the GitRepository of that name, with runs told
apart by their `package` parameter. A run reads the package and version from
`package.json`; if the remote already has the tag it stops there, which is the
usual case and a success. Otherwise it finds the release commit, the newest
that changed the version line, whose subject must be `release: <version>` or
`release: <version>, <summary>`. The release's notes are that commit's body,
less its trailers, or the summary where it has no body: so the release commit's
message is where a release is described, and one with neither is refused. It
then packs the tarball with `npm pack`, no lifecycle script running, and
`runner-release.mjs` makes a draft at the run's commit, uploads the asset and
publishes. A failed run is tried again after ten minutes; delete the newest
`runner-release-<package>-*` TaskRun to try sooner.

The tokens are as the contract's, one for each package's repository, into
`chuggy-runner-release-token-<package>`, and the Task's volume names the one
of its run's package. `tests/runner-release.nix` runs the last step against a
GitHub that is a file's server, `tests/runner-prepare.nix` runs the step
before it over a real history, `tests/runner-release-token.nix` holds the
host's tokens to the Task, and `tests/image-trigger.nix` runs the trigger's
decisions for both CronJobs.

What it does not promise, beside what the contract's release does not: the tag
is made at the commit the trigger runs, which is the release's merge unless
`main` moved again within the minute. A published release is installed by no
runner until kasofsk/chuggy pins it.

#### The worker image's two platforms

A worker image's tag this Task writes is an index of a linux/amd64 and a
linux/arm64 image, and each runner pulls its own. `build-two-platform-image`, in
`two-platform-image.yaml`, builds the amd64 half in its pod as `build-image`
builds an image, while the BuildKit daemon on the Mac mini builds the arm64
half natively and sends it back; the pod pushes that half and the index. The
Mac holds no registry credential. `arm64-builder.sh`'s header has the rest:
what runs on the Mac, how, and the certificates the two speak with. What the
client's key reaches, and who can read it, is in `two-platform-image.yaml`'s.

Once, and at each rotation, an operator makes a set of certificates, installs
the daemon's half on the Mac, starts the daemon there, and puts the client's
half into the Secret `arm64-builder-client` in `chuggy-build`, as that header
lists. No key is in this repository. `arm64-builder-egress` lets the Task's
pods reach the address and port `worker-image-run.yaml` names, and no other.
`tests/arm64-builder.nix` runs the script against that run.

A run fails while the daemon is down. A `TaskRun` of `build-image` with the
same parameters but `arm64-builder` builds the amd64 image alone, as the worker
image was built before, and fixes that commit's tag at it for good: a
commit's image is built once, so a run of this Task refuses a tag that is one
image rather than build over it, as it refuses every worker tag written
before this Task was.

## Ingress

Public traffic arrives through a **Cloudflare Tunnel**, not a port-forward. The
tunnel is an outbound connection from the box to Cloudflare's edge, so the router
needs no configuration and the residential IP can change freely. That kills the
inbound-HTTP half of the NAT problem that dropping Tailscale created — the other
half, agents dialling 6443, still needs the WireGuard mesh.

    internet -> Cloudflare edge -> tunnel -> cloudflared -> Traefik :80
             -> Ingress -> Service -> Pod

cloudflared forwards to Traefik rather than to individual services, so Traefik
owns per-app routing. Adding an app is three things: a hostname in
`chuggy.tunnel.hostnames`, a DNS route, and a k8s Ingress.

    cloudflared tunnel route dns 84115dde-a1d0-4e8a-832a-e4da2cf98180 <host>

**Use the tunnel UUID, not its name.** `cloudflared tunnel route dns gtr ...`
silently created the CNAME against a *different* tunnel here — an unrelated older
one — and reported success. Pass the UUID and verify what the log says it routed.

Hostnames are enumerated rather than wildcarded. A `*.vteng.io` rule would work
and would save a rebuild per app, but then nothing in the repo would say what is
publicly reachable. The list is the record.

### What is and is not exposed

Only HTTP, and only for hostnames in that list. The Kubernetes API is never a
tunnel ingress rule. Verified from outside: `whoami.vteng.io` serves, `6443` and
`22` both refuse.

Routing 6443 through the tunnel was considered for remote `kubectl` and
rejected. It works, and cloudflared cannot read the traffic — kubectl verifies
the k3s certificate end to end — but the gate would then be a Cloudflare Access
policy, putting a third party in the auth path. That is the same objection that
removed Tailscale. Remote `kubectl` goes over the WireGuard mesh instead; see
[Giving someone else access](#giving-someone-else-access).

Be precise about *why* 6443 is safe, though: k3s binds it on `*:6443`, and the
firewall now admits it only from the ranges in `chuggy.k3s.apiAllowedSources` —
the house LAN, the mesh, and the pod range. That is how `kubectl` works from the
workstation. It is not reachable from the internet because there is no
port-forward *and* because no internet range is on that list; it used to be the
first of those alone. If a port-forward is ever added for WireGuard, forward
**only** UDP 51820.

Worth knowing what "reachable" would cost if that ever changed: an
unauthenticated caller gets `401 Unauthorized`, and `system:anonymous` is granted
nothing. Exposure would mean the control plane's authn surface faces the
internet, not that anyone walks in.

### Deliberate deviation

This is a *locally managed* tunnel — ingress rules live in this repo. Cloudflare
recommends token-based remotely managed tunnels for new deployments, with the
config in the dashboard. That would split the source of truth across a dashboard
and a git repo right when a second dev starts reusing this one.

### Credentials

The tunnel secret is at `/var/lib/cloudflared/<id>.json`, `0400
cloudflared:cloudflared`, copied out of band. **It is not in this repo and must
not be** — this repository is public. `chuggy.tunnel.credentialsFile` is a path,
never a value.

Note the ordering trap: the `cloudflared` user does not exist until the first
`nixos-rebuild switch` that enables the service, so the file cannot be chowned to
it beforehand. Switch, chown, restart.

## GitOps

Cluster state is reconciled by **Flux**, not applied by hand. What
`cluster/flux/` names is the desired state; if the cluster drifts from it, Flux
corrects it.

### Three layers, three change rates

| Layer | What | Changes | Applied by |
|---|---|---|---|
| Machine | OS, k3s itself, cloudflared, WireGuard | rarely | `nixos-rebuild` |
| Cluster | apps, ingresses, addons | constantly | Flux, continuously |
| Release | chuggy's two images and its control plane's manifests | per release | Flux, from a published artifact |

Machine and cluster share this repo because for a single-node cluster they are
one unit of reproducibility: clone, `nixos-rebuild switch`, and the box *and* its
workloads exist. `hosts/<name>/` and `cluster/` sit side by side for the same
reason. chuggy's control plane is the one part that is not there after that
command: its manifests are in this repo, under `cluster/chuggy-migrate` and
`cluster/chuggy`, and what applies them is [a release](#the-release-pipeline).

What does *not* belong in the machine layer is app config. NixOS could write app
manifests into k3s's auto-deploy directory and they would be declarative, but
every app change would become an OS rebuild on every box, and nothing would
correct drift.

### Bootstrap, and why it is this short

`services.k3s.manifests` links Flux's manifests into
`/var/lib/rancher/k3s/server/manifests`, which k3s applies at startup:

    nixos-rebuild switch -> k3s starts -> k3s applies Flux
      -> Flux reads this repo -> apps exist

Nobody runs `kubectl`. A fresh box, or the second dev's box, reaches a populated
cluster from one command, less chuggy's control plane, which waits for [the
first release](#operating-a-release).

This deliberately is **not** `flux bootstrap`. That command wants provider write
scope so it can commit manifests and create a deploy key, while those manifests
are already committed here. The current public source needs no credential. A
private source instead names a separately provisioned, read-only Secret with
`chuggy.flux.secretRef`; credential material never enters the Nix store. A new
machine first reconciles an anonymous external bootstrap source, then provisions
that Secret and activates a pinned cutover revision. The Secret cannot precede
the Kubernetes API and `flux-system` namespace that hold it.

**Which repository and branch it follows are host inputs**, not a committed
file. `chuggy.flux.repositoryUrl` and `.branch` generate two `GitRepository`
objects, `fabric` and `fabric-release`, and one root `Kustomization` named
`fabric`, and no other Flux object. `fabric-release` is the same repository and
branch with `spec.ignore` keeping only the files under `cluster/chuggy-migrate/`
and `cluster/chuggy/`, and no `Kustomization` reads it: the release trigger
does. The
root applies `cluster/flux/`, where each layer Flux reconciles is declared as
its own `Kustomization`, so what Flux reconciles, and in what order, is changed
by a commit and not by a host rebuild. `apps`, `build-system`, `track-record`,
`chug-gy` and `headlamp` read `fabric`, each a directory of this repository;
`chuggy-migrate` and `chuggy` read `OCIRepository` `chuggy-release`, each an
overlay of the release it holds. `cluster/flux/sources.yaml` declares that
source and `GitRepository` `chuggy`, the two of a release that are the same on
every host. The controller install is a checked-in manifest too,
because that is a vendored upstream artifact identical on every adopter. A box
being brought up, or one being used to try a change, has to be able to follow
something other than whatever the shared branch holds at that moment, and a
committed sync file made that a property of the repository instead of the host.

The [bootstrap and recovery runbook](docs/bootstrap-and-recovery.md) defines the
external recovery root, private-source provisioning, single-authority cutover,
rollback, and the state required for same-authority disaster recovery.

The object names are not options. Nothing in `cluster/` reads the label;
[Verified](#verified) below does, and so does anyone telling this repo's objects
from the rehearsal's second control loop — **by value**, which is what makes the
name a contract rather than a setting.

`source-controller`, `kustomize-controller`, `helm-controller` and
`notification-controller` are installed. `helm-controller` arrived with
kube-prometheus-stack: a chart that size is worth consuming as a `HelmRelease`
rather than vendoring its rendered output into `cluster/apps/`.
`notification-controller` routes nothing: no `Alert`, `Provider` or `Receiver`
is declared under `cluster/`.

### Adding an app

Drop a manifest in `cluster/apps/`, commit, push. Flux picks it up within 5
minutes, or immediately with `flux reconcile kustomization apps`.

`apps` waits on its health, and `chuggy-migrate` waits on `apps`, so an app
there that does not come up holds every chuggy release. A service no release
uses can have a layer of its own that no other layer waits on instead, as
`cluster/flux/track-record.yaml` does, with a spec in `tests/flux-layers.py`.

**State the namespace on every resource.** Flux rejects namespaced resources that
declare none when the Kustomization sets no `targetNamespace` — the error is
`namespace not specified: the server could not find the requested resource`,
which does not obviously mean what it says.

If the app needs to be public it also needs a hostname in
`chuggy.tunnel.hostnames` and a DNS route, which is a NixOS rebuild.

`prune: true` is set, so deleting a file deletes the resource. Without it,
removals in git are silently ignored.

**A workload that runs a chuggy release image is not an app in this sense.** It
goes in `cluster/chuggy/` and in that directory's `kustomization.yaml`, so that
it rolls after the release's migration, and its `image:` line names the image
at the digest of sixty-four zeroes the others carry, which a release writes
over. The `rollout-order-gtr` check refuses one anywhere else, and
`.chug/tasks/ci.sh` another digest. It reaches the cluster with the next
release, not at its merge.

**Add the file to `cluster/apps/kustomization.yaml` as well.** That directory
carries its own kustomization now — needed so the Ory ConfigMaps get a name
derived from their content — and a kustomization applies what it enumerates and
nothing else. A manifest that is in the directory and not in that list is not
applied, and `prune` then deletes it if it was there before. There is no check
for this; the list and `ls` have to agree, and a reviewer is what makes them.

### Adding a repository

A repository is bound to a project from the console, and nothing here changes:
the binding lives in the database, and every credential a run needs is minted
for the act that needs it from a GitHub App key the pod mounts. This repository
carries nothing per repository, and one check holds that subtraction: it
refuses a rendered cluster in which any pod projects a per-repository token.

    nix build .#checks.x86_64-linux.github-repository-transition

One thing is not this repository's to do. The owner's repository needs a ruleset
that reserves updates to its default branch to the portal App integration and
repository admins, because the credential a work pod is given is the worker
App's, it is `contents: write`, and it reaches every agent-executed pod that can
reach github.com. The list endpoint omits `bypass_actors` and `rules`, so
resolve each ruleset by id; a reader should see rules covering `update`,
`deletion` and `non_fast_forward`, and bypass actors naming only repository
admins and the portal App integration, nothing else:

    gh api repos/<owner>/<name>/rulesets --jq '.[].id' \
      | xargs -I{} gh api repos/<owner>/<name>/rulesets/{} \
          --jq '{name, enforcement, rules: [.rules[].type], bypass_actors}'

**The mirror role and its bare copies are unused.** Nothing here copies a
repository into the rig's git service any more and no pod reads one of those
copies: the mirror CronJob, its ConfigMap and its NetworkPolicy are deleted,
and a work pod clones from GitHub with a credential the worker plane mints for
it. The bare repositories on that service and the `mirror` credential class
its `pre-receive` hook admits are the rig's own — `deploy/rig/git/` in
kasofsk/chuggy is where both are made — and retiring them is the rig's to do.

### Verified

- Flux installed itself via k3s auto-deploy on `nixos-rebuild switch`.
- `whoami` was deleted by hand first, then **created by Flux** from git — it
  carries `kustomize.toolkit.fluxcd.io/name: apps`, which a hand-applied resource
  does not.
- Drift test: `kubectl delete deploy whoami` and Flux restored it on the next
  reconcile. `https://whoami.vteng.io` returned to HTTP 200.

### Running flux by hand

`flux` needs a kubeconfig, and `sudo` drops the `KUBECONFIG` environment
variable, so `sudo flux ...` silently talks to `localhost:8080` and fails. Run it
as your own user — the kubeconfig is world-readable.

## The AKS cluster

`chuggy-production`, the AKS cluster [`infra/azure`](infra/azure/README.md)
makes, runs a Flux of its own, and its entry point is `cluster/aks/`:

    cluster/aks/bootstrap.yaml      its source and root Kustomization, both
                                    `fabric`, applied once by an operator
    cluster/aks/flux/               the layers its root applies, one
                                    Kustomization each, as cluster/flux/ is
                                    for gtr
    cluster/aks/platform/           Traefik, the disk classes and the
                                    priority classes
    cluster/aks/tunnel/             cloudflared
    cluster/aks/ory/                gtr's Hydra, Kratos, Keto and UI, and
                                    the chug CLI's client at Hydra
    cluster/aks/postgres-setup/     the Jobs making databases on the Azure
                                    Postgres, and nothing else
    cluster/aks/monitoring/         gtr's Prometheus, Grafana, Loki and
                                    Alloy, with Alertmanager
    cluster/aks/headlamp/           gtr's Headlamp
    cluster/aks/external-secrets/   External Secrets Operator
    cluster/aks/secrets/            every Secret a workload reads, from the
                                    Key Vault
    cluster/aks/chug-alerts/        what tells Discord that a build or a
                                    deploy of the orchestrator failed
    cluster/aks/github-app-token-minter/
                                    the GitHub App tokens gtr's host mints
    cluster/aks/milestone/          the credit milestone's daily spend check
    cluster/aks/build-system/       Tekton, every build and publish, their
                                    triggers and their admission
    cluster/aks/azure-apply/        the run that plans and applies
                                    `infra/azure` after a merge, where it
                                    stands, its guard and its steps' scripts
    cluster/aks/drift/              the nightly plan of `infra/cloudflare`
                                    ([Drift](#drift))
    cluster/aks/postgres-backup/    the daily copy of the Azure Postgres in
                                    R2, and its restore
    cluster/aks/registry-public/    the read-only registry front members'
                                    runners pull through
    cluster/aks/chuggy-apps/        what chuggy's release needs beside it,
                                    and the source it is read from
    cluster/aks/chug-gy/            gtr's chug.gy
    cluster/aks/track-record/       gtr's Track Record, its scrape and its
                                    dashboard
    cluster/aks/sirdocalot/         sirdocalot, written here
    cluster/aks/spicedb/            SpiceDB's namespace, policies and
                                    migration ([SpiceDB](#spicedb))
    cluster/aks/spicedb-serve/      SpiceDB, read-write and read-only, after
                                    its migration
    cluster/aks/chuggy-git/         chuggy's own git service
    cluster/aks/chuggy-hosting/     the Hosting API, let nothing in
    cluster/aks/identity/           the identity service, and its route at
                                    identity.chug.gy through the door
    cluster/aks/door/               the door, Ory Oathkeeper, and the Job
                                    that publishes its key; asked of every
                                    request at chug.chug.gy and
                                    identity.chug.gy, but a preflight
                                    of the latter's /v1
                                    ([The door](#the-door))
    cluster/aks/components/         what a directory gtr applies is rendered
                                    through to run here
    cluster/aks/settings.py         the settings ConfigMap, from `terraform output`
    cluster/aks/secret-readers.json who may read Secrets there, and why

**Nothing gtr's Flux renders reads `cluster/aks/`.** gtr's root applies
`cluster/flux/`, each layer there a directory beside `cluster/aks/` and not
under it, and `fabric-release` keeps only `cluster/chuggy-migrate/` and
`cluster/chuggy/`. A change here is a deployment on AKS alone. One that changes
what AKS reuses is a change to gtr, and is held to that:

    tests/gtr-render-unchanged.sh <base>

renders `cluster/flux/` and every directory its layers name at `<base>` and at
`HEAD`, and compares them, the install and generated sources' inputs, and the
files `fabric-release` keeps, byte for byte. `nix build
.#checks.x86_64-linux.aks-entry-point` renders the entry point and every layer
in it against `tests/aks-tofu-output.json`, a sample of the outputs below, and
`aks-admission-policies` creates every admission policy and binding they render
in a kube-apiserver of the cluster's minor version, which compiles their CEL as
AKS's does.

### Settings from Terraform

What only Terraform knows is not written here: this repository is public. Every
layer under `cluster/aks/flux/` substitutes `${NAME}` in what it renders from
the ConfigMap `azure-settings` in `flux-system`. A layer that finds no
ConfigMap fails rather than applying an empty value, and so does one naming a
setting the ConfigMap lacks: AKS's kustomize-controller runs with
`StrictPostBuildSubstitutions` (`cluster/aks/flux-system/`). `cluster/aks/settings.py`
renders it from `terraform output -json`, and refuses an output that is missing,
empty or sensitive: a credential goes in a Secret.

| Variable | `terraform output` | What it is |
|---|---|---|
| `REGISTRY_LOGIN_SERVER` | `registry_login_server` | the Container Registry's login server |
| `KEY_VAULT_URI` | `key_vault_uri` | the Key Vault's URI |
| `BLOB_ENDPOINT` | `storage_blob_endpoint` | the storage account's Blob endpoint |
| `POSTGRES_HOST` | `postgres_fqdn` | the Postgres flexible server's host name |
| `EXTERNAL_SECRETS_CLIENT_ID` | `external_secrets_client_id` | the client ID of the identity External Secrets reads the Key Vault as |
| `STORAGE_ACCOUNT_NAME` | `storage_account_name` | the storage account's name, which holds the Blob container `loki` |
| `LOKI_CLIENT_ID` | `loki_client_id` | the client ID of the identity Loki writes that container as |
| `SUBSCRIPTION_ID` | `subscription_id` | the subscription, whose cost the milestone's spend check reads |
| `TOKEN_MINTER_CLIENT_ID` | `token_minter_client_id` | the client ID of the identity the GitHub App token minter reads its keys as |
| `BUILD_PUSH_CLIENT_ID` | `build_push_client_id` | the client ID of the identity builds in `chuggy-build` push as |
| `RELEASE_PUBLISH_CLIENT_ID` | `release_publish_client_id` | the client ID of the identity chuggy's publish steps in `chuggy-publish` push as |
| `SPEND_CHECK_CLIENT_ID` | `spend_check_client_id` | the client ID of the identity the milestone's spend check reads cost and sends its records as |
| `LOGS_INGESTION_ENDPOINT` | `logs_ingestion_endpoint` | the data collection endpoint the cluster's workloads send records to Log Analytics through |
| `SPEND_CHECK_RULE_ID` | `spend_check_rule_id` | the immutable ID of the data collection rule the spend check's records go in by |
| `REGISTRY_FRONT_CLIENT_ID` | `registry_front_client_id` | the client ID of the identity the read-only registry front for members' runners reads the registry as |
| `POSTGRES_BACKUP_CLIENT_ID` | `postgres_backup_client_id` | the client ID of the identity the Postgres backup's report sends its record as |
| `POSTGRES_BACKUP_RULE_ID` | `postgres_backup_rule_id` | the immutable ID of the data collection rule the Postgres backup's records go in by |
| `DRIFT_RULE_ID` | `drift_rule_id` | the immutable ID of the data collection rule the drift checks' records go in by |
| `AZURE_APPLIER_CLIENT_ID` | `azure_applier_client_id` | the client ID of the identity the run that applies `infra/azure` after a merge will sign in as, which the account layer makes |
| `CLOUDFLARE_PLANNER_CLIENT_ID` | `cloudflare_planner_client_id` | the client ID of the identity the nightly plan of `infra/cloudflare` reads as, which the account layer makes |
| `CHUG_BUILDER_CLIENT_ID` | `chug_builder_client_id` | the client ID of the identity the orchestrator's own build in `chug-build` pushes as |
| `CHUG_CLIENT_ID` | `chug_client_id` | the client ID of the identity the orchestrator's server in `chug` reads its secrets from the Key Vault as |

A setting is a row here and an entry in `SETTINGS` in `settings.py`, and the
`aks-entry-point` check holds the two to each other. Every output a layer
reads or will read is a row, those for workloads still to come included, so the
ConfigMap is whole before a layer names one. A managed identity's client ID is
one row each.

`settings.py`'s output is the ConfigMap's one source, applied under the field
manager `azure-settings`, and again whenever an output changes:

    terraform -chdir=infra/azure output -json |
      python3 cluster/aks/settings.py |
      kubectl apply --server-side --field-manager=azure-settings --force-conflicts -f -

`--force-conflicts` takes over any key another manager has set. A key dropped
from `SETTINGS` is then removed, since no manager owns it any longer, and a
layer still naming it fails.

Flux substitutes in every object a layer renders, so `$$` becomes `$` and a
`${...}` that names no setting fails the layer: a Grafana dashboard's
`${datasource}` or a script's `${1}`, reused from `cluster/apps/`. Such an
object carries `kustomize.toolkit.fluxcd.io/substitute: disabled` in its
overlay here, and the check refuses a layer with one that does not.

### Secrets from the Key Vault

Every Secret here is written by External Secrets Operator from a Key Vault
secret an operator has loaded; nothing writes a value into the cluster by hand,
and none is in Git. Two layers do it, because one cannot apply an object of a
kind its own HelmRelease installs: `external-secrets` installs the operator,
and `secrets`, which waits on it, declares the store and the mapping.

The operator runs as the service account `external-secrets` in the namespace
`external-secrets`, which Terraform federates with a managed identity whose
client ID is `EXTERNAL_SECRETS_CLIENT_ID`. That identity holds Key Vault Secrets
User on each Key Vault secret in the table below, one role assignment each
(`external_secrets_reads` in `infra/azure/identities.tf`, and for the
orchestrator's four rows the `external_secrets_chug*` in
`infra/azure/chug.tf`), and on nothing else:
the vault's other secrets, such as `chuggy-github-app-admit-private-key`, are
out of its reach. A row added here is read only once its secret is loaded and its name is
added there; until then its ExternalSecret fails to sync. The
ClusterSecretStore `key-vault` reads `KEY_VAULT_URI` as that identity, and
serves only the namespaces below: an ExternalSecret anywhere else is refused,
since it would read any secret the table names. For the same reason, no
namespace role may create an ExternalSecret: the chart's aggregation into `edit`
and `admin` is off, no Role or ClusterRole here grants it, and so only a
cluster administrator, or the controller for a ClusterExternalSecret, makes
one. Azure's own roles for the cluster are another matter: "Azure Kubernetes
Service RBAC Admin" carries every Kubernetes action, so holding it on one of
the namespaces below reads every secret in the table. Grant it at the
cluster's scope, to superadmins, or not at all.

Each Secret is a ClusterExternalSecret, which makes its ExternalSecret in the
namespace once a layer has made the namespace: until then there is nothing to
write into, and an ExternalSecret declared there would fail the layer. Each
lands under the name and keys the workloads read on gtr, and each Key Vault
secret is named `<Secret>-<key>`, lower case, `_` as `-`:

| Key Vault secret | Namespace | Secret | Key |
|---|---|---|---|
| `chuggy-postgres-credentials-owner-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `owner-password` |
| `chuggy-postgres-credentials-api-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `api-password` |
| `chuggy-postgres-credentials-ticket-service-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `ticket-service-password` |
| `chuggy-postgres-credentials-selector-service-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `selector-service-password` |
| `chuggy-postgres-credentials-scheduler-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `scheduler-password` |
| `chuggy-postgres-credentials-finalizer-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `finalizer-password` |
| `chuggy-postgres-credentials-worker-plane-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `worker-plane-password` |
| `chuggy-postgres-credentials-pool-plane-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `pool-plane-password` |
| `chuggy-postgres-credentials-access-plane-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `access-plane-password` |
| `chuggy-postgres-credentials-metrics-plane-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `metrics-plane-password` |
| `chuggy-postgres-credentials-agreement-plane-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `agreement-plane-password` |
| `chuggy-postgres-credentials-configuration-importer-password` | `chuggy`, `postgres-setup` | `chuggy-postgres-credentials` | `configuration-importer-password` |
| `chuggy-api-idempotency-keying` | `chuggy` | `chuggy-api` | `idempotency-keying` |
| `chuggy-report-flux-token` | `chuggy` | `chuggy-report-flux` | `token` |
| `chuggy-report-build-token` | `chuggy`, `chuggy-build`, `chuggy-publish` | `chuggy-report-build` | `token` |
| `chuggy-report-azure-token` | `chuggy`, `chuggy-apply` | `chuggy-report-azure` | `token` |
| `chuggy-github-app-portal-private-key` | `chuggy` | `chuggy-github-app-portal` | `private-key` |
| `chuggy-github-app-worker-private-key` | `chuggy` | `chuggy-github-app-worker` | `private-key` |
| `chuggy-github-app-portal-client-client-secret` | `chuggy` | `chuggy-github-app-portal-client` | `client-secret` |
| `chuggy-recovery-epoch-epoch` | `chuggy` | `chuggy-recovery-epoch` | `epoch` |
| `chuggy-finalizer-credentials-rig-git` | `chuggy` | `chuggy-finalizer-credentials` | `rig-git` |
| `track-record-chuggy-runners-token` | `chuggy` | `track-record-chuggy-runners` | `token` |
| `chuggy-identity-keys-key-1` | `chuggy` | `chuggy-identity-keys` | `key-1` |
| `cloudflared-tunnel-token` | `cloudflared` | `cloudflared-tunnel` | `token` |
| `cloudflared-tunnel-company-token` | `cloudflared` | `cloudflared-tunnel-company` | `token` |
| `grafana-admin-admin-user` | `monitoring` | `grafana-admin` | `admin-user` |
| `grafana-admin-admin-password` | `monitoring` | `grafana-admin` | `admin-password` |
| `grafana-oauth-client-secret` | `monitoring` | `grafana-oauth` | `client-secret` |
| `headlamp-oidc-oidc-client-secret` | `headlamp` | `headlamp-oidc` | `OIDC_CLIENT_SECRET` |
| `chug-gy-oidc-client-secret` | `chug-gy` | `chug-gy-oidc` | `client-secret` |
| `chug-gy-oidc-session-key` | `chug-gy` | `chug-gy-oidc` | `session-key` |
| `chug-gy-admin-token` | `chug-gy` | `chug-gy-admin` | `token` |
| `track-record-chuggy-token` | `chuggy-work` | `track-record-chuggy` | `token` |
| `sirdocalot-agent-key` | `sirdocalot` | `sirdocalot` | `agent-key` |
| `sirdocalot-password` | `sirdocalot`, `postgres-setup` | `sirdocalot` | `password` |
| `git-credentials-readers` | `chuggy-git` | `git-credentials` | `readers` |
| `git-credentials-writers` | `chuggy-git` | `git-credentials` | `writers` |
| `chuggy-git-worker-password` | `chuggy-work` | `chuggy-git-worker` | `password` |
| `claude-code-oauth-token` | `chuggy-work` | `claude-code` | `oauth-token` |
| `anthropic-api-api-key` | `chuggy-work` | `anthropic-api` | `api-key` |
| `hydra-owner-password` | `ory`, `postgres-setup` | `hydra` | `owner-password` |
| `hydra-app-password` | `ory`, `postgres-setup` | `hydra` | `app-password` |
| `hydra-secrets-system` | `ory` | `hydra` | `secrets-system` |
| `hydra-secrets-cookie` | `ory` | `hydra` | `secrets-cookie` |
| `hydra-secrets-pagination` | `ory` | `hydra` | `secrets-pagination` |
| `kratos-owner-password` | `ory`, `postgres-setup` | `kratos` | `owner-password` |
| `kratos-app-password` | `ory`, `postgres-setup` | `kratos` | `app-password` |
| `kratos-secrets-default` | `ory` | `kratos` | `secrets-default` |
| `kratos-secrets-cookie` | `ory` | `kratos` | `secrets-cookie` |
| `kratos-secrets-cipher` | `ory` | `kratos` | `secrets-cipher` |
| `kratos-courier-smtp-token` | `ory` | `kratos` | `courier-smtp-token` |
| `kratos-github-app-portal-client-client-secret` | `ory` | `kratos-github-app-portal-client` | `client-secret` |
| `kratos-google-client-secret` | `ory` | `kratos-google` | `client-secret` |
| `keto-owner-password` | `ory`, `postgres-setup` | `keto` | `owner-password` |
| `keto-app-password` | `ory`, `postgres-setup` | `keto` | `app-password` |
| `ory-ui-cookie-secret` | `ory` | `ory-ui` | `cookie-secret` |
| `ory-ui-csrf-cookie-secret` | `ory` | `ory-ui` | `csrf-cookie-secret` |
| `postgres-admin-password` | `postgres-setup` | `postgres-admin` | `password` |
| `postgres-backup-password` | `postgres-backup`, `postgres-setup` | `postgres-backup` | `password` |
| `postgres-backup-r2-endpoint` | `postgres-backup` | `postgres-backup-r2` | `endpoint` |
| `postgres-backup-r2-access-key-id` | `postgres-backup` | `postgres-backup-r2` | `access-key-id` |
| `postgres-backup-r2-secret-access-key` | `postgres-backup` | `postgres-backup-r2` | `secret-access-key` |
| `spicedb-owner-password` | `spicedb`, `postgres-setup` | `spicedb` | `owner-password` |
| `spicedb-app-password` | `spicedb`, `postgres-setup` | `spicedb` | `app-password` |
| `spicedb-read-password` | `spicedb`, `postgres-setup` | `spicedb` | `read-password` |
| `spicedb-write-key` | `spicedb`, `chuggy` | `spicedb-write` | `key` |
| `spicedb-read-key` | `spicedb`, `chuggy`, `chug-gy` | `spicedb-read` | `key` |
| `chuggy-hosting-source-identity` | `chuggy-build` | `chuggy-hosting-source` | `identity` |
| `identity-source-identity` | `chuggy-build` | `identity-source` | `identity` |
| `chug-database-password` | `postgres-setup` | `chug-database` | `password` |
| `chug-source-identity` | `chug-build` | `chug-source` | `identity` |
| `chug-server-config` | `chug` | `chug-server` | `config` |
| `chug-alert-discord` | `monitoring` | `chug-alert` | `discord` |
| `chuggy-hosting-api-cloudflare-api-token` | `chuggy-hosting` | `chuggy-hosting-api` | `cloudflare-api-token` |
| `chuggy-hosting-api-operator-token` | `chuggy-hosting` | `chuggy-hosting-api` | `operator-token` |
| `chuggy-hosting-api-password` | `chuggy-hosting`, `postgres-setup` | `chuggy-hosting-api` | `password` |
| `identity-owner-password` | `identity`, `postgres-setup` | `identity-owner` | `password` |
| `identity-app-password` | `identity`, `postgres-setup` | `identity-app` | `password` |
| `kratos-courier-smtp-token` | `identity` | `kratos-courier` | `smtp-token` |
| `door-keys-jwks` | `door` | `door-keys` | `jwks` |
| `door-keys-jwks` | `ory` | `door-public-keys` | `jwks.json` |

The first sixteen are what `chuggy-secrets-sync` writes on gtr, and what
[Generated credentials](#generated-credentials) says of them holds of the
vault's value: a Postgres password is the vault's and the role's, and changing
the first changes nothing in Postgres. The two App keys are the ones the api,
the ticket service, the finalizer, the importer and the worker plane mount,
in `chuggy` alone. The tokens gtr's host mints from them are not here: the
minter mints them ([GitHub App tokens](#github-app-tokens)). The four rows after the two keys are what gtr's operator makes by hand in
`chuggy` ([Before any of it runs](#before-any-of-it-runs), step 5); the twelve
Postgres passwords also land in `postgres-setup`, for the Job that gives them
to the roles ([chuggy on AKS](#chuggy-on-aks)). Ory's rows are what gtr's operator creates by hand in `ory`
(cluster/apps/ory-namespace.yaml), but for the DSNs,
`kratos-courier-smtp-token` and `kratos-google-client-secret`: each of `hydra`, `kratos`
and `keto` also carries `dsn` and `migrate-dsn`, which its ExternalSecret
composes from the two passwords and `POSTGRES_HOST`, so a password is loaded
once. `kratos-courier-smtp-token` is not gtr's, which runs no courier: it is
the password of Cloudflare's relay, from which `kratos`'s ExternalSecret
composes `courier-smtp-connection-uri`, the one value Kratos's courier reads
and its servers do not; `identity` receives the same token as the Secret
`kratos-courier`, by which [the identity service](#the-identity-service) mails
invitations. `kratos-google-client-secret` is not gtr's either,
which does not offer Google: Kratos's servers read it and its courier does not.
The six passwords also land in `postgres-setup`,
without the DSNs, for the Job that gives them to the roles. `postgres-admin-password` is
the server administrator's, and lands in `postgres-setup` and no
other namespace: whoever reads Secrets there holds the server, and nothing
there serves. `postgres-backup-password` is `postgres_backup`'s, the role
[the backup](#postgres-backup) dumps as, which reads every table and writes
none; it lands in `postgres-backup` for the dump and in `postgres-setup` for
the Job that sets it. The three `postgres-backup-r2-*` are
the R2 credential: `infra/cloudflare`'s apply writes the endpoint and its
`roll-tokens.py` the other two. The nine rows after
`chug-gy-oidc-session-key` are gtr's services' ([gtr's services on
AKS](#gtrs-services-on-aks)): each is gtr's value, made by hand there, but
`sirdocalot-password`, which is new, and from which `sirdocalot`'s
ExternalSecret composes `database-url` as Ory's compose their DSNs.

The four `chug-*` rows after `identity-source-identity` are the
orchestrator's ([The orchestrator at chug.chug.gy](#the-orchestrator-at-chugchuggy)): `chug_owner`'s password, for
the Job that gives it to the role and in no other namespace, since the server
reads it from the vault itself; `chug-source-identity`, its own build's
deploy key; `chug-server-config`, its whole configuration, which the
server mounts as a file; and `chug-alert-discord`, the webhook its alerts are
sent to, both below.

SpiceDB's five rows are new, none of them gtr's, and read by
`cluster/aks/spicedb/`, `cluster/aks/spicedb-serve/`, its database's Job and
its callers in `chuggy` and `chug-gy` ([SpiceDB](#spicedb)).
`spicedb` carries the passwords of the three roles on database
`spicedb`: `spicedb_owner`, which runs SpiceDB's migrations,
`spicedb_app_login`, which its read-write deployment serves as, and
`spicedb_read_login`, which its read-only one serves as, with SELECT only.
Its ExternalSecret composes `migrate-dsn`, `dsn` and `read-dsn` from them as
Ory's compose their DSNs, and the three also land in `postgres-setup`,
without the DSNs. `spicedb-write` and `spicedb-read` are the two
deployments' preshared keys, one each, and also land in `chuggy`: the
API, the access plane, the release's migration Job and the provision Jobs
there read `spicedb-write`, and
the scheduler, the pool plane and the worker plane `spicedb-read`.
`spicedb-read` lands in `chug-gy` too, for the site. An operator loads all five as
[Bootstrap](#bootstrap) says.

`chuggy-identity-keys` holds the keys the worker plane signs a job's
identity token with, which a cloud provider exchanges for its own credential
([The job identity issuer](#the-job-identity-issuer)). The plane is given
them as files by chuggy's `CHUG_WORKER_PLANE_IDENTITY_KEY_FILES`, in
`cluster/aks/flux/chuggy.yaml`. Each key is one RSA private key in
PEM of at least 2048 bits, chuggy's `jobIdentityKeyBitsMin`, generated in the
command that loads it, so it is never printed and never left in a file:

    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 |
      az keyvault secret set --vault-name chuggy-production-kv \
        --name chuggy-identity-keys-key-1 --file /dev/stdin --output none

The keys are an ordered list, of which the first signs and every one is
published. A rotation adds the next key last, as `key-2`: its vault secret,
its row here and in this layer, its name in `external_secrets_reads`, and its
file in the worker plane's `CHUG_WORKER_PLANE_IDENTITY_KEY_FILES` and its
volume's `items`, which `job-identity-issuer` holds to a key of the Secret
each. The plane reads its keys once, as it starts, so each step is
published by the restart that change makes. It
moves the new key first no sooner than fifteen minutes later, once those who
verify have fetched the published keys carrying it, and drops the old one
only after its tokens have expired, an hour after the last one it signed. As
with every row, the vault's secret exists before `infra/azure` is applied.

`chuggy-report-azure-token` is new, and not gtr's value: nothing on gtr
presents it. It is generated in the command that loads it, so it is never
printed and never left in a file:

    openssl rand -hex 32 | tr -d '\n' |
      az keyvault secret set --vault-name chuggy-production-kv \
        --name chuggy-report-azure-token --file /dev/stdin --output none

As with every row, the vault's secret exists before `infra/azure` is applied.

`chuggy-hosting-source-identity` and `identity-source-identity` are new, and
not gtr's: each the private half of a read-only deploy key on one private
repository, chuggy-ai/chuggy-hosting and chuggy-ai/identity, with which a
build in `chuggy-build` fetches that repository ([The build
system](#the-build-system)); each one's ExternalSecret adds GitHub's host keys
as `known_hosts`. Its value is a whole OpenSSH private key, which keeps its
final newline, so it is never loaded through `vault()`: ssh refuses a key
without it. It is generated in the command that loads it and registers its
public half, so it is never printed, and its directory is removed after. The
key's comment and title are `chuggy-build` for chuggy-hosting's, as below,
and `identity-build` for identity's, whose command names
`identity-source-identity` and `repos/chuggy-ai/identity/keys` instead:

    d=$(mktemp -d) && ssh-keygen -q -t ed25519 -N '' -C chuggy-build -f "$d/identity" &&
      az keyvault secret set --vault-name chuggy-production-kv --name chuggy-hosting-source-identity --file "$d/identity" --output none &&
      gh api --method POST repos/chuggy-ai/chuggy-hosting/keys -f title="chuggy-build $(date -u +%F)" -f key="$(cat "$d/identity.pub")" -F read_only=true --silent
    rm -rf "$d"

A new key is loaded the same way, and an hour later, once its Secret holds
it, the older key, by its title's date, is deleted from the repository's
deploy keys.

`chug-source-identity` is the same for chuggy-ai/chuggy, the orchestrator's
repository: the private half of a read-only deploy key on it, with which the
orchestrator's own build in `chug-build` fetches the server's source and Flux
reads its newest commit, and to which its ExternalSecret adds the same host
keys as `known_hosts`. The server never reads it. It was loaded, and is rotated, as
`chuggy-hosting-source-identity` is, with that repository and that name, the
key's comment `chug-build` and its title `chug-build <date>`:

    d=$(mktemp -d) && ssh-keygen -q -t ed25519 -N '' -C chug-build -f "$d/identity" &&
      az keyvault secret set --vault-name chuggy-production-kv --name chug-source-identity --file "$d/identity" --output none &&
      gh api --method POST repos/chuggy-ai/chuggy/keys -f title="chug-build $(date -u +%F)" -f key="$(cat "$d/identity.pub")" -F read_only=true --silent
    rm -rf "$d"

It is declared, with no value, in `infra/azure/chug.tf`, as the server's own
secrets are.

The Hosting API's three rows are new, and not gtr's
([The Hosting API](#the-hosting-api)). `chuggy-hosting-api-cloudflare-api-token`
is `infra/cloudflare`'s, which makes the token (`hosting-api.tf`) and whose
`roll-tokens.py` writes its value into the vault. The other two, the operator's token and
`chuggy_hosting_owner`'s password, from which the ExternalSecret composes
`database-url`, are generated into the vault, never printed and without a
newline:

    openssl rand -hex 32 | tr -d '\n' | az keyvault secret set --vault-name chuggy-production-kv --name chuggy-hosting-api-operator-token --file /dev/stdin --output none
    openssl rand -hex 32 | tr -d '\n' | az keyvault secret set --vault-name chuggy-production-kv --name chuggy-hosting-api-password --file /dev/stdin --output none

The identity service's two rows are new, and not gtr's ([The identity
service](#the-identity-service)): `identity_owner`'s password, which
`migrate` signs in with, and `identity_app_login`'s, which `serve` does. Each
Secret's ExternalSecret composes `database-url` from its own password alone,
and both passwords also land in `postgres-setup`, without the URLs, for the
Job that gives them to the roles. They are generated into the vault as the
Hosting API's password is.

`door-keys-jwks` is the door's signing keys, a JSON Web Key Set of private
RSA keys ([The door](#the-door)). It lands whole in `door` alone. In `ory`
it is only the input of `door-public-keys`'s template, which replaces the
Secret's contents with `jwks.json`, each key's `kty`, `kid`, `use`, `alg`,
`n` and `e` and nothing else, for the Job that publishes them at Hydra.

A value loaded into the vault reaches its Secret within the hour, an
ExternalSecret's default refresh.
`tests/aks-secrets.py` holds this table to the ClusterExternalSecrets, and every
Secret a workload under `cluster/aks/` reads to one of them, to a token the
minter writes, or to `chug-events-key`, which a job in the cluster makes.

### Who reads Secrets

Whoever can read a Secret here can read the Postgres administrator's
password, the GitHub App keys and every other value the vault maps. So only
what must reads them, and `cluster/aks/secret-readers.json` lists each
subject that may, where, and why. Against the live cluster, after a change
to any of it:

    kubectl get clusterroles,clusterrolebindings,roles,rolebindings -A -o json |
      python3 tests/aks-secret-readers.py cluster/aks/secret-readers.json

lists every subject that may get, list or watch a Secret, by namespace, and
exits 1 on any the list does not allow. `nix build
.#checks.x86_64-linux.aks-secret-readers` runs it over `tests/aks-rbac.json`,
which is assembled from Kubernetes' bootstrap roles, Flux's install and each
layer's render. AKS installs components whose RBAC is not in this repository:
one the live run names that the list does not is checked to be AKS's, then
added to the list with why and `installedBy`, and its roles and bindings to
the fixture as the live cluster has them.
`aks-secrets` refuses each setting below undone.

| Reader | Reads Secrets in | What it costs |
|---|---|---|
| Traefik | `chug`, `chug-gy`, `chuggy-registry`, `headlamp`, `identity`, `monitoring`, `ory`, `sirdocalot`, `track-record`, where its Ingresses are | It routes nothing outside them. A layer bringing an Ingress adds its namespace to both providers in `platform/traefik.yaml` and a RoleBinding of `traefik-reads-secrets` in that layer, in one change: Traefik routes nothing at all until it can read every listed namespace's Secrets. An Ingress's status carries no address. |
| kube-state-metrics | nowhere | No `kube_secret_*` series; nothing the chart installs reads them. |
| Grafana's sidecars | `monitoring` | Dashboards and data sources load from `monitoring` alone, where all of them are. |
| Loki's rules sidecar | `monitoring` | Rules load from `monitoring` alone; there are none. |
| The Prometheus operator | `monitoring` | Prometheus, Alertmanager and their configuration are read in `monitoring` alone. A ServiceMonitor elsewhere naming a Secret, for basic auth, a bearer token or TLS, needs the operator granted that namespace's; none does. |
| Alloy | nowhere | It reads pods and nothing else. A component reading more, such as `remote.kubernetes.secret`, needs its rule in `monitoring/aks.yaml`. |
| External Secrets' certificate controller | `external-secrets`, one Secret | Nothing: it reads its webhook's certificate by name. |
| The job `hydra-client-chug-events`, in `ory` | `chug`, one Secret | Nothing: it reads `chug-events-key`, which it makes, by name. |
| The job `kratos-test-people`, in `ory` | `chug`, one Secret | Nothing: it reads `chug-test-people`, which it makes, by name. |

Traefik's, the operator's and the certificate controller's charts have no
setting that narrows their ClusterRoles but for one that breaks them, so each
release patches Secrets out of its chart's ClusterRole after rendering, and
a Role or RoleBinding beside it grants back what it needs. Each patch tests
that the rule it changes is the one meant, so a chart release that moves it
fails to render rather than narrowing another rule.

Some readers stay cluster-wide, and the list says so of each:

- **External Secrets Operator**, which writes every Secret the vault maps,
  into each namespace a ClusterExternalSecret selects.
- **cilium-operator**, which AKS installs and manages as the network data
  plane; its RBAC is not ours to change.
- **Flux**, whose kustomize-controller and helm-controller are cluster-admin
  because they apply every layer, Secrets and roles included, and whose
  install, gtr's, binds every controller to one ClusterRole.
- **Kubernetes' own** controllers that read every kind: the garbage
  collector, the namespace controller and the quota controller.
- **Tekton**, whose controller and resolvers read a run's Secrets in its
  namespace, and whose webhook reads its certificate in `tekton-pipelines`,
  as its release binds them; `build-system` vendors it unchanged.
- **AKS's own**, which AKS creates, binds and reconciles, each marked
  `"installedBy": "AKS"` in the list. `aks-secrets` refuses a layer that
  would take on that binding's reach: one that creates or binds one of
  them, runs a pod as one or asks for its token, or names one in a chart's
  values in its namespace (a chart's render is not read, so its values are
  searched instead):
  - `aks-support`, the Microsoft Support identity, used only during a
    support request, with just-in-time access and the customer's consent.
    Its role is cluster-admin in effect.
  - `clusterAdmin` and `clusterUser`, the local accounts, bound to
    cluster-admin. With local accounts disabled (`infra/azure/aks.tf`) AKS
    issues no credential for either; a subscription Owner can turn them
    back on, which the activity log records.
  - `kube-system/persistent-volume-binder`, Kubernetes' volume controller,
    which an AKS role lets get and create every Secret.
  - `kube-system/azure-cloud-provider`, bound to get every Secret, though
    the ServiceAccount does not exist: the cloud provider runs in AKS's
    control plane.

  The Azure Files CSI driver is off (`infra/azure/aks.tf`): its node
  plugin, on every node, could read every Secret.

What the listing cannot show is Azure RBAC, which is where a person is given
this cluster, and the roads to a Secret other than reading it: creating a pod
that mounts it, impersonating a reader, or binding a role.

### GitHub App tokens

gtr's host mints four installation tokens from root-only key files
([GitHub App credentials](#github-app-credentials)). Here the
`github-app-token-minter` layer mints the same four in the cluster, each with
the host's App, installation, repository, permissions and Secret name, under
the key `token`, and the label `chuggy.dev/managed-by=github-app-token`. One
namespace differs: chuggy's publish steps run in `chuggy-publish`, apart from
every build in `chuggy-build`, and the release tokens go there.

| Secret | Namespace | App key | Repository | Permissions |
|---|---|---|---|---|
| `chuggy-contract-publish-token` | `chuggy-publish` | `chuggy-github-app-portal-private-key` | `chuggy` | `contents: write` |
| `chuggy-runner-release-token-chuggy-linux` | `chuggy-publish` | `chuggy-github-app-portal-private-key` | `chuggy-linux` | `contents: write` |
| `chuggy-runner-release-token-chuggy-darwin` | `chuggy-publish` | `chuggy-github-app-portal-private-key` | `chuggy-darwin` | `contents: write` |
| `chuggy-admit-token` | `chuggy-admit` | `chuggy-github-app-admit-private-key` | `chuggy-fabric` | `contents: write`, `pull_requests: write` |

Nothing goes into `chuggy-build`. The list is
`cluster/aks/github-app-token-minter/tokens.json`, and `tests/aks-github-app-tokens.py`
holds it, this table, the minter's rights and its policy to the host's
entries, which the gtr checks hold to the pods that mount them.

**The minter.** One Deployment, `minter` in `github-app-token-minter`,
running as the service account `minter`, which Terraform federates with the
identity whose client ID is `TOKEN_MINTER_CLIENT_ID`. At each refresh it reads
the two App keys from the Key Vault, `chuggy-github-app-portal-private-key` and
`chuggy-github-app-admit-private-key`, and holds them only in memory: openssl
signs the App's JWT from a pipe. A token lives an hour, GitHub's choice; each
is written again every 30 minutes, as the host's timer does, and one that
failed is tried again after two minutes. `chuggy-publish` and `chuggy-admit`
come with the build system, not with this layer: until a namespace exists, the
minter tries a dry run of its write every two minutes, mints nothing for it and
stays up. `kubectl -n github-app-token-minter logs deploy/minter` says what
each round did, one JSON line a token; no line carries a token.

**Its rights.** A Role in `chuggy-publish` or `chuggy-admit` would fail this
layer while they do not exist, so the minter holds a ClusterRole:
`create` on Secrets, and `patch` on the four names. It cannot get, list or
watch any Secret. RBAC cannot narrow `create` by name, nor by namespace without
a Role there, so alone it would reach every namespace, and a service account's
token Secret among them, which the cluster fills with that account's token. The
ValidatingAdmissionPolicy `github-app-token-minter-writes-its-tokens` takes
that back: a write of the minter's is refused unless it is one of the four
Secrets in its namespace, Opaque, carrying `token` alone and the label, and an
update is refused unless the Secret already carries the label, so a Secret made
by hand is never replaced, as the host refuses to. The test refuses the role
without the policy.

**Its keys.** The minter's identity reads those two Key Vault secrets and no
other. The admit key goes into no Secret, as gtr's host copies it into none:
`tests/aks-secrets.py` refuses a mapping of it, External Secrets' identity
reads only what `cluster/aks/secrets/` maps (`external_secrets_reads`), and no
namespace role may create an ExternalSecret. The portal key is also mapped,
into `chuggy-github-app-portal` in `chuggy`, for the control plane, as gtr's
`chuggy` holds a copy. Terraform grants the minter's identity Key Vault
Secrets User on each key in `token_minter_reads` (`infra/azure/identities.tf`)
and on nothing else; a grant made by hand would stop Terraform making the
same one. The admit key in the vault is the one gtr's host signs with,
`/var/lib/chuggy/secrets/github-app/chuggy-admit.pem`. A new key, generated
on the App, goes into both, never printed; the vault's from where it was
downloaded, from an operator's address:

    az keyvault secret set --vault-name chuggy-production-kv \
      --name chuggy-github-app-admit-private-key --file chuggy-admit.pem --output none

The old key is deleted from the App only once both hold the new one: until
then the minter, which reads the key each round, or gtr's host fails to mint.

**What a compromise reaches, against gtr.** Whoever may create a pod or a
TaskRun in a namespace may mount any Secret there, so a namespace is as much as
its most exposed pod.

| Compromised | On AKS | On gtr |
|---|---|---|
| the minter, or `github-app-token-minter` | both App keys: whatever the portal App and the admit App may do where they are installed, `main` included where the rulesets admit the portal App; and the four Secrets, written | root on the host, which holds every App key, the worker's too, and the cluster |
| a build pod, or `chuggy-build` | no App key and no token; `chuggy-hosting-source` and `identity-source`, read-only deploy keys on chuggy-ai/chuggy-hosting and chuggy-ai/identity, a read of each of two repositories | the three release tokens: `contents: write` on kasofsk/chuggy, chuggy-linux and chuggy-darwin, an hour at a time, for as long as the hold lasts |
| the orchestrator's build pod, or `chug-build` | no App key and no token; `chug-source`, a read-only deploy key on chuggy-ai/chuggy, a read of one repository; and a push to the shared registry under `chug/`, and nowhere else | not a namespace there |
| a publish pod, or `chuggy-publish` | the three release tokens, as gtr's `chuggy-build` | not a namespace there: its steps run in `chuggy-build` |
| an admission pod, or `chuggy-admit` | `chuggy-admit-token`: contents and pull requests on gdoteof/chuggy-fabric, which the ruleset keeps off `main` but through a merged pull request | the same |
| `chuggy` | the portal and worker App keys | the same |
| `external-secrets` | every secret the mapping names, the portal key among them, and not the admit key | not a namespace there |

So a build no longer reaches a release token, and the minter reaches the App
keys without reaching the cluster. Nobody but a cluster administrator and Flux
may create a pod in `github-app-token-minter`; Azure's "Azure Kubernetes
Service RBAC Admin", held on that namespace, would be both keys, as
[on the mapping's namespaces](#secrets-from-the-key-vault).

### What differs from k3s

- **Images.** `registry.chuggy.internal` is resolved by k3s's `registries.yaml`
  mirror to the registry in the cluster, which AKS has neither of.
  `components/registry` names each such image under
  `${REGISTRY_LOGIN_SERVER}` at the same digest, so the same digest has to be
  in the Container Registry; its kubelet identity's pull right is Terraform's.
  It rewrites image fields only: the worker images the scheduler names in a
  string, under `cluster/chuggy/`, are that layer's to move.
- **Storage.** `components/azure-disk` moves `local-path` claims to AKS's
  `managed-csi`, and `components/azure-disk-retained` moves `chuggy-retained`
  claims to `managed-csi-retain`, which `platform` declares because no class
  AKS provides keeps the disk after its claim, and drops gtr's static volumes.
  Each refuses to render a claim on the other class. Both are LRS disks, made
  in the zone of the first pod that mounts one, and **every pod mounting one is
  held to that zone from then on**: the VM registry (`registry` in
  `chuggy-vm-registry`). The migration Job's dump is not run here.
  `chuggy-artifacts` is `ReadWriteOnce` on `managed-csi-zrs-retain`, which
  `platform` declares too, and mounted by the api, the ticket service, the
  finalizer and the worker plane, so a disk holds all four **to one node**,
  not one zone ([chuggy on AKS](#chuggy-on-aks)).
  The Container Registry replaces `chuggy-registry`'s claim and Azure's
  Postgres the StatefulSet's.
- **Zone-redundant disks.** `platform` also declares `managed-csi-zrs`, a
  StandardSSD_ZRS disk any zone can attach, bound where its first pod is
  scheduled. Ory, monitoring, Headlamp, chug.gy, Track Record and the git
  service claim on it alone, so their pods are not held to a zone;
  `components/azure-disk-zrs` moves gtr's `local-path` claims there, and
  `aks-entry-point` refuses a claim of theirs on another class, a chart's
  values included.
- **Traefik.** `platform` installs it as k3s does: released as `traefik` into
  `kube-system`, with the default IngressClass `traefik`, so the Ingresses
  and the NetworkPolicies admitting Traefik read as they do on gtr. Unlike
  gtr's, it reads Secrets and routes Ingresses only in the namespaces
  [Who reads Secrets](#who-reads-secrets) lists.
- **servicelb.** Nothing replaces it. AKS gives a `LoadBalancer` Service an
  Azure load balancer, and nothing here asks for one: Traefik's Service is
  `ClusterIP`, and everything comes in through the tunnel.
- **local-path.** As Storage above. `managed-csi` is AKS's.
- **cloudflared.** gtr runs it as a NixOS service. `tunnel` runs two
  connectors, one per tunnel, as a tunnel proxies only its own Cloudflare
  account's DNS records: `cloudflared` holds the second account's
  `chuggy-production`, for the vteng.io names, and `cloudflared-company` the
  company account's, for chug.gy, which moved there on 2026-12-18. Each runs two
  replicas that may not share a node, with a disruption budget keeping one,
  and the two pods differ only in their label and their token's Secret. Both
  read the one set of routes, `cluster/aks/tunnel/config.yaml`, enumerated as
  `chuggy.tunnel.hostnames` is. It routes the ten chug.gy hosts
  [chuggy on AKS](#chuggy-on-aks) lists, `oidc.chug.gy` at two paths alone
  ([The job identity issuer](#the-job-identity-issuer)), and the four
  [gtr's services on AKS](#gtrs-services-on-aks) lists. Of gtr's names, it
  routes only those the cutover keeps serving, and `auth.vteng.io`'s token
  endpoint alone (`cutover/hosts.py`, `SERVED` and `SERVED_PATHS`), each sent
  as its chug.gy name. `aks-entry-point` refuses a host there that no layer's
  Ingress names, but those, and one an Ingress names that it does not route.
- **Secrets.** gtr's come from the host, through `chuggy-secrets-sync`, and
  from an operator's `kubectl create secret`. Here every one comes from the
  Key Vault, as the mapping lists, but the GitHub App tokens, which the
  minter mints, and the orchestrator's key for the identity service's events,
  which a job in `ory` makes ([chuggy on AKS](#chuggy-on-aks)).
- **The durable node.** Manifests pin what must not evaporate to
  `chuggy.dev/durable=true`. On AKS every core node is durable, and carries
  that label once the core pool's `node_labels` say so.

- **Ory.** `ory` is an overlay naming gtr's files under `cluster/apps/`, which
  Flux builds as kustomize does with `--load-restrictor LoadRestrictionsNone`,
  so its generated configuration is gtr's to the byte, but for the welcome page
  and the mapper of Google, which gtr does not offer. Its four servers,
  Hydra, Kratos, Keto and the UI, run two replicas one per zone, each with a
  disruption budget keeping one, and read the Azure server, PostgreSQL 16 or
  later, over TLS; every pod there but the one that keeps
  [the orchestrator's key](#chuggy-on-aks) runs as the service account
  `default`, which mounts no token. Their databases are made in `postgres-setup`, below.
  Kratos's registration hook calls `chuggy-access-plane` in `chuggy`, so a
  registration fails until a release is applied. Its hosts are chug.gy's,
  set by environment over gtr's files.
  Kratos's courier, which gtr does not run, is one Deployment of one replica,
  replaced by Recreate, that sends the verification codes Kratos queues
  through the company Cloudflare account's relay as `no-reply@mail.chug.gy`;
  of Ory's pods it alone holds the relay's token, which [the identity
  service](#the-identity-service) mails invitations by too.
  Traefik limits `id.chug.gy/self-service/verification` to ten requests an
  hour, and `/self-service/login` and `/self-service/registration` to sixty
  each, from each address Cloudflare names in `Cf-Connecting-Ip`, counted by
  each of its two replicas apart; nothing limits mail to one recipient from
  many addresses. A provider's callback is not limited.
  Signing up without an invite is built there and off
  ([Opening sign-up](#opening-sign-up)).
- **Database setup.** Every Job that makes a database or a role on the Azure
  server runs in `postgres-setup`, chuggy's included, a
  Job and a script each, because it runs as the administrator and that
  namespace is the one the administrator's password is written into. Nothing
  else runs there: its NetworkPolicy admits no ingress and egress only to DNS
  and to port 5432 outside the cluster, and its service account mounts no
  token. The Job `ory-database` makes Hydra's, Kratos's and Keto's databases
  and their two roles each as `cluster/apps/ory-namespace.yaml` describes,
  and `postgres_backup`, the role the backup dumps as; `spicedb-database`
  makes SpiceDB's and its three roles ([SpiceDB](#spicedb)); `identity-database`
  makes the identity service's, `identity`, with its owner and its app login
  ([The identity service](#the-identity-service)). The administrator is
  no superuser on Azure, and a new database's `public` schema is
  `azure_pg_admin`'s: `cluster/aks/postgres-setup/ory.sql` says what that
  changes, and fails the Job when a grant on `public` granted nothing. Every
  script can run again. A Job's pod template cannot change, so each script is
  a ConfigMap named for its content: an edit to it is a new template, which
  the layer's `force` applies by deleting the Job and creating it again, and
  the Job runs again. To run one again without an edit, as after a password
  changes in the vault, delete it, and the layer makes it again within five
  minutes. `tests/postgres-setup.py` holds the namespace to this and runs
  the script twice against a local PostgreSQL that answers as Azure's does.
- **Monitoring.** `monitoring` is gtr's three releases, with Alertmanager,
  which routes [the orchestrator's alerts](#the-orchestrator-at-chugchuggy) to
  Discord and every other to no receiver yet. Prometheus, Alertmanager and
  Loki run two replicas one per zone. Grafana runs one: its database is SQLite on a
  `ReadWriteOnce` disk. Loki keeps its chunks and index in the Blob container
  `loki`, writing as the identity Terraform federates with the service account
  `loki` in `monitoring`, whose client ID is `LOKI_CLIENT_ID`; each pod's disk
  holds only its write-ahead log. Alloy runs on every node, the build pools'
  under their taint too.
- **Log retention.** 90 days, against gtr's 15, so a log is still there as
  audit evidence a quarter on. What it costs is the Blob it fills, $0.023 a
  GB-month for Hot ZRS in centralus (Azure's retail price list, 2026-12-11). gtr
  sized Loki's disk at 20Gi for 15 days, at most 1.33 GiB of stored chunks a
  day; at that rate 90 days hold 120 GiB, about **$0.10 a day**, $3 a month,
  before transactions. That is a bound read off gtr's sizing, not a
  measurement: the container's size after a month is.
- **Headlamp.** `headlamp` is gtr's, with two replicas one per zone and a
  Traefik cookie holding each browser to one, since a pod keeps a sign-in's
  state and refresh token in memory. The API server checks the person's
  id_token through an AKS JWT authenticator, an Azure resource (Bootstrap
  below), and AKS names every user it maps `aks:jwt:...`, so the binding names
  gtr's users `aks:jwt:chuggy:<id>`.
- **Arm.** Every image these three layers run, the charts' included, has a
  `linux/arm64` variant in its index, checked against each registry on
  2026-12-11.
- **Requests and limits** for Ory, monitoring and Headlamp are what
  gdoteof/chuggy-fabric#614 measured on gtr; Alertmanager's are not measured.
  Loki's, Grafana's and Alloy's requests are the exception: what each uses
  most days on gtr and a margin, with its peaks left to its limit
  (`cluster/aks/monitoring/aks.yaml` gives the figures), so that the core
  pool's small nodes have room for chuggy ([chuggy on AKS](#chuggy-on-aks),
  "Priority").

Each is public once its chug.gy host's DNS routes to this tunnel
([chuggy on AKS](#chuggy-on-aks)).

A layer that reuses a directory of gtr's is an overlay of it
with the components it needs, as `tests/aks-entry-point.py` tries them over
`cluster/track-record`, `cluster/chug-gy`, `cluster/headlamp` and
`cluster/apps`. Images built for `amd64` alone, as gtr builds Track Record's,
chug.gy's and chuggy's, do not run on the core pool's Arm nodes; the build
system below builds each of them for both platforms.

### gtr's services on AKS

Four of gtr's services have a layer here each, on chug.gy hostnames, beside
gtr's, which are unchanged. Moving them is the cutover's.

| Layer | Host | Image | Data |
|---|---|---|---|
| `chug-gy` | `chug.gy`, `www.chug.gy` | gtr's digests of `chug-gy/web` and `chug-gy/docs` | `chug-gy-data`: `requests.jsonl`, `events.db` |
| `track-record` | `track-record.chug.gy` | gtr's digest of `track-record/server` | `track-record-data`: `track-record.db` |
| `sirdocalot` | `sirdocalot.chug.gy` | `sirdocalot/server`, tagged with its commit | the database `sirdocalot` on the Azure server |
| `chuggy-git` | none; `git.chuggy-git.svc.cluster.local.` | `chuggy-git/server`, tagged with the fabric commit it is built from | `git-repos`: the repositories |

Every claim is on `managed-csi-zrs`. `chug-gy` and `track-record` are
overlays of gtr's directories, through `components/registry` and
`components/azure-disk-zrs`; Track Record's layer also carries its
ServiceMonitor and dashboard from `cluster/apps/`, which `monitoring` leaves
to it. The core nodes are arm64, so gtr's files name digests built here for
both platforms, and copied into gtr's registry so that gtr runs the same
ones. A build on gtr is amd64 alone: until the switch resumes this cluster's
`chug-gy-admit`, a new build of the site on gtr is admitted by gtr's, which
moves both of the site's images back to amd64
(`cluster/aks/chug-gy/kustomization.yaml` says why it does not otherwise).
Track Record's is built by hand ([The build system](#the-build-system)). sirdocalot's own `deploy/` names an image no
registry holds and gtr's host, so `cluster/aks/sirdocalot/` is AKS's own; its
image is built by hand from `runs/build-sirdocalot-run.yaml`, and its tag is
the commit, which a publish writes once and does not move. Its database and
role, `sirdocalot_owner`, are made by `sirdocalot-database` in
`postgres-setup`; its data on gtr moves at the cutover with the other five
databases (`cutover/postgres.sh`).

**The git service** is kasofsk/chuggy's `deploy/rig/git/bootstrap` without
its Ingress and without `rig`. That Flux loop in gtr's `chuggy-git` applies
one ConfigMap, `rig-state`, which nothing reads, so it is not needed; the
finalizer's push to `rig.git` needs the repository, which is here. Its
NetworkPolicy admits the work and session pods of `chuggy-work` and the
finalizer, the pods gtr's `chuggy-workers`, `chuggy-sessions` and
`chuggy-finalizer-egress` let out to it, on 8080. It serves what gtr's does,
smart-HTTP `git http-backend` behind nginx, a push checked against `writers`
and everything else against `readers`, but not from gtr's image, which is
amd64 alone and runs as root: the one amd64 pool, `workeramd64`, holds code
agents wrote, alone, and scales to none between runs, which a standing pod
would prevent. Its image is `cluster/aks/chuggy-git/Dockerfile`, Alpine by
digest with nginx, fcgiwrap and git, built for both platforms by hand from
`runs/build-chuggy-git-run.yaml` and tagged with the fabric commit it is
built from, which the Deployment names. So it runs on the core pool, as
65532, and its namespace enforces `restricted`; nothing `aks-entry-point`
lets it carry places it on the workers' pool.

**What the operator builds first.** Until AKS's first builds, the four
layers, like chuggy's release, name images the Container Registry does not
hold yet, and their pods wait on their pulls; that is expected, not a
failure. After this lands the operator, in ticket
1183, builds and publishes ([The build system](#the-build-system)), in this
order: chuggy's release; chug.gy's site, by resuming `chug-gy-admit`, which
writes its two-platform digest into gtr's file; Track Record, from
`runs/build-track-record-run.yaml`, whose digest is written likewise;
sirdocalot, from `runs/build-sirdocalot-run.yaml`; and the git service, from
`runs/build-chuggy-git-run.yaml` at the commit `cluster/aks/chuggy-git/git.yaml`
names. Each pod starts once its image is there.

**DNS.** Each host is public through the company account's chug.gy zone
and its tunnel (`cloudflared-company`), and `cluster/aks/tunnel/config.yaml`
already names all four. Each is a proxied CNAME to `<uuid>.cfargotunnel.com`,
by the tunnel's UUID (as [Ingress](#ingress) says why), the apex's
flattened. `cutover/cloudflare.py switch` made their records at the cutover,
in the second account, before chug.gy moved on 2026-12-18. The first two move from
gtr's tunnel; the other two are new names, which replace
`track-record.vteng.io` and `sirdocalot.vteng.io`. Those two old names are
served here too, until their callers move (`cutover/hosts.py`, `SERVED`).

**Secrets.** `cutover/secrets.sh` loads each of these, with the rest the
moved data needs, from gtr's Secret of the same name and key, never printing
one (`cutover/README.md`, "Data: secrets"). By hand it is:

    kubectl --context gtr -n <namespace> get secret <Secret> -o jsonpath='{.data.<key>}' |
      base64 -d |
      az keyvault secret set --vault-name chuggy-production-kv \
        --name <Key Vault secret> --file /dev/stdin --output none

| Key Vault secret | From gtr's |
|---|---|
| `chug-gy-admin-token` | `chug-gy/chug-gy-admin`, `token` |
| `track-record-chuggy-token` | `chuggy-work/track-record-chuggy`, `token` |
| `track-record-chuggy-runners-token` | `chuggy/track-record-chuggy-runners`, `token` |
| `sirdocalot-agent-key` | `sirdocalot/sirdocalot`, `agent-key` |
| `git-credentials-readers` | `chuggy-git/git-credentials`, `readers` |
| `git-credentials-writers` | `chuggy-git/git-credentials`, `writers` |
| `chuggy-git-worker-password` | `chuggy-work/chuggy-git-worker`, `password` |
| `claude-code-oauth-token` | `chuggy-work/claude-code`, `oauth-token` |
| `anthropic-api-api-key` | `chuggy-work/anthropic-api`, `api-key` |
| `chuggy-finalizer-credentials-rig-git` | `chuggy/chuggy-finalizer-credentials`, `rig-git` |

`sirdocalot-password` is new, from `openssl rand -hex 32` straight into the
vault. A Track Record token is a row of its database, so the two copied
tokens hold once that database is copied.

**Data.** Each claim is made empty, and its files are copied in once, at the
cutover, with the server stopped on both clusters so nothing writes them.
`cutover/claims.sh` does the steps below and compares every file by sha256
(`cutover/README.md`, "Data: volumes"). The
chug.gy and Track Record images have no shell, so a pod of its own mounts each
claim, as 65532, the user each of the three servers runs as on AKS, so the
files it writes there are that user's; `<context>` is each cluster's. On gtr
the git service's repositories are root's, and readable by any user as git
writes them; a `tar` that reports a file it cannot read is not a complete
copy:

    # on gtr and on AKS, for chug-gy/chug-gy-data, track-record/track-record-data
    # and chuggy-git/git-repos:
    flux --context <context> suspend kustomization <layer>   # not gtr's chuggy-git: no layer has it
    kubectl --context <context> -n <namespace> scale deployment <deployment> --replicas=0
    kubectl --context <context> -n <namespace> run claim-copy --restart=Never --image=busybox:1.37 \
      --overrides='{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":65532,"runAsGroup":65532,
        "fsGroup":65532,"seccompProfile":{"type":"RuntimeDefault"}},"containers":[{"name":"claim-copy","image":"busybox:1.37",
        "command":["sleep","3600"],"securityContext":{"allowPrivilegeEscalation":false,
        "capabilities":{"drop":["ALL"]}},"volumeMounts":[{"name":"claim","mountPath":"/claim"}]}],
        "volumes":[{"name":"claim","persistentVolumeClaim":{"claimName":"<claim>"}}]}}'
    kubectl --context <context> -n <namespace> wait --for=condition=Ready pod/claim-copy

    # then once each:
    kubectl --context gtr -n <namespace> exec claim-copy -- tar -C /claim -cf - . |
      kubectl --context aks -n <namespace> exec -i claim-copy -- tar -C /claim -xf -
    kubectl --context aks -n <namespace> delete pod claim-copy
    flux --context aks resume kustomization <layer>

gtr's server stays stopped: from then on AKS's copy is the one written.

**What names `track-record.vteng.io`**, and changes to `track-record.chug.gy`
at the cutover:

- here, `cluster/track-record/track-record.yaml`'s Ingress and header, and
  `chuggy.tunnel.hostnames` in `hosts/gtr/default.nix`;
- kasofsk/chuggy's `.chug/tasks/ci.sh`, the default of `TRACK_RECORD_URL`, and
  the cases in `.chug/tasks/ci.test.sh` that expect it;
- kasofsk/chuggy-common's `.chug/tasks/ci.sh` and `ci.test.sh`, likewise.

The work pods' environment, `CHUG_SCHEDULER_WORKER_ENVIRONMENT` in
`cluster/chuggy/chuggy-scheduler.yaml`, sets only `TRACK_RECORD_TOKEN_FILE`,
and so reaches whatever host `ci.sh`'s default names; it needs no change for
the host, and `TRACK_RECORD_URL` set there would move it ahead of the
repositories. The tokens it and the worker plane mount are unchanged.

### The build system

`build-system` runs every build and publish gtr's `cluster/build-system` runs,
in three namespaces of its own, and pushes to the Container Registry at
`${REGISTRY_LOGIN_SERVER}`, which pods reach through its private endpoint.
Every build pulls Docker Hub's images through Google's public mirror,
`mirror.gcr.io`, as `cluster/aks/build-system/buildkitd.toml` says and why.
Each file's header argues its part; this is the whole.

**Two identities, one a namespace.** A build runs a commit's code, so it
cannot share a namespace with what publishes: whatever may create a pod in a
namespace may run it as any service account there.

| Namespace and account | Identity | Pushes to |
|---|---|---|
| `chuggy-build/builder` | `BUILD_PUSH_CLIENT_ID` | `staging/` |
| `chuggy-publish/release-publisher` | `RELEASE_PUBLISH_CLIENT_ID` | `chuggy/api`, `chuggy/web`, `chuggy/release`, `chuggy/worker`, `chuggy/worker-runtime`, `chuggy/chat`, `chug-gy/web`, `chug-gy/docs`, `track-record/server`, `sirdocalot/server`, `chuggy-git/server`, `chuggy-hosting/api`, `identity/server` |

A trailing `/` is every repository under it. The publisher reads `staging/`
and pushes nothing there; the builder neither reads nor pushes anything else.
These rows are what Terraform grants each identity by repository, from
`infra/azure/registry-pushes.json` (`infra/azure/registry.tf`): the builder
writes `staging/`, and the publisher reads `staging/` and writes its row.
`tests/aks-build-system.py` holds every image a run writes to its identity's
row, and the rows apart. The orchestrator's own build writes `chug/` by a
grant of its own, apart from both and from this list ([The orchestrator at
chug.chug.gy](#the-orchestrator-at-chugchuggy)).

**How an image reaches a release repository.** A build, in `chuggy-build`,
pushes the commit's image to its staging repository, tagged with the commit.
A publish, in `chuggy-publish`, starts once that build has succeeded, reads
the staging tag itself, and copies the digest it names to the release
repository under the same tag; a release tag that is there at another digest
is refused. The publish never takes a digest a build reported.

**Why that digest is the commit's.** The staging tag is written by one step,
`index` (`image.sh`), which runs a script and image this repository pins and
no code of the commit's, in a run admission held to the address and commit
its Flux source holds. It is written once, and only when every half it lists
is an image of its own platform in that staging repository. No step that
runs a commit's code holds the registry credential: each Task names those
steps in `azure.workload.identity/skip-containers`, so the workload identity
webhook gives them no token, and none of them mounts the volume the
credential is written to. So a commit's code can put nothing under
`staging/`, and the step that can, writes the tag of the commit admission
allowed.

**Nothing a build can reach starts anything in `chuggy-publish`.** No service
account in `chuggy-build` mounts an API token or is bound to any role, and
the build pods' egress excludes the node's metadata service. The triggers run
in `chuggy-triggers`: `build-trigger` may create runs in `chuggy-build`, and
in `chuggy-apply`, where the `azure-apply` layer grants it and holds what it
creates (under "Applying `infra/azure` after a merge"), and `publish-trigger`, which reads of a run in `chuggy-build` only its
parameters, annotations and success, all of them admission's, is the only subject, with Tekton's
controller, that may create a pod or a run in `chuggy-publish`. What each
creates is held by admission to a run file under `runs/`.
`tests/aks-build-system.py` reads every binding the layer renders and
refuses any other.

**Two platforms, each built natively.** Every image is built for linux/amd64
and linux/arm64, because the core pool is Arm. A build runs a half on the
`buildamd64` pool and a half on `buildarm64`, both scaling from zero and
tainted `chuggy.dev/node-role=builder:NoSchedule`; neither emulates the
other, and the Mac takes no part. No cache is shared between builds
(`build.yaml`). A commit whose staging tag is already one image is refused,
not rebuilt (`image.sh`), so an image first built for one platform needs a
new commit to be built for two.

**Three rules a trigger line may add.** `run-trigger.sh` decides a line of
`runs/build-triggers` as gtr's `image-trigger.sh` does, unless the line sets
any of these; the `apply-azure` line sets all three.

- `NO_RETRY=true`: a failed run for the commit or the inputs the source holds
  is never started again, at any age, where otherwise it is retried after
  `RETRY_DELAY_SECONDS`. A run that applies something must not be repeated
  by a timer. Another commit or other inputs start a run as before; a person
  retries by deleting the failed run.
- `WAIT_FOR_LAYER=<Kustomization>`: nothing is started until that
  Kustomization in `flux-system` has `status.lastAppliedRevision` the
  revision the source holds, so a run never runs a new commit with the
  previous commit's Task and scripts. `build-trigger` is granted `get` on the
  Kustomization `azure-apply` alone (`triggers.yaml`), so a line that waits
  for another fails, and starts nothing.
- `NOT_ON=<day>[,<day>]...`: nothing is started on a day it names, Monday to
  Sunday as UTC has it, a retry included; a run already started runs on. A
  run a node's drain must not meet names the days its node may be drained.
  A value that is not days, spelled out and separated by commas, is refused.

`tests/run-trigger.py` runs the script as `triggers.sh` runs a line, with
each, with them together and with none.

**Secrets.** The `chuggy-report-build` mapping adds `chuggy-publish`, whose
report Task reads it as `chuggy-build`'s does; no other mapping adds a
namespace. The `chuggy-hosting-source` and `identity-source` mappings write
into `chuggy-build` alone, and each one's one reader is the `fetch` step of
its own copy of `build-half`, `build-half-chuggy-hosting` and
`build-half-identity`.
The minter writes the three release tokens into `chuggy-publish`
and `chuggy-admit-token` into `chuggy-admit`, and only the steps gtr mounts
them in mount them here.

**Cutover.** AKS runs all of this since chuggy moved (`cutover/README.md`,
"Switch"): one change set `suspend: false` on the two triggers and the two
admits, `worker-admit` and `chug-gy-admit`, and `suspend: true` on gtr's
eleven CronJobs in `cluster/build-system`. `tests/aks-build-system.py` holds
the two clusters opposite: these four agree, gtr's eleven agree, and exactly
one side runs, so no second cluster publishes every release twice. Before
the move, `cutover/trigger-once.sh` ran one line of a suspended trigger at a
time for AKS's first release; it refuses the publish lines `contract`,
`chuggy-linux` and `chuggy-darwin`, which would make a second GitHub release
of what gtr makes. Track Record is built by
hand, as on gtr: write its commit for `@track-record-commit@` in
`runs/build-track-record-run.yaml` and create it in `chuggy-build`; the
publish follows it. sirdocalot, which gtr does not build, is built the same
way from `runs/build-sirdocalot-run.yaml`, the git service from
`runs/build-chuggy-git-run.yaml`, at the fabric commit
`cluster/aks/chuggy-git/git.yaml` names, the Hosting API from
`runs/build-chuggy-hosting-run.yaml`, and the identity service from
`runs/build-identity-run.yaml`.

**Two private repositories, each fetched with its own key.**
chuggy-ai/chuggy-hosting and chuggy-ai/identity are private, and every other
build fetches with no credential (`fetch.sh`). So each is built by a copy of
`build-two-platform-image` whose halves are a copy of `build-half`, one pair
a repository: the Hosting API by `build-chuggy-hosting-image` and
`build-half-chuggy-hosting` (`build-chuggy-hosting.yaml`), the identity
service by `build-identity-image` and `build-half-identity`
(`build-identity.yaml`). Each key then reaches its repository's builds and no
other's, the other key-holding copy's included; one Task taking the Secret's
name as a parameter would let a run name either. The fetch is SSH on port
443, which the build pods' egress already allows, with a read-only deploy key
on that one repository, against GitHub's host keys pinned in its Secret and
never scanned at run time. Only a copy's `fetch` mounts its key; its
`build`, which runs the commit's Dockerfile, holds nothing.
`tests/aks-build-system.py` holds the copies to their originals, and each
key to its one step. No Flux source or trigger reads either repository,
since either would need a key in `flux-system`: a person starts each build,
and `publish-trigger` publishes it.

### The read-only registry front

Members' runners and chat hosts pull chuggy's worker and chat images from
outside the cluster, and the Container Registry is private to it.
`registry-public` is the front they pull through, on gtr's contract
(["Images, the registry, and the order things come up in"](#images-the-registry-and-the-order-things-come-up-in)):
`/v2` pulls only, of the repositories a runner or chat host is handed, every
request put to the pool plane's `/registry/authorize` first, whose refusal
and 401 challenge the client is answered with. Its Middleware and the
NetworkPolicy admitting Traefik alone are gtr's.

It is a Distribution in proxy mode over the Container Registry, reading as
the identity federated with `chuggy-registry/registry-public`
(`REGISTRY_FRONT_CLIENT_ID`), by the credential `acr-credential.sh` exchanges
the pod's token for. Distribution refuses a push to a proxy, and its
configuration is read-only besides. It caches what it pulls on an emptyDir
for a day. A worker image is pullable through it as soon as a publish has
written it to its release repository: the front fetches a digest on its
first pull, and no publish writes anything for it. A compromise of the front
reaches the repositories below, read-only, and what it has cached of them:
it holds no Secret and no Kubernetes credential.

| Namespace and account | Identity | Reads |
|---|---|---|
| `chuggy-registry/registry-public` | `REGISTRY_FRONT_CLIENT_ID` | `chuggy/chat`, `chuggy/worker`, `chuggy/worker-generic`, `chuggy/worker-runtime` |

The operator grants that identity Container Registry Repository Reader on
those four repositories and nothing else. They are every repository the
scheduler's and the pool plane's settings in `cluster/chuggy/` name, which
are what an assignment, its runtime or a chat host's image can be. The
Ingress routes `/v2/` and those four alone. No publish here writes
`chuggy/worker-generic`; every image of it the scheduler offers or a ticket
pins has to be copied into the registry before a runner handed one can pull it
(`cutover/images.py` reads the pins from the database).

Its host is `registry.chug.gy`, where gtr's front is
`chuggy-registry.vteng.io`, and `cluster/aks/tunnel/config.yaml` routes it;
it is public once its DNS routes to this tunnel. The pool plane it asks is
the `chuggy` layer's, and the pool plane hands members' runners this host
for their images, so every request fails until a release is applied
(["chuggy on AKS"](#chuggy-on-aks)).
`tests/aks-registry-public.py` holds the front to all of this, and runs the
credential helper.

### chuggy on AKS

chuggy's control plane runs here in three layers, in this order:

| Layer | Directory | Waits on |
|---|---|---|
| `chuggy-apps` | `cluster/aks/chuggy-apps/` | nothing |
| `chuggy-migrate` | `release/chuggy-migrate` of the release | `chuggy-apps`, `postgres-setup`, `spicedb-serve` |
| `chuggy` | `release/chuggy` of the release | `chuggy-migrate` |

`chuggy-apps` is what gtr's `apps` layer applies for chuggy beside the
release: the `chuggy` namespace, `chuggy-work` and the control plane's
NetworkPolicies (gtr's files), the `chuggy-artifacts` claim, the disruption
budgets, and the OCIRepository `chuggy-release`. It also holds the hosted
workers' admission policies, which are AKS's own. The other two are gtr's
layers read from that source, with what AKS changes written over the release
in `cluster/aks/flux/chuggy-migrate.yaml` and `cluster/aks/flux/chuggy.yaml`,
each of whose headers lists its changes. Nothing of a release is written in
git, here or in `cluster/chuggy-migrate` and `cluster/chuggy`, which stay
gtr's to the byte.

**No release, no artifact.** `chuggy-release` reads
`${REGISTRY_LOGIN_SERVER}/chuggy/release`, which AKS's own `publish-release`
writes (["The build system"](#the-build-system)), from kasofsk/chuggy
567f17bb7c5a3a10f7d1af7b05be95baad2001a5 or later. **Until the operator
publishes the first release there, the source holds no artifact, and
`chuggy-migrate` and `chuggy` report that and apply nothing.** Nothing else
waits on them. The release's own overlay names the two images under the
Container Registry, at their digests (`API_PULL` and `CONSOLE_PULL` in
`cluster/aks/build-system/publish.sh`); the two layers set no `images`,
because the kustomize-controller this cluster runs replaces the overlay's
entry of the same name whole, digest and all.

**The database** is the Azure server's, empty. The `chuggy-database` Job in
`postgres-setup` (`cluster/aks/postgres-setup/chuggy.sql`) makes every role
kasofsk/chuggy's roles file makes, with the memberships no migration can grant
itself, and the database `chuggy`. It gives its `public` schema to
`chuggy_owner` before granting anything on it, as `ory.sql` does, revokes
CONNECT from PUBLIC, and grants CONNECT to each login and to
`postgres_backup`. Each password is the vault's, through
`chuggy-postgres-credentials`, which is written into `postgres-setup` for that
reason alone. gtr's steps 1 and 4 of
["Before any of it runs"](#before-any-of-it-runs) are this Job; the migration
connects as `chuggy_owner` with `sslmode=require`, and gtr's dump before it
is not run here (the server's backups and
["Postgres backup"](#postgres-backup) stand in).

**Copies.** The pool plane, the console and the scheduler run two copies, one
in each of two zones, each with a disruption budget keeping one. The api, the
ticket service, the finalizer and the worker plane run one each: each mounts
`chuggy-artifacts`, a `ReadWriteOnce` disk on `managed-csi-zrs-retain`, which
any zone attaches and which outlives its claim, and **all four are required
onto one node**, because one disk attaches to one node. Nothing here is
`ReadWriteMany`. Artifacts in a Blob container, read and written by the four
as Loki writes its chunks, would let them spread over zones and run more than
one copy each; that is a change to kasofsk/chuggy's artifact store, not to
this repository.

**Priority.** The core pool ranks its pods in three classes above the default
of zero (`cluster/aks/platform/priority.yaml`):

| Class | Value | Carried by |
|---|---|---|
| `chuggy-durable` | 1000000 | the api, the ticket service, the finalizer and the worker plane |
| `chuggy-serving` | 100000 | every other Deployment of the `chuggy` layer, Ory's and the door |
| `chuggy-logs` | 100000, preempting nothing | Alloy |

Every other pod the layers run keeps zero: monitoring but Alloy, Headlamp,
the tunnel, the registry front, the build system and every Job. Where a node
has no room for a pod of a preempting class, the scheduler preempts
lower-ranked pods there rather than leave it Pending, the lowest-ranked and
most recently started first, a disruption budget permitting. The four rank
highest because once one of them runs the other three can go to no other
node, and because they hold chuggy's state here, the artifacts disk, as
`chuggy-durable` (gtr's class, `cluster/apps/priority-classes.yaml`) marks
PostgreSQL and the registries on gtr. They preempt a serving pod only when
nothing ranked zero on the node is enough. Alloy preempts nothing, so it
never takes a worker's place on the worker or build pools, and the serving
pods cannot preempt it, so a node's logs are not held up for them.

A preempted pod is placed again where there is room, its zone-redundant disk
with it, within its own constraints: Prometheus, Alertmanager and Loki only
in a zone their other replica is not in, and a DaemonSet's pod only on its
node. Meanwhile Prometheus's and Alertmanager's other replica serves alone,
Loki's takes the streams once the preempted one has left its ring, and
Grafana, of which there is one, is down. One that fits nowhere has the core
pool's autoscaler add a node. Under memory pressure the kubelet evicts first
the pods using more than they requested, whatever their class, and only then
by rank.

**Hosted workers** run on the worker pool, `workeramd64`
(`infra/azure/workers.tf`). A worker runs code an agent wrote, so the pool's
nodes are tainted `chuggy.dev/node-role=worker:NoSchedule`. Only worker and
session pods tolerate the taint. On such a node, a worker shares the node
only with other workers and session pods, and with node DaemonSets, which
tolerate every taint with a toleration that names no key.
`CHUG_SCHEDULER_WORKER_NODE_SELECTOR` is `{"chuggy.dev/node-role":"worker"}`.
The scheduler has no toleration setting, so `cluster/aks/chuggy-apps/workers.yaml`
does the rest at admission:

- A MutatingAdmissionPolicy acts on pods the scheduler's account,
  `system:serviceaccount:chuggy:chuggy-scheduler`, creates in `chuggy-work`,
  and on no other pods. It appends the pool's toleration to whatever
  tolerations the pod carries, unless an equal one is already there. It also
  rewrites `registry.chuggy.internal/` to `${REGISTRY_LOGIN_SERVER}/` in every
  container's, init container's and ephemeral container's image. The
  repository and digest are left as they are.
- A ValidatingAdmissionPolicy refuses a toleration of
  `chuggy.dev/node-role=worker` (by `worker` or by `Exists` on the key)
  anywhere else. It refuses a pod outside `chuggy-work` that carries it, and
  a pod in `chuggy-work` that carries it unless the scheduler created it. It
  refuses a pod update that adds it. It refuses a Deployment, StatefulSet,
  DaemonSet, Job or CronJob whose pod template carries it, in any namespace,
  because their controllers create pods as themselves. It exempts nothing.
  Nothing AKS runs names the key, and AKS's DaemonSets tolerate every taint
  with an empty-key toleration, which the policy does not refuse.

**A node comes up for a pending worker** because the pool scales from none. A
worker pod that fits no node stays Pending. The cluster autoscaler reads its
selector and the toleration the policy added, sees that a `workeramd64` node
would take it, and adds one. The autoscaler takes the node away again once no
worker is left on it.

**The images a worker can be handed must be in the Container Registry**,
under the same repository and digest as on gtr. The scheduler's image settings
(`CHUG_SCHEDULER_OFFERED_IMAGES` and the others) are gtr's and name
`registry.chuggy.internal/`, which AKS's nodes do not resolve. Worker
admissions rewrite those values, so renaming them in the files would go
stale. The pods are rewritten instead. The cutover copies the images in use
into the registry, and AKS's publish writes the later ones there. A digest
missing from the registry leaves its worker unable to pull.

**Hostnames.** Everything public here is on chug.gy, through this cluster's
tunnel (`cluster/aks/tunnel/config.yaml`), and `aks-entry-point` holds the
tunnel's routes equal to the hosts the Ingresses name, beside the vteng.io
names and paths the cutover keeps serving (`cutover/hosts.py`):

| Host | Serves | gtr's |
|---|---|---|
| `app.chug.gy` | the console and the API | `chuggy.vteng.io` |
| `mcp.chug.gy` | the tool server | `mcp.vteng.io` |
| `pool.chug.gy` | the pool plane | `chuggy-pool.vteng.io` |
| `worker.chug.gy` | the worker plane | `chuggy-worker.vteng.io` |
| `registry.chug.gy` | the read-only registry front | `chuggy-registry.vteng.io` |
| `id.chug.gy` | Kratos and Ory's UI | `id.vteng.io` |
| `auth.chug.gy` | Hydra, the issuer | `auth.vteng.io` |
| `grafana.chug.gy` | Grafana | `grafana.vteng.io` |
| `headlamp.chug.gy` | Headlamp | `headlamp.vteng.io` |
| `oidc.chug.gy` | the job identity issuer's two documents, the worker plane's ([The job identity issuer](#the-job-identity-issuer)) | none |

The API's audience is `https://app.chug.gy/api` and the tool server's
`https://mcp.chug.gy/mcp`. Kratos's session cookie is on `chug.gy`. Its
return URLs and CORS admit `app.chug.gy` and `chug.chug.gy`, so a page at either
can end the session; Hydra's CORS admits `app.chug.gy` alone. Ory's files are gtr's;
the hosts are environment overrides in `cluster/aks/ory/aks.yaml`, and
`aks-entry-point` holds every value naming a vteng.io host that gtr's
`hydra.yaml` and `kratos.yaml` give, a URL or the passkey's relying party, to
an override. Ory's UI's welcome page is a copy of gtr's
with the console's host (`cluster/aks/ory/ui/welcome.hbs`), and Kratos's second
provider, Google, is AKS's alone ([Signing in with GitHub](#signing-in-with-github)).

**DNS.** `cutover/cloudflare.py` wrote the ten and the site's `chug.gy` and
`www.chug.gy` by Cloudflare's API, all at the cutover but `oidc.chug.gy`,
which a later `switch` made. Since 2026-12-18 they are in the company
account's zone, each a proxied CNAME to that account's tunnel, by its UUID,
not its name (["Ingress"](#ingress) says why), and the script writes
vteng.io alone (`cutover/README.md`, "Switch").

**Hydra's clients**, but `chug`, are made on this cluster's Hydra, whose
database is new, by an operator, each secret going into the vault without
being printed (the `vault` function is [Bootstrap](#bootstrap)'s):

    hydra() { kubectl -n ory exec -i deploy/hydra -c hydra -- hydra "$@" \
      --endpoint http://127.0.0.1:4445; }
    hydra create oauth2-client --id chuggy-ui --name "chuggy console" \
      --token-endpoint-auth-method none \
      --grant-type authorization_code,refresh_token --response-type code \
      --scope openid,offline_access --skip-consent \
      --audience https://app.chug.gy/api \
      --redirect-uri https://app.chug.gy/auth/callback
    hydra create oauth2-client --id chuggy-grafana --name Grafana --format json \
      --grant-type authorization_code --response-type code \
      --scope openid,email --skip-consent \
      --redirect-uri https://grafana.chug.gy/login/generic_oauth |
      jq -r .client_secret | vault grafana-oauth-client-secret
    hydra create oauth2-client --id chuggy-headlamp --name Headlamp --format json \
      --grant-type authorization_code,refresh_token --response-type code \
      --scope openid,offline_access --skip-consent \
      --redirect-uri https://headlamp.chug.gy/oidc-callback |
      jq -r .client_secret | vault headlamp-oidc-oidc-client-secret
    hydra create oauth2-client --id chuggy-chug-gy --name chug.gy --format json \
      --grant-type authorization_code --response-type code \
      --scope openid --skip-consent \
      --redirect-uri https://chug.gy/admin/callback |
      jq -r .client_secret | vault chug-gy-oidc-client-secret
    hydra create oauth2-client --id chuggy-claude --name Claude \
      --token-endpoint-auth-method none \
      --grant-type authorization_code,refresh_token --response-type code \
      --scope offline_access \
      --audience https://mcp.chug.gy/mcp --audience https://app.chug.gy/api \
      --redirect-uri https://claude.ai/api/mcp/auth_callback

`chug`, the orchestrator's command line signing in through the door, is
declared and not made by hand: `cluster/aks/ory/chug-client.json` is the
client, and an edit there is how it changes. The CronJob `hydra-client-chug`
in `ory` puts it to Hydra's admin API every ten minutes, creating it where it
is missing and replacing it whole, under the same id, where it exists. It is
a CronJob because a client lives in Hydra's database: a Job that has finished
does not run again when that database is made anew or restored without the
client, and this puts it back. It calls the API and not the `hydra` command,
whose `create` fails on a client that exists and whose `update` fails on one
that does not. gtr has no client of that id. Hydra lets a loopback redirect
take any port but matches its path exactly, so the redirect is
`http://127.0.0.1/`, with its slash. It does not skip consent, because any
program on the person's computer can use a public client's id.
`tests/aks-hydra-client.py` holds every field.

`chug-events`, by whose token the orchestrator's server opens the identity
service's stream `/v1/events`, is declared too, in
`cluster/aks/ory/chug-events-client.json`, but for its key, which nobody
carries. The CronJob `hydra-client-chug-events` in `ory` makes a P-256 key
where there is none, keeps the private half in the Secret `chug-events-key` in
`chug`, as a JWK under `key.json`, and puts the client with the public half to
Hydra as `chug` is put, every ten minutes. It never replaces a key: one it
cannot read as what it writes, or any answer but the Secret or its absence,
fails the run. The private half is in that Secret and nowhere else, so to
rotate it, delete the Secret and run the job:

    kubectl -n chug delete secret chug-events-key
    kubectl -n ory create job --from=cronjob/hydra-client-chug-events chug-events-key-rotated

then restart what mounts the Secret, if it does not read the file again. From
that run on, Hydra refuses what the old key signs; an access token it had
already issued lasts out its fifteen minutes. The account the job runs as may
read that Secret and create Secrets in `chug`, which an admission policy holds
to that one (`cluster/aks/ory/chug-events-client.yaml`).
`tests/aks-hydra-events-client.py` holds the client and the rights, and runs
the script.

**Four test people** have accounts at Kratos and are nobody real:
`owner-one@test.invalid`, `member-one@test.invalid`, `owner-two@test.invalid`
and `nobody@test.invalid`. The orchestrator's smoke test signs in as them at
`https://id.chug.gy`, to try what an owner, a member and a stranger may do.
They are ordinary accounts, with a verified address, a password and nothing
else; what an owner or a member may reach is granted elsewhere. No address under
`.invalid` can receive mail, so mail to them goes nowhere. The CronJob
`kratos-test-people` in `ory` makes the accounts, and keeps their passwords in
the Secret `chug-test-people` in `chug`, whose one key `people.json` is a list
of the four, each its `email`, `password` and `id`, Kratos's identity id. A pod
in `chug` mounts it; an administrator tries it without printing a password by

    kubectl -n chug get secret chug-test-people -o jsonpath='{.data.people\.json}' |
      base64 -d | jq 'map(del(.password))'

Every ten minutes the job holds each account to the Secret and writes only what
differs. It never replaces the Secret, so to rotate the passwords, delete it and
run the job:

    kubectl -n chug delete secret chug-test-people
    kubectl -n ory create job --from=cronjob/kratos-test-people test-people-rotated

Each account gets a new password and keeps its id. A session begun with the old
password lasts until it expires. If an account was deleted, the job makes
another with the password the Secret holds, but Kratos gives it another id: the
job then fails, naming the person, until the Secret is deleted as above, and
whatever that person was granted is granted again to the new id. The account the
job runs as may read that Secret and create Secrets in `chug`, which an
admission policy holds to that one (`cluster/aks/ory/test-people.yaml`).
`tests/aks-test-people.py` holds the rights, and runs the script against Kratos
itself.

A machine's client is made with Hydra's admin API, `POST /admin/clients`, and
not the command, because `hydra create oauth2-client --file` ignores a
`client_id` in the file. Its `client_id` is the machine's id from the identity
service, its grant is `client_credentials`, and it authenticates by
`private_key_jwt` with ES256, registered with the machine's public key.

Each of those made by the commands above is gtr's client of the same id,
argued in ["Monitoring"](#monitoring) and the sections after it, with its
hosts moved.
Those are for a Hydra whose database is new. The cutover restores gtr's
database instead, whose clients `cutover/hydra-clients.py` moves to chug.gy,
and copies gtr's client secrets into the vault (`cutover/README.md`, "Data").
The site here names `https://auth.chug.gy` as its issuer
(`cluster/aks/chug-gy/kustomization.yaml`); gtr's keeps `auth.vteng.io`. Headlamp's issuer is
`https://auth.chug.gy`, so the AKS JWT authenticator in
[Bootstrap](#bootstrap) names that issuer.

**Secrets.** Four Secrets gtr's operator makes by hand are mapped from the
vault into `chuggy` ([the mapping](#secrets-from-the-key-vault)):
`chuggy-github-app-portal-client`, the Portal App's OAuth client secret;
`chuggy-recovery-epoch`; `chuggy-finalizer-credentials`; and
`track-record-chuggy-runners`. `chuggy-finalizer-credentials`' `rig-git` is
the `operator` writer's password for `rig.git` on the git service
([gtr's services on AKS](#gtrs-services-on-aks)). The last three, and the
git service's, are already in `infra/azure/identities.tf`'s list for External
Secrets; after the Portal App's client secret and the recovery epoch are
loaded, the operator adds their names there, as that file says a name is
added after its value.

**The first release**, in this order, because nothing here can enforce it.
At the cutover, steps 4 and 5 are not run: gtr's epoch comes with its
database and its vault value, and the artifacts by `cutover/claims.sh`
(`cutover/README.md`).

1. Load every `chuggy-*` value the mapping lists, and see `chuggy-database`
   complete in `postgres-setup`.
2. Suspend the `chuggy` layer, so the four do not start on an empty disk and
   the finalizer and scheduler do not start without an epoch:

       flux suspend kustomization chuggy

3. Publish the release, and see `chuggy-migrate`'s Job complete.
4. **Establish the first recovery epoch**, a vault value and a row carrying
   the same value (`cluster/chuggy/chuggy-finalizer.yaml` argues it). The
   server is reachable from `postgres-setup` alone, so the insert runs there,
   as `chuggy_owner`, with the password read from the Secret and not
   printed. The vault may already hold gtr's epoch, copied there for the
   cutover (`cutover/README.md`, "Data: secrets"). Make and write a fresh one
   all the same: an epoch is never shared by two live databases.

       epoch="epoch-$(uuidgen)"
       printf %s "$epoch" | vault chuggy-recovery-epoch-epoch
       kubectl -n postgres-setup run recovery-epoch --rm -i --restart=Never \
         --image=postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e \
         --overrides='{"spec":{"automountServiceAccountToken":false,
           "securityContext":{"runAsNonRoot":true,"runAsUser":70,"runAsGroup":70,
             "seccompProfile":{"type":"RuntimeDefault"}},
           "containers":[{"name":"recovery-epoch",
             "image":"postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e",
             "stdin":true,"command":["psql","--no-psqlrc","-v","ON_ERROR_STOP=1"],
             "env":[{"name":"PGHOST","value":"<POSTGRES_HOST>"},
               {"name":"PGDATABASE","value":"chuggy"},{"name":"PGUSER","value":"chuggy_owner"},
               {"name":"PGSSLMODE","value":"require"},
               {"name":"PGPASSWORD","valueFrom":{"secretKeyRef":
                 {"name":"chuggy-postgres-credentials","key":"owner-password"}}}],
             "securityContext":{"allowPrivilegeEscalation":false,
               "capabilities":{"drop":["ALL"]}}}]}}' \
         <<<"INSERT INTO recovery_epoch (epoch) VALUES ('$epoch');"

   `<POSTGRES_HOST>` is the `azure-settings` ConfigMap's `POSTGRES_HOST`.
5. **Copy gtr's artifacts onto the claim**, 7.3 GB, before any of the four
   starts. A pod in `chuggy` mounts the claim as the four's user, 1000, which
   binds it, and the copy streams from gtr's directory into it:

       kubectl -n chuggy run artifacts-copy --restart=Never \
         --image=postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e \
         --overrides='{"spec":{"automountServiceAccountToken":false,
           "securityContext":{"runAsUser":1000,"runAsGroup":1000,"fsGroup":1000},
           "containers":[{"name":"artifacts-copy",
             "image":"postgres:18.4-alpine3.23@sha256:996d0920e4ff9df1fc19dacb904492f3c1ec0ec1cc338f0ad7123be7731c5f5e",
             "command":["sleep","infinity"],
             "volumeMounts":[{"name":"artifacts","mountPath":"/artifacts"}]}],
           "volumes":[{"name":"artifacts",
             "persistentVolumeClaim":{"claimName":"chuggy-artifacts"}}]}}'
       kubectl -n chuggy wait --for=condition=Ready pod/artifacts-copy --timeout=10m
       ssh gtr sudo tar -C /var/lib/chuggy/artifacts -cf - . |
         kubectl -n chuggy exec -i artifacts-copy -- tar -C /artifacts -xf -
       ssh gtr sudo du -sb /var/lib/chuggy/artifacts
       kubectl -n chuggy exec artifacts-copy -- du -sb /artifacts
       kubectl -n chuggy delete pod artifacts-copy

   The two sizes agree. A copy taken while gtr's four run is of a directory
   that is still changing; taken at cutover, after they stop, it is the last.
6. Resume the layer, and the four start on the node the first of them is
   scheduled to:

       flux resume kustomization chuggy

**The smoke test**, once DNS routes the nine moved names here and the cutover settings
below are made (`cutover/README.md`, "Verify", is the whole of it): sign in at `https://app.chug.gy`, which sends the browser to
`id.chug.gy` and GitHub and back; file a ticket; and see a member's runner
pull its worker image through `registry.chug.gy` and take the job.

**Settings outside this repository that change at cutover:**

- The Chuggy Portal App's callback URL:
  `https://id.chug.gy/self-service/methods/oidc/callback/github`, in place
  of `https://id.vteng.io/...`.
- Every GitHub App webhook URL on vteng.io moves to its chug.gy host.
- The CNAMEs above, `oidc.chug.gy`'s apart.
- The AKS JWT authenticator's issuer, `https://auth.chug.gy`.
- The Hydra clients: gtr's, restored with its database and moved to chug.gy
  by `cutover/hydra-clients.py`.
- Anything outside configured with one of gtr's hosts in the table above is
  pointed at its chug.gy host.

### The orchestrator at chug.chug.gy

chuggy-ai/chuggy's server, which runs chuggy's own tickets, moves here from
the machine it runs on now, served at `chug.chug.gy` through
[the door](#the-door). It is the `chug` app: not the `chuggy` layer's
control plane, and sharing nothing with it. To keep the two apart, everything
of the orchestrator's is named `chug` and kept in files of that name:
`infra/azure/chug.tf`, `cluster/aks/secrets/chug.yaml`,
`cluster/aks/postgres-setup/chug.{yaml,sql}`, `cluster/aks/chug-build/`,
`cluster/aks/chug-triggers/`, `cluster/aks/chug-alerts/`,
`cluster/aks/chug/`, `cluster/aks/chug-migrate/`, `cluster/aks/chug-effects/`
and `cluster/aks/chug-api/`.
Its identities are tagged `app = "chug"`. Its vault secrets are `chug-*`, which the
chug.gy site's `chug-gy-*` are not.

It reads its secrets from the vault itself, by name, as its configuration
names them (its `secrets` of kind `AzureKeyVault`), signing in as the managed
identity `chuggy-production-chug`, federated with the service account `chug`
in the namespace `chug`, whose client ID is the output `chug_client_id`. That
identity holds Key Vault Secrets User on each of its nine secrets, one role
assignment each, and on nothing else, so none of them is in a Kubernetes
Secret: its database password, the files signing key, the GitHub App key,
the GitHub App's client secret, the job identity key, the RSA key that is to
replace it, the session key, the web client's secret and the key it signs Web
Push notifications with.

No secret value is Terraform's. Each secret is declared in
`infra/azure/chug.tf` as an Azure Resource Manager resource (`azapi`), which
Resource Manager answers without its value, so no plan, state or Terraform
identity holds or reads one. Each value is only ever given through the API,
by an operator with `az keyvault secret set`: the PEMs as text, the files
and session keys and the web client's secret as base64 with content type
`application/octet-stream`, which the server decodes, and the database
password as a value made for it. A secret is loaded first and then declared
by `import`; Terraform never makes or changes one, and ignores every
attribute of each, since a write through Resource Manager without a value is
no way to keep one. The same file declares the company account's DNS token
for chug.gy, `cloudflare-token-company-dns`, which `infra/cloudflare` is given
to declare its record and the identity service's, and which nothing in the cluster
reads, its build's deploy key, `chug-source-identity`, which External Secrets
reads into `chug-build` and the server does not, its configuration,
`chug-server-config`, and the webhook its alerts are sent to,
`chug-alert-discord`, both below.

Its database is `chug` on the Azure Postgres server, owned by `chug_owner`,
which the server signs in as and which runs its migrations, once per image.
`chug-database` in `postgres-setup` makes both
(`cluster/aks/postgres-setup/chug.sql`), and gives the role the vault's
`chug-database-password`, the one of its secrets External Secrets also
reads, into `postgres-setup` alone. `postgres_backup` reads it as it reads
every database, so the daily backup dumps it.

**Its project files.** The screenshots and logs a ticket carries, each
named by its sha256, are kept in the container `files` of the storage account
`chuggyproductionchug` (`infra/azure/chug.tf`), apart from the cluster's own
account. Its clients put and get them directly, by URLs the server signs for
minutes with a user delegation key: `chug` on a person's machine, the
runners, and the browser showing the console, none of them in the cluster. So
its public endpoint admits any address, but it takes no shared key and serves
nothing anonymously: every request carries such a signature or an Entra
token. The server reaches it at a private endpoint in the cluster's blob
zone, signing in as `chuggy-production-chug`, which holds Storage Blob Data
Contributor on the container and Storage Blob Delegator on the account, and
nothing else there. The server's configuration names the container (`files`
of kind `AzureBlob`); the API has no lasting disk to keep a file on.
A file deleted or overwritten there, or the container deleted, can be brought
back for 30 days (soft delete). No copy is kept outside the account: the
[Postgres backup](#postgres-backup) holds the database alone.

**Its registry and its build.** The orchestrator uses the cluster, Flux,
Tekton, the Postgres server and the Key Vault, and is not bound by
app.chug.gy: so it is built apart from [the build
system](#the-build-system), whose runs report to app.chug.gy. It pushes to
the shared registry, under `chug/` alone, by a grant of its own,
`chug_registry_push` in `infra/azure/chug.tf`: Container Registry Repository
Writer on the repositories under `chug/`, in the shape of
`infra/azure/registry.tf`'s grants, to the managed identity
`chuggy-production-chug-builder` (`CHUG_BUILDER_CLIENT_ID`), federated with
`chug-build/builder` alone. It is kept outside
`infra/azure/registry-pushes.json` because every change to that list
replaces the publisher's grant, a Replace the apply makes only with an
approval from app.chug.gy. Nodes pull `chug/server` as they pull every repository
there.

Its build is the `chug-build` layer, `cluster/aks/chug-build/`, in the
namespace `chug-build`, whose egress is `chuggy-build`'s: one Task,
`build-chug`, run as `builder`. It fetches chuggy-ai/chuggy over SSH on 443
with the deploy key `chug-source`, mounted in its `fetch` step alone, builds
the repository's root `Dockerfile` with no build argument, for linux/arm64
alone on the arm64 builder pool, and pushes
`${REGISTRY_LOGIN_SERVER}/chug/server:<commit>` directly, with no staging
and no publish. The steps that fetch and build hold no
Azure token. It reuses the build system's `fetch.sh`, `acr-login.sh` and
`image.sh` as they are, and reports nowhere.

It ends by pushing a release, `${REGISTRY_LOGIN_SERVER}/chug/release`, an OCI
artifact with a directory for each of `chug-migrate`, `chug-effects` and
`chug-api`: that layer's manifest as this repository held it, running the
image just built by its digest (`cluster/aks/chug-build/release.sh`). Its
version is the clock, `<seconds>.0.0`, and a build whose version would not be
the highest there fails. The `OCIRepository` `chug-release` in `flux-system`,
which the `chug` layer applies, takes the highest, and the three layers apply it.
`tests/aks-chug-release.py` runs the script over this repository.

`tests/aks-chug-build.py` holds the layer to all of this.

Each merge to chuggy-ai/chuggy's `main` starts a build, by the layer
`chug-triggers`, `cluster/aks/chug-triggers/`. Flux reads that repository each
minute, as the GitRepository `chug` in `chug-build`, with the same deploy key;
and each minute the CronJob `build-trigger` in `chug-triggers` runs the build
system's `run-trigger.sh`, which creates
`cluster/aks/chug-build/runs/build-chug-run.yaml` for the newest commit. One
build runs at a time and none is cancelled: of the commits merged while one
runs, the newest is built when it ends and the others never are. A build that
failed is started again after five minutes, while its commit is the newest. The
trigger's account may read that one source and list, create and delete TaskRuns
in `chug-build`. Two admission policies hold what it creates:
`chug-trigger-creates-the-run-file` refuses it any run but the run file's, and
`chug-trigger-builds-what-chug-holds` any commit but the one the source holds.
With the source gone, the trigger starts nothing, and no other run is refused.
`tests/aks-chug-triggers.py` holds the layer to this and runs the trigger.

**Running it.** The `chug` layer, `cluster/aks/chug/`, makes the namespace
`chug` and what the server stands on there, and three layers after it run
the server, each waiting on the one before to be ready:

| Layer | Runs | Replaced | Its data |
|---|---|---|---|
| `chug-migrate`, after `chug` | the Job `chug-migrate`, `migrate` | made again on a new image | the pod's own |
| `chug-effects` | the Deployment `chug-effects`, `serve` | Recreate | the claim `chug-data` |
| `chug-api` | the Deployment `chug-api`, `serve` | rolled, none unavailable | the pod's own |

The API answers requests and rolls on every deploy. The effects are the one
process that delivers, finalizes and calls the forges, and stop before they
start: two would both act on a ticket, and the forge's clones are on one
ReadWriteOnce disk, the claim `chug-data` (8Gi, zone-redundant and
retained), at `/var/lib/chuggy`. All three run as the service account
`chug`, annotated with `CHUG_CLIENT_ID`, with no API token. Flux never prunes
the namespace or the claim.

`cluster/aks/flux/chug-effects.yaml` sets the replicas of `chug-effects`, 0 or
1, and turning it on or off is a change of that number. While it is off
nothing here delivers, finalizes or follows the journals: tickets reach no
runner, and what is read of them goes stale. It is off while the
orchestrator serves elsewhere, and on for a rehearsal only with that one
stopped.

The Service `chug` is the API's alone. The Ingress `chug` serves it at
`chug.chug.gy`, through Traefik and the company account's tunnel. Traefik
first asks [the door](#the-door) about every request, by the Middleware
`door` in `cluster/aks/chug/chug.yaml`. The door signs its token for the
audience `https://chug.chug.gy`, which the server must accept; a browser
without a session is sent to sign in at `id.chug.gy` and returned to
`chug.chug.gy`. The pods' egress is
DNS, Postgres and the Key Vault at their private addresses, and HTTPS at
public ones, never the metadata addresses. `chug-effects` alone also reaches the
identity service's pods, for its stream of events, and mounts the key it asks
Hydra for a token with, `chug-events-key`, at `/etc/chug-events/key.json`.

Its configuration, the whole `server.json`, is the vault secret
`chug-server-config`, as text, which External Secrets copies into the
Secret `chug-server` in `chug` alone, mounted read-only at
`/etc/chug/server.json`. It is in the vault and not in this repository
because it holds the web client's secret inline and the tenant's
identifiers, and this repository is public. The server's identity does not
read it; External Secrets does, by its own role assignment. To change it,
an operator writes the new file to the vault and restarts both processes, the
effects first, once
External Secrets has refreshed the Secret, which it does hourly, or at once
on `kubectl -n chug annotate externalsecret chug-server force-sync=$(date +%s) --overwrite`:

    az keyvault secret set --vault-name chuggy-production-kv --name chug-server-config --file server.json --output none
    kubectl -n chug rollout restart deployment/chug-effects
    kubectl -n chug rollout status deployment/chug-effects
    kubectl -n chug rollout restart deployment/chug-api

Both processes are configured by the one vault secret. External Secrets
adds two keys to the Secret `chug-server`, made of `config`: `api.json`, with
`effects` false, and `effects.json`, with `effects` left out, which the server
reads as true. `chug-api` mounts the first, and `chug-effects` and the Job the
second, so what the vault's own value says of `effects` reaches neither.

A migration that fails holds the two layers after the Job, and the pods
running stay. The Job is not tried again by itself after its fourth attempt:
read its log, and delete it for Flux to make it again, or deploy an image
that fixes it:

    kubectl -n chug logs job/chug-migrate
    kubectl -n chug delete job chug-migrate

`migrate` refuses a database holding a migration its image does not, so going
back to an image from before a migration fails there. `serve` does not: the
API's old pod may start again while the next image's migrations are applied.
So a migration must leave the release before it working.

To copy a database in, suspend all four layers first, or Flux starts what was
stopped: `flux suspend kustomization chug-api chug-effects chug-migrate chug`.

**Deploying it.** The three layers apply the newest release `chug-build`
pushed, so a merge to chuggy-ai/chuggy's `main` is built and deployed with no
merge here and nobody starting it.
They keep what this repository sets on the layers themselves, such as the
replicas of `chug-effects`. A change to a manifest under
`cluster/aks/chug-migrate/`, `chug-effects/` or `chug-api/` is carried by the
next build and does nothing before it, and the image commit written there
runs nowhere. The annotation `chug.chug.gy/commit` on each workload is the
commit it was last given, which its pods run once it is ready:

    kubectl -n flux-system get ocirepository chug-release
    kubectl -n chug get deployment,job -o yaml | grep chug.chug.gy/commit

To pause that, stop the trigger; the layer is suspended first, or Flux starts
the trigger again. A build that is running still ends and deploys:

    flux suspend kustomization chug-triggers
    kubectl -n chug-triggers patch cronjob build-trigger -p '{"spec":{"suspend":true}}'

`flux resume kustomization chug-triggers` starts it again, and the newest
commit is built if the newest build is of another.

To build an older commit, or take a release back, pause it first, or the next
merge deploys over what was done. An older commit is built by creating the run
file by hand, as its header shows. To take a release back, delete its version
from the registry, and the source falls back to the one before. That fails
across a migration, which the image before does not have: fix forward there. Or
hold what runs with `flux suspend source oci chug-release`.

**When one fails.** Discord is told, by the layer `chug-alerts`,
`cluster/aks/chug-alerts/`, over the cluster's Prometheus and Alertmanager:
when the newest build to end failed, at once, and when `chug-migrate`,
`chug-effects` or `chug-api` has not been ready for ten minutes. It is told
again when that is over, and each day it is not. A failed layer is named with
those that wait on it: the first of the three is the one to look at. Nothing
is said when the trigger stops starting builds, or when the cluster or its
monitoring is down.

The channel is the webhook's, whose address is `chug-alert-discord` in the
vault. Whoever has the address can post there, so it is typed at a prompt that
does not show it, and to change it is to load another, made in the channel's
settings under Integrations, and delete the old one there:

    read -rs url && printf %s "$url" | az keyvault secret set --vault-name chuggy-production-kv --name chug-alert-discord --file /dev/stdin --output none; unset url
    kubectl -n monitoring annotate externalsecret chug-alert force-sync=$(date +%s) --overwrite

To see that a message arrives, send an alert with the rules' labels, which
ends by itself after five minutes:

    kubectl -n monitoring exec alertmanager-kube-prometheus-stack-alertmanager-0 -c alertmanager -- \
      amtool --alertmanager.url=http://127.0.0.1:9093 alert add ChugTest app=chug namespace=monitoring severity=warning \
      --annotation=summary='A test of the orchestrator alerts' --annotation=description='Nothing failed.' --annotation=resolved='The test is over.'

`tests/aks-chug-alerts.py` evaluates the rules and renders the messages.

`tests/aks-chug.py` holds the layers to this.

### SpiceDB

`cluster/aks/spicedb/` runs SpiceDB v1.57.2, from `authzed/spicedb` by its
digest, against the database `spicedb` on the Azure server, in the
namespace `spicedb`. **It is the access authority, and nothing shadows it.**
Five of chuggy's processes are given `<prefix>ACCESS_AUTHORITY=spicedb`, an
endpoint and a key file by their AKS patches in
`cluster/aks/flux/chuggy.yaml`, and no `<prefix>ACCESS_SHADOW`, so none
writes or asks Keto. They keep gtr's Keto URLs, which go unread. Keto has
not been written since, so going back to it is not a revert: recovery is on
SpiceDB, its database restored from ["Postgres backup"](#restoring) and its
schema written again by the `spicedb-schema` CronJob, below.

| Process | Prefix | Calls | With the key in |
|---|---|---|---|
| `chuggy-api` | `CHUG_API_` | `spicedb`, writing and reading | `spicedb-write` |
| `chuggy-access-plane` | `CHUG_ACCESS_PLANE_` | `spicedb`, writing and reading | `spicedb-write` |
| `chuggy-scheduler` | `CHUG_SCHEDULER_` | `spicedb-read` | `spicedb-read` |
| `chuggy-pool-plane` | `CHUG_POOL_PLANE_` | `spicedb-read` | `spicedb-read` |
| `chuggy-worker-plane` | `CHUG_WORKER_PLANE_` | `spicedb-read` | `spicedb-read` |

**The chug.gy site is a reader beside the scheduler, the pool plane and the
worker plane**, and no shadow. Its AKS patch in
`cluster/aks/chug-gy/kustomization.yaml` gives its `web` container
`CHUG_SITE_SPICEDB_ENDPOINT`, `spicedb-read`'s Service on 50051, and
`CHUG_SITE_SPICEDB_KEY_FILE`, the key in `spicedb-read` as a file of a
read-only volume at `/var/run/chug-gy/spicedb/key`. The volume is optional,
because the Deployment is `Recreate` and a pod waiting on a missing Secret
would take the site down; without the key a site that reads it serves no
admin page. Until kasofsk/chug.gy reads them, the site asks Keto as
[chug.gy's admin sign-in](#chuggys-admin-sign-in) says, and its Keto URL and
egress stay.

Checks, listings, claims, erasure, and the API's and the access plane's
readiness are SpiceDB's, and so is every write. The key is a file of a
read-only volume at `/var/run/chuggy/spicedb/key`, read once at start. No
`SPICEDB_TIMEOUT_MS` is set, so each call is bounded by chuggy's default. The release writes the schema before it
migrates, below.

**What an outage costs:**

- `spicedb` down: the API and the access plane go unready, and their checks
  and writes fail.
- `spicedb-read` down: the scheduler's, the pool plane's and the worker
  plane's checks fail, and they stay ready.
- SpiceDB down when a release is published: its migration Job fails and the
  release does not roll. It runs again when the Job is deleted, or with the
  next release.

**Two deployments, two replicas each**, because a reader needs nothing a
writer holds:

| Deployment | Serves | Signs in as | DSN | Accepts the key in |
|---|---|---|---|---|
| `spicedb` | `spicedb:50051`, reads and writes | `spicedb_app_login` | `dsn` | `spicedb-write` |
| `spicedb-read` | `spicedb-read:50051`, reads alone | `spicedb_read_login` | `read-dsn` | `spicedb-read` |

`spicedb_app_login` may read and write the tables and make none;
`spicedb_read_login` may only read them, and its transactions are read-only
by default. `spicedb-read` also runs with `--datastore-readonly`, which
refuses writes and turns garbage collection off, without the revision
heartbeat, which writes, and with a write pool of one connection opened on
no demand. So the key for reads cannot write, and a read-only caller holds
no key that could. `spicedb_owner` owns the database, and only the Job
`spicedb-migrate`, which runs `spicedb datastore migrate head` on every new
version, signs in as it. The three roles are made by `spicedb-database` in
`postgres-setup`.

**The servers start after their migration, and a release after the
servers.** The `spicedb` layer holds the namespace, the policies, the
budgets, the scrape and the migration Job, and waits on it; the two
deployments are `cluster/aks/spicedb-serve/`'s, a layer that waits on
`spicedb`, as `chuggy` waits on `chuggy-migrate`. `chuggy-migrate` waits on
`spicedb-serve`, because the release's migration Job writes the schema to
`spicedb`.

`spicedb` admits the API, the access plane, the release's migration Job and
the provision Jobs in `chuggy`; `spicedb-read` the scheduler, the pool plane
and the worker plane in `chuggy` and the site in `chug-gy`; both admit
Prometheus on 9090, and reach DNS and the server alone. Each caller in
`chuggy` is let out to the one it calls, on 50051, by
`cluster/aks/chuggy-apps/spicedb.yaml`, the site by
`cluster/aks/chug-gy/spicedb.yaml`, and the provision Jobs to nothing
else but DNS. The four pods hold at most 112 of the server's connections.
`tests/spicedb.py` holds all of this.

**The release writes the schema.** The migration Job's patch in
`cluster/aks/flux/chuggy-migrate.yaml` adds the init container
`spicedb-schema`, after `wait-for-postgres` and before `migrate`, which runs
the release's own `provision:spicedb-schema` against `spicedb` with the key
in `spicedb-write`, and never forces. It exits 0 when the schema is written
or unchanged. On 1, a removal or a change refused, or 2, could not run, the
Job fails (`backoffLimit: 0`), `chuggy-migrate` is not Ready, and `chuggy`
does not roll that release. Read it with
`kubectl -n chuggy logs job/chuggy-migrate-<release> -c spicedb-schema`.

**Two suspended CronJobs in `chuggy` write it on demand**,
`cluster/aks/chuggy-apps/spicedb.yaml`, each running that command of
chuggy's API image against `spicedb` with the key in `spicedb-write`:

| CronJob | Runs | Exit 0 | Exit 1 | Exit 2 |
|---|---|---|---|---|
| `spicedb-schema` | `provision:spicedb-schema` | written or unchanged | refused a removal or a change | could not run |
| `spicedb-schema-force` | the same, `CHUG_PROVISION_SCHEMA_FORCE=1` | written or unchanged | refused | could not run |

`spicedb-schema` rewrites a schema SpiceDB lost, after a restore or a
repair, and checks one before a merge. `spicedb-schema-force` is for a
release refused because its schema removes or changes a definition, once
the change is meant: run it with that release's image, then delete the
release's Job so it runs again. It is also for a rollback to an earlier
release's schema, run with that release's image.

**Nothing copies Keto's relations into SpiceDB.** With SpiceDB the
authority, the copy's apply would remove from SpiceDB every grant Keto
lacks, and its dry run would advise exactly that apply, so neither is
deployed.

**To grant by hand**, run `provision:project-access` or
`provision:access-defaults` in the API's or the access plane's pod, the
only Deployments `spicedb` admits, with SpiceDB the authority and the
writer's endpoint and key:

    kubectl -n chuggy exec deployment/chuggy-api -c api -- env \
      CHUG_PROVISION_ACCESS_AUTHORITY=spicedb \
      CHUG_PROVISION_SPICEDB_ENDPOINT=spicedb.spicedb.svc.cluster.local:50051 \
      CHUG_PROVISION_SPICEDB_KEY_FILE=/var/run/chuggy/spicedb/key \
      CHUG_PROVISION_ACTION=... \
      node --experimental-strip-types src/roots/provisionProjectAccess.ts

with the command's own variables in place of `CHUG_PROVISION_ACTION=...`.

**To run a CronJob**, run one at a time: a CronJob's `concurrencyPolicy`
does not govern a Job made by hand, so first see that no provision pod is
still running. Git holds no release, so the Job is given the image the API
Deployment runs:

    name=spicedb-schema    # or spicedb-schema-force
    kubectl -n chuggy get pods -l app=chuggy-spicedb-provision \
      --field-selector=status.phase!=Succeeded,status.phase!=Failed
    image=$(kubectl -n chuggy get deployment chuggy-api \
      -o jsonpath='{.spec.template.spec.containers[?(@.name=="api")].image}')
    job=$name-$(date -u +%Y%m%d%H%M)
    kubectl -n chuggy create job --from=cronjob/$name "$job" --dry-run=client -o json |
      jq --arg image "$image" '.spec.template.spec.containers[0].image = $image' |
      kubectl -n chuggy create -f -
    kubectl -n chuggy logs -f "job/$job"
    kubectl -n chuggy get pods -l job-name="$job" \
      -o jsonpath='{.items[0].status.containerStatuses[0].state.terminated.exitCode}'

The first command lists nothing when none is running. The last prints the
exit code the table reads: the Job is Complete on 0 and Failed on either of
the others, which only the code tells apart. Each Job runs one pod, with no
retry, and is ended after ten minutes, which only a hang reaches. A Job made
this way belongs to its CronJob, which keeps the last three of each outcome.

**To rotate a key**, set a new value of `spicedb-write-key` or
`spicedb-read-key` in the vault. The External Secrets Operator writes it
into the Secret within the hour, and SpiceDB reads its key only when it
starts, so then restart the deployment that accepts it:
`kubectl -n spicedb rollout restart deployment/spicedb` (or
`spicedb-read`). From then it accepts the new key and refuses the old. The
chuggy processes also read their key only at start, so restart those of the
same role too: `chuggy-api` and `chuggy-access-plane` for `spicedb-write`,
`chuggy-scheduler`, `chuggy-pool-plane` and `chuggy-worker-plane` for
`spicedb-read`, and for `spicedb-read` the site, which reads its key at
start too: `kubectl -n chug-gy rollout restart deployment/chug-gy`. Between the two restarts that role's checks fail. A
provision Job and a release's migration Job read the key when they start. A
role's password is rotated as Ory's are: set the vault value, let both
Secrets refresh, delete the Job `spicedb-database` so it sets the password
again, then restart both deployments.

### The job identity issuer

The worker plane on AKS is chuggy's job identity issuer: a job whose workload
lists `chuggy.connector.<name>` is handed a token the plane signs, which a
cloud provider exchanges for its own credential. `cluster/aks/flux/chuggy.yaml`
gives the plane `CHUG_WORKER_PLANE_IDENTITY_ISSUER`, `https://oidc.chug.gy`,
and `CHUG_WORKER_PLANE_IDENTITY_KEY_FILES`, the files of `chuggy-identity-keys`
it mounts read-only. Making and rotating that key is
[Secrets from the Key Vault](#secrets-from-the-key-vault)'s. kasofsk/chuggy's
`deploy/rig/images/README.md` states both variables, and the plane refuses to
start on a value breaking a rule there, so `job-identity-issuer` holds the
render to those rules. gtr's plane is no issuer: gtr holds no key, and the same
check refuses a gtr render naming either variable, the Secret or the host.

**The address is permanent.** Each tenant's issuer is the base URL, `/` and the
tenant: `vteng`'s is `https://oidc.chug.gy/vteng`. A tenant writes it into a
cloud trust policy, an AWS IAM OIDC provider or a Microsoft Entra federated
credential, which matches a token's `iss` to it exactly and fetches the keys
from under it. Moving the base URL breaks every such policy until its tenant
rewrites it. So the issuer is a name of its own and not `worker.chug.gy`, which
is where harnesses call back and can move without it.

**What the name answers.** AWS and Entra fetch a tenant's
`/.well-known/openid-configuration` and the `/jwks` it names over the internet,
from their own addresses and with no credential. The tunnel passes those two
paths, for any tenant chuggy accepts, and answers every other path of
`oidc.chug.gy` 404 (`cluster/aks/tunnel/config.yaml`). The Ingress cannot say as
much: its paths are prefixes and the tenant comes first, so the worker plane's
Ingress serves every path of `oidc.chug.gy`. A request reaching Traefik with
that name inside the cluster therefore reaches whatever the plane serves, its
probes and its `/v1` routes, each of which authenticates a bearer, as it would
at `worker.chug.gy`; Traefik's Service is `ClusterIP`, so from outside only the
tunnel reaches it. The plane answers a tenant chuggy refuses 404 and any
other it accepts with its documents, so they say nothing of which tenants
exist.

**What in Cloudflare could stand in the way.** Nothing in this repository sets
the chug.gy zone's security, so nothing here rules any of these out. In the
company account's dashboard ([infra/cloudflare/README.md](infra/cloudflare/README.md),
"The company account"), on its chug.gy zone, whose settings were not carried
from the moved one, an operator checks:

- **Bot Fight Mode** (Security, Bots) is off. It challenges requests it scores
  as automated, which a provider's fetch is, across the whole zone.
- **Security Level** is not "I'm Under Attack", which challenges every request.
- **Browser Integrity Check** is off, or skipped for `oidc.chug.gy` by a
  configuration rule: it may refuse a request with no or an unusual
  User-Agent.
- **WAF custom rules, rate limiting rules and IP access rules**: none
  challenges or blocks `oidc.chug.gy`, a country or network rule among them,
  which AWS's and Microsoft's addresses could fall in.
- **Cloudflare Access** (Zero Trust, Access, Applications): no application
  covers `oidc.chug.gy`, by its name or a wildcard.

A challenge or a block answers 403, a challenge with `cf-mitigated: challenge`,
which is what the checks below look for.

**After the merge**, in order. The patches are in the `chuggy` layer's
declaration, which Flux applies from `main`, so they act on the release
running now; a release from before chuggy's issuer ignores the variables and
answers the two paths 404 until the next.

1. The Secret is there; the worker plane does not start without it:

       kubectl --context aks -n chuggy get secret chuggy-identity-keys -o jsonpath='{.data}' | jq 'keys'

   lists `key-1`. If not, [Secrets from the Key Vault](#secrets-from-the-key-vault)
   says how the key is made and `infra/azure` applied.
2. Flux applies the merge, and the plane restarts with the variables:

       flux --context aks get kustomizations  # fabric, tunnel and chuggy Ready, at the merge commit
       kubectl --context aks -n chuggy rollout status deploy/chuggy-worker-plane --timeout=15m

   A plane refusing a variable stays unready and the one before it keeps
   serving; `kubectl --context aks -n chuggy logs deploy/chuggy-worker-plane`
   names the variable.
3. The DNS record: `oidc.chug.gy` is a proxied CNAME to the company
   account's tunnel in that account's zone, where it has been since the move.
   `cutover/cloudflare.py` made it before then, and writes vteng.io alone now.

4. Wait until the name resolves to Cloudflare, a minute or so:

       dig +short oidc.chug.gy

5. The two documents, from a machine outside the cluster:

       curl -sS -D - https://oidc.chug.gy/vteng/.well-known/openid-configuration
       curl -sS -D - https://oidc.chug.gy/vteng/jwks
       curl -sS -o /dev/null -w '%{http_code}\n' https://oidc.chug.gy/health/ready

   The first two answer 200, `content-type: application/json` and
   `cache-control: public, max-age=300`, with no `cf-mitigated` header; the
   first names `"issuer":"https://oidc.chug.gy/vteng"` and
   `"jwks_uri":"https://oidc.chug.gy/vteng/jwks"`, and the second one RSA
   key. The third answers 404, from the tunnel. A 403 is one of the settings
   above; a 404 on the first two, the release running predates the issuer.

### The credit milestone

The $25,000 credit milestone needs five Azure service categories each spending
at least $1 every day for 60 days in a row, by 7 June 2027; one day under $1
restarts that category's count. Azure's budgets alert only on going over, so
the `milestone` layer runs `spend-check`, a CronJob in `milestone`, at 12:00
UTC each day. It reads the subscription's actual cost a day by service name
from the Cost Management query API, as the service account `spend-check`, which
Terraform federates with an identity that reads cost and sends records by one
data collection rule, and nothing else; its client ID is
`SPEND_CHECK_CLIENT_ID`, and the subscription `SUBSCRIPTION_ID`.

It reads settled days only: usage posts a day or two late, so the last day it
reads is three days before the run, and each day is that last day once. It
watches six categories, by Cost Management's `ServiceName`: `Virtual Machines`,
`Azure Database for PostgreSQL`, `Azure Kubernetes Service`, `Container
Registry`, `Log Analytics` and `Storage`. The seventh, the spare, joins
`WATCHED` in `cluster/aks/milestone/spend-check.py` once NAT Gateway,
Application Insights or Azure OpenAI is chosen. Each run:

- **records** every category's run, the watched ones and any other the
  subscription spent on: one JSON line each, keyed by the columns below, with
  that day's cost (`CostUsd`), its count of consecutive days at or above $1
  ending there (`Run`, and `RunReachesWindow` when the count reaches back over
  the 90 days it reads), and `Dip` when it is watched and spent under $1.50:
  under $1 has restarted its count, and under $1.50 is a dip close to it. A
  watched category with no row that day spent nothing, and is recorded at $0.
  Loki keeps the lines 90 days; in Grafana's Explore,
  `{namespace="milestone", app="spend-check"} | json` lists them.
- **sends** the same records, last and in one request, to the table
  `SpendCheck_CL` in the Log Analytics workspace, through the Logs Ingestion
  API at `LOGS_INGESTION_ENDPOINT` by the data collection rule
  `SPEND_CHECK_RULE_ID` (`infra/azure/milestone.tf`), as the same identity.
  The table keeps them a year, past the milestone's deadline. The columns are
  `Day`, `Category`, `Watched`, `CostUsd`, `Run`, `RunReachesWindow` and
  `Dip`, spelled as the rule declares them: it drops a key it does not.

**The alert path is Azure Monitor's**, to the operators' action group, as every
other platform alert: one alert on a record with `Dip` true, naming its
`Category`, and one when no well-formed record of a watched category has
arrived in 26 hours, which is a run that failed, did not run or could not
send. The dip alert is off until `spend_check_dip_alert` turns it on, once a
run first reports every watched category at $1.50 or more: before the
platform runs whole, every day is a dip. The spend check holds no mail
credential. An operator reads the records in
the workspace's Logs with

    SpendCheck_CL | where Watched | order by Day desc

A run that cannot read the cost or whose send is refused fails, and sends
nothing, so the missing-record alert fires; the chart's `KubeJobFailed` also
shows it in Prometheus, which is
[found by looking](#alerts-evaluate-and-go-nowhere). A run missed altogether
sends no record of that day; the next run's counts still show a dip in it.
`tests/spend-check.py` runs the check over responses in the API's shape.

### The Hosting API

chuggy-ai/chuggy-hosting's `services/api`, which deploys and runs apps on the
hosting Cloudflare account, runs as the layer `chuggy-hosting`
(`cluster/aks/chuggy-hosting/api.yaml`): one pod, at
`chuggy-hosting/api:489775af43ad941b3218f2876995273097cf8a89` by that tag and
its digest, built from `runs/build-chuggy-hosting-run.yaml`. Its records are
the database `chuggy_hosting` on the Azure server, owned by the role
`chuggy_hosting_owner`, which `chuggy-hosting-database` in `postgres-setup`
makes as sirdocalot's is made; the API signs in as that role and migrates
`public` before it listens. Its Cloudflare key, operator token and database
password are the vault's ([Secrets from the Key
Vault](#secrets-from-the-key-vault)), in `chuggy-hosting` alone.

Nothing is let in: no Ingress, no route, and a NetworkPolicy that admits
nothing. Out, it reaches the resolver, Postgres on 5432 outside the cluster's
pod and service ranges, and 443 at public addresses, where Cloudflare's API
is. `tests/aks-entry-point.py` holds this. An operator calls it through a
port-forward, which NetworkPolicy does not see:

    kubectl -n chuggy-hosting port-forward service/api 8080:80

An app's path answers only to the operator token. The Cloudflare token admits the
cluster's egress address alone, so a copy of it is of no use outside the
cluster.

### The identity service

chuggy-ai/identity's server, which decides which tenant a person may enter,
runs as the layer `identity` (`cluster/aks/identity/identity.yaml`): two pods,
at `identity/server:154af9f33dc54353ceac68bb10b9d8247c9f38b4` by that tag and
its digest, built from `runs/build-identity-run.yaml`, spread over nodes
where they can be and one kept through a drain. Its records are the database
`identity` on the Azure server, which `identity-database` in `postgres-setup`
makes as SpiceDB's is made, without the read-only pair: `identity_owner`
owns it, and each pod's init container runs `migrate` as that role;
`identity_app_login` may read and write rows and make nothing, and the
server runs `serve` as it. Each reads its own role's URL, and the serving
container mounts nothing of the owner's. The serving container alone mounts
the relay's token, from the Secret `kratos-courier` ([Secrets from the Key
Vault](#secrets-from-the-key-vault)).

[The door](#the-door) asks its `/check`, and Traefik sends it what the door
lets through at `https://identity.chug.gy` (`cluster/aks/identity/route.yaml`):
a tenant's machines, which it adds, lists, rekeys and ends; `/v1/tenants`,
by GET for the tenants the caller may enter and by POST to create one;
`/v1/tenants/<tenant>/end`, by POST, by which a tenant's owner ends it;
`/v1/tenants/<tenant>/invitations`, by which its owner invites a person by
email address (POST) and lists the open invitations (GET), and
`/v1/tenants/<tenant>/invitations/<id>/cancel`, by POST; and
`/v1/invitations/<id>`, by which the person invited reads one (GET) and, by
POST of its `/accept`, enters the tenant. It keeps each machine's OAuth client
at Hydra.

`/console` and what is under it is for its own console, pages for the
deployment's operators, by an Ingress of its own, `identity-console`, through
the door and not through `console-origin`, so no other origin reads them. A
person signed in who is no operator is answered 403. The pages show people by
the addresses the service reads from Kratos's admin API, at `kratos.adminUrl` in
`config.json`, and by their ids where Kratos does not answer. The service sends
them `Cache-Control: no-store, no-transform`: without `no-transform`, Cloudflare,
in front, replaces each address in the HTML with `[email protected]` and adds
scripts the pages' Content-Security-Policy refuses.

The console acts, by forms, each a POST under `/console`. An operator creates a
tenant, ends one and reinstates it, gives an owner to a live tenant that has
none, sets who can create a tenant, and adds and removes operators. In a tenant
the operator owns, they also admit a person, make and remove owners, and end a
machine. The service answers 403 to a POST that does not say it came from the
console: `Sec-Fetch-Site` must be `same-origin` or, where that header is not
sent, `Origin` must name the service's own host. It checks this itself, beside
the door's check of the origin.

It mails each invitation's link, `https://chug.chug.gy/invitations/<id>`, as
`no-reply@mail.chug.gy` through the relay Kratos's courier sends by, with the
same send-only token. The Middleware `invitation` (`cluster/aks/chug/chug.yaml`)
answers that link before the door does: it sends the browser to Kratos's
sign-in, to be returned to the console's page for that invitation, and Kratos
returns one already signed in at once.

Whoever invites may set `metadata` on the invitation, a JSON object of at most
2,048 bytes, by which a product says what the invitation is for. The service
stores it, never reads it, and does not let it change. The tenant's list of open
invitations answers it. The person invited is shown neither it nor who invited
them, and it is in no mail or log line.

It also serves `/v1/events`, one stream of the facts of what ended or resumed
access and of each invitation accepted, for the orchestrator's server to read
inside the cluster and not through the door. Each `InvitationAccepted` carries
`inviter`, the id of the person who sent the invitation, and its `metadata`,
where it has one. The configuration's `events` names the one token that opens
it: Hydra's, for the audience `https://identity.chug.gy/events` alone, to the
client `chug-events`; while Hydra has no such client, nobody reads the
stream. A stream ends when its token expires, and when its pod is stopped.

The door's pods, Traefik's, and those of `chug-api` and `chug-effects` in
`chug` are let in, on 8080, and a NetworkPolicy admits nothing else. What
leaves `chug` is that namespace's own policy, in `cluster/aks/chug/chug.yaml`.
The Ingresses serve `/v1/tenants`, `/v1/invitations` and `/console` alone, so `/v1/events`,
`/check`, `/healthz` and `/readyz`, on the same port, are reached by no route.
A policy admits to a port and not to a path, so the orchestrator's pods reach
those others too; `/check` says whether a person may enter a tenant, and
changes nothing.

Out, it reaches the resolver, Postgres on 5432 and the relay on 465, both
outside the cluster's pod and service ranges, Hydra's pods, on 4444 for the
keys the door's token is verified by and on 4445, the admin port, for the
machines' clients, and Kratos's, on 4434, its admin port, for people's
addresses, and nothing else. Neither admin port authenticates anybody, and each
admits these pods by a policy AKS alone has, both in
`cluster/aks/ory/identity-network-policy.yaml`. Each process holds at most
sixteen database connections, ten to answer by, two to carry out client work,
two the streams read on, one the mail is sent by and one that listens, so a
rollout, two pods and one more, holds at most forty-eight.
`tests/aks-identity.py` and `tests/aks-door.py` hold who reaches what.

An operator runs its commands in a running pod, as `identity_app_login`,
with the pod's own configuration. Each prints its outcome as one line of
JSON; `deployment` and `tenant` exit 0 when accepted, 1 when refused and 2
when they could not run:

    kubectl -n identity exec deploy/identity -c identity -- node --no-warnings packages/server/src/main.ts deployment '<DeploymentRequest>' --config /etc/identity/config.json
    kubectl -n identity exec deploy/identity -c identity -- node --no-warnings packages/server/src/main.ts tenant '<tenant id>' '<TenantRequest>' --config /etc/identity/config.json
    kubectl -n identity exec deploy/identity -c identity -- node --no-warnings packages/server/src/main.ts tenants '<person id>' --config /etc/identity/config.json

The requests' shapes are chuggy-ai/identity's (`packages/server/AGENTS.md`).

Whether an invitation's mail was sent is in the server's log, by the
invitation's id and never by the address:

    kubectl -n identity logs -l app=identity -c identity --prefix --tail=-1 | grep '<invitation id>'

`an invitation was mailed` is the relay having taken it, which is not yet
delivery. `an invitation's mail was not sent yet` carries the `reason` and is
tried again until the invitation expires, 7 days after it was made. `an
invitation's mail was refused` is final: the relay refused the address or the
message, and the owner cancels and invites again. No such line is a mail not yet
tried, which either pod does within 30 seconds, or one tried by a pod since
replaced, whose lines Loki keeps:
`{namespace="identity"} |= "<invitation id>"`. The tenant's owner reads the same
as `mail`, `Pending`, `Sent` or `Failed`, in the list of open invitations.

A new image is a change to `identity.yaml`, its tag and digest; nothing
deploys a new commit by itself. `serve` answers `/readyz` only while the
database is at exactly its build's migrations, so a release that adds a
migration makes the old pods unready as soon as the first new pod's
`migrate` has run, and the Service has no endpoint until the new pods
serve.

### The door

Ory Oathkeeper v26.2.0 runs as the layer `door` (`cluster/aks/door/`) in
front of https://chug.chug.gy and https://identity.chug.gy: two pods over two
zones, read-only, with no API token, answering Traefik's forward-auth on its
API port, 4456, alone. Traefik asks it of every request at those hosts, but a
preflight of `/v1` at `identity.chug.gy`, by a Middleware `door` in each product's
namespace. What it lets through at
`chug.chug.gy` (`cluster/aks/chug/chug.yaml`) goes to
[the orchestrator](#the-orchestrator-at-chugchuggy); what it lets through at
`identity.chug.gy` (`cluster/aks/identity/route.yaml`) goes to
[the identity service](#the-identity-service). Nothing routes to the door
itself, and nothing serves its proxy port.

At `identity.chug.gy` eight rules let requests through, and every refusal is
JSON but one: `identity-console` sends a browser that is not signed in to sign
in. `identity-machines` takes GET and POST of
`/v1/tenants/<tenant>/machines` and what is below it, with a Hydra access
token for the door and never by a cookie. `identity-tenants` takes GET and
POST of `/v1/tenants` itself, with that token or a Kratos session cookie, and
asks the identity service of no tenant, as a page of the orchestrator's is
asked. `identity-tenant-end` takes POST alone of `/v1/tenants/<tenant>/end`
alone, with either, and asks of the tenant in the path, whose permanent id the
service's answer puts in the token: the service ends no other.
`identity-invitations` takes GET and POST of
`/v1/tenants/<tenant>/invitations`, and `identity-invitation-cancel` POST of
`/v1/tenants/<tenant>/invitations/<id>/cancel`, as `identity-tenant-end` does.
`identity-invitation` takes GET of `/v1/invitations/<id>`, and
`identity-invitation-accept` POST of `/v1/invitations/<id>/accept`, by a session
cookie alone, and ask of no tenant, because the person invited is of none yet.
An `<id>` is a UUID, in lower case. `identity-console` takes GET, HEAD and POST
of `/console` and what is below it, by a session cookie alone and never a
machine's token, and asks of no tenant; a browser it sends to sign in is
returned to https://identity.chug.gy/console, which Kratos allows.

`identity-invitation` and `identity-invitation-accept` alone sign `verifiable_addresses`, the session's own
`identity.verifiable_addresses` as Kratos answers it, by which the identity
service decides whether the person proved the address invited; it is `[]` where
the session has none, which proves nothing. Hydra's token does not say which
addresses were proved, so neither rule takes it, and nothing a client sends is
in the claim.

What every rule here but `identity-machines` and `identity-console` asks names the product
`https://chug.chug.gy`, and the token each signs is for
`https://identity.chug.gy` alone. The two answer different questions. The
identity service uses the product only to refuse a request with a cookie, by a
method other than GET, HEAD or OPTIONS, from any other origin, so it is the
one origin whose page may act with a person's session: the orchestrator's
console's. `identity-console` names `https://identity.chug.gy`, its own pages'
origin, so those pages alone may POST to it, and a page of
`https://chug.chug.gy` may not. A POST with a session from any other origin, or
from none, is 403 by each of those rules. The audience is who may take the token,
which is the service the request goes to, so the orchestrator refuses it.

A path that reaches the door with a percent-encoded character in it, such as
`%2F`, matches no rule. Traefik resolves doubled slashes and dot segments
before it routes, and Oathkeeper before it matches, so the rule decides on
the path the service is sent, but for a slash at its end, which Oathkeeper
drops and the service is sent: `/v1/tenants/` is let through as `/v1/tenants`
is.

The orchestrator's console, a page of `https://chug.chug.gy`, asks from the
browser and reads those answers, but `/console`'s. The Middleware
`console-origin`, before the door's in the list of the Ingress of `/v1`, allows that origin alone, with credentials, by GET and POST and with the
request header `Content-Type`, on every answer, a 401 and a 403 among them,
and answers a preflight without asking the door. Any other origin's answer
carries no `Access-Control-Allow-Origin`, so its browser keeps it from the
page.

At `chug.chug.gy`, by the rules `chug-*`, every request must carry a Hydra access token or a Kratos
session cookie, but these, which the door lets through asking no one: GET and
HEAD of a file under `/files/`, PUT of one at `/files/<token>`, GET and HEAD of a
tenant's `/v1/tenants/<tenant>/sign-in`, GET and HEAD of the client,
`/client/chug.mjs`, `/client/chug.mjs.sha256` and `/client/install.sh`, and GET
and HEAD of the two documents a cloud reads to trust a tenant's job identity
tokens, `/job-identity/<tenant>/.well-known/openid-configuration` and
`/job-identity/<tenant>/jwks`.

The chug CLI signs in at Hydra as the public client `chug`, declared in
`cluster/aks/ory/chug-client.json`, asking for the audience
`https://chug.chug.gy/door`, and sends its access token as
`Authorization: Bearer`. The door verifies it by the keys at hydra-public's `/.well-known/jwks.json`, RS256, from `https://auth.chug.gy`,
for `https://chug.chug.gy/door`, and unexpired; an ID token, another
client's, one expired, and the door's own sent back, whose audience is the
product's, are 401. Hydra grants that audience to a client registered for
it alone, so which clients reach the door is which clients are registered
with it. A browser's cookie the door checks with Kratos by GET whatever the
caller's method. Either way the person is the token's or the session's
subject, Kratos's identity id, and the door asks the identity service
whether that person may make that request of that tenant, from that origin,
and passes on the claims the service answers with as a token, which the
product is given in place of the client's, for the product's own audience,
`https://chug.chug.gy` or `https://identity.chug.gy`. Without either, at
`chug.chug.gy`, a browser is sent to sign in at https://id.chug.gy and is returned to
https://chug.chug.gy, which Kratos allows; anything else is 401. A runner's
self-signed token is not taken. A refusal is 403; a
URL no rule matches, 404. Its rules are `cluster/aks/door/rules.json`.

**What a product must check** of the token, on every request, before it
reads a claim:

- its signature, RS256, by the key of its `kid` in
  https://auth.chug.gy/.well-known/jwks.json;
- `iss`, which is `https://auth.chug.gy`;
- `aud`, which carries the product's own URL, and is refused when it does
  not: another product's token is not this one's;
- `exp`; the door's tokens live five minutes.

**The key.** The door signs with the last key of the set in the vault's
`door-keys-jwks` ([Secrets from the Key
Vault](#secrets-from-the-key-vault)), and re-reads the file every 30
seconds; a new set needs no restart. The Job `door-publish-keys` in `ory`
puts the set's public members to Hydra as `chuggy.door`, which Hydra on AKS
publishes beside its own two sets, and fails unless the public key set then
carries every `kid` and no private member. A changed set is published by
raising `fabric.chuggy.dev/door-key-round` in
`cluster/aks/door/publish.yaml`, which runs the Job again.

A key is replaced so that no product meets a `kid` it cannot find: the new
public key is published beside the old before the door signs with it. Each
step rewrites the vault's set through a pipe, so no key is printed or
written to disk:

    vault() { az keyvault secret "$1" --vault-name chuggy-production-kv --name door-keys-jwks "${@:2}"; }
    rewrite() { vault show --query value -o tsv | jq -c "$1" | vault set --file /dev/stdin --output none; }

1. Put a new key first, so the old one still signs:
   `docker run --rm oryd/oathkeeper:v26.2.0 credentials generate --alg RS256 | jq -c --slurpfile old <(vault show --query value -o tsv) '{keys: (.keys + $old[0].keys)}' | vault set --file /dev/stdin --output none`.
   The first set is the generated one alone:
   `docker run --rm oryd/oathkeeper:v26.2.0 credentials generate --alg RS256 | vault set --file /dev/stdin --output none`.
2. Once both Secrets carry it, within the hour, raise the round and merge.
   The Job publishes both public keys.
3. Once every product has read the published set again, put the new key
   last: `rewrite '{keys: (.keys | reverse)}'`. The door signs with it
   within the hour and 30 seconds.
4. Five minutes after it does, no token by the old key is alive: take the
   old key out, `rewrite '{keys: [.keys[-1]]}'`, and raise the round again.

`tests/aks-door.py` holds all of this, its route included, to the render,
and runs the rules in Oathkeeper itself, `identity.chug.gy`'s Middlewares in
the Traefik release the cluster runs, the template in helm and the Job's
script against a stand-in Hydra. A new Traefik in `platform/traefik.yaml` is a
new one in `tests/aks-door.nix` too.

### Postgres backup

Azure's continuous backup restores the server inside Azure, and is lost with
the account. The `postgres-backup` layer keeps a copy outside it, daily at
03:17 UTC, in one pod of four steps:

1. `dump` dumps every database `postgres_backup` can connect to, chuggy's and
   Ory's and `postgres`, but not Azure's `azure_maintenance` and `azure_sys`,
   each with `pg_dump` in custom format and read back whole, and the roles,
   without their passwords, which are the vault's. `postgres_backup` is a
   role of its own, which [`postgres-setup`](#what-differs-from-k3s) makes: a
   member of `pg_read_all_data` with CONNECT on every database, and no
   superuser. A table it cannot read fails the run, naming it, and one under
   row-level security is such a table: `pg_read_all_data` does not bypass a
   policy, and `--enable-row-security`, which would dump only the rows a
   policy shows it, is not passed. `chuggy`'s `service_lease` is the one
   exception, dumped without its rows: they say which process of the
   scheduler and of the finalizer may act, for seconds, and the processes a
   restore starts take the leases again. A column beyond the lease's three
   fails the run instead (`dump.sh` says more).
2. `encrypt` tars them and encrypts the tar with age to every key in
   `cluster/aks/postgres-backup/recipients.txt`, and removes the plaintext.
3. `upload` writes it to the R2 bucket `chuggy-postgres-backups` as
   `postgres/<UTC second the dump began>.tar.age`. It alone holds the R2
   credential, and it never sees the plaintext.
4. `report` sends one record, the object's key and its size, to the table
   `PostgresBackup_CL` in the audit workspace, through the data collection
   rule `POSTGRES_BACKUP_RULE_ID` (`infra/azure/postgres-backup.tf`), as the
   workload identity `postgres-backup`. It runs only after the three before
   it exited 0, and it alone is given that identity's token: the identity
   can send records by that one rule and do nothing else.

**A day with no record mails the operators.** The Azure Monitor alert
`chuggy-production-postgres-backup-missing` fires when no record of an
uploaded copy has arrived in 30 hours, the longest a good run can take to
report, and again each day until one does. It is evaluated in Azure, not in
the cluster, so a run that fails at any step, a CronJob that never fires and
a cluster that is down all reach the operators the same way.
`kubectl -n postgres-backup get jobs` shows a failed run, and so does the
rehearsal below. Until `recipients.txt` names a key every run fails at
`encrypt`, and the alert says so daily.

A run whose `report` fails is not run again: its copy is already in R2, and a
second would read as a planted one (below). Only a node lost while `report`
runs leaves its exit unknown, and that run is retried. So the alert can also
mean a copy that is there but was not reported, which `kubectl -n
postgres-backup logs -l batch.kubernetes.io/job-name=<backup job> -c upload`
names. That includes a day the audit workspace's intake cap stopped its record,
which the cap's own alert says first.

**The destination is Cloudflare R2**, which we already use, under an account
that is not Azure's. Its storage is $0.0185 a GB-month after the first 10, and
its reads and egress are free. Thirty copies of a 1 GB dump are 30 GB, about
$0.37 a month; a 10 GB one about $5.37. A day's upload is one or a few writes,
well within the free million.

**R2 has no write-only credential.** Its narrowest, an Object Read & Write
token on this one bucket, can also read, list and delete. So:

- reading a copy yields nothing, because it is encrypted to keys the cluster
  does not hold;
- deleting or overwriting one is refused for 30 days, whoever asks, because
  the bucket's lock (`r2/lock.json`) holds every object under `postgres/` that
  long.

What a stolen credential can do is add objects, and **an added object can be
a planted copy**. The recipients are public in Git, and age does not say who
encrypted a file, so whoever holds the token can upload a well-formed copy of
any data, under any name. Neither the rehearsal nor a decryption can tell it
from the backup's. What bounds it is when R2 received it, which the uploader
does not choose: the rehearsal takes the copy R2 received last, and refuses it
when its name is a second after that or more than four hours before, the
longest a backup run lasts. So a copy named for a time to come cannot pass as
the newest and hide a stopped backup, nor an old copy return as today's. A
copy planted today under today's name passes; a real restore checks the copy's
contents as well, below.

**Retention is 30 daily copies**, enforced by Cloudflare and not by anything
in the cluster. The lifecycle rule (`r2/lifecycle.json`) deletes a copy at 30
days, and the lock keeps it until then. The bucket is in the company
Cloudflare account, in eastern North America, where no token may change a
bucket's settings; `infra/cloudflare/backup-bucket.sh make` makes it with both
rules, from this tree, through a token of its own that lasts an hour
([The backup bucket](infra/cloudflare/README.md#the-backup-bucket)).

The credential is the token `chuggy-postgres-backup`, which
[`infra/cloudflare`](infra/cloudflare/README.md) makes: Object Read & Write on
`chuggy-postgres-backups` alone, and only from the cluster's egress address,
so a stolen copy is of no use outside the cluster. The mapping reads three Key
Vault secrets: `postgres-backup-r2-endpoint`, which its apply writes, and
`postgres-backup-r2-access-key-id` and `postgres-backup-r2-secret-access-key`,
which the roll after it writes
([Rolling](infra/cloudflare/README.md#rolling)).

`postgres-backup-password`, the dump's role's, is already there, and the
server administrator's password is not in this namespace.

**The keys.** Each private key is made on a machine that is offline, and
stays there:

    age-keygen -o chuggy-postgres-backup.key

The public key it prints is added to `recipients.txt` through a pull request.
Hold two keys, in two places with two people, so that losing one is not
losing the backups. Until a key is listed, `encrypt` refuses and the run
fails.

#### Restoring

**The rehearsal** restores the newest copy into a scratch PostgreSQL inside a
pod, which touches neither the server nor the bucket, and checks it:

- the copy is the one R2 received last, and its name agrees with when R2
  received it, as above;
- the copy is no older than 26 hours, so it also says whether the daily run
  is working;
- it decrypts with the key sent in, and age refuses a copy with a byte
  changed after encryption; this says nothing of who encrypted it;
- the roles restore with every membership the copy grants, and its options,
  and then each database, with its owners and grants, in one transaction
  that stops at the first error, less Azure's own extensions `azure` and
  `pgaadauth`, which Azure installs in `postgres` and a server
  elsewhere does not have: the rehearsal names them as it leaves them out,
  and nothing of chuggy's or Ory's uses them;
- every table the copy carries data for is there, and the copy holds at
  least one row.

**Rehearse it monthly**, on the first, and after any change to this layer or
to the server's major version. The CronJob `postgres-restore` records that
schedule, but it is suspended and never fires on its own: it needs a private
key, which only an operator holds. An operator with one runs:

    job=postgres-restore-$(date -u +%Y%m%d%H%M)
    kubectl -n postgres-backup create job --from=cronjob/postgres-restore "$job"
    kubectl -n postgres-backup wait "job/$job" --timeout=15m \
      --for=jsonpath='{.status.ready}'=1
    kubectl -n postgres-backup exec -i "job/$job" -c restore -- sh -c \
      'umask 077; cat >/run/age/identity.part && mv /run/age/identity.part /run/age/identity' \
      <chuggy-postgres-backup.key
    kubectl -n postgres-backup logs -f "job/$job" -c restore

It ends `... and held`, with the Job Complete. Otherwise its last line says
what did not hold, and the Job is Failed.

The key is in the cluster only between the `exec` and the decryption: in a
volume held in that pod's memory, which only `restore` mounts and which the
script empties once it has decrypted. It is in no Secret and on no disk.

**Restoring for real**, into a new server, is the same steps run by hand from
a machine that holds a key and an R2 credential that can read. The backup's
own works only from the cluster: make one with Object Read on
`chuggy-postgres-backups` in the company account, in `infra/cloudflare` while
Azure stands, or in that account's dashboard when it does not, since the token
administrator is in its Key Vault. A copy is
chosen by when R2 received it and by its contents, never by its name alone,
since the credential could have planted one:

1. List the copies with the times R2 received them, newest last:
   `rclone lsf --use-server-modtime --format tp --time-format unix
   r2:chuggy-postgres-backups/postgres/ | sort -n`, with rclone 1.76 or later,
   as the pods run: an older one prints `unix` for the time, and `sort` then
   orders the copies by the names the credential chose. Take the newest whose name
   is the UTC second a backup run began, at most four hours before R2 received
   it. A copy made before the bucket moved to the company account was received
   when it was copied, so this rule passes none of them, and one of those is
   taken by its name. Where a day holds more than one copy, or a copy no `upload` log
   (`kubectl -n postgres-backup logs job/<backup job> -c upload`) names, the
   token may have been stolen: revoke it before going on.
2. Download it, and extract it with
   `age --decrypt --identity chuggy-postgres-backup.key <copy> | tar -x`.
3. Before loading it anywhere that serves, restore it into a scratch server
   as the rehearsal does, and check its contents against what is known of the
   lost one: the roles and databases are chuggy's, Ory's and SpiceDB's, and the newest
   tickets and users are the ones last seen. A copy that disagrees is set
   aside, and the one received before it taken through these steps instead.
4. Load the roles with `psql --file globals.sql`, as the new server's
   administrator. It prints each refusal and goes on past it; outside Azure,
   the tablespace at `/mnt/pg_tmp`, a directory only Azure's server has, is
   one. Then list the role grants the copy holds that the new server lacks,
   line by line and with their grantors, as the rehearsal compares them:
   `grep -E '^GRANT ("([^"]|"")+"|[a-z_][a-z0-9_$]*) TO ' globals.sql | grep -vxFf <(pg_dumpall --globals-only --no-role-passwords | grep -E '^GRANT ("([^"]|"")+"|[a-z_][a-z0-9_$]*) TO ')`.
   Grant each by hand before going on. Then, for each name in `databases`, run `createdb <name>` (not
   for `postgres`, which every server has) and `pg_restore --dbname <name> <name>.dump`. On a server outside
   Azure, leave Azure's extensions out of `postgres` as the rehearsal does:
   `pg_restore --list postgres.dump | grep -Ev ' (EXTENSION -|COMMENT - EXTENSION) (azure|pgaadauth) ' >postgres.list`,
   then restore it with `--use-list postgres.list`.
5. Give each role its password from the vault: the copy carries none.
6. Once `spicedb` is restored and `spicedb_owner` has its password, and
   before SpiceDB serves from it, run
   `spicedb datastore repair transaction-ids --datastore-engine=postgres`,
   with the image `cluster/aks/spicedb/` names, as `spicedb_owner`: its DSN
   is the vault's `migrate-dsn` (`SPICEDB_DATASTORE_CONN_URI` in the
   environment, never an argument). SpiceDB's revisions are the server's
   transaction IDs, and a new server's count from below those the copy
   holds, so a write after the restore would read as older than the data.
   The repair advances the count past the highest the copy holds, and does
   nothing where it is past already.

`tests/postgres-backup.py` runs the scripts as the rendered pods give them
against a local PostgreSQL and a local S3 store, dumping as a role made as
`postgres_backup` is, and holds the bucket's two rules to the prefix the pods
write.

### Applying `infra/azure` after a merge

A Tekton run applies `infra/azure` after a merge: `build-trigger` starts a
run in apply mode after every merge that changes `infra/azure/` or
`cluster/aks/settings.py`, `plan-trigger` starts one each night in `plan`
mode, which applies nothing, a person may start one in either, and admission
refuses any run but those. The layer `azure-apply` holds the run and everything
it stands in, and is a layer of its own, so a fault in it stops it alone and
suspending it is one object:

- the namespace `chuggy-apply`, which enforces `restricted`, and in it the
  service account `azure-applier`, annotated with `AZURE_APPLIER_CLIENT_ID`
  and asking for a token of a day, the longest Azure's workload identity
  takes: Terraform reads the token once in each process and presents it again
  at every later sign-in, and the kubelet replaces it only at four fifths of
  its life. It is the namespace's one identity, alone there because whatever
  may create a pod in a namespace may run it as any account there. Neither it
  nor `default` mounts an API token by default; the run's last step is
  given one.
- its network policy: nothing in, and out only what a publish's pods have,
  DNS and HTTPS at public addresses and at private ones outside the pod and
  service ranges, never 169.254.0.0/16 or 168.63.129.16.
- the one thing `azure-applier` may do in the cluster: patch the ConfigMap
  `flux-system/azure-settings`, which is to say rewrite the settings every
  layer here substitutes from. That is what the run's last step applies them
  with, as under "Settings from Terraform"; it may not create the ConfigMap,
  which is an operator's to make.
- the source `fabric-azure`, `fabric` read again keeping only `infra/azure/`
  and `cluster/aks/settings.py`, which `build-trigger` starts a run from when
  its digest moves. It is not the reporter of that name, which chuggy verifies
  by `chuggy-report-azure`; that Secret is mapped into `chuggy-apply` too,
  where the run asks chuggy what was approved, and reports, with it.
- the Task `apply-azure` and the Pipeline of that name, below.
- `build-trigger`'s grant here, to list, create and delete PipelineRuns and
  nothing else, and the two admission policies below that hold what it, or
  anyone, creates.

The identity, its federation with
`system:serviceaccount:chuggy-apply:azure-applier` and every right it holds in
Azure are the account layer's (chuggy-ai/chuggy-azure); nothing here can widen
them. `tests/aks-azure-apply.py` holds the layer as it renders.

Before the run applies, `cluster/aks/azure-apply/guard.py` reads the plan it
made, `terraform show -json`, and refuses the whole plan where applying it is
not safe unattended, printing each refused change's address, actions and rule
and never a `before` or `after` value. It refuses a plan that errored or is
incomplete, a resource in a module, and a plan missing an output
`cluster/aks/settings.py` reads. Of each managed change:

- one to a resource on `PROTECTED`, what the run itself stands on (the
  cluster, its identity and role assignments, its egress address, the
  resource group, the network, its subnets, private endpoints and their DNS),
  or on `BY_HAND`, what the applier's identity has no right to write (the two
  custom role definitions, the spend check's role assignment and the delete
  lock), is refused unless it is an unmoved no-op, whatever is approved;
- a create, an update or a no-op is allowed;
- a delete, a replace or a deposed object is allowed only where chuggy answers
  that its address and its effect, Delete or Replace, are approved together;
- `forget`, and any action the guard does not know, is refused.

WHAT IS APPROVED is what chuggy answers the run's step `approvals`
(`cluster/aks/azure-apply/approvals.py`), which asks, with the reporter's
bearer and a user agent of its own, as chug.gy's edge refuses Python's
default, `GET <actions>/apply-azure/approvals/<commit>`: which Delete and
Replace subjects an Admin approved in the tickets the run's commit brought in.
Every uncertainty approves nothing: no answer, a status but 200, one that is
not exactly chuggy's shape, one of another commit. `complete` false still
approves what is listed, since what chuggy leaves out, for room or because it
weighs only the newest landings, is only ever not approved; it is false on
every answer once more tickets have landed than chuggy weighs. Only a ticket's
landing in the fabric counts, however its pull request was merged; a commit
merged or pushed outside a ticket is never weighed. An approval is live until
an `apply-azure` success reaches its ticket's commit, so after a person applies
a refused change by hand, they delete the failed run, and the next success
ends it.

`tests/azure-apply-guard.py` pins both lists, holds each to a resource
`infra/azure` declares, and runs every rule over plans in the documented
shape; a change that weakens the guard is a change to that test.

The run is the Pipeline `apply-azure` (`cluster/aks/azure-apply/run.yaml`):
the Task of that name, once and never retried, then a report to chuggy of how
it ended, as the action `<mode>-azure` at the fabric commit it ran. The Task
is nine steps in one pod as `azure-applier`, and a step that fails stops every
step after it, which is what makes the guard a gate: `fetch` checks the commit
out, `terraform` downloads Terraform by its pinned hash, `plan` plans,
`record` sends what a plan-mode plan found to the drift table
([Drift](#drift)) and nothing in `apply` mode, `approvals` asks chuggy what was
approved and always succeeds, `guard` reads the plan and the answer, `apply`
applies it in `apply` mode and does nothing in `plan` mode, and `render` and
`settings` write `azure-settings` from the outputs where something was applied.
Azure's token reaches `plan`, `record` and `apply` alone, the API's `settings`
alone, and the reporter's bearer `approvals` alone. A plan-mode run asks of
`apply-azure` too, so it previews the apply's verdict. The checkout and the
plan, which hold in clear whatever the state does, are on a memory volume
and never on a node's disk. The pod runs on the `core` pool, which the guard
refuses to change, and the autoscaler does not take its node while it runs.

THE MEMORY LIMITS ARE ESTIMATES, to be read off the first runs: Terraform's
own use on arm64 is unmeasured, taken as 1Gi for `apply` and for `plan`. The
providers are no secret and are not in memory: `init` unpacks them, about
650 MB, into Terraform's plugin cache on the disk volume `providers`, which
`plan` writes and `apply` reads, and links each from the data directory. The
steps' requests together come to 1Gi, all of which the scheduler reserves for
the pod though its steps run one at a time.

**The trigger.** The line `apply-azure` of `runs/build-triggers` reads
`fabric-azure` each minute and compares its digest, which moves only when a
file the source keeps does, with the annotation `fabric.chuggy.dev/azure-inputs`
of the newest apply-mode run in `chuggy-apply`; where they differ it starts a
run from `runs/apply-azure-run.yaml` at the commit the source holds, once the
layer `azure-apply` has applied that commit, so the run uses that commit's
Task and scripts. A plan-mode run, a person's or the nightly one, is not this
line's: it neither waits for one nor deletes it. A change to
`cluster/aks/azure-apply/` alone starts nothing, and on a Sunday (UTC)
nothing is started at all. A run that failed is never retried by the
trigger.

**The nightly plan.** The CronJob `plan-trigger` in `chuggy-triggers` runs
`cluster/aks/build-system/plan-trigger.sh` at 04:00 UTC, as `build-trigger`.
It starts a plan-mode run from the same run file at what `fabric-azure` then
holds, whose `record` step sends one record to the drift table. While an
apply-mode run has not finished it starts nothing, and says so in its log. It
keeps the newest seven plan-mode runs, a person's among them, and deletes the
finished ones beyond those. Nothing is retried: a night with no record is
what the alert on a silent check is for ([Drift](#drift)).
`tests/plan-trigger.py` runs the script as the CronJob does.

**What holds a run against a drain.** An apply whose pod is evicted part way
stops without releasing the state's lease, and may leave in Azure a resource
the state does not name. The Task carries
`cluster-autoscaler.kubernetes.io/safe-to-evict: "false"`, so the autoscaler
does not take its node. AKS schedules its upgrades, of Kubernetes' patches and
of the node image, in two windows `infra/azure/aks.tf` declares, each Sunday
09:00 to 13:00 UTC; the line sets `NOT_ON=Sunday`, so no apply starts on a
Sunday, and one started at the last minute of Saturday has ended by its
pipeline timeout of 3h30m, at 03:30 on Sunday, before either window opens.
The nightly plan, started by 05:00, has ended by 08:30.
`tests/aks-azure-apply.py` holds every day from a window's opening less that
timeout to its close to the days the line names. There is no
PodDisruptionBudget: a drain honours one only for its timeout, 30 minutes
unless `drain_timeout_in_minutes` on `core` raises it, which is
`infra/azure`'s; `minAvailable: 1` fires kube-prometheus-stack's
`KubePdbNotEnoughHealthyPods` between runs, and `maxUnavailable: 0` makes AKS
refuse every upgrade. What this does not hold a run against: maintenance AKS
deems urgent or critical, which it makes outside the windows; node
auto-repair, which is not scheduled; an upgrade AKS finishes after its window
closes, or one stopped at a drain's timeout, which resumes at the cluster's
next update; a person's upgrade or drain; and the loss of a node. Before an
upgrade or a drain, read `kubectl -n chuggy-apply get pipelineruns`, and wait
for any run still going.

A RUN THAT FAILED IS READ BEFORE IT IS DELETED, because deleting it is the
retry: the next minute the trigger starts another, which applies whatever
the source then holds. Where the guard refused, a person applies the change
by hand from main, and then deletes the run, so that the next run plans
nothing and its success is what chuggy counts as applied. A lease a stopped
apply left held fails the next apply-mode run after five minutes, the
`-lock-timeout` of `plan.sh` in apply mode and `apply.sh`; a person breaks it
with `terraform force-unlock <lock id>` once no run is going. A plan-mode run
shows what a retry would apply.

A person starts a run the same way, from a checkout of main, with the three
values `fabric-azure` holds and the mode, `plan` or `apply`:

    mode=plan
    IFS='|' read -r url revision digest <<EOF
    $(kubectl -n flux-system get gitrepository fabric-azure \
        -o jsonpath='{.spec.url}{"|"}{.status.artifact.revision}{"|"}{.status.artifact.digest}')
    EOF
    sed -e "s|@source-url@|$url|" \
        -e "s|@source-commit@|${revision##*@sha1:}|" \
        -e "s|@source-inputs@|$digest|" \
        -e "s|value: apply|value: $mode|" \
        cluster/aks/azure-apply/runs/apply-azure-run.yaml |
      kubectl create -f -

A plan-mode run plans with `-lock=false`, so it neither waits for an apply nor
fails one; started while an apply is going, it may record a difference that
apply was making. It records `infra/azure`, as the nightly one does. How a run
ended is the action `apply-azure`, or `plan-azure` in plan mode, on that commit
in chuggy, and in the cluster:

    kubectl -n chuggy-apply get pipelinerun <run>
    kubectl -n chuggy-apply get pods -l tekton.dev/pipelineRun=<run>,tekton.dev/pipelineTask=apply
    kubectl -n chuggy-apply logs <pod> -c step-plan
    kubectl -n chuggy-apply logs <pod> -c step-record
    kubectl -n chuggy-apply logs <pod> -c step-guard
    kubectl -n chuggy-apply logs <pod> -c step-apply

Delete an apply-mode run once it is read, `kubectl -n chuggy-apply delete
pipelinerun <run>`. The line `apply-azure` expires apply-mode runs beyond the
newest ten, and `plan-trigger` every plan-mode run but the newest seven.

ADMISSION HOLDS EVERY RUN IN `chuggy-apply` TO THE RUN FILE, IN PLAN OR APPLY
MODE, AT WHAT WAS MERGED (`cluster/aks/azure-apply/admission.yaml`). A
PipelineRun there, whoever creates it, is refused unless its spec is the run
file's but its params, its params are `url`, `commit` and `mode`, in that
order, the mode `plan` or `apply`, and its URL, commit and inputs annotation
are what `fabric-azure` holds; where that source is not there, every run is
refused. A run runs the commit's Terraform with the applier's token, and
`fetch.sh` fetches any hash the remote serves, a ticket's unmerged branch
among them, so a run is safe only at what was merged. A pod or a TaskRun
there is refused unless Tekton's controller creates it, and a TaskRun's
`mode` is `plan` or `apply`.
`tests/aks-azure-apply.py` refuses a binding in any layer that grants more
than a read in `chuggy-apply` but `build-trigger`'s and Tekton's controller's:
writing the Task, the Pipeline or `apply-scripts`, or a token for
`azure-applier`, is acting as the applier as surely as a run is. Three others
are exempt for what the check holds of each: the token minter's, whose
writes its admission policy holds to named `Opaque` Secrets, none in
`chuggy-apply`; Tekton's events controller's, writing `events` alone; and
Tekton's resolvers', writing `resolutionrequests` alone, which a run naming
its Pipeline never makes. It cannot see AKS's own bindings, Flux's
`cluster-reconciler-flux-system` or the kube-system controllers'.

### A ticket that changes `infra/azure`

A ticket that changes `infra/azure` selects the plan `azure` of
`.chug/configurations/chuggy-fabric.json`, not the default `approved`: its
checks and review, then `plan-azure`, then `approval-azure`. It carries no
overrides, which release refuses. It lands through `stacked`, the default.
When the applier asks which Delete and Replace subjects are approved, chuggy
weighs a ticket by its landing in the fabric, however its pull request was
merged, among the newest 64 landings, in the asked commit's history and not
yet reached by an `apply-azure` success; a commit merged or pushed outside a
ticket is never weighed.

`plan-azure` runs `main`'s `.chug/tasks/plan-azure.sh`, never the ticket's, on
a runner of the ticket's owner, the only place the `azure` connector gives a
job the planner identity's token, so it waits until that owner's runner claims
it. The planner reads production's state, and plans without a lease and
without refreshing.
The script's header states what it plans, when it plans nothing instead, and
what leaves the job; `tests/plan-azure.py` holds it and the catalog's entries.

A person approving sees `azure-plan/plan.md`: main's commit and the ticket's,
Terraform's version, and each change's address and effect, then Terraform's
readable plan, as `terraform show -no-color` prints it with sensitive values
masked. Nothing in it is taken from the JSON plan, and the JSON plan, the saved
plan and the tokens never leave the job. Where the readable plan would take the
document past 1,000,000 bytes it is cut at a line's end, under a line saying
so; the job's log holds all of it. Only an Admin may answer it: what lands is applied unattended by the
next run `build-trigger` starts, so the approver is the last person to read a
change before Azure carries it out. The stage keeps its destructive rule,
Admin too, because chuggy lists a stage's Delete and Replace approvals, and
the one Replace of `infra/azure` handed back where no plan was made, only
where it has one, and those are what the guard asks chuggy for.

WHAT A RUN APPLIES IS CHANGED ON THE PLAN `azure` ALONE, AND NEVER WITH WHAT
APPLIES IT. Every ticket's checks run `main`'s `.chug/tasks/applier-apart.sh`
after `ci.sh`, never the ticket's own. `ci`, which every other plan checks
with, refuses any change to what a run applies, `infra/azure` or
`cluster/aks/settings.py`, so none lands without being planned and shown to
an approver. `ci-azure`, the `azure` plan's, refuses a change touching both
that and what applies it: the azure-apply layer, the scripts and trigger line
that start and run it, and `.chug/`, which decides how a ticket is evaluated.
`plan-azure.sh` runs the same check before it plans anything. Both sides are
listed, each path with why, in that file's header, and
`tests/applier-apart.py` holds them to the tree. Renaming a resource the
guard lists therefore takes two tickets, the guard's list first. File an
`infra/azure` ticket only once any applier change it would stack on has
merged: its checks read the ticket's change from its merge base with `main`,
so they refuse it until then, and its agent, set to make them pass, may undo
the other change.

### Drift

A hand change to what Terraform governs, in Azure or in Cloudflare, is found
the next morning, not undone unread by the next apply. Each night one check
plans each root, `infra/azure` and `infra/cloudflare`, against `main`, and
neither applies anything. `infra/azure`'s is the nightly plan-mode run above,
whose step `record` (`cluster/aks/azure-apply/record.py`) sends its record.

Each check sends one record to the table `Drift_CL`: `Check`, the root it
planned; `Commit`, the fabric commit it read; and `Differences`, how many
resources and outputs differ, 0 for nothing to change. It sends it through the
data collection rule `DRIFT_RULE_ID` (`infra/azure/drift.tf`). A plan's
contents and values never leave the run.

**`infra/cloudflare`'s is the layer `drift`** (`cluster/aks/drift/`): the
CronJob `cloudflare-plan`, at 04:30 UTC, which runs the applier's own scripts,
so the two checks cannot plan or count differently. It signs in to Azure as
`cloudflare-planner`, which the account layer lets read the two states the plan
reads, the Key Vault secrets it needs and the egress address, and send by the
drift rule. It needs the values of two of those secrets, the readers and the
backup's endpoint. It signs in to Cloudflare as the readers
(`infra/cloudflare/README.md`, "The readers"), read from the Key Vault into the
plan's environment, and never as an administrator or `terraform-chug-gy-dns`.

The state it reads holds the value each token was made with, dead once the token
is rolled, which is done after every apply that makes one
(`infra/cloudflare/README.md`, "Rolling"). Between the two, whatever runs as
`cloudflare-planner` can write what a token made then does, if it is admitted
from the cluster's egress address, as the backup's and the Hosting API's are.
Whoever may create a pod, a Job or a token in `drift` runs as it: the cluster's
administrators, Flux and Tekton's controller, each of which reads those tokens'
Secrets already (`cluster/aks/drift/platform.yaml`).

An operator reads a night's run, or starts one, and deletes the one started
once it is read:

    kubectl -n drift get jobs
    kubectl -n drift logs job/<job> -c plan
    kubectl -n drift logs job/<job> -c record
    kubectl -n drift create job --from=cronjob/cloudflare-plan cloudflare-plan-manual
    kubectl -n drift delete job cloudflare-plan-manual

**A further check is one more step of that run**, after `record`, as
`cluster/aks/drift/plan.yaml`'s header says. It sends a record of its own under
its own `Check`, and the same alerts read it.

**The alert path is Azure Monitor's.** `chuggy-production-drift` mails the
operators when a record has differences, naming the check and how many
differ, and again the next morning while they remain. A difference is a hand
change, or a merge not yet applied. `chuggy-production-drift-missing` mails
them when a check has sent no record in 26 hours, naming it: it failed, did
not start, or could not send. It waits for `drift_missing_alert` until both
checks have sent.

An operator reads the records with `Drift_CL | order by TimeGenerated desc`.

### Bootstrap

An operator runs it once, after merge; nothing in this repository does.
Before it, Terraform has the outputs in the table above, the core pool labelled
`chuggy.dev/durable=true`, and a Cloudflare tunnel made for the cluster with
`cloudflared tunnel create chuggy-production`, whose routes are therefore the
config file and not Cloudflare's dashboard. A second tunnel is made the same
way in the company Cloudflare account, which holds chug.gy since 2026-12-18
and whose records only a tunnel of that account proxies. The first tunnel's token is in
the Key Vault as `cloudflared-tunnel-token`, and the company account's tunnel's
as `cloudflared-tunnel-company-token` from that account's login, each loaded
without being printed:

    cloudflared tunnel token chuggy-production |
      az keyvault secret set --vault-name chuggy-production-kv \
        --name cloudflared-tunnel-token --file /dev/stdin --output none

and every other value in [the mapping](#secrets-from-the-key-vault) is loaded
the same way before the layer that reads it. Ory's are new, none of them
gtr's, and all but the three after the commands below are generated as
`cluster/apps/ory-namespace.yaml` generates them: hex for
a password, which the DSN carries unescaped, and exactly 32 characters for
Kratos's cipher key, without a newline:

    vault() { tr -d '\n' | az keyvault secret set --vault-name chuggy-production-kv \
      --name "$1" --file /dev/stdin --output none; }
    for name in hydra-owner-password hydra-app-password kratos-owner-password \
        kratos-app-password keto-owner-password keto-app-password; do
      openssl rand -hex 24 | vault "$name"
    done
    for name in hydra-secrets-system hydra-secrets-cookie hydra-secrets-pagination \
        kratos-secrets-default kratos-secrets-cookie \
        ory-ui-cookie-secret ory-ui-csrf-cookie-secret; do
      openssl rand -base64 32 | vault "$name"
    done
    openssl rand -hex 16 | vault kratos-secrets-cipher

`kratos-github-app-portal-client-client-secret` is GitHub's, the Chuggy Portal
App's client secret that `cluster/apps/ory-namespace.yaml` copies on gtr.
`kratos-google-client-secret` is Google's, the secret of the OAuth client that
`cluster/aks/ory/aks.yaml` names.
`kratos-courier-smtp-token` is Cloudflare's: the company account's send-only
token `kratos-courier`, made by that account's token administrator
(infra/cloudflare/README.md).

SpiceDB's are new too, generated in the command that loads them as Ory's
are: hex for a password, which the DSN carries unescaped, and for a preshared
key:

    for name in spicedb-owner-password spicedb-app-password spicedb-read-password; do
      openssl rand -hex 24 | vault "$name"
    done
    for name in spicedb-write-key spicedb-read-key; do
      openssl rand -hex 32 | vault "$name"
    done

As with every row, the vault's secret exists before `infra/azure` is applied.

The API server checks Headlamp's id_tokens through a JWT authenticator that
mirrors gtr's `chuggy.k3s.jwtAuthenticators`, under the prefix AKS requires.
It is an AKS preview feature, added by an operator and not by Terraform:

    az extension add --name aks-preview
    az feature register --namespace Microsoft.ContainerService --name JWTAuthenticatorPreview
    cat > chuggy-authenticator.json <<'EOF'
    {
      "issuer": { "url": "https://auth.chug.gy", "audiences": ["chuggy-headlamp"] },
      "claimMappings": {
        "username": { "claim": "sub", "prefix": "aks:jwt:chuggy:" },
        "groups": { "expression": "['aks:jwt:chuggy:members']" }
      }
    }
    EOF
    az aks jwtauthenticator add --resource-group chuggy-production \
      --cluster-name chuggy-production --name chuggy \
      --config-file chuggy-authenticator.json

    az aks get-credentials --resource-group chuggy-production --name chuggy-production
    kubelogin convert-kubeconfig -l azurecli

    kubectl kustomize --load-restrictor=LoadRestrictionsNone cluster/aks/flux-system |
      kubectl apply --server-side -f -
    terraform -chdir=infra/azure output -json |
      python3 cluster/aks/settings.py |
      kubectl apply --server-side --field-manager=azure-settings --force-conflicts -f -
    kubectl apply --server-side -f cluster/aks/bootstrap.yaml

The `secrets` layer writes `cloudflared-tunnel` and
`cloudflared-tunnel-company` once the `tunnel` layer has made their namespace.
A cluster where an operator created `cloudflared-tunnel` by hand has it taken
over, with the vault's value.

Then a server-side dry run of each layer, substituted from the cluster's own
ConfigMap, and failing, as the controller does, on a setting it lacks:

    flux diff kustomization platform --path ./cluster/aks/platform --strict-substitute
    flux diff kustomization tunnel --path ./cluster/aks/tunnel --strict-substitute
    flux diff kustomization external-secrets --path ./cluster/aks/external-secrets --strict-substitute
    flux diff kustomization secrets --path ./cluster/aks/secrets --strict-substitute
    flux diff kustomization ory --path ./cluster/aks/ory --strict-substitute
    flux diff kustomization monitoring --path ./cluster/aks/monitoring --strict-substitute
    flux diff kustomization headlamp --path ./cluster/aks/headlamp --strict-substitute
    flux diff kustomization milestone --path ./cluster/aks/milestone --strict-substitute
    flux diff kustomization postgres-backup --path ./cluster/aks/postgres-backup --strict-substitute
    flux diff kustomization postgres-setup --path ./cluster/aks/postgres-setup --strict-substitute
    flux diff kustomization github-app-token-minter --path ./cluster/aks/github-app-token-minter --strict-substitute
    flux diff kustomization build-system --path ./cluster/aks/build-system --strict-substitute
    flux diff kustomization chuggy-apps --path ./cluster/aks/chuggy-apps --strict-substitute

`chuggy-migrate` and `chuggy` read a release, not this repository: pull it
with `flux pull artifact oci://<REGISTRY_LOGIN_SERVER>/chuggy/release:<tag>
--output <dir>` and diff `<dir>/release/chuggy-migrate` and
`<dir>/release/chuggy` the same way. Before the first release there is
nothing to diff. `chug-migrate`, `chug-effects` and `chug-api` read theirs from
`<REGISTRY_LOGIN_SERVER>/chug/release:<version>`, each at `<dir>/<layer>`.

Once every layer is Ready, the listing in
[Who reads Secrets](#who-reads-secrets) is run against the cluster.

A new Flux release is the first command again, and a change to
`bootstrap.yaml` the last: no Flux object applies either. Applying
`cluster/flux-system/gotk-components.yaml` itself, as gtr's bootstrap does,
replaces kustomize-controller's arguments and drops strict substitution; the
`aks-entry-point` check holds `cluster/aks/flux-system/` to the gate.

## Monitoring

`kube-prometheus-stack`, pinned to 88.5.0 and installed as a `HelmRelease` —
which is what made `helm-controller` necessary. There is no sensible
plain-manifest equivalent: the chart is the Prometheus operator, its CRDs,
node-exporter, kube-state-metrics, and a few dozen dashboards.

| Component | What it gives you |
|---|---|
| Prometheus | 15d of metrics, scraped from the cluster and the node |
| Grafana | `grafana.vteng.io`, through the tunnel |
| node-exporter | the box itself — CPU, memory, disk, load |
| kube-state-metrics | object state — restarts, phases, PVC usage |
| Loki | 15d of pod logs, queried through the same Grafana |
| Alloy | the DaemonSet that reads them off each node and pushes them |

Both Prometheus and Grafana carry `nodeSelector: chuggy.dev/durable=true`. They
hold `local-path` volumes and so are pinned to this box regardless; saying it
out loud is the habit that keeps stateful work off spot agents later.

**The Grafana admin credential is not in this repo**, the same rule as the
cloudflared tunnel secret. It is a Secret created out of band:

    kubectl create secret generic grafana-admin -n monitoring \
      --from-literal=admin-user=admin --from-literal=admin-password=<pw>

Without `admin.existingSecret` the chart falls back to the well-known default
`prom-operator`, which on a publicly reachable Grafana is the same as no
password at all. Anonymous access and sign-up at the form are both off.

**The company's own people also sign in, through Hydra**, each by their
Kratos identity id: Grafana gives a group to the `sub` of a token on its list,
and refuses a sign-in without it, so every other chuggy member who signs in is
refused whether or not Grafana holds an account for them. A person on the list
is given an account at their first sign-in, so a Grafana whose database is new
lets them in; `monitoring.yaml` says how another person is admitted. A Viewer
queries every data source: all of Prometheus and every pod's logs in Loki,
whatever tenant they belong to. The sign-in needs a Hydra client and a second
Secret holding its secret:

    kubectl -n ory exec deploy/hydra -c hydra -- hydra create oauth2-client \
      --endpoint http://127.0.0.1:4445 --id chuggy-grafana --name Grafana \
      --grant-type authorization_code --response-type code \
      --scope openid,email --skip-consent \
      --redirect-uri https://grafana.vteng.io/login/generic_oauth
    kubectl create secret generic grafana-oauth -n monitoring \
      --from-literal=client-secret=<the client secret Hydra returned>

Both exist before `monitoring.yaml` reaches the cluster. Without the Secret the
Grafana pod cannot start, the release is not Ready, and `apps` holds everything
behind it, chuggy's own releases included.

#### That Secret is only read once, and the sidecars pay for it

**Grafana applies `GF_SECURITY_ADMIN_PASSWORD` when it first creates the admin
user and never again.** The password after that lives in `grafana.db` on
Grafana's `local-path` claim, which outlives every rollout. So editing the
Secret does not change the login — it changes what everything *else* believes
the login is, and the two drift apart silently.

The thing that finds out is not you. Both of Grafana's sidecars authenticate
with that Secret to call the admin API, and when it is stale they get a 401:

    POST /api/admin/provisioning/datasources/reload  status=401
    POST /api/admin/provisioning/dashboards/reload   status=401

**The failure is invisible from every direction that normally reports one.**
Flux is green, the ConfigMap exists and carries its label, the sidecar writes
the file into `/etc/grafana/provisioning/` — and Grafana never re-reads it. The
401 appears only in the sidecar container's own log. What you see in the UI is
the old state, or nothing.

Provisioning files ARE read at startup, so `kubectl rollout restart deployment
kube-prometheus-stack-grafana -n monitoring` picks up anything the sidecar
could not. That is the workaround; this is the fix, run against a Grafana whose
Secret is the one you want to keep:

    kubectl exec -n monitoring deploy/kube-prometheus-stack-grafana -c grafana -- \
      sh -c 'grafana cli --homepath /usr/share/grafana \
             admin reset-admin-password "$GF_SECURITY_ADMIN_PASSWORD"'

It reads the password out of the pod's own environment, so the value is never
typed and never lands in a shell history. Afterwards the database and the
Secret agree, the reloads return 200, and a datasource or dashboard added to
`cluster/apps/` appears without a restart.

`server.root_url` is set to the public address. Without it Grafana builds
redirect and share links from the in-cluster address, and they break the moment
you follow one.

### Headlamp: the cluster, read-only, for the company's own people

`cluster/headlamp/headlamp.yaml` runs Headlamp 0.46 at `headlamp.vteng.io`, in
a layer of its own that no other layer waits on. **The company's own people
sign in, through Hydra, and see the cluster as ClusterRole `view`** — the
people Grafana admits, and for the same reason it is no wider: a
Grafana Viewer already reads every pod's logs through Loki. Every other chuggy
member signs in too, and is refused every read but what every authenticated
caller is given: the API's discovery, and Tekton's version in ConfigMap
`tekton-pipelines/pipelines-info`.

Headlamp redeems the code itself and sends the person's id_token to the API
server as the bearer. The API server verifies it against `https://auth.vteng.io`
by the JWT authenticator gtr declares (`chuggy.k3s.jwtAuthenticators` in
`hosts/gtr/default.nix`), names the person `chuggy:<sub>` — their Kratos
identity id — in group `chuggy:members`, and RBAC decides: one
ClusterRoleBinding gives `view` to the company's own people, each a `User` by
that name, and nothing is bound to the group. Another person is admitted by
adding a `User` `chuggy:<their Kratos identity id>` to that binding, and their
id to Grafana's list in `monitoring.yaml`, which `tests/grafana-sign-in.py`
holds to it.
Headlamp's own ServiceAccount is bound to nothing; the chart's default binding
of it to `cluster-admin` is off, and so is acting as it on a person's behalf.
The authenticator accepts only tokens whose audience is `chuggy-headlamp`,
which is Headlamp's id_tokens and nothing else Hydra issues: another client's
id_tokens carry its own id, and no client is granted `chuggy-headlamp` as an
access-token audience. The `headlamp` check holds each of these.

**What `view` carries here.** Every namespace's workloads, pods, Services,
Ingresses, NetworkPolicies, events, claims and ConfigMaps, each pod's spec and
its logs, and, through the roles Flux and Tekton aggregate into `view`, every
Flux object (a HelmRelease's values included) and every Tekton run. No
ConfigMap or pod environment value here holds a credential: the database
passwords reach their pods from Secrets by `$(...)` expansion.

**What it does not.** No Secret, no write of any kind, no `exec`, `attach`,
`port-forward` or service proxy, and no Roles or bindings. Cluster-scoped
objects other than namespaces — nodes, PersistentVolumes, StorageClasses,
CRDs — are not in `view`, so Headlamp's pages for them answer forbidden. Helm
management in Headlamp and its plugin manager are off.

**Its session.** Hydra's id_token lives 15 minutes. Headlamp asks for
`offline_access` and keeps the refresh token in its own memory, and 0.46
refreshes an id_token that is expired or within ten seconds of it on the
person's next request, so the 15 minutes are not seen. A person is sent back
through Hydra when Headlamp's session (24 hours, the chart's default) or
Hydra's refresh token (`ttl.refresh_token`, 30 days) runs out, or when
Headlamp's pod restarts and forgets every refresh token: auto-login takes them
straight to the sign-in. Headlamp asks for `openid` itself and for what its
scopes name, which is `offline_access` alone; Hydra's scope strategy is
`exact`, so the client is registered with those two and no other.

**On a cold boot** Hydra is down until the API server is up. That holds
nothing: the API server starts and is ready without its issuer, discovers it in
the background every ten seconds, and until it answers refuses a member's
token, which is a sign-in that fails and nothing else.

The client and its secret are out of band, the same rule as Grafana's:

    kubectl -n ory exec deploy/hydra -c hydra -- hydra create oauth2-client \
      --endpoint http://127.0.0.1:4445 --id chuggy-headlamp --name Headlamp \
      --grant-type authorization_code,refresh_token --response-type code \
      --scope openid,offline_access --skip-consent \
      --redirect-uri https://headlamp.vteng.io/oidc-callback
    kubectl create secret generic headlamp-oidc -n headlamp \
      --from-literal=OIDC_CLIENT_SECRET=<the client secret Hydra returned>

Register it with no `--audience`: an audience on this client would let its
access tokens authenticate as well. The Secret carries `OIDC_CLIENT_SECRET`
and nothing else; the client id, issuer, scopes, callback, PKCE and auto-login
are plain values in the HelmRelease. Its namespace is the layer's, so create
the Secret once the layer has applied it. Until the Secret exists the pod waits
in `CreateContainerConfigError` and the `headlamp` layer is not Ready, which
holds nothing else. The release retries a failed install without limit
(`install.remediation.retries: -1`), uninstalling it between attempts, so the
first install after the Secret exists comes Ready with no reconcile by hand.

**After merge**, the two operator steps, in this order:

1. Rebuild gtr at the merge commit, which adds `headlamp.vteng.io` to the
   tunnel and the authenticator to the API server (k3s restarts for it):

       sudo nixos-rebuild switch \
         --flake github:gdoteof/chuggy-fabric/<full-commit-sha>#gtr

2. Route the name to the tunnel, by its UUID:

       cloudflared tunnel route dns 84115dde-a1d0-4e8a-832a-e4da2cf98180 headlamp.vteng.io

Until the first, a person who signs in is refused by the API server; until the
second, the name does not resolve.

### chug.gy's admin sign-in

`cluster/chug-gy/chug-gy.yaml` gives chug.gy an admin dashboard at
`https://chug.gy/admin`. **A person signs in with their chuggy account through
Hydra, and the site asks Keto whether they hold `read_marketing` on
`Site:main`** before it shows anything. Site admins hold it with no tuple
written; anyone else is granted it by a tuple on `Site:main#marketing_readers`.

The browser goes to the public issuer, `https://auth.vteng.io`. The site
redeems the code and fetches the signing keys from hydra-public over the pod
network, so its policy lets it out to hydra-public (4444), keto-read (4466) and
the resolver, and not to the internet.

The client and the Secret are out of band, the same rule as Grafana's and
Headlamp's:

    kubectl -n ory exec deploy/hydra -c hydra -- hydra create oauth2-client \
      --endpoint http://127.0.0.1:4445 --id chuggy-chug-gy --name chug.gy \
      --grant-type authorization_code --response-type code \
      --scope openid --skip-consent \
      --redirect-uri https://chug.gy/admin/callback
    kubectl -n chug-gy create secret generic chug-gy-oidc \
      --from-literal=client-secret=<the client secret Hydra returned> \
      --from-literal=session-key=<64 hex characters from a random source>

Register it with no `--audience`. An access token carries the audiences its
client was granted: the chuggy API and its planes accept
`https://chuggy.vteng.io/api` and the API server accepts `chuggy-headlamp`, so
with no audience none of them accepts a token chug.gy's client gets. The
Secret's mount is optional, so the pod runs without it and the site's admin
pages stay off until it exists.

### Claude's MCP connector

`cluster/chuggy/chuggy-tool-server.yaml` serves chuggy's tools at
`https://mcp.vteng.io/mcp` to a remote MCP client, Claude's apps first. **A
person adds it as a custom connector, with `chuggy-claude` as its OAuth client
ID and no secret, signs in with their chuggy account through Hydra, and the
server then acts as them**: every tool call is the API's to answer under their
own bearer, so they may do through Claude what they may
do in the console. Claude connects from Anthropic's cloud, and its redirect is
on claude.ai.

The client is out of band, the same rule as Headlamp's and chug.gy's. It is a
public client and has no secret, so there is no Secret to create:

    kubectl -n ory exec deploy/hydra -c hydra -- hydra create oauth2-client \
      --endpoint http://127.0.0.1:4445 --id chuggy-claude --name Claude \
      --token-endpoint-auth-method none \
      --grant-type authorization_code,refresh_token --response-type code \
      --scope offline_access \
      --audience https://mcp.vteng.io/mcp --audience https://chuggy.vteng.io/api \
      --redirect-uri https://claude.ai/api/mcp/auth_callback

The two audiences are the tool server's resource, which it verifies a bearer
against, and the API's, which every call it makes is verified against. Hydra
ignores RFC 8707's `resource`, so the server's `/authorize` asks for both
itself, and Hydra grants an audience only to a client registered for it. There is no
`--skip-consent`: a person is shown the consent page before Claude acts as them.

**Not dynamic registration.** Given no client ID, Claude registers a client of
its own, and Hydra's endpoint for that is not enabled here. Beyond assigning a
client's id and secret itself, Hydra's dynamic registration refuses only `metadata`,
`access_token_strategy`, `skip_consent` and `skip_logout_consent`. An open
endpoint would let anyone register a client allowed the API's audience, with
any redirect and any CORS origin. `cluster/apps/ory/hydra.yaml` says the admin
port's reach is what bounds that today.

**After merge**, and once a chuggy release carries the tool server, the
operator steps, in this order:

1. Create the client, as above.
2. Rebuild gtr at the merge commit, which adds `mcp.vteng.io` to the tunnel:

       sudo nixos-rebuild switch \
         --flake github:gdoteof/chuggy-fabric/<full-commit-sha>#gtr

3. Route the name to the tunnel, by its UUID:

       cloudflared tunnel route dns 84115dde-a1d0-4e8a-832a-e4da2cf98180 mcp.vteng.io

Until the first, Hydra refuses the sign-in; until the other two, the name does
not reach the server.

### Flux and Tekton are scraped, and a release has a page

`cluster/apps/release-dashboard.yaml` points Prometheus at the Flux controllers
and at Tekton's, and `monitoring.yaml` has kube-state-metrics read Flux's own
objects, so each layer and source is a series saying whether it is ready and
what revision it holds. That is Flux's documented arrangement; its controllers
report how long they took and never what state an object is in.

The **Chuggy releases** dashboard (`/d/chuggy-releases`) is built on those: the
layers and sources as they stand, the trigger, the release runs by outcome, how
long Flux took over the two release layers, and under them the logs of one run,
of the dump and migration, and of the rollout.
`?var-run=<run>` narrows the run panels to one PipelineRun. Tekton counts runs
by pipeline and not by run, so a single run's detail is its logs, and those are
gone when Loki's retention passes.

A link from that page to its data breaks silently. `tests/release-dashboard.py`
holds the ones its header lists, and what a query means is not among them.

### Chuggy's usage is scraped

`cluster/apps/chuggy-metrics-plane-monitor.yaml` has Prometheus scrape the
metrics plane once a minute: what every run cost and how long it took, every
ended attempt and session turn, every ticket's journal entries, lead and run
times, reworks, cost and escalations, and how many tickets stand in each
phase, by tenant, project and owner. The plane reads each series afresh from
the database, so a total covers every row there is and a restart loses
nothing. **Whoever signs into Grafana can query all of it, every tenant's
included**, as they can every other series. `owner` is the `sub` a member
signs in with, so it narrows a dashboard and bounds nothing.

The **Chuggy usage** dashboard (`/d/chuggy-usage`) is built on those: what ticket
work and chat cost, their tokens and turns, how long agents and CI took and how
attempts ended, where work ran, and tickets by phase. Tenant and Project narrow
it, and Who chooses between everyone and `${__user.login}`, the signed-in
member's own `owner`. The plane names when each series began, and Prometheus
writes a zero at that time, so a range counts a series' first value too.
`tests/usage-dashboard.py` holds each query to the families the plane serves
and to the variables that narrow it.

The **Chuggy tickets** dashboard (`/d/chuggy-tickets`) is built on the same
series: tickets released, landed and revoked, those open by phase and those
escalated, the first-pass rate and reworks, where a result sent a ticket back
from, lead and run time, how long escalations held apart by whether a member
or the scheduler ended them, and what a landed ticket cost. A ticket's owner
is the member who first wrote its draft, so Who narrows it as it narrows the
usage page. Repository narrows it to the tickets that name one clone URL,
shown as its owner and name; All counts a ticket that names none too. The
plane names no ticket, so the page counts them and links to the console for
each one.
`tests/tickets-dashboard.py` holds it as the usage dashboard is held.

The **Chuggy ticket timings** dashboard (`/d/chuggy-ticket-timings`) is the
tickets page's deep dive on time, and each page's header links to the other:
how long work and evaluation cycles took, how a landed ticket's time divides
between its phases, how long evaluation stages, the agent's runs and the wait
for a runner took, and lead and run time. A histogram is drawn as its
distribution, a bar for each bucket counting what fell in it over the
selected time, and work and evaluation cycles a day at a time in a heatmap
too. Tenant, Project, Repository and Who
narrow it as they do the tickets page.
`tests/ticket-timings-dashboard.py` holds it as the tickets dashboard is
held, and each distribution's bars to the buckets of its family.

### Track Record is scraped, and has a page

`cluster/apps/track-record-monitor.yaml` has Prometheus scrape Track Record's
own port for metrics: its hits and misses, the time each hit saved and each
pass took to earn, by namespace and command, as kasofsk/track-record's README
lists them. Unlike the plane's, these are counters the server keeps in memory,
so a restart starts them again and `increase()` is what reads them. The
Ingress does not route to the port, and `track-record-admits-prometheus`
admits Prometheus alone to it.

The **Track Record** dashboard (`/d/track-record`) is built on those: the time
hits saved and passes took to earn, the share saved and the hit rate over the
range, each hour's time and lookups, a row a command, and the server's
requests, latency, sweeps and memory. Namespace narrows everything counted by
record. Time saved counts only hits on records made by track-record v0.2.0 or
later; each command's row also estimates it as its hits at its mean pass,
which counts the hits that do not say. The server's counters carry when each
series began, so a series' first value counts, but for a few minutes after a
command's first hit or pass since a server start every total reads high:
`increase` extrapolates a series only seconds old.
`tests/track-record-dashboard.py` holds its queries to the series the server
serves.

### Runners' reports are scraped

`cluster/apps/chuggy-pool-plane-monitor.yaml` has Prometheus scrape the pool
plane's runners' reports every 30 seconds: each runner's latest report of its
machine and its work, `chuggy_runner_*`, by tenant, by owner and by machine.
The plane holds them in memory, so a restart empties the page until each runner
reports again, and a runner silent for three minutes leaves it. Whoever signs
into Grafana can query them, as they can every other series.

The **Chuggy runners** dashboard (`/d/chuggy-runners`) is built on those: what
each runner is, whether its machine is healthy, what it is doing, and how long
its image pulls and runs take. A runner reports only where its own
configuration turns reporting on. Who opens on the signed-in member's own
runners; Everyone widens it to every member's. Every runner is a member's own,
so the page has no project or pool. The plane stops serving a runner soon after
its last report, so each of the page's tables keys its rows on the last report
seen in the selected time, and a runner that stops reporting reads Offline
instead of leaving the page. A pool-plane release can drop a report period of
counts from its totals, which the manifest's header explains. `tests/runners-dashboard.py` holds it as the
usage dashboard is held, to the families the pool plane serves.

`dashboards/` writes the usage, tickets, ticket timings and runners
dashboards' manifests whole, and each one's test refuses a manifest other
than what its writer writes.

### Control-plane targets are switched off

`kubeControllerManager`, `kubeScheduler`, `kubeEtcd`, and `kubeProxy` are all
disabled. k3s runs the control plane as a single process, so none of them has a
separately scrapeable endpoint. Left enabled they become targets that are
permanently down and alerts that never clear — and an alert you have learned to
ignore is worse than no alert.

### Alerts evaluate, and go nowhere

Alertmanager is disabled. The rules still evaluate and still show as firing in
the Prometheus UI; there is simply nothing to route them to.

Two alerts therefore fire permanently: `Watchdog`, which is designed to, and
`PrometheusNotConnectedToAlertmanagers`, which is the stack correctly noticing
the above. **Both are expected. Anything else firing is real.**

What this costs is worth naming: monitoring here is pull-only. Nothing pages,
nothing mails, nothing posts to a channel — you find out by looking. That is a
fair trade while one person watches one box, and it is the first thing to
revisit when that stops being true.

### The storage numbers are not real

**Know the second sharp edge on `local-path`:** it does not enforce quota. The
[cluster section](#the-cluster) covers what a node-local directory does to
*scheduling*; this is what it does to the *numbers*. A PVC is a directory on the
root filesystem, so the `20Gi` on Prometheus and the `5Gi` on Grafana are what
was requested, not a ceiling.

The tell is that every volume reports the same figure —
`kubelet_volume_stats_used_bytes` reads identically for all four PVCs on this
box, because it is measuring one filesystem four times.

So Prometheus is bounded by `retention: 15d`, not by its claim, and the only
honest storage signal on this node is root disk usage. Watch that. Ignore the
per-volume percentages, and do not write an alert against them.

### Grafana's memory, and the GOMEMLIMIT trap

Grafana runs with a 1Gi limit and a 256Mi request. It arrived at 512Mi and was
OOMKilled on roughly an 18-minute cycle — four restarts in the 35 minutes after
the stack first came up.

**Do not set `GOMEMLIMIT` from `grafana.env`.** The chart already emits it,
wired by `resourceFieldRef` to whatever `resources.limits.memory` says, and
offers no values key to override it. A second one merges by name into a single
entry carrying both `value` and `valueFrom`, which the API server rejects:

    spec.template.spec.containers[2].env[8].valueFrom: Invalid value: "":
    may not be specified when `value` is not empty

Helm cannot patch that, the release stalls on `RetriesExceeded`, and Grafana
stays on the old spec and keeps dying — a fix that ships without taking effect,
which is the worst shape a fix can have. Raise `resources.limits.memory`
instead; the soft ceiling moves with it.

That ceiling was never the problem, though, and the reasoning that first put it
there was wrong. Go paces the heap against the live set rather than growing to
fill the limit, so at 512Mi it was already collecting hard with the heap pressed
against the cap — leaving no room for what the runtime does not account for,
which here is the page cache behind the mmap'd bleve index Grafana 13 keeps at
`GF_UNIFIED_STORAGE_INDEX_PATH`. The cgroup went over on memory Go was never
counting. Raising the limit fixes that; lowering the soft ceiling would have
made it worse.

### Logs

`cluster/apps/logging.yaml`, and it is a separate file from `monitoring.yaml`
on purpose: two charts, two release lifecycles. An upgrade of
kube-prometheus-stack should not be able to take logging down with it, and
deleting one file should leave the other standing.

| | |
|---|---|
| Loki | 7.3.0, single binary, filesystem storage on a 20Gi `local-path` claim |
| Alloy | 1.12.0, a DaemonSet reading `/var/log/pods` on every node |
| datasource | a labelled ConfigMap, picked up by Grafana's sidecar |

The datasource is a ConfigMap here rather than more `kube-prometheus-stack`
values so that adding logs costs no upgrade of the metrics release. It landed
in Grafana only after a restart, though, for a reason that has nothing to do
with Loki — see [that Secret is only read
once](#that-secret-is-only-read-once-and-the-sidecars-pay-for-it).

Nothing new is exposed and there is no second credential. Loki has no ingress:
Grafana proxies the queries in-cluster and the browser only ever talks to
Grafana, so whoever Grafana admits reads every stream: the admin and the
company's own people.

Query it in Grafana under **Explore → Loki**. Each stream carries `namespace`,
`pod`, `container`, and `app` — the last so a log query names a workload the
same way a Service selector does:

    {app="chuggy-api"}
    {namespace="chuggy"} |= "error"

**It is not Promtail.** Promtail is the collector every Loki tutorial still
names and it reached end of life in March 2026. Alloy replaced it, and the
pipeline in `logging.yaml` is the same four stages Promtail ran — discover
pods, turn each into a log path, parse the CRI framing, push — written in
Alloy's syntax rather than a `scrape_config`.

#### What the chart defaults would have installed

Loki's chart is written for a cluster that is not this one. Left alone it
brings MinIO, two memcached pools, an nginx gateway, a canary DaemonSet and a
test pod — roughly 10Gi of requests before a single log line arrives. Each is
switched off explicitly in `logging.yaml`, and each is a thing a larger
deployment would want back.

Three of its defaults are load-bearing rather than merely large, and all three
fail in ways that do not name themselves:

- `auth_enabled` defaults to **true**, which makes Loki multi-tenant and makes
  every read and write require an `X-Scope-OrgID` header. The symptom is a
  datasource that looks right and answers `no org id`.
- `replication_factor` defaults to **3**. One ingester cannot replicate to
  three, and it declines to start.
- `retention_enabled` on the compactor defaults to **false**, so
  `retention_period` is a number Loki reads and ignores. Nothing tells you; the
  disk simply grows. Both are set, and the period is 15d to match Prometheus.

#### Two things about reading logs off a node

**k3s writes real files under `/var/log/pods`.** On some runtimes those entries
are symlinks into the container runtime's state directory, and a collector that
mounts only `/var/log` finds dangling links. Here `readlink -f` on a pod log
resolves to itself, so the one `/var/log` mount is the whole of what Alloy
needs. That is worth re-checking rather than assuming if this ever runs on
something other than k3s.

**Alloy runs as uid 0, and that is not incidental.** `/var/log/pods` is
`0750 root:root`. A collector that cannot read it does not crash — it reports
healthy and ships nothing, which is the failure shape you would find out about
from an empty Grafana a week later.

Its read offsets live on a `hostPath` at `/var/lib/alloy` rather than the
chart's default of the container's writable layer. A restart discards that
layer, and an Alloy that has forgotten how far it read starts every log file on
the node again from the beginning. This is a cache and not state, which is why
it is a plain `hostPath` and not a `chuggy.state` directory — losing it costs a
duplicate ingest and nothing else, and `modules/chuggy-state.nix` is for data
that must outlive the object mounting it.

#### The storage numbers are not real here either

Loki's 20Gi is a `local-path` claim, so it is a request and not a ceiling — the
[same sharp edge](#the-storage-numbers-are-not-real) as Prometheus and Grafana.
`retention_period: 360h` is what actually bounds it. Root disk usage remains the
only honest storage signal on this node.

## The chuggy control plane

One process per responsibility, all out of one image:

| Workload | Command | Database role | Listens |
|---|---|---|---|
| `chuggy-api` | `src/roots/nativeHttp.ts` | `chuggy_api` | yes, 3000 |
| `chuggy-ticket-service` | `src/roots/ticketService.ts` | `chuggy_ticket_service` | no |
| `chuggy-scheduler` | `src/roots/scheduler.ts` | `chuggy_scheduler` | no |
| `chuggy-finalizer` | `src/roots/finalizer.ts` | `chuggy_finalizer` | no |
| `chuggy-worker-plane` | `src/roots/workerPlane.ts` | `chuggy_worker_plane` | yes, 3001 |
| `chuggy-pool-plane` | `src/roots/poolPlane.ts` | `chuggy_pool_plane` | yes, 3002, and its runners' reports on 3005 |
| `chuggy-access-plane` | `src/roots/accessPlane.ts` | `chuggy_access_plane`, for invite links alone: roles are Keto's and people Kratos's, over their APIs | yes, 3003 |
| `chuggy-metrics-plane` | `src/roots/metricsPlane.ts` | `chuggy_metrics_plane`, reading the columns its series are made of and writing nothing | yes, 3004 |
| `chuggy-agreement-plane` | `src/roots/agreementPlane.ts` | `chuggy_agreement_plane`, adding agreements and never altering or removing one | yes, 3006 |
| `chuggy-tool-server` | `src/roots/toolServer.ts` | none: it calls the API under each caller's own bearer | yes, 3007 |

Plus `chuggy-migrate-<commit>-registry`, a Job that dumps the database and then
applies the schema, named by a release for the chuggy commit it applies it
from. It waits for the database in
one initContainer, dumps it in the next, and then migrates once,
`backoffLimit: 0`.

**A release rolls out in order: the dump, the migration, the services.** The
Job is a Flux layer of its own, `chuggy-migrate`, and the services are another,
`chuggy`, which depends on it; `apps` applies neither. So the services of a
release are applied only once its Job has completed, and when the dump or the
migration fails they stay as they were: `chuggy` reads `DependencyNotReady` and
applies nothing. That holds every later change to the services as well, until
a release of another chuggy commit replaces the Job or a person clears it.
Nothing restores the dump — it is on the `chuggy-dumps`
volume for a person to restore from.
`cluster/chuggy-migrate/chuggy-migrate.yaml` argues the order and says what it
costs.

**Retrying the Job was never able to survive the NetworkPolicy warm-up, and the
rig says so.** kube-router admits a pod *IP*, and it needs a few seconds after
that IP appears; a failed Job pod is replaced rather than restarted, so each
attempt is a fresh address starting the same wait from nothing. A Job of this
shape whose container connects once produced five consecutive pods with five
distinct IPs, over 2m42s, every one refused. A pod that asked again inside the
same sandbox was admitted on its second attempt, two seconds in. That is also
why the api, the ticket service, the scheduler and the finalizer
each wait the same way before their process starts: a process whose first
connection is refused exits, and a restart on a rollout reads like a fault.

**A dump or a migration that fails is terminal and needs a human.** A release
of another chuggy commit carries a Job of another name, but until there is one
nothing about the Job changes and there is nothing for Flux to re-create: it
re-applies an identical `Failed` Job every five minutes, the API server accepts
it as unchanged, and neither runs again. The trigger starts no run for it
either: the run that published that release succeeded.

**The Kustomization reports it.** `wait: true` health-checks every object the
layer applies, and kstatus reads a `Failed` Job as failed, so `flux get
kustomization chuggy-migrate` goes `Ready=False` with the Job in its message,
and `chuggy` behind it reads `DependencyNotReady`. That layer applies the Job
and its script and nothing else, so no other workload is in that bit. It is
still quieter than it sounds: Alertmanager is off and no `Alert` is declared for
`notification-controller`, so nothing routes it anywhere.

Read the pod, fix the cause, then delete the Job so the next reconcile builds it
afresh:

    kubectl -n chuggy logs job/chuggy-migrate-<commit>-registry -c dump
    kubectl -n chuggy logs job/chuggy-migrate-<commit>-registry -c migrate
    kubectl -n chuggy delete job chuggy-migrate-<commit>-registry

Nothing has put this rig in that state — treat it as argued from the mechanism,
not observed.

**The failure that matters is the opposite one, and it is worse: the Job reports
success.** Migration 17 grants EXECUTE on a function `chuggy_boundary_owner`
owns, and it is issued by `chuggy_owner`, the role the Job connects as. Where
`chuggy_owner` is not a member of that role, a GRANT with no grant option goes
one of two ways, and which one decides whether anyone hears about it:

| grantor holds | PostgreSQL answers | outcome |
|---|---|---|
| no privilege on the object at all | `ERROR: permission denied` | transaction rolls back, exit 1, loud |
| **any** privilege, inherited included | `WARNING: no privileges were granted` | statement succeeds granting nothing, **everything commits** |

**A database without that membership is on the warning branch**, by a route
worth spelling out: the function's ACL never names `chuggy_owner`, but it grants
EXECUTE to `chuggy_ticket_service`, and `chuggy_owner` is a member of that
group — so it inherits a privilege, and the check is satisfied.
`has_function_privilege('chuggy_owner', …, 'EXECUTE')` is true while the same
call `WITH GRANT OPTION` is false; that pair is the discriminator. Membership in
every service group is deliberate in `postgres-roles.sql`, so a correctly
provisioned database is on this branch by construction.

Then the Job goes `Complete`, the ledger advances, the grant does not land, and
the API's selector-context reads fail at runtime with `permission denied for
function project_capacity_account`. **Deleting the Job does not fix it** — the
ledger committed, so a re-run has nothing pending and applies nothing. Recovery
is the membership grant plus re-issuing migration 17's grant by hand. Which is
why prerequisite 1 below has to happen *before* the Job runs, not after.

**This rig is past it**, because the roles file has been re-run here: the
membership is in `pg_auth_members`, `WITH GRANT OPTION` on that function is true
for `chuggy_owner`, and the function's ACL carries
`chuggy_api=X/chuggy_boundary_owner`. The step stays ordered where it is,
because a fresh database is the state it is written for.

An image the registry does not hold is not this case — that pod waits in
`ImagePullBackOff` with the Job still active, and publishing the expected digest
is enough.
The Job carries no `activeDeadlineSeconds`, which is the same decision: a
deadline would turn that wait into the terminal `Failed` state above. While it
waits, the services are held as they are for a failure.

The wait for the database is bounded anyway, and does not cost that back: it
runs in the initContainer, so its clock cannot start until the image is on the
node. Thirty attempts and then a non-zero exit, so a database that is genuinely
down ends as a failed Job rather than as a Job that hangs.

The API image already contains every control-plane command: its Dockerfile
copies the whole source tree and sets the API as its default. A release writes
its one digest onto every `image:` field that names it, the Job's included, so
they move together. The migration Job's name changes with chuggy's commit
because Kubernetes makes its pod template immutable; a release that changes
the Job and not that commit is what `force` on its layer is for.

Three of them open no socket, so they have no probe and no Service. They
report an unmet precondition by name and exit; the kubelet restarts them. A
process that is alive and making no progress is therefore invisible to
Kubernetes, and closing that needs a health listener in chuggy itself.

### The network boundary around them

`cluster/apps/chuggy-control-plane-network-policy.yaml` holds eight
NetworkPolicies: one that admits nothing to the four processes with no listener
or to the migration Job, one that admits the API from Traefik, a session pod,
Flux's notification-controller and the tool server alone, and six egress rules
that each state completely where one workload may go. The widest is the
scheduler's, which needs the Kubernetes API server at an address that is a DHCP
lease, so it permits everything but the pod and service networks; the file
argues why and what would narrow it.

**`chuggy-api` is bounded in both directions.** `chuggy-api-egress` admits the
resolver, PostgreSQL, Keto's read and write ports, Hydra's admin port and public
HTTPS on 443, and refuses the rest: every other pod on the cluster, the rig's
own git service, and the house LAN, which the public arm excepts along with the
pod and service networks. That 443 arm is three destinations no rule here can
name as hostnames — OIDC discovery and JWKS against `auth.vteng.io`, which
leaves the cluster and comes back through the tunnel, `api.github.com` for the
installation tokens the pod mints, and `github.com` for a bound repository's
`ls-remote` and `fetch`. It is the only one of these the internet reaches, so it
is the one whose rule fails as an outage rather than as a loop that stalls.

**`chuggy-access-plane` is the one workload outside `ory` admitted to Kratos's
admin port**, which authenticates nobody and makes an identity or a session for
anyone, but for [the identity service](#the-identity-service) on AKS. It finds or makes there the account an invitation names, and reads
there who the people on a list are. `cluster/apps/ory-network-policy.yaml`
admits its pod to that port and to Keto's write port and not to Hydra's admin
port, `chuggy-access-plane-egress` in `cluster/chuggy/chuggy-access-plane.yaml`
is the other half, and `tests/ory-admin.py` and `tests/keto.py` hold both. That
manifest argues what follows: a list of people is answered 503 while Kratos is
not answering, though the pod stays Ready; an invitation asks `api.github.com`
with no credential, out of an allowance GitHub counts against the public
address everything here leaves by; and the account an invitation makes signs in
with GitHub and no other way.

**`chuggy-metrics-plane` admits Prometheus alone, and reaches the resolver and
PostgreSQL alone.** No path it serves takes a token, and `/metrics` answers
whoever reaches it with every tenant's usage at the cost of a full aggregate,
so its ingress policy is all that keeps that from the pod network. It verifies
no token, so it has no public arm. Both policies are in
`cluster/chuggy/chuggy-metrics-plane.yaml`, and `tests/metrics-plane.py` holds
them.

**`chuggy-agreement-plane` admits Traefik alone, and reaches the resolver,
PostgreSQL and public HTTPS alone**, the last for its issuer's discovery
document and key set. What it keeps is people's agreements to the policies the
deployment names, and the address and user agent each was made from; the
address is what Cloudflare's edge reported, and proves nothing. Both policies
are in `cluster/chuggy/chuggy-agreement-plane.yaml`, and
`tests/agreement-plane.py` holds them.

**`chuggy-tool-server` admits Traefik alone, and reaches the resolver, the API
and public HTTPS alone**, the last for its issuer's discovery document and key
set and for the GitHub `read_docs` reads chuggy's docs from. It holds no
database and has no arm to PostgreSQL. Both policies are in
`cluster/chuggy/chuggy-tool-server.yaml`, and `tests/tool-server.py` holds
them.

**`chuggy-pool-plane` admits Traefik to its port and Prometheus alone to its
runners' reports.** The reports take no token and name every runner by tenant,
project and owner, so they have a port and a Service of their own, and neither
public route to the plane, its Ingress or the registry front's middleware,
names that Service. The policy is in `cluster/chuggy/chuggy-pool-plane.yaml`,
and `tests/pool-plane-metrics.py` holds it and the routes.

**`chuggy-ui` is selected by none of the eight, in either direction**, and that
is the state this PR leaves it in rather than a decision it argues. It is the
console: nginx serving static files, reached from Traefik, with no `proxy_pass`
in it — the browser reaches the API through Traefik and this pod opens no
connection to it. Nothing here restricts what may reach it or where it may go.
Bounding it is worth doing and is not this change.

**No probe has been run through any of these.** They were built against the API
server and their selectors checked against the labels the cluster carries, but
none has been applied to the running rig. Three are worth watching on the first
reconcile: both rules on `chuggy-api`, the ones standing in front of something
that already works, and the egress rule on `chuggy-migrate`, standing in front
of the one thing that has to work before anything else does.

### Before any of it runs

What a person does before a box's first release, each step argued in the file
that needs it. **Steps 1 and 4 finish before 2, and nothing here can enforce
that**: the trigger starts a box's first release without being asked and Flux
applies it as soon as it is published, so the two release layers are suspended
before anything else, and what a human must do to the database is done before
they are resumed.

    flux suspend kustomization chuggy-migrate chuggy

1. **Run kasofsk/chuggy's roles file, from the commit about to be released.**
   [Generated credentials](#generated-credentials) gives the command and what
   precedes it, `systemctl is-active chuggy-secrets-sync` saying `active`.
   `chuggy-pg-role-env` hands the file one variable for each key of
   `chuggy-postgres-credentials`, `CHUG_PG_CONFIGURATION_IMPORTER_PASSWORD`
   among them, and the file re-issues every password it reads.

   It is first because of two memberships no migration can grant itself.
   `chuggy_owner` in `chuggy_boundary_owner` is what makes migration 17's
   `GRANT EXECUTE` land: without it 17 commits while granting nothing, and no
   re-run of the Job repairs that. `chuggy_configuration_importer_login`
   in `chuggy_configuration_importer` is everything the importer may do,
   because it connects as the login and sets no role. Read that they landed:

   ```sh
   kubectl -n chuggy exec postgres-0 -- \
     psql -U postgres -d chuggy -Atc \
     "SELECT r.rolname, count(am.member) FROM pg_roles r
        LEFT JOIN pg_auth_members am ON am.roleid = r.oid
       WHERE r.rolname IN ('chuggy_boundary_owner',
                           'chuggy_configuration_importer')
       GROUP BY 1 ORDER BY 1;"
   kubectl -n chuggy exec postgres-0 -- \
     psql -U postgres -d chuggy -Atc \
     "SELECT r.rolname, m.rolname FROM pg_auth_members am
        JOIN pg_roles r ON r.oid = am.roleid
        JOIN pg_roles m ON m.oid = am.member
       WHERE r.rolname IN ('chuggy_boundary_owner',
                           'chuggy_configuration_importer');"
   ```

   The first prints a row for each of the two roles, and a missing row is a
   name this database does not have: `-Atc` prints nothing and exits 0 for an
   empty result, so without it a mistyped name and an absent grant look the
   same. The second lists `chuggy_boundary_owner|chuggy_owner` and
   `chuggy_configuration_importer|chuggy_configuration_importer_login` among
   its rows.
2. **Resume the two layers**, as [Operating a release](#operating-a-release)
   does. The trigger has published the first release by then or publishes it
   unasked, and its Job migrates the database as soon as the layers read it.
3. **The artifact directory is the host's.** `chuggy.state.artifacts.path`
   names it and the state module creates it, with the owner and mode its
   options state. `cluster/apps/chuggy-artifacts.yaml` binds
   `/var/lib/chuggy/artifacts`, which is what both hosts here set. The claim
   going `Bound` says nothing of the directory, because binding is two API
   objects agreeing; `test -d` on the node does.
4. **See that PostgreSQL accepts what the Secret holds.** A green
   `chuggy-secrets-sync` proves the host and the cluster hold one value and
   nothing about the server. The roles file re-issues every password it names,
   so a run of it with values other than `chuggy-postgres-credentials` holds
   leaves each pod refused at its next start. Authenticate as each login that
   Secret has a key for before step 2.
5. **Make the control plane's Secrets that no unit generates**, by hand. A
   value never goes in this repository, which is public. The manifest named
   carries the command and argues it: `chuggy-finalizer-credentials` in
   `chuggy-finalizer.yaml`, `chuggy-github-app-portal` and
   `chuggy-github-app-portal-client` in `chuggy-api.yaml`, and
   `chuggy-github-app-worker` in `chuggy-worker-plane.yaml`, and, once Track
   Record answers, `track-record-chuggy-runners` in
   `cluster/track-record/track-record.yaml`. The two Apps' keys
   are the host's own key files, copied: `keySecret` beside each App's
   `privateKeyFile` on the host is the name, and `tests/forge-app-key.py`
   holds the manifests to it. A pod whose Secret is missing is never built,
   under one of two names: a `secretKeyRef` env gives
   `CreateContainerConfigError`, a mounted Secret gives `ContainerCreating` on
   a `FailedMount`.
6. **Establish the first recovery epoch**, as a Secret and a row that carry the
   same value. `chuggy-recovery-epoch` is read by both the scheduler and the
   finalizer, and the row is what they fence against; no migration writes it,
   because the table is created empty. `chuggy-finalizer.yaml` carries the two
   commands. The value is generated, never written down here.

### Signing in with GitHub

The login page at `id.vteng.io` opens on GitHub alone, through the
`chuggy-portal` App, and keeps the password form behind `Use a password`. **It
signs in an identity that already holds the GitHub account, and makes one only
for a person the access plane's gate admits.** An account no identity holds
falls through to registration, and before Kratos stores anything it asks the
plane whether the browser holds an open invite link whose maker may make
accounts. Admitted, the person is given an identity and signed in. Refused,
they are sent to `https://chuggy.vteng.io/invite` with the flow's id and no
identity. Registering with a password asks the same gate with no token and is
always refused.

`id.chug.gy` offers Google beside it, by the variables in
`cluster/aks/ory/aks.yaml` and its mapper, `cluster/aks/ory/oidc.google.jsonnet`,
under the same gate, and makes an identity only of an address Google verified.
A person whose identity holds only GitHub links Google at `/settings` first:
until then the gate takes them for a stranger. `tests/aks-kratos-providers.py`
holds it. Sign-up there without an invite is off
([Opening sign-up](#opening-sign-up)).

An identity also holds an account because its owner, signed in by password or
by passkey, pressed `Link GitHub` on `https://id.vteng.io/settings`, or because whoever
wrote it through Kratos's admin API gave it
`credentials.oidc.config.providers` with `provider: github` and the account's
numeric id as `subject` — the `id` that `https://api.github.com/users/<login>`
prints. A registration, and a link made on the settings page, each leave that
person's GitHub access token for the App, and a refresh token where the App
issues one, in Kratos's database, encrypted, where the admin API returns them;
a credential written through the admin API leaves none.
`cluster/apps/ory/kratos.yaml` argues the configuration and
`tests/kratos-github.py` holds it. `cluster/apps/ory/ui/login.hbs` draws the
card over one image's markup, and `tests/ory-ui-view.py` refuses another image
until the view names it.

**A passkey is enrolled at the id host's `/settings` and offered on the card
that confirms a signed-in person, not on the card that signs one in.** That
card is the fresh sign-in a destructive approval asks for (`prompt=login`),
which a round trip to GitHub cannot answer. Registering with a passkey asks
the gate with no token and is always refused, as a password is, and leaves the
credential the browser made in the person's passkey manager. The relying party
is `id.chug.gy`, restated for AKS over the `id.vteng.io` gtr's `kratos.yaml`
names, and it cannot move: a browser binds a passkey to it, and another id
strands every enrolment. Kratos at the pinned version asks the browser, and
nothing in `kratos.yaml` sets, for a platform authenticator, which leaves a
security key out; for a discoverable credential; and for user verification
preferred, not required, so `amr` naming `passkey` does not say the person was
verified. Once an identity holds a passkey its settings page offers `Unlink
GitHub`. A person who unlinks it signs in at the ordinary card by following
`Use a password` and taking the passkey their browser offers in the E-Mail
field's autofill; a browser that offers none leaves them no way in there, and
that is accepted.

This was run against the pinned Kratos, Hydra and UI images with this tree's
views, `localhost` as the relying party, a virtual authenticator in a headless
browser and no edge; `Unlink GitHub` only on an identity written through the
admin API. It was not run on `id.chug.gy` in a real browser, with a real
authenticator and its autofill, through the console's `/invite` page, or on a
refresh through GitHub.

**Three things come before the merge that deploys it, and nothing here can
enforce the order.** Two are in the App's settings at GitHub,
`https://github.com/organizations/kasofsk/settings/apps/chuggy-portal`:

1. **A callback URL**,
   `https://id.vteng.io/self-service/methods/oidc/callback/github`, added
   beside the ones already there. GitHub accepts a `redirect_uri` only when it
   is on that list. Without it Kratos starts and shows the button, and GitHub
   refuses the request the button makes; password sign-in is untouched.
2. **The account permission "Email addresses", read-only.** Kratos's
   `github-app` provider lists the account's addresses on every sign-in and
   fails the sign-in when GitHub refuses, though only a registration uses the
   answer. Without it a person authorizes at GitHub and lands on
   `id.vteng.io/error` under an upstream error naming
   `GET https://api.github.com/user/emails`.
3. **The Secret `kratos-github-app-portal-client` in `ory`**, holding the App's
   client secret. It is the value `chuggy-github-app-portal-client` carries in
   `chuggy`, read from the same root-only file on the node,
   `/var/lib/chuggy/secrets/github-app/chuggy-portal-client-secret`;
   `cluster/apps/ory-namespace.yaml` carries the command and says why it is
   not the other copy's. The client id needs no Secret and is in
   `kratos.yaml`: GitHub publishes it, as `client_id` at
   `https://api.github.com/apps/chuggy-portal` and as Client ID on the
   settings page.

   Kratos starts on an empty client secret and fails every GitHub sign-in at
   the exchange, so read that the key holds something, without printing it:

   ```sh
   kubectl -n ory get secret kratos-github-app-portal-client \
     -o jsonpath='{.data.client-secret}' | base64 -d | wc -c
   ```

**Merged before the Secret exists, it leaves sign-in up and holds every
release.** `cluster/apps/ory-kratos.yaml` says how: the new Kratos pod is never
built, the old one serves on from a ConfigMap that is already pruned, and
`apps` reads not-Ready, with `chuggy-migrate` and `chuggy` held behind it.
Making the Secret is the repair. After a merge in the right order,
`kubectl -n ory rollout status deployment/kratos` returning is the Secret
resolved, and the login page carrying `Sign in with GitHub` is the method
served.

**The plane admits Kratos before Kratos asks it, and nothing on the rig
enforces that order.** The hook is under `cluster/apps`, which a merge
applies; the element of the plane's ingress policy that admits Kratos is under
`cluster/chuggy`, which a release applies. `tests/kratos-github.py` refuses a
tree that has the first without the second, so what can still be wrong is the
rig: the hook merged while the release running there is older than the
policy, or than the plane that serves the gate. Nobody is admitted by any of
it, and signing in is untouched. A person whose GitHub account no identity
holds is shown `id.vteng.io/error` in place of the console: at once where the
plane answers and has no such route, and after three attempts and about three
seconds where it is down or its policy refuses Kratos, which
`cluster/chuggy/chuggy-api.yaml` records a policy here doing rather than
dropping. The error behind that page is Kratos's own, and for a call that was
not answered it names the gate's address inside the cluster.

**None of this has been run against GitHub, and registration has not been run
against the access plane.** Signing in was run against the pinned Kratos and
Hydra images and a stand-in for GitHub's two hosts: sign-in for an identity
that holds the account, the failure on the email addresses, linking and
unlinking, and a Hydra login challenge completed by a GitHub sign-in.
Registration was run against the Kratos the pinned image carries and nothing
else, started on the files this tree mounts, with stand-ins for GitHub's two
hosts and for the plane's gate: the gate admitting and refusing, a password
refused, the plane down, without the route, and never answering, and a cookie
holding the text Kratos skips a hook on. It was not run through Hydra, the
edge or the console. The permission's name, and what GitHub does with a
callback it does not list, are GitHub's documentation.

### Opening sign-up

At `id.chug.gy` a person can be let to sign up without an invite: with GitHub,
with Google, or with an e-mail address and a code mailed to it, adding a
password in settings afterwards. **It is off.** All of it is one Kustomize
component, `cluster/aks/ory/open-sign-up/`, and gtr has none of it.

| | Closed, as now | Open |
|---|---|---|
| GitHub, Google | an identity for a browser holding an open invite link | an identity where the provider verified the address |
| E-mail and a code | refused, and nothing is mailed | an identity once the right code comes back |
| Password, passkey | refused by the access plane's gate | the same, and added in settings |
| Signing in by a mailed code | no | yes, to any stored address |
| Changing the address in settings | yes | no |
| Recovery | off | off: a person who forgot a password signs in by code |

The rate limits on `id.chug.gy` are the same in both.

**Before opening it**, two things nothing here can hold:

1. **Review the stored addresses nobody verified.** Open, every address stored
   with an identity is a way to sign in as it, verified or not, so whoever
   reads mail at a mistyped one gets that person's identity. List them, and
   correct or delete each, or have its owner verify it:

   ```sh
   kubectl -n ory exec deploy/kratos -c kratos -- \
     kratos list identities --page-size 500 --format json \
     --endpoint http://127.0.0.1:4434 |
     jq -r '.next_page_token as $next
       | (.identities[] | . as $i | .verifiable_addresses[]?
         | select(.verified | not) | [$i.id, .value] | @tsv),
         (if ($next // "") != "" then "more: --page-token \($next)" else empty end)'
   ```

2. **The access plane's gate is up**, because every refusal in the table is its
   answer: `kubectl -n chuggy rollout status deployment/chuggy-access-plane`.
   While it is down nobody it would refuse is made an identity, and each is
   shown an error page in place of the refusal.

**To open it**, add one line to `cluster/aks/ory/kustomization.yaml`:

```yaml
components:
  - over-gtr
  - open-sign-up
```

It goes after `over-gtr`, which sets one of the same variables. **To close it**,
take the line out: identities made meanwhile stay, and one whose only way in
was a mailed code cannot sign in until it is opened again. The checks
`aks-open-sign-up`, `aks-kratos-providers` and `aks-entry-point` hold the live
render closed and refuse that line, so the commit that opens sign-up changes
what they hold.

`tests/aks-open-sign-up.py` renders both states and holds each. No check runs
Kratos.

### Storage, and what it does and does not survive

Artifacts are a static `PersistentVolume` over a host directory, in a
`chuggy-retained` StorageClass that provisions nothing and reclaims `Retain`.
Deleting the claim leaves the data and leaves the volume `Released`, which an
operator has to clear before it binds again. The finalizer, the worker plane
and the API write it; the ticket service reads it read-only.

**PostgreSQL is not on that.** `pgdata-postgres-0` is still a dynamically
provisioned `local-path` claim with `Delete` on it, holding live data. Moving it
means stopping the database, copying the data directory, and deleting and
recreating the claim — destructive work on a running rig, and its own change.

Neither claim is proved against a reboot. `Retain` and a host path are the
argument, not the evidence: nothing here has replaced a pod and read the data
back, and nothing has rebooted the box. What would prove it is exactly that —
write through the finalizer, delete the pod, read through the API; then reboot
and repeat.

**Database dumps have a volume, and the migration Job writes to it.**
`cluster/apps/chuggy-dumps.yaml` declares a volume in the same class over
`chuggy.state.dumps.path` and a claim in `chuggy`, and the migration Job's
`dump` container mounts that claim. Before it migrates, the Job writes an
archive of the `chuggy` database and the server's roles there, and keeps as
many as `CHUG_DUMP_KEEP` in its manifest says; the server's other databases,
Ory's among them, are not in it. It is on the same disk as the database: a dump
kept there protects against a migration that damages the data, not against
losing the disk, and it is not the off-installation backup
`docs/bootstrap-and-recovery.md` calls for. Nothing restores from it
automatically.

## Giving someone else access

Two separable questions, and conflating them is the trap: *what may they do*
(authorization) and *how do they reach the API* (transport).

### Deploying is a git question, not a cluster question

Cluster state comes from `cluster/`, so the way to let someone ship
something is a pull request, not a kubeconfig. Flux applies it and the audit
trail is the commit history.

Notice the converse, because it is the part that bites: **kustomize-controller
applies this directory as cluster-admin**, so anyone who can merge to `main` can
grant themselves anything — including by editing `cluster/apps/dev2-access.yaml`.
Branch protection is the real security boundary. RBAC only constrains what they
can do with `kubectl`.

That leaves debugging — logs, describe, exec, port-forward — as the only thing
that genuinely needs API access.

### Why not SSH, and why not a client certificate

Handing over an SSH key grants everything, with no dial to turn:

- `security.sudo.wheelNeedsPassword = false`, so `wheel` is root.
- `/etc/rancher/k3s/k3s.yaml` is mode 0644, so even a user kept out of `wheel`
  reads it.
- That kubeconfig authenticates as `system:admin` in group `system:masters`,
  which the API server special-cases *before* RBAC runs. It cannot be scoped and
  it cannot be revoked without rotating the cluster CA.

Note what this means for `--write-kubeconfig-mode=0644`: its justification is
that geoff is the only human with a shell, which stays true as long as access is
granted the way below. Give anyone a shell and that mode has to drop to 0600
first.

Kubernetes has no user database either — an identity is an x509 CN/O or a token.
Client certs are the usual reflex and the wrong one for a person: **the API
server has no CRL support**, so an issued cert stays valid until the cluster CA
rotates. Deleting a ServiceAccount invalidates every token ever minted for it, at
once. `kubectl create token` caps at 365 days here and re-issuing is cheap, so
prefer a short duration.

### Transport: the mesh, not the tunnel

The API stays off the internet. A peer joins the WireGuard mesh and dials
`10.100.0.1:6443`, which is already on the API certificate's SANs — that is what
`chuggy.k3s.apiSans` was staged for.

The tunnel was the tempting alternative, since it needs no router configuration.
It was rejected: without a Cloudflare Access policy the route is 6443 on the
public internet, and with one, a third party sits in the auth path. See
[What is and is not exposed](#what-is-and-is-not-exposed).

The mesh costs a **UDP 51820 port-forward and dynamic DNS**, which is item 1 of
[Remaining](#remaining) — needed for spot agents regardless, so it is scheduled
work being done early rather than new work.

Two things the router needs, and the second is easy to miss:

- Forward **UDP 51820 only** to the node. Not TCP, nothing else.
- **Reserve the node's DHCP address first.** `192.168.0.114` is a lease, not a
  static address. A forward pointing at an address the node can lose is a
  failure that shows up weeks later as "the mesh stopped working."

### What the roles carry

`cluster/apps/dev2-access.yaml` binds `view` cluster-wide, `edit` in the
`chuggy` namespace, and a two-rule `node-reader`. Landing it in `cluster/apps/`
*is* applying it — there is no separate apply step.

| | `view`, everywhere | `edit`, in `chuggy` |
|---|---|---|
| pod logs | yes | yes |
| exec, port-forward | no | yes |
| secrets | no | **read and write** |
| nodes | `kubectl top` only | — |

`node-reader` exists because `view` grants nodes only under `metrics.k8s.io`, so
`kubectl get nodes` is otherwise denied — a papercut, given it is the first thing
anyone types.

`edit` reading secrets in `chuggy` is the line to be deliberate about. It is what
`edit` means, so anything that must stay private to the cluster operator does not
belong in that namespace.

### Setting it up

1. **Turn `PasswordAuthentication` off, from the console.** Dropping
   `trustedInterfaces` means a mesh peer reaches sshd where before only the LAN
   did. A key is still required, so this is not a hole — but a password prompt
   facing one more network is not worth keeping.
2. Router: DHCP reservation for the node, then forward UDP 51820 to it.
3. They run `wg genkey | tee private.key | wg pubkey` and send the **public** key
   only.
4. Add them to `chuggy.wireguard.peers` with a `/32` from the human range, then
   `nixos-rebuild switch`.
5. Push `cluster/apps/dev2-access.yaml`. Flux applies it within 5 minutes.
6. `kubectl create token dev2 -n chuggy --duration=720h`. Send them that and the
   cluster CA out of `/etc/rancher/k3s/k3s.yaml` — never the kubeconfig itself,
   which carries the `system:masters` client cert.

Their `wg0` points at the node's public endpoint with
`AllowedIPs = 10.100.0.1/32`, and their kubeconfig at `https://10.100.0.1:6443`.
Revoke by deleting the ServiceAccount, removing the peer, or both — the first
kills the credential, the second kills the route.

## Scaling out to spot workers

Not built. What is in place, what it costs, and what remains.

### Why WireGuard, and what it gives up

Tailscale was removed in favour of raw WireGuard: no third-party control plane, no
account to be logged out of, fully declarative, and free. It is the right call for
a small fixed set of machines.

**Be clear about the one real loss.** Tailscale's main value here was NAT
traversal — STUN hole-punching with DERP relays as a fallback — so a box behind a
home router was reachable without touching the router. Raw WireGuard has none of
that, and **k3s agents dial the server**, so the server must be reachable. The GTR
sits behind a TP-Link at `192.168.0.1`. That means:

- **A UDP port-forward of 51820** to the node, configured on the router. Without
  it no cloud agent can establish a tunnel, and there is no relay to fall back on.
- **Dynamic DNS**, because a residential IP is not stable. The agents need a name
  that keeps resolving after the ISP changes the address.

Neither is hard, but both are outside this repo — they live in the router and in
DNS, and nothing here will tell you when they break.

### In place

Firewall opens 51820/udp (WireGuard) globally, because a peer's first packet
arrives from wherever it happens to be. 6443 (API) and 8472/udp (flannel VXLAN)
are open only from the ranges in `chuggy.k3s.apiAllowedSources`, which is why
the mesh range has to be on that list — `wg0` is deliberately **not** a trusted
interface. It was, on the theory that trusting it kept 6443 and 8472 off the
LAN-facing rules; it never did, since those ports were opened globally either
way, and the trust meanwhile exposed every other listening port on the box to
any peer. A peer now gets 22, and 6443 and 8472/udp from its own range, and
nothing else.

`10.100.0.1` is already on the API certificate's SANs, so a peer's kubectl
verifies TLS without any per-client certificate work. The durable node is
labelled.

The private key is generated on the host at first activation and never leaves it.
**No key material belongs in this repo** — peers carry public keys only, which are
not secret. This repository is public.

### Remaining

1. **Port-forward UDP 51820 and set up dynamic DNS.** See above.
2. **Get the node token to the cloud side.** It is at
   `/var/lib/rancher/k3s/server/node-token` and is a joining credential — cloud
   provider secret store, or sops-nix/agenix if it must be declared.
3. **Solve peer churn.** NixOS WireGuard peers are declarative, so adding one is a
   rebuild — which does not fit instances that appear and vanish. The pattern that
   does fit: **pre-allocate a pool of worker slots.** Generate N keypairs offline,
   bake the public keys into `chuggy.wireguard.peers` with fixed addresses
   (`10.100.0.10/32` upward), and keep the private keys in the cloud secret store.
   A launching instance claims an unused slot and comes up as an already-known
   peer, with no server rebuild.

   Costs: concurrency is capped at N until you rebuild to raise it, slot claiming
   needs some coordination (an ASG instance index is usually enough), and a
   reclaimed slot reuses a key a previous instance held — fine inside a trust
   boundary you own, but rotate periodically. The escape hatch is
   `wg set wg0 peer ...` at runtime, which works but does not survive a reboot and
   drifts from the declared config.
4. **Taint the spot agents** so only work tolerating eviction lands there. Spot
   instances are reclaimed with roughly two minutes' notice; nothing holding a PVC
   or unreplicated state should be schedulable onto them.

## Adding the second box

Start from `hosts/example/`, not from `hosts/gtr/`. The example is a complete
host that holds none of gtr's disks, addresses, names, keys or peers, and it is
in `nixosConfigurations` so that `nix flake check` keeps it building. Copying
gtr instead means deciding, line by line, which of its values were about gtr —
and the ones that are easy to miss are the ones that do nothing visible when
they are wrong.

1. Copy `hosts/example/` to `hosts/<name>/`.
2. `nixos-generate-config` on the new machine and **replace**
   `hardware-configuration.nix` with its output. The one in the example builds
   and will not boot: nothing on your machine is labelled `nixos` unless you
   labelled it.
3. Set the hostname, and add a radio blacklist if the box has radios — `lspci -k`
   will tell you what they are. Blacklisting `iwlwifi` on a box with a MediaTek
   card silently does nothing. The `warnings` block at the bottom of the file
   names the host it is on, so from here on the rebuild warnings are about your
   box and not the example's; two of them go quiet when steps 4 and 5 are done,
   and the plaintext-ingress one stays on until something terminates TLS. Keep
   it — a warning you are meant to still be seeing is not a warning to delete.
4. Replace every address — the LAN range, the mesh address and the API SANs. The
   example uses RFC 5737's documentation ranges throughout, 192.0.2.0/24 for the
   LAN and 198.51.100.0/24 for the mesh, so an unedited copy reaches nothing
   rather than coming up on a network that is somebody's. Nothing refuses it:
   the host has to keep evaluating or `nix flake check` stops building it, so an
   unedited copy warns at every rebuild instead.
5. Point `chuggy.flux.repositoryUrl` at **your** repository. The example names
   RFC 2606's `git.example.com`, which resolves for nobody; this repository's
   own URL would give the box gtr's `cluster/apps/` — somebody else's ingress
   hostnames and identity provider, against Secrets you do not have. That is
   the one wrong answer here that comes up looking healthy, so the example
   warns until it is changed.
6. Set the worker budgets against what the machine actually has.
7. Pick the right `nixos-hardware` modules for its CPU/GPU, and add one entry to
   `nixosConfigurations` in `flake.nix`.

It gets its own cluster and its own `cluster/apps/`. Nothing is shared at
runtime — only the modules.

## What changed from the original desktop config

The box was a workstation with a root-owned, unversioned `/etc/nixos` that
imported three paths out of `/home/geoff/nixconfig/`, a directory scheduled for
deletion. That coupling is gone — `nixos-hardware` is a pinned flake input.

**Stripped:** X11, xmonad, lightdm + the enso greeter, DisplayLink, PipeWire,
PulseAudio, Bluetooth, CUPS, Noisetorch, Alacritty, the font set, GDK scaling
vars. lightdm is the *display manager* — the graphical login screen that starts X
and hands off to the window manager; the chain was lightdm → X11 → xmonad.
Closure went 11.5 GB → 4.9 GB, 395 packages removed.

**Radios off.** The AX200 is a combo Wi-Fi/Bluetooth card. Disabling the stacks
removes the daemons, but the devices still enumerate and NetworkManager still
wants a supplicant — so `iwlwifi` and `btusb` are blacklisted and
`wpa_supplicant` masked. Gives up wireless as a fallback; acceptable with a second
unused NIC and physical access.

**Firewall cut to what's needed.** Was `[ 2375 22 80 443 ]` plus TCP 4000–5550 and
UDP 24800. Port **2375 is the unauthenticated, unencrypted Docker daemon API** —
nothing was bound to it, so not a live breach, but anything that bound it would
have had root-equivalent access from the LAN. 80/443 had no server, 4000–5550 was
1,551 ports for dev servers dead since 2024, 24800 was Synergy.

**Dropped broken and dead config.** `programs.ssh.extraConfig` set a system-wide
`IdentityFile` of `/home/geoff/.ssh/id_rsa_github`, a file that does not exist.
`cachix.nix` was never in `imports`, so its substituter had never applied.
`networking.extraHosts` mapped `192.168.0.107 nixos` — the box's own hostname
pointing at an IP it no longer held.

**Fixed `NetworkManager-wait-online`.** It failed on every rebuild but never at
boot: the journal shows `Finished` at each real boot and `Failed` only on live
restarts. After a live restart NetworkManager stops re-signalling startup
completion — `nmcli` reports `STARTUP=starting` indefinitely while
`STATE=connected` — so `nm-online -s` times out. It is NM's own flag, not a stuck
device; unmanaging the idle Wi-Fi and cable-less second NIC changed nothing, and
NetworkManager 1.48 has no `--any`. The unit is masked. Note that k3s orders
itself `After=network-online.target`, which now activates immediately rather than
waiting for a real link — k3s restarts on failure, so this is tolerable, but it is
the thing to look at first if k3s ever comes up before the network.

**Added.** `configurationLimit = 10` (/boot hit 96% because nothing capped
generations), weekly `nix.gc` with 30-day retention plus `nix.optimise` (the store
had reached 217 GB), and `nvme-cli`/`smartmontools`, both missing when an SSD
health check was first needed.

**Kept deliberately.** The `geoff` user — it is the SSH path, and removing it
removes the way in — along with `programs.zsh.enable`, without which that user's
login shell breaks. NetworkManager, because it holds the DHCP lease and swapping
to systemd-networkd is a console job. `PasswordAuthentication` at its default;
disabling it is right, but from the console. `system.stateVersion = "23.05"`,
which is frozen at install value by design and must never be bumped to match the
release.

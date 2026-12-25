{
  description = "NixOS config for chuggy fabric nodes -- k3s on repurposed mini PCs";

  inputs = {
    # Pinned to the release the boxes already run. Bumping is a deliberate,
    # separate change -- do it on its own commit so a failed rebuild has one
    # obvious cause.
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-24.11";

    nixos-hardware.url = "github:NixOS/nixos-hardware";
    # Without this, nixos-hardware drags in its own unstable nixpkgs purely to
    # satisfy its checks -- a second full tarball fetched for nothing.
    nixos-hardware.inputs.nixpkgs.follows = "nixpkgs";
  };

  outputs = { self, nixpkgs, nixos-hardware, ... }:
    let
      system = "x86_64-linux";
      lib = nixpkgs.lib;
      pkgs = nixpkgs.legacyPackages.${system};

      # Every node gets the same behaviour; hosts differ only in their own
      # directory. Add a host by dropping in hosts/<name>/{default,hardware-
      # configuration}.nix and one line below.
      substrate = [
        ./modules/common.nix
        ./modules/node-prep.nix
        ./modules/wireguard.nix
        ./modules/k3s-server.nix
        ./modules/chuggy-state.nix
        ./modules/chuggy-secrets.nix
        ./modules/github-app-token.nix
        ./modules/chuggy-images.nix
        ./modules/chuggy-work.nix
        ./modules/mini-chuggy.nix
        ./modules/cloudflare-tunnel.nix
        ./modules/ddns.nix
        ./modules/flux.nix
      ];

      mkNode = { hostPath, extraModules ? [ ] }:
        nixpkgs.lib.nixosSystem {
          inherit system;
          modules = substrate ++ [
            (hostPath + "/hardware-configuration.nix")
            (hostPath + "/default.nix")
          ] ++ extraModules;
        };

      # The messages an evaluation would refuse with. Reading config.assertions
      # rather than catching the throw is what lets a check name *which* refusal
      # it expected: builtins.tryEval reports that something failed and never
      # says what, so a check built on it passes when the wrong thing breaks.
      refusalsOf = overrides:
        map (a: a.message)
          (lib.filter (a: !a.assertion)
            (mkNode { hostPath = ./hosts/example; extraModules = [ overrides ]; }).config.assertions);

      # Fails the build unless one override of a required input produces a
      # refusal that names it. The interesting half is the negative: a module
      # that quietly grew a default, or an assertion that reads a value it does
      # not mean to accept, would still evaluate -- and this is what notices.
      refuses = name: overrides: expected:
        let
          messages = refusalsOf overrides;
        in
        pkgs.runCommand "chuggy-refuses-${name}" { } (
          if lib.any (m: lib.hasInfix expected m) messages
          then "touch $out"
          else ''
            echo "hosts/example evaluated with the ${name} override, or refused for another reason." >&2
            echo "expected a refusal mentioning: ${expected}" >&2
            echo "got: ${lib.escapeShellArg (lib.concatStringsSep " || " messages)}" >&2
            exit 1
          ''
        );

      accepts = name: overrides:
        let
          messages = refusalsOf overrides;
        in
        pkgs.runCommand "chuggy-accepts-${name}" { } (
          if messages == [ ]
          then "touch $out"
          else ''
            echo "unexpected refusal: ${lib.escapeShellArg (lib.concatStringsSep " || " messages)}" >&2
            exit 1
          ''
        );

      # The same for what hosts/example says rather than refuses. An example has
      # to keep evaluating -- it is the host `nix flake check` builds -- so where
      # a real host would assert, it warns, and these are what hold the warning
      # in place: an example edited into something plausible stops saying it and
      # this is what notices.
      warns = name: expected:
        let
          messages = (mkNode { hostPath = ./hosts/example; }).config.warnings;
        in
        pkgs.runCommand "chuggy-warns-${name}" { } (
          if lib.any (m: lib.hasInfix expected m) messages
          then "touch $out"
          else ''
            echo "hosts/example no longer warns about ${name}." >&2
            echo "expected a warning mentioning: ${expected}" >&2
            echo "got: ${lib.escapeShellArg (lib.concatStringsSep " || " messages)}" >&2
            exit 1
          ''
        );

      firewallRules = host: import ./tests/firewall-rules.nix { inherit pkgs lib host; };
      registryWiring = host: import ./tests/registry-wiring.nix { inherit pkgs host; };
      dumpsWiring = host: import ./tests/dumps-wiring.nix { inherit pkgs host; };
      rolloutOrder = host: import ./tests/rollout-order.nix { inherit pkgs host; };
      dumpScript = import ./tests/dump-script.nix { inherit pkgs; };
      chugCi = import ./tests/chug-ci.nix { inherit pkgs; };
      fluxWiring = host: expectSecretRef:
        import ./tests/flux-wiring.nix { inherit pkgs host expectSecretRef; };
      fluxLayers = host: import ./tests/flux-layers.nix { inherit pkgs host; };
      fluxReleaseSource = host:
        import ./tests/flux-release-source.nix { inherit pkgs host; };
      fluxComponents = host:
        import ./tests/flux-components.nix { inherit pkgs host; };
      buildPlatform = import ./tests/build-platform.nix { inherit pkgs; };
      azureInfra = import ./tests/azure-infra.nix { inherit pkgs; };
      releasePipeline = import ./tests/release-pipeline.nix { inherit pkgs; };
      releaseTrigger = import ./tests/release-trigger.nix { inherit pkgs; };
      imageTrigger = import ./tests/image-trigger.nix { inherit pkgs; };
      runTrigger = import ./tests/run-trigger.nix { inherit pkgs; };
      planTrigger = import ./tests/plan-trigger.nix { inherit pkgs; };
      releasePublish = import ./tests/release-publish.nix { inherit pkgs; };
      admitWorker = import ./tests/admit-worker.nix { inherit pkgs; };
      workerAdmit = import ./tests/worker-admit.nix { inherit pkgs; };
      chugGyAdmit = import ./tests/chug-gy-admit.nix { inherit pkgs; };
      releaseBuild = import ./tests/release-build.nix { inherit pkgs; };
      arm64Builder = import ./tests/arm64-builder.nix { inherit pkgs; };
      releaseReport = import ./tests/release-report.nix { inherit pkgs; };
      releaseAlert = import ./tests/release-alert.nix { inherit pkgs; };
      configurationImporter = import ./tests/configuration-importer.nix { inherit pkgs; };
      developmentWorker = import ./tests/development-worker.nix { inherit pkgs; };
      sessionPlacement = import ./tests/session-placement.nix { inherit pkgs; };
      githubRepositoryTransition = import ./tests/github-repository-transition.nix { inherit pkgs; };
      githubAppToken = import ./tests/github-app-token.nix { inherit pkgs; };
      forgeAppKey = import ./tests/forge-app-key.nix {
        inherit pkgs;
        apps = self.nixosConfigurations.gtr.config.chuggy.githubAppTokens.apps;
      };
      contractRelease = import ./tests/contract-release.nix { inherit pkgs; };
      contractPrepare = import ./tests/contract-prepare.nix { inherit pkgs; };
      contractPublishToken = import ./tests/contract-publish-token.nix {
        inherit pkgs;
        host = self.nixosConfigurations.gtr;
      };
      runnerRelease = import ./tests/runner-release.nix { inherit pkgs; };
      runnerPrepare = import ./tests/runner-prepare.nix { inherit pkgs; };
      runnerReleaseToken = import ./tests/runner-release-token.nix {
        inherit pkgs;
        host = self.nixosConfigurations.gtr;
      };
      workerAdmitToken = import ./tests/worker-admit-token.nix {
        inherit pkgs;
        host = self.nixosConfigurations.gtr;
      };
      actionReporters = import ./tests/action-reporters.nix {
        inherit pkgs;
        host = self.nixosConfigurations.gtr;
      };
    in
    {
      nixosConfigurations = {
        # geoff's Beelink GTR -- AMD Ryzen 9 7940HS.
        gtr = mkNode {
          hostPath = ./hosts/gtr;
          extraModules = [
            nixos-hardware.nixosModules.common-cpu-amd
            nixos-hardware.nixosModules.common-cpu-amd-pstate
            nixos-hardware.nixosModules.common-gpu-amd
          ];
        };

        # The second supported host: a machine that is not gtr, stating its own
        # inputs. It is a real nixosConfiguration rather than a fixture tucked
        # into a test, because what is worth checking is that it builds the same
        # way gtr does -- see hosts/example/default.nix. Its hardware
        # configuration is a placeholder and will not boot on your machine until
        # you replace it.
        example = mkNode { hostPath = ./hosts/example; };

        # The portable one-node role uses the same deliberately inert host
        # inputs as example while proving that every Chuggy responsibility can
        # coexist on one machine.
        mini-example = mkNode {
          hostPath = ./hosts/example;
          extraModules = [ ./examples/mini-chuggy-node.nix ];
        };
      };

      checks.${system} = {
        # Both hosts build. gtr is the running box; example is the claim that
        # nothing of gtr's has become load-bearing in modules/.
        gtr = self.nixosConfigurations.gtr.config.system.build.toplevel;
        example = self.nixosConfigurations.example.config.system.build.toplevel;
        mini-example = self.nixosConfigurations.mini-example.config.system.build.toplevel;
        development-worker = developmentWorker;

        # The session pod's labels and the four objects that select them, held
        # against the rendered cluster rather than against the files: the way
        # this goes wrong is a pod no policy selects, which is unisolated in
        # both directions and looks correct in every file separately.
        session-placement = sessionPlacement;

        # Which of Keto's two ports is reachable from where. The write port
        # grants permission and authenticates nobody, and the way it comes open
        # is a pod that no policy in `ory` selects -- which denies nothing and
        # looks correct in every file separately.
        keto = import ./tests/keto.nix { inherit pkgs; };

        # Who may reach Hydra's and Kratos's admin ports, which register any
        # client and create any identity: `ory`, the API on Hydra's alone and
        # the access plane on Kratos's alone. On gtr; `aks-identity` holds AKS's.
        ory-admin = import ./tests/ory-admin.nix { inherit pkgs; };

        # Hydra's janitor against the server: its image, the ConfigMap whose
        # token lifetimes it prunes by, the serving role's DSN, the token
        # cleanup alone, and a pod no Service in `ory` selects.
        hydra-janitor = import ./tests/hydra-janitor.nix { inherit pkgs; };

        # What signing in with GitHub may do: sign in an identity that holds
        # the account, and make one only for a person the access plane's gate
        # admits. The method and the registration flow that bounds it are two
        # sections of one document, each method that can register carries its
        # own hook to that gate, and the client secret reaches one element of
        # a list by its position. The mapper and the hooks' bodies are
        # evaluated, and the login view's script reads the gate's cookie.
        kratos-github = import ./tests/kratos-github.nix { inherit pkgs; };

        # The image the login page and the allow page are served by against
        # the one each view was read against, and where each view is mounted
        # against where that image reads it. A view hides parts of a card by
        # what that image draws, and a new image or a moved mount is one line
        # that evaluates whatever the page then looks like. And the login
        # view's script presses the card's GitHub button and nothing else.
        ory-ui-view = import ./tests/ory-ui-view.nix { inherit pkgs; };

        # The access plane's issuer, audience and algorithms against the API's,
        # which they are copies of: the console signs a person out when one of
        # the two refuses a token the other accepts. And its database: the URL
        # against its login role and its group role, the password against one
        # Secret key, and its egress against PostgreSQL beside what it reached
        # before it had one. And who reaches its port, where its gate and its
        # probes take no token: the edge and Kratos, and no other source.
        access-plane = import ./tests/access-plane.nix { inherit pkgs; };

        # The metrics plane's database, held as the access plane's is, and its
        # issuer against the API's, which every owner label is cut from. And
        # its scrape: one monitor Prometheus selects, a timeout above the
        # plane's read timeout, and Prometheus alone admitted to its port,
        # which serves every tenant's usage to whoever reaches it.
        metrics-plane = import ./tests/metrics-plane.nix { inherit pkgs; };

        # The agreement plane's issuer, audience and algorithms against the
        # API's, and its database, each held as the access plane's are. And
        # where it is reached and goes: Traefik alone, the `chuggy` Ingress's
        # arm for its prefix naming its Service and a port that Service
        # declares, and the resolver, PostgreSQL and public HTTPS alone. And the
        # header an agreement's address is taken from, without which every one
        # records Traefik's.
        agreement-plane = import ./tests/agreement-plane.nix { inherit pkgs; };

        # The tool server's audience, issuer and algorithms against the API's,
        # and its client against the README's `hydra create oauth2-client`:
        # one id, the two audiences it asks Hydra for, public, and no skipped
        # consent. Its probes on both health routes, Traefik alone admitted to
        # its port, the resolver, the API and public HTTPS alone reached, no
        # PostgreSQL, and its Ingress's host in gtr's tunnel hostnames.
        tool-server = import ./tests/tool-server.nix {
          inherit pkgs;
          host = self.nixosConfigurations.gtr;
        };

        # The pool plane's runners' reports, which name every runner by tenant,
        # project and owner and take no token: their own listener and Service,
        # which no public route to the plane names, Prometheus alone admitted
        # to their port, and one monitor scraping it oftener than a runner
        # reports.
        pool-plane-metrics = import ./tests/pool-plane-metrics.nix { inherit pkgs; };

        # Headlamp and the API server's trust of its sign-in: the chart's
        # ServiceAccount bound to nothing, `view` bound to people by name and
        # no binding under cluster/ to every member, gtr's authenticator held
        # to Headlamp's issuer and client id and restarting k3s when it
        # changes, no flag on a host that names none, and the Ingress's host
        # in gtr's tunnel hostnames.
        headlamp = import ./tests/headlamp.nix {
          inherit pkgs;
          host = self.nixosConfigurations.gtr;
          unauthenticated = self.nixosConfigurations.example;
        };

        # Who Grafana lets in: a sign-in only by the Kratos identity ids
        # Headlamp's company binding names, no form, no anonymous viewer and
        # no account found by an address.
        grafana-sign-in = import ./tests/grafana-sign-in.nix { inherit pkgs; };

        # The rendered cluster, which must carry no per-repository token at
        # all now that every pod mints its own.
        github-repository-transition = githubRepositoryTransition;
        github-app-token = githubAppToken;

        # An App id, a file a process opens and a projection that puts a key
        # there. The host mints from the same Apps, so the id in a manifest is a
        # copy of the host's, and a key file nothing projects is an error at the
        # first mint rather than at start-up.
        forge-app-key = forgeAppKey;

        # And the tokens the host mints for a release, against the Task that
        # mounts each: the name, the namespace, the repository and the App.
        contract-publish-token = contractPublishToken;
        runner-release-token = runnerReleaseToken;
        worker-admit-token = workerAdmitToken;

        # The release step of the Task that publishes the contract, call by
        # call, against a GitHub that is a server of the test's own.
        contract-release = contractRelease;

        # Its prepare step and the gh that step gives the publish script: the
        # declaration read, the tag skipped, the script's output held to the
        # one release the run is for.
        contract-prepare = contractPrepare;

        # The same two steps of the Task that releases a runner package: the
        # release made from the directory, and the notes read off the release
        # commit behind the run's, over a real history.
        runner-release = runnerRelease;
        runner-prepare = runnerPrepare;

        # A roster the API reads, a file each reporter is verified by, the
        # Secret the host makes for it, the release run that presents one and
        # the Provider Flux signs a rollout's events with another: each a name
        # written in two places, and a report answered 404 when they differ.
        action-reporters = actionReporters;

        # And the actions this repository declares, held to the rules chuggy
        # reads them by: one file it refuses and no action of the commit is
        # declared, so every report of one is ignored without a word.
        declared-actions = import ./tests/declared-actions.nix { inherit pkgs; };

        # A roster the worker plane reads and the Secret each file it names is
        # projected from: a file nothing projects is a plane that does not
        # start, and a file projected from another Secret is that Secret
        # served to a project's runners.
        held-credentials = import ./tests/held-credentials.nix { inherit pkgs; };

        # D30 and D14 in a form a check can hold: an enabled host that has not
        # said what a task may cost, or who may reach its API, is refused rather
        # than built against a guess.
        refuses-without-worker-cpu =
          refuses "without-worker-cpu"
            { chuggy.work.worker.cpu = lib.mkForce null; }
            "chuggy.work.worker.cpu is unset";

        refuses-without-worker-memory =
          refuses "without-worker-memory"
            { chuggy.work.worker.memory = lib.mkForce null; }
            "chuggy.work.worker.memory is unset";

        refuses-without-worker-ephemeral-storage =
          refuses "without-worker-ephemeral-storage"
            { chuggy.work.worker.ephemeralStorage = lib.mkForce null; }
            "chuggy.work.worker.ephemeralStorage is unset";

        refuses-without-artifacts-path =
          refuses "without-artifacts-path"
            { chuggy.state.artifacts.path = lib.mkForce null; }
            "chuggy.state.artifacts.path is unset";

        refuses-without-registry-path =
          refuses "without-registry-path"
            { chuggy.state.registry.path = lib.mkForce null; }
            "chuggy.state.registry.path is unset";

        refuses-without-dumps-path =
          refuses "without-dumps-path"
            { chuggy.state.dumps.path = lib.mkForce null; }
            "chuggy.state.dumps.path is unset";

        refuses-without-api-allowed-sources =
          refuses "without-api-allowed-sources"
            { chuggy.k3s.apiAllowedSources = lib.mkForce null; }
            "chuggy.k3s.apiAllowedSources is unset";

        refuses-without-flux-repository =
          refuses "without-flux-repository"
            { chuggy.flux.repositoryUrl = lib.mkForce null; }
            "chuggy.flux.repositoryUrl is unset";

        # An empty list is not the same omission and needs its own check: it
        # satisfies `!= null`, so the refusal above would have passed a host
        # whose firewall admits its own pods and nobody else.
        refuses-with-empty-api-allowed-sources =
          refuses "empty-api-allowed-sources"
            { chuggy.k3s.apiAllowedSources = lib.mkForce [ ]; }
            "chuggy.k3s.apiAllowedSources is empty";

        # The three things about the example that only a reader would otherwise
        # catch: that its addresses are still the ones nobody can be using, that
        # nothing on it terminates TLS, and that it follows no repository.
        warns-about-documentation-addresses =
          warns "documentation-addresses" "still carries the example's documentation";

        warns-about-plaintext-ingress =
          warns "plaintext-ingress" "nothing on this host terminates TLS";

        warns-about-documentation-repository =
          warns "documentation-repository" "repositoryUrl still names the documentation";

        # Named for the modules it boots -- chuggy-state, chuggy-secrets,
        # chuggy-images and chuggy-work -- rather than for the substrate: the
        # other seven in the list above are not imported there, and a name that
        # said substrate would be reporting on them without having built one.
        state-and-secrets-boot = import ./tests/state-and-secrets.nix { inherit pkgs; };

        # What the firewall a host builds does with 6443 and 8472, read off the
        # built script. Both hosts, because the rule is generated per host from
        # that host's own source list; a check that ran on one of them would be
        # silent about the shape of the other.
        firewall-rules-gtr = firewallRules self.nixosConfigurations.gtr;
        firewall-rules-example = firewallRules self.nixosConfigurations.example;

        # The tunnel unit gtr builds retries after a pause and has no start
        # limit, so a boot with late DNS does not leave it failed. gtr alone,
        # because it is the only host with the tunnel on.
        cloudflare-tunnel-gtr = import ./tests/cloudflare-tunnel.nix {
          inherit pkgs;
          host = self.nixosConfigurations.gtr;
        };

        # The node's containerd endpoint and the Service address are one
        # contract even though NixOS and Kubernetes consume different files.
        registry-wiring-gtr = registryWiring self.nixosConfigurations.gtr;
        registry-wiring-example = registryWiring self.nixosConfigurations.example;

        # The dumps directory is one path written twice, as a host option and
        # as a PersistentVolume's. gtr alone, because `cluster/apps` is the
        # cluster gtr follows and the example follows a repository of its own.
        dumps-wiring-gtr = dumpsWiring self.nixosConfigurations.gtr;

        # What makes a release roll out in order that the layer declarations
        # do not say: which rendered directory each object is in, and the
        # order inside the pod that dumps and then migrates. gtr, for the
        # reason above and because the uid that pod writes the dump as is held
        # to the owner gtr gives the directory.
        rollout-order-gtr = rolloutOrder self.nixosConfigurations.gtr;

        # And the dump itself: the script that pod mounts, run by the command
        # the pod gives it, against a PostgreSQL started for the purpose.
        dump-script = dumpScript;

        # The registry's public front: an Ingress into its namespace puts every
        # request to the pool plane first and reaches nothing that can write.
        registry-public = import ./tests/registry-public.nix { inherit pkgs; };

        # The release dashboard: a link from it to its data breaks silently, so
        # the ones release-dashboard.py's header lists are held on what the tree
        # declares.
        release-dashboard = import ./tests/release-dashboard.nix { inherit pkgs; };

        # The Track Record dashboard: every query against the series the
        # server serves, each narrowed by Namespace where it can be, and the
        # rest track-record-dashboard.py's header lists.
        track-record-dashboard = import ./tests/track-record-dashboard.nix { inherit pkgs; };

        # The usage dashboard: a query naming a series the metrics plane does
        # not serve, or one the page's variables do not narrow, draws "No
        # data" or more than it says, so each is held against a copy of the
        # plane's families.
        usage-dashboard = import ./tests/usage-dashboard.nix { inherit pkgs; };

        # The runners dashboard: the same against the families the pool plane
        # serves of a runner, and a table that keeps a runner that stops.
        runners-dashboard = import ./tests/runners-dashboard.nix { inherit pkgs; };

        # The tickets dashboard: the same as the usage dashboard, against the
        # metrics plane's ticket families.
        tickets-dashboard = import ./tests/tickets-dashboard.nix { inherit pkgs; };

        # The ticket timings dashboard: the same again, and a distribution's
        # bars named by every bucket its family's bounds give it.
        ticket-timings-dashboard = import ./tests/ticket-timings-dashboard.nix { inherit pkgs; };

        # The first command of a Chuggy ticket's checks, and the only check that
        # reads .chug/tasks/ci.sh.
        chug-ci = chugCi;

        # The bootstrap check proves no in-cluster credential is required before
        # Kubernetes exists. The cutover check changes URL, branch, and Secret
        # reference together, which is the two-stage transition in the runbook.
        flux-wiring-bootstrap = fluxWiring self.nixosConfigurations.gtr null;
        flux-wiring-private-cutover = fluxWiring
          (mkNode {
            hostPath = ./hosts/example;
            extraModules = [{
              chuggy.flux.repositoryUrl = lib.mkForce "ssh://git@git.internal/fabric.git";
              chuggy.flux.secretRef = "fabric-source-auth";
              chuggy.flux.branch = lib.mkForce "mini-release";
            }];
          })
          "fabric-source-auth";

        # The layers gtr's root Kustomization applies, rendered from the
        # directory it names, against the spec each is held to.
        flux-layers = fluxLayers self.nixosConfigurations.gtr;

        # The files gtr's narrowed source keeps of this repository. The lines
        # that narrow it are the module's and no host's, so one host reads
        # them for all.
        flux-release-source = fluxReleaseSource self.nixosConfigurations.gtr;

        # The Flux install gtr hands k3s, on who its NetworkPolicies let post
        # to notification-controller and on whose fields kustomize-controller
        # is started to take over. The file is the module's and no host's, so
        # one host reads it for all.
        flux-components = fluxComponents self.nixosConfigurations.gtr;

        # What a build stands on and no render shows; the file says which.
        build-platform = buildPlatform;

        # The Azure environment's Terraform: formatted, and addressing pods
        # and services where the NetworkPolicies expect them.
        azure-infra = azureInfra;

        # The company Cloudflare account's tokens under infra/cloudflare: none
        # writes R2 beyond a bucket's objects, and each administrator a plan
        # reads is admitted by admit-operators.sh. The Postgres backup's token
        # is there, and is planned only while no company token writes R2.
        cloudflare-tokens = import ./tests/cloudflare-tokens.nix { inherit pkgs; };

        # The company account's backup bucket, made and filled by
        # infra/cloudflare/backup-bucket.sh, run against fakes: its tokens
        # deleted whatever the path, and no secret in an argument or output.
        backup-bucket = import ./tests/backup-bucket.nix { inherit pkgs; };

        # The Cloudflare tokens' values, rolled into the Key Vault by
        # infra/cloudflare/roll-tokens.py, run against fakes: a state from
        # before the vault secrets left it is refused, a failure leaves the
        # vault as it was, and no value is in an argument, a file or output.
        roll-tokens = import ./tests/roll-tokens.nix { inherit pkgs; };

        # And the guard a merged plan of infra/azure is read by before it is applied:
        # what it refuses, its two lists pinned, and no value printed.
        azure-apply-guard = import ./tests/azure-apply-guard.nix { inherit pkgs; };

        # And the scripts the applier's steps run: the plan, the record of what
        # a plan-mode one found, its apply under one interrupt, the settings
        # rendered and applied after it, the workload identity Terraform is
        # given, and its binary fetched by a pinned hash.
        azure-apply-steps = import ./tests/azure-apply-steps.nix { inherit pkgs; };

        # And the plan a ticket changing it is shown for approval: made by
        # main's script from the ticket's Terraform, read-only, refused where
        # the ticket's tree could reach past its resources, and summarised
        # from its JSON without a value, beside Terraform's masked plan; and
        # the catalog's workloads and plan for it.
        plan-azure = import ./tests/plan-azure.nix { inherit pkgs; };

        # And who may change it: infra/azure on the plan `azure` alone, and
        # never in one ticket with what applies it, by main's
        # applier-apart.sh in each ticket's checks and in plan-azure.sh.
        applier-apart = import ./tests/applier-apart.nix { inherit pkgs; };

        # And the layer its run stands in: one identity alone in its
        # namespace, which may patch azure-settings and nothing else, reaching
        # only DNS and HTTPS, and the source a trigger will read.
        aks-azure-apply = import ./tests/aks-azure-apply.nix { inherit pkgs; };

        # And the layer the nightly plan of infra/cloudflare stands in: one
        # identity granted nothing in the cluster, one CronJob that plans as
        # the readers and records what differs, and its two scripts, run.
        aks-drift = import ./tests/aks-drift.nix { inherit pkgs; };

        # The AKS cluster's Flux entry point under cluster/aks/: every layer
        # renders, substitutes only its settings, and names nothing AKS lacks.
        aks-entry-point = import ./tests/aks-entry-point.nix { inherit pkgs; };
        aks-flow-mappings = import ./tests/aks-flow-mappings.nix { inherit pkgs; };
        aks-kratos-providers = import ./tests/aks-kratos-providers.nix { inherit pkgs; };

        # And sign-up at id.chug.gy: closed as the live layer renders it, and
        # open as it would render with the switch named, where only a proven
        # address makes an identity; and each check run on a broken copy.
        aks-open-sign-up = import ./tests/aks-open-sign-up.nix { inherit pkgs; };

        # And its Secrets: each one a workload there reads is written from the
        # Key Vault, as gtr's workloads read it, by the token minter, or by the
        # job that makes the orchestrator's events key.
        aks-secrets = import ./tests/aks-secrets.nix { inherit pkgs; };

        # And the job identity issuer: the worker plane's two variables as
        # chuggy reads them, its keys mounted from the Secret mapped for them,
        # https://oidc.chug.gy reaching its two documents alone, and gtr
        # naming none of it.
        job-identity-issuer = import ./tests/job-identity-issuer.nix { inherit pkgs; };

        # And its GitHub App tokens: the four gtr's host mints, minted in the
        # cluster with the host's App, installation, repository, permissions
        # and Secret, into chuggy-publish and chuggy-admit, by a minter that
        # can write those four and nothing else; and the minter's script, run.
        aks-github-app-tokens = import ./tests/aks-github-app-tokens.nix {
          inherit pkgs;
          host = self.nixosConfigurations.gtr;
        };
        aks-token-minter = import ./tests/aks-token-minter.nix { inherit pkgs; };

        # And who reads them: every subject an RBAC listing lets read a
        # Secret, held to cluster/aks/secret-readers.json, over a fixture
        # and over it with Traefik reading every namespace's.
        aks-secret-readers = import ./tests/aks-secret-readers.nix { inherit pkgs; };

        # And its build system: each pipeline in its namespace, as its
        # account; nothing a build reaches able to start anything in
        # chuggy-publish; admission equal to the run files; no step that
        # runs a commit's code holding a credential; and each identity's
        # registry repositories its own.
        aks-build-system = import ./tests/aks-build-system.nix { inherit pkgs; };

        # And the orchestrator's own build, apart from it: its deploy key in
        # the fetch alone, no token where its code runs, linux/arm64 only, its
        # own grant and identity, and nothing reporting to app.chug.gy.
        aks-chug-build = import ./tests/aks-chug-build.nix { inherit pkgs; };

        # And what starts that build: a grant on one source and the build's
        # runs, admission equal to the run file, and its script run over
        # recorded states, one build at a time and the newest commit next.
        aks-chug-triggers = import ./tests/aks-chug-triggers.nix { inherit pkgs; };

        # And what tells a person that a build or a deploy of it failed: both
        # rules evaluated, their alerts routed to the one receiver, and the
        # messages it sends rendered.
        aks-chug-alerts = import ./tests/aks-chug-alerts.nix { inherit pkgs; };

        # And the release that build ends with, its script run over this
        # tree: the three layers as they are here, at the image it built.
        aks-chug-release = import ./tests/aks-chug-release.nix { inherit pkgs; };

        # And the orchestrator itself: its image the build's, its
        # configuration its Secret's file alone, no API token, its disk
        # retained, no metadata egress, and chug.chug.gy alone served, by
        # its API; migrated, then its effects stopped before they start, then
        # its API rolled, each with its own `effects`, by the Secret's
        # template run in helm.
        aks-chug = import ./tests/aks-chug.nix { inherit pkgs; };

        # And the identity service: migrated as its database's owner, served
        # as its app login with nothing of the owner's and alone with the
        # relay's token, two replicas, the door's pods, Traefik's and the
        # orchestrator's alone let in, /v1/tenants, /v1/invitations and
        # /console alone routed, its stream one client's, configured as the
        # door, Hydra and Kratos are, and reaching Hydra's two ports, Kratos's
        # admin port and the relay's; and whom each admin port in `ory` admits
        # from outside it.
        aks-identity = import ./tests/aks-identity.nix { inherit pkgs; };

        # And the door, Ory Oathkeeper, in front of https://chug.chug.gy and
        # https://identity.chug.gy: its rules run in Oathkeeper itself against
        # stand-ins for Hydra's public keys, Kratos and the identity service,
        # its key's public half made by the template and published by the
        # Job's script against a stand-in Hydra, its pods reaching Hydra, Kratos and the identity service
        # alone, those hosts served by no Ingress that does not ask it, and
        # identity.chug.gy's answers, run in Traefik, read by chug.chug.gy's
        # page and no other origin's, but /console's, which no other origin's
        # page reads.
        aks-door = import ./tests/aks-door.nix { inherit pkgs; };

        # And the chug CLI's client at Hydra: every field as declared, put by
        # a CronJob to Hydra's admin port, which admits it, its script run
        # against a stand-in Hydra.
        aks-hydra-client = import ./tests/aks-hydra-client.nix { inherit pkgs; };

        # And the orchestrator's, `chug-events`, with the key its CronJob makes:
        # the client as declared, the job's rights and the admission policy
        # holding them, and its script run against a stand-in API server and
        # Hydra.
        aks-hydra-events-client = import ./tests/aks-hydra-events-client.nix { inherit pkgs; };

        # And the four test people its smoke test signs in as: the rights of
        # the job that keeps them, and its script run against Kratos itself,
        # stopped after each write, and a stand-in API server.
        aks-test-people = import ./tests/aks-test-people.nix { inherit pkgs; };

        # And the read-only registry front members' runners pull through:
        # behind the pool plane, routing and reading only the repositories
        # runners pull, writing nowhere; and its credential helper, run.
        aks-registry-public = import ./tests/aks-registry-public.nix { inherit pkgs; };

        # And every admission policy its layers render, created in a
        # kube-apiserver of its minor version, which compiles their CEL as
        # AKS's does.
        aks-admission-policies = import ./tests/aks-admission-policies.nix { inherit pkgs; };

        # And the credit milestone's spend check, the script its pod runs,
        # over Cost Management responses: a dip, a day posting late, a
        # category missing and a run restarting.
        spend-check = import ./tests/spend-check.nix { inherit pkgs; };

        # And the daily copy of its Postgres: dumped, encrypted, uploaded and
        # restored by the scripts its pods mount, against a local PostgreSQL
        # and S3 store.
        postgres-backup = import ./tests/postgres-backup.nix { inherit pkgs; };

        # And the Jobs that make its databases, in the one namespace its
        # administrator's password reaches: each database's `public` its
        # owner's before anything is granted on it, run against a local
        # PostgreSQL that answers as Azure's does.
        postgres-setup = import ./tests/postgres-setup.nix { inherit pkgs; };

        # And SpiceDB on it: who reaches its read-write and read-only
        # deployments, what they reach, which secret each pod holds, and what
        # keeps the read-only one read-only, over every AKS layer's render.
        spicedb = import ./tests/spicedb.nix { inherit pkgs; };

        # The cutover from gtr to AKS (cutover/README.md): its move of the six
        # databases, run between a server as gtr's is and one as Azure's is;
        # and its other scripts -- secrets, Hydra's clients, images, volumes,
        # DNS and the triggers -- against stand-ins for what they drive.
        cutover-postgres = import ./tests/cutover-postgres.nix { inherit pkgs; };
        cutover-tools = import ./tests/cutover-tools.nix { inherit pkgs; };
        cutover-principals = import ./tests/cutover-principals.nix { inherit pkgs; };
        # And the script members run to move their machines to chug.gy.
        cutover-members = import ./tests/cutover-members.nix { inherit pkgs; };

        # The release pipeline: what its manifests give a pod and what they
        # keep from one, and everything a run would otherwise be the one to
        # find.
        release-pipeline = releasePipeline;

        # The trigger's decision, every line of it, by the script its pod
        # mounts against an API server that is a file.
        release-trigger = releaseTrigger;

        # The same of the image trigger, which builds the site's image at the
        # commit its source holds, and of the worker image triggers, which
        # build at the digest of the inputs theirs holds.
        image-trigger = imageTrigger;

        # And AKS's copy of it, run-trigger.sh, run as a line of its trigger
        # list: the rules a line may add, that a failed run is not retried,
        # that nothing starts before a layer has applied the commit and that
        # nothing starts on a day the line names, and that a line setting
        # none is decided as before.
        run-trigger = runTrigger;

        # And what starts the nightly plan of infra/azure, plan-trigger.sh: a
        # run in plan mode at what the source holds, none while an apply is
        # going, and only finished plan-mode runs expired.
        plan-trigger = planTrigger;

        # And what a run publishes: the overlay over this repository's own two
        # release directories, what it may change and must, and the version
        # it may be pushed under.
        release-publish = releasePublish;

        # The change that admits a worker release, written from the digests
        # its builds report, and what the rewritten tree is held to; and the
        # site's image, admitted the same way.
        admit-worker = admitWorker;
        worker-admit = workerAdmit;
        chug-gy-admit = chugGyAdmit;

        # And the two steps before it: one commit fetched by its hash, and
        # whether its image is the registry's or is built, against a
        # repository and a registry that are this build's own.
        release-build = releaseBuild;

        # And what runs the linux/arm64 half of a two-platform build, on the
        # Mac: its certificates, and the daemon as docker there is told to
        # run it, against the run that speaks to it.
        arm64-builder = arm64Builder;

        # And the one after it: what a run tells chuggy of each task that
        # ended, against an API that is this build's own, whatever that API
        # answers and when it answers nothing.
        release-report = releaseReport;

        # And what says so when the trigger stops: the alert, evaluated over
        # what a CronJob is exported as, suspended and not.
        release-alert = releaseAlert;

        configuration-importer = configurationImporter;
      };
    };
}

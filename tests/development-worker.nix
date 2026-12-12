{ pkgs }:

pkgs.runCommand "chuggy-development-worker" {
  nativeBuildInputs = [ pkgs.gnugrep pkgs.kubectl ];
} ''
  set -eu
  root=${../.}
  scheduler="$root/cluster/chuggy/chuggy-scheduler.yaml"
  worker_plane="$root/cluster/chuggy/chuggy-worker-plane.yaml"
  network="$root/cluster/apps/chuggy-work.yaml"
  policy="$root/cluster/apps/postgres-network-policy.yaml"

  kubectl kustomize "$root/cluster/apps" > rendered.yaml
  kubectl kustomize "$root/cluster/chuggy" > rendered-chuggy.yaml
  grep -F 'CHUG_SCHEDULER_WORKER_DEADLINE_SECS' "$scheduler" >/dev/null
  grep -F '"attemptLeaseSecs":300' "$scheduler" >/dev/null
  grep -F 'CHUG_WORKER_PLANE_HEARTBEAT_LEASE_SECS' "$worker_plane" >/dev/null
  grep -F '"secretName": "chuggy-git-worker"' "$scheduler" >/dev/null
  # A forge credential is minted by the plane and is not mounted here, so a
  # per-repository token in the scheduler's mounts is a credential nothing
  # refreshes standing in for one that is short-lived.
  test "$(grep -c 'github-worker-token\|github-reader-token\|github-finalizer-token' "$scheduler" || true)" -eq 0
  # Every grant this file writes starts with the in-cluster git credential and
  # the model credential. Nothing per repository sits between them -- a forge
  # credential is minted per act rather than granted as a slot. The three are
  # the two attempt arms, which add the Codex credential, the Track Record
  # token and the workflow-runs token the plane mints, and the session policy,
  # which adds the API key a subsidized lead speaks through.
  session_grants="$(grep -Fc '"credentials": ["chuggy-git-worker", "claude-code", "anthropic-api"]' "$scheduler" || true)"
  attempt_grants="$(grep -Fc '"credentials": ["chuggy-git-worker", "claude-code", "codex-auth", "track-record", "chuggy.github-workflow-runs"]' "$scheduler" || true)"
  grants="$(grep -Ec '^ +"credentials": \[' "$scheduler" || true)"
  if [ "$attempt_grants" != 2 ] || [ "$session_grants" != 1 ] || [ "$grants" != 3 ]; then
    echo "development-worker: expected two grants of the in-cluster git credential, the model credentials \"claude-code\" and \"codex-auth\", \"track-record\" and \"chuggy.github-workflow-runs\", and one of the first two with \"anthropic-api\"; found $attempt_grants and $session_grants of $grants" >&2
    exit 1
  fi
  grep -F '"secretName": "claude-code"' "$scheduler" >/dev/null
  grep -F '"secretName": "track-record-chuggy"' "$scheduler" >/dev/null
  grep -E 'value: "registry\.chuggy\.internal/chuggy/worker-runtime@sha256:[0-9a-f]{64}"' "$scheduler" >/dev/null
  if grep -F '"CHUG_WORKER_WORKSPACE"' "$scheduler" >/dev/null; then
    echo "development-worker: CHUG_WORKER_WORKSPACE is written by the launchers, and a map that supplies it is refused" >&2
    exit 1
  fi
  grep -F '"ephemeralStorageLimit": "20Gi"' "$scheduler" >/dev/null
  grep -F '"fsGroup":1000' "$scheduler" >/dev/null
  grep -F '"mayCompleteTask": false' "$scheduler" >/dev/null
  grep -F 'kubernetes.io/metadata.name: chuggy-git' "$network" >/dev/null
  grep -F '{ protocol: TCP, port: 443 }' "$network" >/dev/null

  # The PostgreSQL an attempt runs gates against is a sidecar of its pod: the
  # scheduler names the image, and neither the work namespace's egress nor the
  # server's ingress admits a path from a worker to the control plane's server.
  grep -F '"image": "docker.io/library/postgres:18-alpine@sha256:' "$scheduler" >/dev/null
  if grep -F '"chuggy.dev/postgres-client"' "$scheduler" >/dev/null; then
    echo "worker pods are labelled as postgres clients" >&2; exit 1
  fi
  if grep -F 'port: 5432' "$network" >/dev/null; then
    echo "the work namespace has an egress to PostgreSQL" >&2; exit 1
  fi
  grep -F 'name: postgres-admits-labelled-clients' "$policy" >/dev/null
  if grep -F 'kubernetes.io/metadata.name: chuggy-work' "$policy" >/dev/null; then
    echo "the server's ingress admits the work namespace" >&2; exit 1
  fi
  touch "$out"
''

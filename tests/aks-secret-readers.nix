# Who may read a Secret on the AKS cluster: aks-secret-readers.py over
# aks-rbac.json, an RBAC listing in the shape
# `kubectl get clusterroles,clusterrolebindings,roles,rolebindings -A -o json`
# gives, held to cluster/aks/secret-readers.json. It must pass, and must refuse
# the same listing with Traefik's ClusterRole reading Secrets again, as the
# chart's does without the post-render patch in cluster/aks/platform/.
#
# THE FIXTURE IS ASSEMBLED: Kubernetes v1.33's bootstrap roles
# (plugin/pkg/auth/authorizer/rbac/bootstrappolicy/testdata), Flux's install,
# each AKS layer's render with its charts' at their pinned versions and its
# post-render patches, and cilium-operator's binding, as AKS makes it; and,
# recorded from the live cluster, the roles and bindings AKS installs for the
# readers the list marks installedBy AKS. The live listing is the operator's run
# after merge (README.md, "Who reads Secrets"); a reader it names that this
# does not, the fixture takes too.
{ pkgs }:

pkgs.runCommand "chuggy-aks-secret-readers" {
  nativeBuildInputs = [ pkgs.python3 pkgs.jq ];
} ''
  set -eu
  allowlist=${../cluster/aks/secret-readers.json}
  python3 ${./aks-secret-readers.py} "$allowlist" ${./aks-rbac.json}

  jq '(.items[] | select(.kind == "ClusterRole" and .metadata.name == "traefik-kube-system") | .rules)
        += [{"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "list", "watch"]}]' \
    ${./aks-rbac.json} > widened.json
  status=0
  python3 ${./aks-secret-readers.py} "$allowlist" widened.json > listed 2> err || status=$?
  if [ "$status" -ne 1 ] || ! grep -q '^ServiceAccount:kube-system/traefik reads Secrets in \*' err; then
    echo "a Traefik reading every namespace's Secrets was not refused (exit $status):" >&2
    cat err >&2
    exit 1
  fi
  touch "$out"
''

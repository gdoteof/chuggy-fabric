"""The cutover's names: each of gtr's vteng.io hosts and the chug.gy host
that replaces it on AKS, and what becomes of each vteng.io name at the
switch (cutover/README.md, "Switch"). hydra-clients.py and cloudflare.py read
them from here, and tests/aks-entry-point.py holds the AKS tunnel's routes
for the served names and paths to this file.
"""

# gtr's host -> AKS's, as README.md's "Hostnames" table gives them.
MOVED = {
    "chuggy.vteng.io": "app.chug.gy",
    "mcp.vteng.io": "mcp.chug.gy",
    "chuggy-pool.vteng.io": "pool.chug.gy",
    "chuggy-worker.vteng.io": "worker.chug.gy",
    "chuggy-registry.vteng.io": "registry.chug.gy",
    "id.vteng.io": "id.chug.gy",
    "auth.vteng.io": "auth.chug.gy",
    "grafana.vteng.io": "grafana.chug.gy",
    "headlamp.vteng.io": "headlamp.chug.gy",
    "track-record.vteng.io": "track-record.chug.gy",
    "sirdocalot.vteng.io": "sirdocalot.chug.gy",
}

# The site's names, gtr's until the switch (and AKS's during the rehearsal,
# while gtr is frozen), with no vteng.io name before them.
SITE = ["chug.gy", "www.chug.gy"]

# AKS's alone, with no gtr name before it and nothing on gtr's tunnel: the job
# identity issuer (README.md, "The job identity issuer"). A rollback deletes
# it with the other chug.gy names gtr does not serve.
AKS_ONLY = ["oidc.chug.gy"]

# Every chug.gy name AKS serves.
CHUG_GY = sorted(MOVED.values()) + SITE + AKS_ONLY

# At the switch, a vteng.io name a browser or an interactive client reaches
# answers 308 to its chug.gy name, keeping path and query, at Cloudflare's
# edge. Each one's client either follows a redirect or must be signed in again
# at the new name anyway: every token and session dies with the issuer's move.
# The paths SERVED_PATHS names are the exception.
REDIRECTED = [
    "chuggy.vteng.io",
    "mcp.vteng.io",
    "id.vteng.io",
    "auth.vteng.io",
    "grafana.vteng.io",
    "headlamp.vteng.io",
]

# And a name a machine reaches keeps being served, by AKS, under its old name
# until each client has moved: registry clients (`/v2`) and the runners, CI
# jobs and agents that POST to the others do not all follow a redirect, and a
# runner keeps its pool URL from registration. AKS's tunnel routes each to its
# chug.gy Ingress with that name as the Host header.
SERVED = [
    "chuggy-pool.vteng.io",
    "chuggy-worker.vteng.io",
    "chuggy-registry.vteng.io",
    "track-record.vteng.io",
    "sirdocalot.vteng.io",
]

# Of the redirected names, the paths AKS serves rather than redirects, under
# its chug.gy name, for as long as a runner or chat host registered on gtr
# still polls (README.md, "After": a temporary bridge). Each such machine
# keeps the token URL its registration answered,
# `https://auth.vteng.io/oauth2/token`, and POSTs its client secret there in
# an Authorization header (client_secret_basic). A redirect to another origin
# drops that header, Node's fetch included, so the POST would reach Hydra with
# no secret and be refused. So the name's record is AKS's tunnel's, its
# redirect rule excepts these paths, and AKS's tunnel routes them alone.
SERVED_PATHS = {
    "auth.vteng.io": ["/oauth2/token"],
}

# gtr's alone, and not moved: whoami is gtr's test page, gtr-ip its address.
STAY = ["whoami.vteng.io", "gtr-ip.vteng.io"]

assert sorted(REDIRECTED + SERVED) == sorted(MOVED)
assert set(SERVED_PATHS) <= set(REDIRECTED)

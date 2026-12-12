"""Sets a Cloudflare token administrator's address filter to RANGES.

admit-operators.sh runs this in a pod in the cluster, whose egress address the
filter always admits. The token arrives on standard input, one line, and is
printed nowhere. RANGES is a JSON list of CIDRs; ACCOUNT the account's name,
or empty for the one account the token sees.
"""

import json
import os
import sys
import urllib.request

API = "https://api.cloudflare.com/client/v4"
token = sys.stdin.readline().strip()


def call(method, path, body=None):
    request = urllib.request.Request(
        API + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)["result"]


ranges = json.loads(os.environ["RANGES"])
# An empty ACCOUNT is the one account the token sees, for an account named in
# no file (README.md, "The second account").
seen = call("GET", "/accounts")
accounts = [a["id"] for a in seen if not os.environ["ACCOUNT"] or a["name"] == os.environ["ACCOUNT"]]
if len(accounts) != 1:
    sys.exit(f"the token sees no single account {os.environ['ACCOUNT'] or '(the one it sees)'}")
account = accounts[0]
me = call("GET", f"/accounts/{account}/tokens/verify")["id"]
now = call("GET", f"/accounts/{account}/tokens/{me}")

body = {key: now[key] for key in ("name", "not_before", "expires_on") if now.get(key)}
body["policies"] = [
    {
        "effect": policy["effect"],
        "resources": policy["resources"],
        "permission_groups": [{"id": group["id"]} for group in policy["permission_groups"]],
    }
    for policy in now["policies"]
]
body["condition"] = {"request_ip": {"in": ranges}}
call("PUT", f"/accounts/{account}/tokens/{me}", body)

after = call("GET", f"/accounts/{account}/tokens/{me}")["condition"]["request_ip"]["in"]
print(json.dumps({"admitted ranges": len(after), "as asked": sorted(after) == sorted(ranges)}))
sys.exit(0 if sorted(after) == sorted(ranges) else 1)

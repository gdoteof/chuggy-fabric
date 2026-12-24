"""Make Hydra hold one OAuth2 client as it is declared.

    declare-client.py <client definition> <Hydra admin URL>

chug-events-key.py calls declare() with a definition it completes itself.

The definition is the JSON body Hydra's admin API takes, with its `client_id`.
It is PUT at <admin>/admin/clients/<client_id>, which replaces the client
whole: a field the definition does not name goes back to Hydra's default. PUT
makes no client, and answers 404 for one Hydra does not hold; the definition
is then POSTed to <admin>/admin/clients, which makes it under the id it names.
The client is then read back, and has to hold every field as declared.

Exit 0 when it does and 1 when it does not. No answer of Hydra's is printed:
a created client's carries a registration access token.
"""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request


def call(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None


def declare(declared, admin):
    client = declared["client_id"]
    clients = f"{admin}/admin/clients"
    url = f"{clients}/{urllib.parse.quote(client, safe='')}"

    done, wanted = "replaced", 200
    status, _ = call("PUT", url, declared)
    if status == 404:
        done, wanted = "created", 201
        status, _ = call("POST", clients, declared)
    if status != wanted:
        print(f"Hydra answered {status}, and {client} is not {done}", file=sys.stderr)
        return 1

    status, held = call("GET", url)
    differing = sorted(field for field, value in declared.items() if (held or {}).get(field) != value)
    if status != 200 or differing:
        print(f"Hydra ({status}) does not hold {client} as declared: {differing}", file=sys.stderr)
        return 1
    print(f"{client}: {done}")
    return 0


def main(path, admin):
    with open(path) as file:
        return declare(json.load(file), admin)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))

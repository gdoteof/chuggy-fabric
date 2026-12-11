#!/usr/bin/env python3
"""The Postgres backup's last step: say that a copy is in R2.

`upload` writes RECEIPT once rclone has stored the copy: one line, the object's
key in the bucket and its size in bytes. This sends that as one record to the
table PostgresBackup_CL through the Logs Ingestion API, by the rule
POSTGRES_BACKUP_RULE_ID through the endpoint LOGS_INGESTION_ENDPOINT, where
Azure Monitor alerts the operators when no record has arrived in 30 hours
(infra/azure/postgres-backup.tf). It runs only when every container before it
exited 0, so a record means a run that dumped, sealed and uploaded.

THE RECORD'S KEYS ARE THE TABLE'S COLUMNS, spelled as the data collection
rule declares them: it matches them case-sensitively and drops any other key
without a word, so a misspelled one arrives as an empty column.

IT RETRIES A FAILED SEND HERE, and not as a Job: the Job's retry would run
the whole pod again, a second dump and a second copy, so the Job's
`podFailurePolicy` fails it outright when this exits 1. A throttled request,
one Azure fails on its side, and one that cannot connect or whose connection
drops before the answer is read are each sent again, ATTEMPTS times in all.
A send whose answer timed out may have arrived, so its record can arrive
twice; the alert counts one or more.

Stdlib only: the image is python's own. It signs in by workload identity, as
the service account `postgres-backup` in `postgres-backup`, which Terraform
federates with an identity that sends records by the one rule and does
nothing else. No other container of the pod is given its token.

Exit 0 when it sent; 1 when it could not.
"""

import datetime
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# The Logs Ingestion API's resource, and its scope as Entra spells it: the
# resource URI with its trailing slash, then `/.default`.
MONITOR_SCOPE = "https://monitor.azure.com//.default"
STREAM = "Custom-PostgresBackup_CL"
INGESTION_API_VERSION = "2023-01-01"
ATTEMPTS = 5
RECEIPT_LINE = re.compile(r"(?P<object>[A-Za-z0-9._/-]+) (?P<bytes>[1-9][0-9]*)\n?")


class Unsent(Exception):
    """A request Azure did not take."""


def receipt(path):
    """The record the receipt at `path` says, refused unless it is one line
    of a key and a size above nothing."""
    with open(path) as file:
        text = file.read()
    line = RECEIPT_LINE.fullmatch(text)
    if line is None:
        raise ValueError(f"the receipt is not `<object> <bytes>`: {text[:200]!r}")
    return {
        "TimeGenerated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "Object": line["object"],
        "Bytes": int(line["bytes"]),
    }


def backoff(retry_after, attempt):
    """The seconds to wait before the next attempt: what `Retry-After` asks
    for where it gives seconds, up to a minute, and otherwise, an HTTP date
    among them, a wait that doubles each attempt."""
    try:
        return max(0, min(int(retry_after), 60))
    except (TypeError, ValueError):
        return 2**attempt


def request(url, data, headers):
    """The JSON a request answers, or None for an empty answer, retried while
    Azure throttles it, fails on its side, or cannot be reached.

    `urlopen` wraps a failure to send in URLError, but one while the answer is
    read, a timeout or a connection the far end dropped, reaches here as the
    OSError or HTTPException it is."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=60) as response:
                answer = response.read()
            return json.loads(answer) if answer else None
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or attempt == ATTEMPTS:
                raise Unsent(f"{url} answered {error.code}: {error.read()[:500]!r}") from None
            wait = backoff(error.headers.get("Retry-After"), attempt)
        except (OSError, http.client.HTTPException) as error:
            if attempt == ATTEMPTS:
                raise Unsent(f"{url} could not be reached: {error!r}") from None
            wait = 2**attempt
        time.sleep(wait)


def token(scope):
    """An access token for `scope`, for the federated credential the workload
    identity webhook mounts."""
    with open(os.environ["AZURE_FEDERATED_TOKEN_FILE"]) as file:
        assertion = file.read().strip()
    authority = os.environ["AZURE_AUTHORITY_HOST"].rstrip("/")
    form = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": os.environ["AZURE_CLIENT_ID"],
            "scope": scope,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": assertion,
        }
    ).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    answer = request(f"{authority}/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token", form, headers)
    return answer["access_token"]


def send(record):
    """The record, by the rule POSTGRES_BACKUP_RULE_ID names through the
    endpoint LOGS_INGESTION_ENDPOINT."""
    url = (
        f"{os.environ['LOGS_INGESTION_ENDPOINT'].rstrip('/')}"
        f"/dataCollectionRules/{os.environ['POSTGRES_BACKUP_RULE_ID']}/streams/{STREAM}"
        f"?api-version={INGESTION_API_VERSION}"
    )
    headers = {"Authorization": f"Bearer {token(MONITOR_SCOPE)}", "Content-Type": "application/json"}
    request(url, json.dumps([record]).encode(), headers)


def main():
    try:
        record = receipt(os.environ["RECEIPT"])
        send(record)
    except (Unsent, OSError, KeyError, ValueError, TypeError) as error:
        print(f"report: cannot report the copy: {error}", file=sys.stderr, flush=True)
        return 1
    print(f"report: sent {record['Object']}, {record['Bytes']} bytes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Send what a plan-mode plan found to the drift table.

    MODE=plan|apply CHECK=<root> COMMIT=<hash>|COMMIT_FILE=<file> WORK_DIR=<directory> \\
        LOGS_INGESTION_ENDPOINT=<address> DRIFT_RULE_ID=<id> python3 -I -B record.py

Two plans are recorded by this: infra/azure's, by the step `record` of the Task
`apply-azure`, between `plan` and `approvals` (run.yaml), and
infra/cloudflare's, by the container `record` of the CronJob `cloudflare-plan`
(../drift/plan.yaml). It sends one record to the table Drift_CL through the
Logs Ingestion API, by the rule DRIFT_RULE_ID, where Azure Monitor alerts the
operators of a record with differences (infra/azure/drift.tf; README.md,
"Drift"). In `apply` mode it reads and sends nothing: what an apply's plan
found is what a merge asked for, not drift.

CHECK is the root plan.sh planned, one of CHECKS: the alert on a silent check
waits for each by that name, so a record under another is heard by nobody.

THE COMMIT is given as COMMIT, or as the hash in COMMIT_FILE where a step before
this chose it (../drift/head.sh). Exactly one of the two is given.

DIFFERENCES is how many resources and outputs the plan would change: 0 where
plan.sh wrote `none`, and otherwise every entry of `resource_changes` but a
no-op or a read, and every one of `output_changes` but a no-op. It is at least
1 for `some`, since Terraform said something changes. Terraform leaves either
key out where it has nothing to list.

NO PART OF THE PLAN IS PRINTED OR SENT but that count, an error included: the
plan holds in clear what the root's state holds (plan.sh). A plan that is not
what this reads is refused by what is wrong with it, never by what it says.

THE RECORD'S KEYS ARE THE TABLE'S COLUMNS, spelled as the data collection rule
declares them: it matches them case-sensitively and drops any other key
without a word.

A throttled request, one Azure fails on its side, and one that cannot connect
or whose connection drops are each sent again, ATTEMPTS times in all. A send
whose answer was lost may have arrived, so a record can arrive twice.

Stdlib only: the image is python's own. It signs in by workload identity, as
`azure-applier` in the one and `cloudflare-planner` in the other, each of which
the account layer lets send by the one rule.

Exit 0 when it sent or MODE is apply; 1 for anything else.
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

CHECKS = {"infra/azure", "infra/cloudflare"}
# The Logs Ingestion API's resource, and its scope as Entra spells it: the
# resource URI with its trailing slash, then `/.default`.
MONITOR_SCOPE = "https://monitor.azure.com//.default"
STREAM = "Custom-Drift_CL"
INGESTION_API_VERSION = "2023-01-01"
ATTEMPTS = 5


class Refused(Exception):
    """An input this does not record."""


class Unsent(Exception):
    """A request Azure did not take."""


def setting(name):
    value = os.environ.get(name)
    if not value:
        raise Refused(f"{name} is unset or empty")
    return value


def planned_commit():
    """The hash of the commit that was planned, from the one of COMMIT and
    COMMIT_FILE that is given."""
    commit, path = os.environ.get("COMMIT"), os.environ.get("COMMIT_FILE")
    if bool(commit) == bool(path):
        raise Refused(f"{'both' if commit else 'neither'} of COMMIT and COMMIT_FILE given, not one")
    if path:
        with open(path) as file:
            commit = file.read().removesuffix("\n")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise Refused(f"{'COMMIT_FILE' if path else 'COMMIT'} does not give a full commit hash")
    return commit


def changed(entry, unchanged):
    """Whether a change's `actions` are none of `unchanged`."""
    actions = entry.get("actions") if isinstance(entry, dict) else None
    if not isinstance(actions, list) or not actions or not all(isinstance(action, str) for action in actions):
        raise Refused("plan.json has a change whose actions are not a list of names")
    return actions not in unchanged


def differences(work):
    """How many resources and outputs the plan plan.sh left in `work` changes."""
    try:
        with open(os.path.join(work, "changes")) as file:
            changes = file.read().strip()
    except (OSError, ValueError):
        raise Refused("plan.sh left no `changes` this can read") from None
    if changes not in ("none", "some"):
        raise Refused("`changes` is neither none nor some")
    try:
        with open(os.path.join(work, "plan.json"), encoding="utf-8") as file:
            plan = json.load(file)
    except (OSError, ValueError, RecursionError):
        raise Refused("plan.sh left no plan.json this can read as JSON") from None
    if not isinstance(plan, dict):
        raise Refused("plan.json is not an object")
    resources = plan.get("resource_changes", [])
    outputs = plan.get("output_changes", {})
    if not isinstance(resources, list):
        raise Refused("plan.json's resource_changes is not a list")
    if not isinstance(outputs, dict):
        raise Refused("plan.json's output_changes is not an object")
    count = sum(
        changed(resource.get("change") if isinstance(resource, dict) else None, (["no-op"], ["read"]))
        for resource in resources
    ) + sum(changed(output, (["no-op"],)) for output in outputs.values())
    return 0 if changes == "none" else max(1, count)


def backoff(retry_after, attempt):
    """The seconds to wait before the next attempt: what `Retry-After` asks
    for where it gives seconds, up to a minute, and otherwise a wait that
    doubles each attempt."""
    try:
        return max(0, min(int(retry_after), 60))
    except (TypeError, ValueError):
        return 2**attempt


def request(url, data, headers):
    """The body a request answers, retried while Azure throttles it, fails on
    its side, or cannot be reached."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=60) as response:
                return response.read()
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
    with open(setting("AZURE_FEDERATED_TOKEN_FILE")) as file:
        assertion = file.read().strip()
    form = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": setting("AZURE_CLIENT_ID"),
            "scope": scope,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": assertion,
        }
    ).encode()
    authority = f"{setting('AZURE_AUTHORITY_HOST').rstrip('/')}/{setting('AZURE_TENANT_ID')}"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    try:
        return json.loads(request(f"{authority}/oauth2/v2.0/token", form, headers))["access_token"]
    except (ValueError, KeyError, TypeError):
        raise Unsent("Entra's answer holds no access token") from None


def record():
    """Read the plan, and send what it found; the record sent."""
    check = setting("CHECK")
    if check not in CHECKS:
        raise Refused(f"CHECK is '{check}', not one of {sorted(CHECKS)}")
    commit = planned_commit()
    url = (
        f"{setting('LOGS_INGESTION_ENDPOINT').rstrip('/')}"
        f"/dataCollectionRules/{setting('DRIFT_RULE_ID')}/streams/{STREAM}"
        f"?api-version={INGESTION_API_VERSION}"
    )
    found = {
        "TimeGenerated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "Check": check,
        "Commit": commit,
        "Differences": differences(setting("WORK_DIR")),
    }
    headers = {"Authorization": f"Bearer {token(MONITOR_SCOPE)}", "Content-Type": "application/json"}
    request(url, json.dumps([found]).encode(), headers)
    return found


def main():
    mode = os.environ.get("MODE", "")
    if mode == "apply":
        print("record: MODE is apply, so nothing is recorded", flush=True)
        return 0
    try:
        if mode != "plan":
            raise Refused(f"MODE is '{mode}', not plan or apply")
        sent = record()
    except (Refused, Unsent, OSError) as error:
        print(f"record: nothing is recorded: {error}", file=sys.stderr, flush=True)
        return 1
    except ValueError as error:
        # Its text may quote what it refused, the token in a header among it.
        print(f"record: nothing is recorded: {type(error).__name__}", file=sys.stderr, flush=True)
        return 1
    print(f"record: sent {sent['Check']} at {sent['Commit']}: {sent['Differences']} differences", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

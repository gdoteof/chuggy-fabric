#!/usr/bin/env python3
"""The credit milestone's daily spend check (README.md, "The credit milestone").

The milestone needs five Azure service categories each to spend at least
FLOOR every day for sixty days in a row; one day under it restarts that
category's count. Azure's budgets alert only on going over, so this reads the
subscription's actual cost a day, by service name, from the Cost Management
query API, and:

  - prints one JSON record a category, every category the subscription
    spent on and every one WATCHED, with its cost on the last settled day,
    its current run of days at or above FLOOR, and `Dip` when it is WATCHED
    and spent under ALERT_BELOW, which is a dip already or one close to it.
    Loki keeps the lines;
  - then sends the same records, in one request, to the table SpendCheck_CL
    through the Logs Ingestion API, where Azure Monitor alerts the operators
    on a `Dip` and on a day with no record (infra/azure/milestone.tf).

ONLY SETTLED DAYS. Usage posts a day or two late, so a day reads low until it
has; the last day read is SETTLE_DAYS before today, UTC, and no day after it
is. Each settled day is the last one exactly once, so each dip is sent once.
A category with no row on a day spent nothing on it, and is recorded at $0.

THE RECORD'S KEYS ARE THE TABLE'S COLUMNS, spelled as the data collection
rule declares them: it matches them case-sensitively and drops any other key
without a word, so a misspelled one arrives as an empty column.

ONE SEND, LAST. Every record of a run goes in a single request after the cost
is read and the records printed, so a run that fails sends nothing and a Job
retried does not leave half a run's rows.

Stdlib only: the image is python's own. It signs in by workload identity, as
the service account `spend-check` in `milestone`, which Terraform federates
with an identity that reads cost and sends records by the one rule.

Exit 0 when it read and sent; 1 when it could not.
"""

import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

FLOOR = 1.00
ALERT_BELOW = 1.50
SETTLE_DAYS = 3
# Enough for a whole run of sixty, inside the three months a daily query
# returns.
WINDOW_DAYS = 90
# Cost Management's ServiceName for each category the milestone counts. The
# spare, NAT Gateway, Application Insights or Azure OpenAI, joins this list
# once one is chosen.
WATCHED = (
    "Virtual Machines",
    "Azure Database for PostgreSQL",
    "Azure Kubernetes Service",
    "Container Registry",
    "Log Analytics",
    "Storage",
)

MANAGEMENT = "https://management.azure.com"
API_VERSION = "2023-11-01"
# The Logs Ingestion API's resource, and its scope as Entra spells it: the
# resource URI with its trailing slash, then `/.default`.
MONITOR_SCOPE = "https://monitor.azure.com//.default"
STREAM = "Custom-SpendCheck_CL"
INGESTION_API_VERSION = "2023-01-01"
# The Logs Ingestion API refuses a request of 1 MB or more.
INGESTION_LIMIT = 1_000_000
COST_COLUMNS = ("Cost", "PreTaxCost")
ATTEMPTS = 4


class Unreadable(Exception):
    """A response this cannot read as cost a day by service."""


# --- what a day's costs say, without I/O ------------------------------------


def window(today):
    """The first and last day read: the last settled day, and the days of a
    run before it."""
    last = today - datetime.timedelta(days=SETTLE_DAYS)
    return last - datetime.timedelta(days=WINDOW_DAYS - 1), last


def query_body(first, last):
    return {
        "type": "ActualCost",
        "timeframe": "Custom",
        "timePeriod": {
            "from": f"{first.isoformat()}T00:00:00Z",
            "to": f"{last.isoformat()}T23:59:59Z",
        },
        "dataset": {
            "granularity": "Daily",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
            "grouping": [{"type": "Dimension", "name": "ServiceName"}],
        },
    }


def usage_date(value):
    """UsageDate as the API gives it: the number 20261208, or an ISO date."""
    text = str(int(value)) if isinstance(value, (int, float)) else str(value)
    try:
        if len(text) == 8 and text.isdigit():
            return datetime.date(int(text[:4]), int(text[4:6]), int(text[6:]))
        return datetime.date.fromisoformat(text[:10])
    except ValueError as error:
        raise Unreadable(f"UsageDate {value!r} is not a date") from error


def daily_costs(pages):
    """{category: {day: cost}} from the query's pages."""
    costs = {}
    for page in pages:
        properties = page.get("properties") if isinstance(page, dict) else None
        if not isinstance(properties, dict):
            raise Unreadable("a page has no `properties`")
        names = [column.get("name") for column in properties.get("columns") or []]
        cost = next((names.index(name) for name in COST_COLUMNS if name in names), None)
        if cost is None or "UsageDate" not in names or "ServiceName" not in names:
            raise Unreadable(f"the columns are {names}, not a cost, UsageDate and ServiceName")
        date, service = names.index("UsageDate"), names.index("ServiceName")
        currency = names.index("Currency") if "Currency" in names else None
        for row in properties.get("rows") or []:
            if currency is not None and row[currency] != "USD":
                raise Unreadable(f"a row is in {row[currency]}, and the floor is in dollars")
            day = usage_date(row[date])
            category = costs.setdefault(row[service], {})
            category[day] = category.get(day, 0.0) + float(row[cost])
    return costs


def run(days, first, last):
    """The days at or above FLOOR ending at `last`, and whether the run
    reaches back to `first`, so is at least that long."""
    count, day = 0, last
    while day >= first and days.get(day, 0.0) >= FLOOR:
        count += 1
        day -= datetime.timedelta(days=1)
    return count, day < first


def check(costs, first, last):
    """One record a category on `last`, WATCHED first, keyed by the table's
    columns."""
    records = []
    for category in list(WATCHED) + sorted(set(costs) - set(WATCHED)):
        days = costs.get(category, {})
        count, whole = run(days, first, last)
        cost = days.get(last, 0.0)
        records.append(
            {
                "Day": f"{last.isoformat()}T00:00:00Z",
                "Category": category,
                "Watched": category in WATCHED,
                "CostUsd": round(float(cost), 2),
                "Run": count,
                "RunReachesWindow": whole,
                "Dip": category in WATCHED and cost < ALERT_BELOW,
            }
        )
    return records


def ingestion_body(records):
    """The records as the one request carries them."""
    body = json.dumps(records).encode()
    if len(body) >= INGESTION_LIMIT:
        raise ValueError(f"{len(body)} bytes of records, over the Logs Ingestion API's 1 MB")
    return body


# --- Azure ------------------------------------------------------------------


def request(url, data=None, headers=None):
    """The JSON a request answers, or None for an empty answer, retried while
    Azure throttles it."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, data=data, headers=headers or {}), timeout=60
            ) as response:
                answer = response.read()
                return json.loads(answer) if answer else None
        except urllib.error.HTTPError as error:
            if error.code not in (429, 503) or attempt == ATTEMPTS:
                raise RuntimeError(f"{url} answered {error.code}: {error.read()[:500]!r}") from None
            wait = error.headers.get("x-ms-ratelimit-microsoft.costmanagement-entity-retry-after")
            time.sleep(min(int(wait or error.headers.get("Retry-After") or 30), 120))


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
    answer = request(f"{authority}/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token", form)
    return answer["access_token"]


def query(subscription, first, last):
    """Every page the query answers."""
    headers = {
        "Authorization": f"Bearer {token(f'{MANAGEMENT}/.default')}",
        "Content-Type": "application/json",
    }
    body = json.dumps(query_body(first, last)).encode()
    url = (
        f"{MANAGEMENT}/subscriptions/{subscription}/providers/Microsoft.CostManagement/query"
        f"?api-version={API_VERSION}"
    )
    pages = []
    while url:
        page = request(url, body, headers)
        pages.append(page)
        url = (page.get("properties") or {}).get("nextLink")
    return pages


def send(records):
    """Every record, in one request, by the rule SPEND_CHECK_RULE_ID names
    through the endpoint LOGS_INGESTION_ENDPOINT."""
    body = ingestion_body(records)
    url = (
        f"{os.environ['LOGS_INGESTION_ENDPOINT'].rstrip('/')}"
        f"/dataCollectionRules/{os.environ['SPEND_CHECK_RULE_ID']}/streams/{STREAM}"
        f"?api-version={INGESTION_API_VERSION}"
    )
    headers = {"Authorization": f"Bearer {token(MONITOR_SCOPE)}", "Content-Type": "application/json"}
    request(url, body, headers)


def today():
    return datetime.datetime.now(datetime.timezone.utc).date()


def main():
    first, last = window(today())
    try:
        costs = daily_costs(query(os.environ["SUBSCRIPTION_ID"], first, last))
    except (RuntimeError, Unreadable, OSError, KeyError) as error:
        print(json.dumps({"error": f"cannot read cost: {error}"}), flush=True)
        return 1
    records = check(costs, first, last)
    for record in records:
        print(json.dumps(record), flush=True)
    try:
        send(records)
    except (RuntimeError, OSError, KeyError, ValueError) as error:
        print(json.dumps({"error": f"cannot send the records: {error}"}), flush=True)
        return 1
    print(json.dumps({"sent": len(records)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

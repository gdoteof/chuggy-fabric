#!/usr/bin/env python3
"""The credit milestone's spend check, run over Cost Management responses.

    spend-check.py <cluster/aks/milestone/spend-check.py> <responses directory>

Each file in the directory is the pages one query answers, in the API's shape:
the columns, the rows, a `nextLink` to the next page. The check is run as its
pod runs it, `main()`, with the query answering those pages, the day fixed at
2026-12-11, so the last settled day is 2026-12-08, and every other request it
makes, to Entra and to the Logs Ingestion API, answered here and kept. What
each case holds:

  - dip.json: Storage at $1.21 and Log Analytics at $0.83 on the last settled
    day. Both are a `Dip`; Storage's run goes on, Log Analytics' is 0. A
    category not watched, Key Vault, is recorded and is no dip.
  - late.json: the two days after the last settled one read a tenth of the
    rest, as usage not yet posted does. No dip, and no run counts them.
  - missing.json: Container Registry has no row at all, and Azure Kubernetes
    Service none on the last day. Each is sent at $0 with a run of 0, a dip.
  - reset.json, two pages, the second with a PreTaxCost column and ISO dates:
    Virtual Machines under $1 on 12-04 restarts its count, to 4, and $1.00
    exactly on 12-06 counts.

Of every run that reads: one request to the Logs Ingestion API, to the rule's
stream on the endpoint, with a token for the Logs Ingestion scope, carrying
every record printed and only those, each with exactly the table's columns in
their types.

And, without a response: the window queried, a run that reaches back over the
window, a response in another currency or without the columns refused and
sending nothing, a run whose query fails sending nothing and exiting 1, a run
whose send is refused exiting 1 after its records are printed, and a batch of
1 MB refused.
"""

import datetime
import email.message
import importlib.util
import io
import json
import re
import sys
import tempfile
import urllib.error
import urllib.parse
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT = Path(sys.argv[1])
RESPONSES = Path(sys.argv[2])
TODAY = datetime.date(2026, 12, 11)
LAST = datetime.date(2026, 12, 8)
WATCHED = [
    "Virtual Machines",
    "Azure Database for PostgreSQL",
    "Azure Kubernetes Service",
    "Container Registry",
    "Log Analytics",
    "Storage",
]
AUTHORITY = "https://login.example.invalid"
TENANT = "44444444-4444-4444-4444-444444444444"
ENDPOINT = "https://chuggy-production-abcd.eastus2-1.ingest.monitor.azure.com"
RULE = "dcr-00000000000000000000000000000000"
INGESTION = (
    f"{ENDPOINT}/dataCollectionRules/{RULE}/streams/Custom-SpendCheck_CL?api-version=2023-01-01"
)
SCOPE = "https://monitor.azure.com//.default"
# The table's columns, as infra/azure/milestone.tf declares them, but for
# TimeGenerated, which the rule sets on arrival.
COLUMNS = {
    "Day": "datetime",
    "Category": "string",
    "Watched": "boolean",
    "CostUsd": "real",
    "Run": "int",
    "RunReachesWindow": "boolean",
    "Dip": "boolean",
}

spec = importlib.util.spec_from_file_location("spend_check", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

failures = []


def expect(where, got, wanted):
    if got != wanted:
        failures.append(f"{where}: {got!r}, not {wanted!r}")


def typed(value, kind):
    """Whether a JSON value is what the rule reads as a column of `kind`."""
    if kind == "datetime":
        return isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT00:00:00Z", value) is not None
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "real":
        return isinstance(value, float)
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    raise AssertionError(kind)


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def run_main(pages=None, query_fails=False, send_status=204):
    """main() as the pod runs it: its exit, its records by category, the
    other lines it printed, and the requests it sent to the Logs Ingestion
    API, each as (url, headers, records) with the scope its token was for."""
    asked, scopes, sent = [], {}, []

    def query(subscription, first, last):
        asked.append((subscription, first, last))
        if query_fails:
            raise RuntimeError("answered 403")
        return pages

    def urlopen(request, timeout=None):
        if request.full_url == f"{AUTHORITY}/{TENANT}/oauth2/v2.0/token":
            form = urllib.parse.parse_qs(request.data.decode())
            issued = f"token-{len(scopes)}"
            scopes[issued] = form["scope"]
            return Answer(json.dumps({"access_token": issued}).encode())
        headers = dict(request.header_items())
        bearer = headers.get("Authorization", "").removeprefix("Bearer ")
        sent.append(
            (request.full_url, request.get_method(), headers.get("Content-type"), scopes.get(bearer), json.loads(request.data))
        )
        if send_status != 204:
            raise urllib.error.HTTPError(
                request.full_url, send_status, "refused", email.message.Message(), io.BytesIO(b"{}")
            )
        return Answer(b"")

    check.query, check.today = query, lambda: TODAY
    check.urllib.request.urlopen = urlopen
    output = io.StringIO()
    with redirect_stdout(output):
        status = check.main()
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    records = {line["Category"]: line for line in lines if "Category" in line}
    others = [line for line in lines if "Category" not in line]
    if pages is not None and asked != [("", datetime.date(2026, 9, 10), LAST)]:
        failures.append(f"main() queried {asked}")
    return status, records, others, sent


def held_sent(where, records, sent):
    """One request, to the rule's stream with a Logs Ingestion token, of
    every record printed, each exactly the table's columns in their types."""
    expect(f"{where}: requests sent", len(sent), 1)
    if not sent:
        return
    url, method, content, scope, body = sent[0]
    expect(f"{where}: the URL sent to", url, INGESTION)
    expect(f"{where}: the method", method, "POST")
    expect(f"{where}: the content type", content, "application/json")
    expect(f"{where}: the token's scope", scope, [SCOPE])
    expect(f"{where}: the records sent", body, list(records.values()))
    for record in body if isinstance(body, list) else [body]:
        expect(f"{where}: the columns of {record.get('Category')}", sorted(record), sorted(COLUMNS))
        for column, kind in COLUMNS.items():
            if column in record and not typed(record[column], kind):
                failures.append(f"{where}: {record.get('Category')}'s {column} {record[column]!r} is not a {kind}")
        expect(f"{where}: {record.get('Category')}'s day", record.get("Day"), "2026-12-08T00:00:00Z")


def case(name):
    return json.loads((RESPONSES / name).read_text())


federated = tempfile.NamedTemporaryFile("w", suffix=".jwt", delete=False)
federated.write("assertion\n")
federated.close()
check.os.environ.update(
    {
        "SUBSCRIPTION_ID": "",
        "AZURE_FEDERATED_TOKEN_FILE": federated.name,
        "AZURE_AUTHORITY_HOST": AUTHORITY + "/",
        "AZURE_TENANT_ID": TENANT,
        "AZURE_CLIENT_ID": "22222222-2222-2222-2222-222222222222",
        "LOGS_INGESTION_ENDPOINT": ENDPOINT + "/",
        "SPEND_CHECK_RULE_ID": RULE,
    }
)

# --- the window -------------------------------------------------------------

first, last = check.window(TODAY)
expect("the window", (first, last), (datetime.date(2026, 9, 10), LAST))
expect("the window's length", (last - first).days + 1, 90)
period = check.query_body(first, last)["timePeriod"]
expect("the period queried", period, {"from": "2026-09-10T00:00:00Z", "to": "2026-12-08T23:59:59Z"})
expect("the categories watched", list(check.WATCHED), WATCHED)

# --- a dip ------------------------------------------------------------------

status, records, others, sent = run_main(case("dip.json"))
expect("dip: exit", status, 0)
expect("dip: records", list(records), WATCHED + ["Key Vault"])
expect("dip: Storage", (records["Storage"]["CostUsd"], records["Storage"]["Run"]), (1.21, 8))
expect("dip: Log Analytics", (records["Log Analytics"]["CostUsd"], records["Log Analytics"]["Run"]), (0.83, 0))
expect("dip: Key Vault", (records["Key Vault"]["Run"], records["Key Vault"]["Watched"], records["Key Vault"]["Dip"]), (0, False, False))
expect("dip: dips", sorted(c for c, r in records.items() if r["Dip"]), ["Log Analytics", "Storage"])
expect("dip: reported sent", others, [{"sent": 7}])
held_sent("dip", records, sent)

# --- posting late -----------------------------------------------------------

status, records, others, sent = run_main(case("late.json"))
expect("late: exit", status, 0)
expect("late: dips", [c for c, r in records.items() if r["Dip"]], [])
expect("late: runs", {c: r["Run"] for c, r in records.items()}, {c: 8 for c in WATCHED})
held_sent("late", records, sent)

# --- missing entirely -------------------------------------------------------

status, records, others, sent = run_main(case("missing.json"))
expect("missing: exit", status, 0)
for category in ("Container Registry", "Azure Kubernetes Service"):
    record = records.get(category, {})
    expect(f"missing: {category}", (record.get("CostUsd"), record.get("Run"), record.get("Dip")), (0.0, 0, True))
held_sent("missing", records, sent)
if sent and not any(r["Category"] == "Container Registry" for r in sent[0][4]):
    failures.append("missing: Container Registry's $0 day is not sent")

# --- the run resetting ------------------------------------------------------

status, records, others, sent = run_main(case("reset.json"))
expect("reset: exit", status, 0)
expect("reset: Virtual Machines' run", records["Virtual Machines"]["Run"], 4)
expect("reset: every other run", {c: r["Run"] for c, r in records.items() if c != "Virtual Machines"}, {c: 8 for c in WATCHED[1:]})
held_sent("reset", records, sent)

day = datetime.timedelta(days=1)
whole = {LAST - n * day: 1.0 for n in range(5)}
expect("a run back over the window", check.run(whole, LAST - 4 * day, LAST), (5, True))
expect("a run inside the window", check.run(whole, LAST - 5 * day, LAST), (5, False))

# --- what is refused --------------------------------------------------------

dip = case("dip.json")
euro = json.loads(json.dumps(dip))
euro[0]["properties"]["rows"][0][3] = "EUR"
bare = json.loads(json.dumps(dip))
bare[0]["properties"]["columns"] = bare[0]["properties"]["columns"][1:]
for where, pages in (("another currency", euro), ("no cost column", bare)):
    try:
        check.daily_costs(pages)
        failures.append(f"{where} is read")
    except check.Unreadable:
        pass
    status, records, others, sent = run_main(pages)
    expect(f"{where}: exit", (status, records, sent), (1, {}, []))

status, records, others, sent = run_main(query_fails=True)
expect("a query refused: exit", (status, records, sent), (1, {}, []))

status, records, others, sent = run_main(case("dip.json"), send_status=403)
expect("a send refused: exit", status, 1)
expect("a send refused: still printed", len(records), 7)
expect("a send refused: requests sent", len(sent), 1)
expect("a send refused: reported", [list(line) for line in others], [["error"]])

try:
    check.ingestion_body([{"Category": "x" * check.INGESTION_LIMIT}])
    failures.append("a batch of 1 MB is sent")
except ValueError:
    pass

Path(federated.name).unlink()

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print("spend check: dip, late, missing and reset held, and each sent once")

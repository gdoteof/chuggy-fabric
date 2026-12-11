#!/usr/bin/env python3
"""The credit milestone's spend check, run over Cost Management responses.

    spend-check.py <cluster/aks/milestone/spend-check.py> <responses directory>

Each file in the directory is the pages one query answers, in the API's shape:
the columns, the rows, a `nextLink` to the next page. The check is run as its
pod runs it, `main()`, with the query answering those pages, the day fixed at
2026-12-11, so the last settled day is 2026-12-08, and the mail kept rather
than sent. What each case holds:

  - dip.json: Storage at $1.21 and Log Analytics at $0.83 on the last settled
    day. Both are mailed; Storage's run goes on, Log Analytics' is 0. A
    category not watched, Key Vault, is recorded and not mailed.
  - late.json: the two days after the last settled one read a tenth of the
    rest, as usage not yet posted does. Nothing is mailed, and no run counts
    them.
  - missing.json: Container Registry has no row at all, and Azure Kubernetes
    Service none on the last day. Each is recorded at $0 with a run of 0, and
    mailed.
  - reset.json, two pages, the second with a PreTaxCost column and ISO dates:
    Virtual Machines under $1 on 12-04 restarts its count, to 4, and $1.00
    exactly on 12-06 counts.

And, without a response: the window queried, a run that reaches back over the
window, a response in another currency or without the columns refused, and a
run whose query or mail fails exiting 1, as does a dip with no mail relay in
the environment, which the pod has until its Secret is written, after its
records are printed.
"""

import datetime
import importlib.util
import io
import json
import sys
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

spec = importlib.util.spec_from_file_location("spend_check", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

SEND = check.send
MAIL = ("MAIL_SERVER", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_FROM", "MAIL_TO")

failures = []


def expect(where, got, wanted):
    if got != wanted:
        failures.append(f"{where}: {got!r}, not {wanted!r}")


def run_main(pages=None, query_fails=False, send_fails=False, relay=True):
    """main() as the pod runs it: its exit, its records by category, the
    other lines it printed, and the mails it sent. Without a relay, the
    script's own send() runs with no MAIL_* in the environment."""
    sent, asked = [], []

    def query(subscription, first, last):
        asked.append((subscription, first, last))
        if query_fails:
            raise RuntimeError("answered 403")
        return pages

    def send(subject, text):
        if send_fails:
            raise OSError("connection refused")
        sent.append((subject, text))

    check.query, check.send, check.today = query, send if relay else SEND, lambda: TODAY
    output = io.StringIO()
    with redirect_stdout(output):
        status = check.main()
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    records = {line["category"]: line for line in lines if "category" in line}
    others = [line for line in lines if "category" not in line]
    if pages is not None and asked != [("", datetime.date(2026, 9, 10), LAST)]:
        failures.append(f"main() queried {asked}")
    return status, records, others, sent


def case(name):
    return json.loads((RESPONSES / name).read_text())


check.os.environ["SUBSCRIPTION_ID"] = ""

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
expect("dip: Storage", (records["Storage"]["cost"], records["Storage"]["run"]), (1.21, 8))
expect("dip: Log Analytics", (records["Log Analytics"]["cost"], records["Log Analytics"]["run"]), (0.83, 0))
expect("dip: Key Vault", (records["Key Vault"]["run"], records["Key Vault"]["under_alert"]), (0, False))
expect("dip: under the alert", sorted(c for c, r in records.items() if r["under_alert"]), ["Log Analytics", "Storage"])
expect("dip: mails", len(sent), 1)
expect("dip: reported mailed", others, [{"mailed": ["Log Analytics", "Storage"]}])
if sent:
    subject, text = sent[0]
    expect("dip: subject", subject, "Credit milestone: 2 under $1.50 on 2026-12-08")
    for line in (
        "  Storage: $1.21",
        "  Log Analytics: $0.83, under $1.00: its run restarts",
        "  Virtual Machines: 8",
        "  Log Analytics: 0",
    ):
        if line not in text.splitlines():
            failures.append(f"dip: the mail has no line {line!r}:\n{text}")
    if "Key Vault" in text:
        failures.append("dip: the mail names Key Vault, which is not watched")

# --- posting late -----------------------------------------------------------

status, records, others, sent = run_main(case("late.json"))
expect("late: exit", status, 0)
expect("late: mails", sent, [])
expect("late: the day recorded", {r["day"] for r in records.values()}, {"2026-12-08"})
expect("late: runs", {c: r["run"] for c, r in records.items()}, {c: 8 for c in WATCHED})

# --- missing entirely -------------------------------------------------------

status, records, others, sent = run_main(case("missing.json"))
expect("missing: exit", status, 0)
for category in ("Container Registry", "Azure Kubernetes Service"):
    record = records.get(category, {})
    expect(f"missing: {category}", (record.get("cost"), record.get("run"), record.get("under_alert")), (0, 0, True))
expect("missing: mailed", others, [{"mailed": ["Azure Kubernetes Service", "Container Registry"]}])

# --- the run resetting ------------------------------------------------------

status, records, others, sent = run_main(case("reset.json"))
expect("reset: exit", status, 0)
expect("reset: Virtual Machines' run", records["Virtual Machines"]["run"], 4)
expect("reset: every other run", {c: r["run"] for c, r in records.items() if c != "Virtual Machines"}, {c: 8 for c in WATCHED[1:]})
expect("reset: mails", sent, [])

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
status, records, others, sent = run_main(case("dip.json"), send_fails=True)
expect("a mail refused: exit", status, 1)
expect("a mail refused: still recorded", len(records), 7)
for name in MAIL:
    check.os.environ.pop(name, None)
status, records, others, sent = run_main(case("dip.json"), relay=False)
expect("a dip without a relay: exit", status, 1)
expect("a dip without a relay: still recorded", len(records), 7)
status, records, others, sent = run_main(case("late.json"), relay=False)
expect("no dip without a relay: exit", (status, len(records)), (0, 6))

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print("spend check: dip, late, missing and reset held")

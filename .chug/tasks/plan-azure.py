#!/usr/bin/env python3
"""What plan-azure.sh asks of Python: the directory it plans, whether it plans
one at all, the token exchange's two documents, and the two handoffs.

    plan-azure.py prepare TICKET MAIN DEST HANDOFF MAIN_COMMIT TICKET_COMMIT
    plan-azure.py request OUT
    plan-azure.py bearer TOKEN_RESPONSE OUT
    plan-azure.py subscription SUBSCRIPTIONS
    plan-azure.py summarize PLAN_JSON HANDOFF MAIN_COMMIT TICKET_COMMIT PLAN_TEXT

TICKET and MAIN are each commit's infra/azure as `git archive` writes it.
`prepare` builds DEST from TICKET with main's lock and backend file, or, where
the tree is refused, writes the refusal to HANDOFF and exits 3. `summarize`
writes the plan's change summary, from PLAN_JSON alone, and document to
HANDOFF, or a refusal, and exits 3 for that; the document carries PLAN_TEXT,
`terraform show -no-color` of the same plan, in which Terraform masks
sensitive values, and nothing is read from it. `request` writes the
client-assertion form from AZURE_CLIENT_ID and AZURE_FEDERATED_TOKEN_FILE,
`bearer` the header carrying the ARM token, and `subscription` prints the one subscription ID the list
holds. The rules are plan-azure.sh's header; this file states none of its own.
No token is printed, and no attribute value is taken from the JSON plan.

Exit 0 done, 3 refused with the handoffs written, 1 on a failure.
"""

import importlib.util
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode

KEYWORDS = ("terraform", "provider", "data", "ephemeral", "action", "action_trigger", "module", "import", "check")
CALL = re.compile(
    r"\b(file[A-Za-z0-9_]*|templatefile|nonsensitive)"
    r"(?:\s|/\*.*?\*/|#[^\n]*\n|//[^\n]*\n)*\(",
    re.DOTALL,
)
OUTSIDE_CHANGES = ("action_invocations", "deferred_action_invocations", "deferred_changes")
LOCK = ".terraform.lock.hcl"
BACKEND = "environments/production.backend.hcl"
ADDRESS_MAX = 512
DOCUMENT_MAX = 1_000_000
CHANGES_MAX = 1024
SUBJECT = "infra/azure"
COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
SUBSCRIPTION = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
GUARD = Path(__file__).resolve().parents[2] / "cluster/aks/azure-apply/guard.py"

_IDENT = re.compile(r"[^\W\d][\w-]*")
_NUMBER = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
_HEREDOC = re.compile(r"<<(-?)([^\W\d][\w-]*)\r?\n")


class Unreadable(Exception):
    """A .tf file this reading cannot follow, which is refused."""


class Refused(Exception):
    """Why no plan is made."""


def _guard():
    spec = importlib.util.spec_from_file_location("guard", GUARD)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    return guard


# Reading HCL. The lexer follows comments, quoted templates with their
# escapes and interpolations, and heredocs, so that a string or a comment is
# one token or none and the code around it is read as code. Anything it cannot
# follow is Unreadable, and refused.

def _code(text, i, tokens, closing):
    """Lex code from i, into tokens, until the `}` closing an interpolation
    where `closing`, or the end of the text; the index after it."""
    depth = 0
    while i < len(text):
        c = text[i]
        if c in " \t\r":
            i += 1
        elif c == "\n":
            tokens.append(("newline", "\n"))
            i += 1
        elif c == "#" or text.startswith("//", i):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                raise Unreadable("a /* comment is not closed")
            i = end + 2
        elif c == '"':
            end = _quoted(text, i + 1)
            tokens.append(("string", text[i:end]))
            i = end
        elif text.startswith("<<", i):
            end = _heredoc(text, i)
            tokens.append(("string", text[i:end]))
            i = end
        elif (match := _IDENT.match(text, i)) is not None:
            tokens.append(("ident", match[0]))
            i = match.end()
        elif (match := _NUMBER.match(text, i)) is not None:
            tokens.append(("number", match[0]))
            i = match.end()
        elif c == "{":
            depth += 1
            tokens.append(("punct", c))
            i += 1
        elif c == "}":
            if depth == 0:
                if closing:
                    return i + 1
                raise Unreadable("a } closes nothing")
            depth -= 1
            tokens.append(("punct", c))
            i += 1
        else:
            tokens.append(("punct", c))
            i += 1
    if closing or depth:
        raise Unreadable("a { or an interpolation is not closed")
    return i


def _template(text, i):
    """Past a `${` or `%{` at i: the index after its closing `}`."""
    return _code(text, i + 2, [], True)


def _quoted(text, i):
    """The index after the `"` closing a quoted template whose body starts at i."""
    while i < len(text):
        c = text[i]
        if c == "\\":
            if i + 1 >= len(text) or text[i + 1] == "\n":
                raise Unreadable("a string ends in a backslash")
            i += 2
        elif c == "\n":
            raise Unreadable("a quoted string runs past its line")
        elif text.startswith(("$${", "%%{"), i):
            i += 3
        elif text.startswith(("${", "%{"), i):
            i = _template(text, i)
        elif c == '"':
            return i + 1
        else:
            i += 1
    raise Unreadable("a quoted string is not closed")


def _heredoc(text, i):
    """The index after the closing marker of a heredoc whose `<<` is at i. A
    line holding only the marker, however indented, closes it."""
    match = _HEREDOC.match(text, i)
    if match is None:
        raise Unreadable("a << is not a heredoc")
    marker = match[2]
    i = match.end()
    line_start = True
    while i < len(text):
        if line_start:
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            if text[i:end].strip() == marker:
                return end
            line_start = False
        if text.startswith(("$${", "%%{"), i):
            i += 3
        elif text.startswith(("${", "%{"), i):
            i = _template(text, i)
        elif text[i] == "\n":
            line_start = True
            i += 1
        else:
            i += 1
    raise Unreadable("a heredoc is not closed")


def tokens(text):
    """The code tokens of an HCL file, comments dropped."""
    found = []
    _code(text, 0, found, False)
    return found


def blocks(text):
    """Every block named by one of KEYWORDS, at any depth, as (keyword, text):
    the tokens from the keyword through its closing `}`, joined by a space.
    An `action` with no label is an argument block of a resource, as an
    alert's is, and not one of them."""
    toks = tokens(text)
    found = []
    for start, (kind, word) in enumerate(toks):
        if kind != "ident" or word not in KEYWORDS:
            continue
        j = start + 1
        while j < len(toks) and toks[j][0] in ("string", "ident", "newline"):
            j += 1
        if j >= len(toks) or toks[j] != ("punct", "{"):
            continue
        if word == "action" and all(k == "newline" for k, _ in toks[start + 1:j]):
            continue
        depth = 0
        for end in range(j, len(toks)):
            if toks[end] == ("punct", "{"):
                depth += 1
            elif toks[end] == ("punct", "}"):
                depth -= 1
                if depth == 0:
                    break
        else:
            raise Unreadable(f"a {word} block is not closed")
        found.append((word, " ".join(t for k, t in toks[start:end + 1] if k != "newline")))
    return found


def calls(text):
    """Every call of a function that reads a file or unmasks a value, as its
    name through the `)` balancing its `(`, written as the file writes it."""
    found = []
    for match in CALL.finditer(text):
        depth = 0
        for end in range(match.end() - 1, len(text)):
            if text[end] == "(":
                depth += 1
            elif text[end] == ")":
                depth -= 1
                if depth == 0:
                    break
        else:
            raise Unreadable(f"a call of {match[1]} is not closed")
        found.append((match[1], text[match.start():end + 1]))
    return found


# The tree.

def left_out(relative):
    """Whether a path of infra/azure is one Terraform reads that is never
    put in the planned directory: `.terraform*`, `terraform.d`, `*.tf.json`,
    `override.tf` and `*_override.tf`, by any segment, in any letter case."""
    for name in (part.lower() for part in Path(relative).parts):
        if name.startswith(".terraform") or name == "terraform.d":
            return True
    name = Path(relative).name.lower()
    return name.endswith(".tf.json") or name == "override.tf" or name.endswith("_override.tf")


def _walk(root):
    """Every path below root, relative, as (path, is_dir); Refused where one
    is neither a regular file nor a directory."""
    found = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise Refused(
                "the ticket's infra/azure holds something that is neither a regular "
                "file nor a directory, such as a symbolic link"
            )
        found.append((relative, path.is_dir()))
    return found


def _sources(root, paths):
    """The text of each .tf file among paths."""
    texts = {}
    for relative, is_dir in paths:
        if not is_dir and relative.lower().endswith(".tf"):
            try:
                texts[relative] = (root / relative).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise Unreadable("a .tf file is not UTF-8")
    return texts


def refusals(ticket, main):
    """Every reason the ticket's tree is not planned; empty where it is."""
    try:
        paths = _walk(ticket)
    except Refused as refused:
        return [str(refused)]
    reasons = []
    if any(left_out(relative) for relative, _ in paths if relative != LOCK):
        reasons.append(
            "the ticket's infra/azure holds a file or directory that is never planned: "
            "one named `.terraform*` other than the lock, `terraform.d`, `*.tf.json`, "
            "`override.tf` or `*_override.tf`"
        )
    try:
        theirs = _sources(ticket, paths)
        ours = _sources(main, [(p.relative_to(main).as_posix(), p.is_dir()) for p in sorted(main.rglob("*"))])
        ticket_blocks = Counter(b for text in theirs.values() for b in blocks(text))
        main_blocks = Counter(b for text in ours.values() for b in blocks(text))
        ticket_calls = [c for text in theirs.values() for c in calls(text)]
        main_calls = {text for text in ours.values() for _, text in calls(text)}
    except Unreadable as unreadable:
        return reasons + [f"a .tf file cannot be read: {unreadable}"]
    differing = sorted({word for word, _ in (ticket_blocks - main_blocks) + (main_blocks - ticket_blocks)})
    if differing:
        named = ", ".join(f"`{word}`" for word in differing)
        reasons.append(f"a {named} block differs from main's, or is added or removed")
    written = sorted({name for name, text in ticket_calls if text not in main_calls})
    if written:
        named = ", ".join(f"`{name}`" for name in written)
        reasons.append(f"a call of {named} is written otherwise than any of main's")
    return reasons


def build(ticket, main, dest):
    """DEST: the ticket's tree without what is left out, and main's lock and
    backend file in place of the ticket's."""
    dest.mkdir(parents=True)
    for relative, is_dir in _walk(ticket):
        if left_out(relative):
            continue
        if is_dir:
            (dest / relative).mkdir()
        else:
            shutil.copyfile(ticket / relative, dest / relative)
    for relative in (LOCK, BACKEND):
        (dest / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(main / relative, dest / relative)


# The plan.

def summary(plan, effect):
    """The change summary's changes of a `terraform show -json` document, as
    (address, effect) in the plan's order; Refused where it cannot be one."""
    if not isinstance(plan, dict):
        raise Refused("the plan is not a JSON object")
    for key in OUTSIDE_CHANGES:
        if plan.get(key) not in (None, []):
            raise Refused(f"the plan holds `{key}`, which a change summary cannot name")
    changes = plan.get("resource_changes", [])
    if not isinstance(changes, list):
        raise Refused("the plan's resource changes are not a list")
    found = {}
    for change in changes:
        if not isinstance(change, dict):
            raise Refused("a resource change is not an object")
        if change.get("mode") == "data":
            continue
        body = change.get("change")
        actions = body.get("actions") if isinstance(body, dict) else None
        if change.get("mode") != "managed":
            raise Refused("a resource change is neither a managed resource nor data")
        try:
            named = effect(actions)
        except (ValueError, TypeError):
            raise Refused("a change's actions have no effect in a change summary, such as `forget`")
        if named is None:
            continue
        address = change.get("address")
        if not isinstance(address, str) or not address:
            raise Refused("a change has no address")
        if len(address) > ADDRESS_MAX:
            raise Refused(f"a change's address is longer than {ADDRESS_MAX} code points")
        if any(unicodedata.category(c) == "Cc" for c in address):
            raise Refused("a change's address holds a control character")
        found[(address, named)] = None
    if len(found) > CHANGES_MAX:
        raise Refused(f"the plan holds more than {CHANGES_MAX:,} changes")
    return list(found)


def _fence(lines):
    run = max((len(r) for line in lines for r in re.findall(r"`+", line)), default=0)
    return "`" * max(3, run + 1)


def _header(main_commit, ticket_commit):
    for commit in (main_commit, ticket_commit):
        if not COMMIT.fullmatch(commit):
            raise ValueError("a commit is not a full hash")
    return [f"main is at `{main_commit}`, the ticket at `{ticket_commit}`."]


def _readable(text):
    """Terraform's text as lines, each control character but tab replaced."""
    return [
        "".join("\ufffd" if unicodedata.category(c) == "Cc" and c != "\t" else c for c in line)
        for line in text.removesuffix("\n").split("\n")
    ]


def _size(lines):
    return sum(len(line.encode("utf-8")) + 1 for line in lines)


def plan_document(changes, main_commit, ticket_commit, version, text):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+-]{1,64}", version):
        version = "of a version it did not name"
    lines = ["# The Azure plan", "", *_header(main_commit, ticket_commit),
             f"Planned with Terraform {version}, without refreshing state.", ""]
    if not changes:
        return "\n".join(lines + ["The plan changes nothing.", ""])
    rows = [f"{effect:<8} {address}" for address, effect in changes]
    fence = _fence(rows)
    count = "1 change" if len(changes) == 1 else f"{len(changes)} changes"
    lines += [f"{count}, each an effect and the address it is on:", "", fence, *rows, fence, "",
              "## Terraform's plan", "",
              "As `terraform show` prints it, with sensitive values masked.", ""]
    shown = _readable(text)
    fence = _fence(shown)
    if _size(lines + [fence, *shown, fence]) > DOCUMENT_MAX:
        lines += ["It is cut at the end of a line, to keep this document within "
                  f"{DOCUMENT_MAX:,} bytes; the job's log holds all of it.", ""]
        room = DOCUMENT_MAX - _size(lines + [fence, fence])
        kept = 0
        for line in shown:
            room -= _size([line])
            if room < 0:
                break
            kept += 1
        shown = shown[:kept]
    return "\n".join(lines + [fence, *shown, fence, ""])


def refusal_document(reasons, main_commit, ticket_commit):
    lines = ["# The Azure plan: none was made", "", *_header(main_commit, ticket_commit), "",
             "No plan was made, because:", ""]
    lines += [f"- {reason}." for reason in reasons]
    lines += ["", f"The change summary names one Replace of `{SUBJECT}` in its place, so "
              "this is answered as a destructive change. Read the ticket's diff of "
              "`infra/azure` instead.", ""]
    return "\n".join(lines)


def _write(handoff, changes, document):
    """Write both handoffs into HANDOFF, which must not exist yet."""
    handoff.mkdir()
    body = {"version": 1, "changes": [{"subject": s, "effect": e} for s, e in changes]}
    with open(handoff / "changes.json", "x", encoding="utf-8") as out:
        json.dump(body, out, indent=2)
        out.write("\n")
    with open(handoff / "plan.md", "x", encoding="utf-8") as out:
        out.write(document)


def refuse(handoff, reasons, main_commit, ticket_commit):
    _write(handoff, [(SUBJECT, "Replace")], refusal_document(reasons, main_commit, ticket_commit))


# The token exchange.

def request():
    """The client-assertion form trading the federated token for ARM's."""
    assertion = Path(os.environ["AZURE_FEDERATED_TOKEN_FILE"]).read_text().strip()
    return urlencode({
        "client_id": os.environ["AZURE_CLIENT_ID"],
        "scope": "https://management.azure.com/.default",
        "grant_type": "client_credentials",
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
        "client_assertion": assertion,
    })


def bearer(response):
    token = response.get("access_token") if isinstance(response, dict) else None
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
        raise Refused("the token response holds no access token")
    return f"Authorization: Bearer {token}\n"


def subscription(listing):
    """The one subscription a listing holds; Refused for none or several."""
    value = listing.get("value") if isinstance(listing, dict) else None
    if not isinstance(value, list) or listing.get("nextLink"):
        raise Refused("the subscription list cannot be read")
    if len(value) != 1:
        raise Refused(f"the planner sees {len(value)} subscriptions, not one")
    found = value[0].get("subscriptionId") if isinstance(value[0], dict) else None
    if not isinstance(found, str) or not SUBSCRIPTION.fullmatch(found):
        raise Refused("the subscription has no ID")
    return found


def _private(path, text):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as out:
        out.write(text)


def main(argv):
    command, arguments = (argv[1], argv[2:]) if len(argv) > 1 else (None, [])
    try:
        if command == "prepare" and len(arguments) == 6:
            ticket, main_tree, dest, handoff = (Path(a) for a in arguments[:4])
            reasons = refusals(ticket, main_tree)
            if reasons:
                refuse(handoff, reasons, *arguments[4:])
                return 3
            build(ticket, main_tree, dest)
            return 0
        if command == "summarize" and len(arguments) == 5:
            plan = json.loads(Path(arguments[0]).read_text())
            text = Path(arguments[4]).read_bytes().decode("utf-8", errors="replace")
            handoff = Path(arguments[1])
            try:
                changes = summary(plan, _guard().effect)
            except Refused as refused:
                refuse(handoff, [str(refused)], *arguments[2:4])
                return 3
            version = plan.get("terraform_version")
            _write(handoff, changes, plan_document(changes, *arguments[2:4], version, text))
            return 0
        if command == "request" and len(arguments) == 1:
            _private(arguments[0], request())
            return 0
        if command == "bearer" and len(arguments) == 2:
            _private(arguments[1], bearer(json.loads(Path(arguments[0]).read_text())))
            return 0
        if command == "subscription" and len(arguments) == 1:
            print(subscription(json.loads(Path(arguments[0]).read_text())))
            return 0
    except (Refused, OSError, ValueError, KeyError) as error:
        print(f"plan-azure.py {command}: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

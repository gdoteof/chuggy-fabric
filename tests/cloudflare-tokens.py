#!/usr/bin/env python3
"""Refuse a company-account Cloudflare token that may write R2 beyond a
bucket's objects, a Postgres backup token that is not the company account's
or is planned beside such a token, and an administrator admit-operators.sh
does not admit.

    cloudflare-tokens.py <repository root>

It reads the Terraform under infra/cloudflare, and runs none of it but the
one expression it evaluates (WRITERS), with `tofu console` or, without it,
`terraform console`.

READING. Each .tf file is read by a lexer. A string runs from its quote to
the one closing it; `${...}` or `%{...}` in it is code, which may hold strings
of its own; `$${`, `%%{` and a backslash escape are text. Comments (`#`, `//`,
`/* */`) are blanked. A heredoc is a finding, as is a string, comment or
bracket left open. `resource "cloudflare_account_token"` blocks and the
entries of `locals` blocks are matched by their brackets outside strings and
comments. Anything this has to find and does not, or cannot read, is a
finding.

ACCOUNT. A token block is the company account's when it has
`provider = cloudflare.company`, and it has that exactly when it has
`account_id = local.company_account_id`: one without the other is a finding.
The company's `company_claude_sessions`, `kratos_courier` and `company_dns`
must be found, each the company account's.

R2. A token's groups are in its `policies`. Each string in that value, and in
the value of each `local.<name>` it reads, and of each local those read, is a
group name, alone or after `<scope>/`. In the company account, one matching
`Workers R2 .* Write` but `Workers R2 Storage Bucket Item Write` is a finding
naming the block and the group, and so is a string that holds a template and
`Workers R2`, which this cannot resolve. A string elsewhere in the block, a
precondition's among them, is not a group the token holds.

THE BACKUP'S TOKEN. cluster/aks/postgres-backup/backup.yaml and restore.yaml
each name one `BUCKET` (`{ name: BUCKET, value: ... }`). For each, exactly
one `cloudflare_account_token` block holds a string ending
`_default_<BUCKET>`, a comment counting for nothing; it has
`provider = cloudflare.company`, and its `lifecycle` holds a `precondition`
whose `condition` is, token for token, each of PRECONDITIONS: that the company
account still offers Workers R2 Storage Write, without which the writers'
check finds nothing, and that `local.company_r2_writers` is empty.
`postgres_backup_r2_endpoint`'s `value` is exactly ENDPOINT.

WRITERS. `local.company_r2_writers` reads
`data.cloudflare_account_tokens.company.result` exactly once. That is
replaced with `var.tokens`, and the console, run with HOME in its work
directory, evaluates it over FIXTURE, a name to its policies of (effect,
groups); it must give WRITERS_EXPECTED, sorted.

ADMINISTRATORS. The `cloudflare-token-admin(-x)` names in providers.tf and
variables.tf are exactly the Key Vault secrets in admit-operators.sh's
`administrators`, so no account is read by a plan whose administrator's
filter that script does not set.

A token in the Chuggy account may write R2: an app's file store is a bucket
there, and the backup bucket is not.

THE CASES, each on a copy of the layer and cluster/aks/postgres-backup,
after the tree, each refused with the finding named or passing as given:

- Workers R2 Storage Write added to `company_claude_sessions`: refused;
- `hosting_api`, which holds Workers R2 Storage Write through
  `local.hosting_api`, moved into the company account: refused;
- `kratos_courier`'s group made `com.cloudflare.api.account/Workers R2 Data
  Catalog Write`: refused;
- its `resources` moved above `permission_groups`, its group made Workers R2
  Storage Write: refused;
- its group written as a template, `Workers R2 ${"Storage"} Write`: refused;
- its `provider` line dropped: refused;
- the company administrator dropped from admit-operators.sh: refused;
- its group made `com.cloudflare.edge.r2.bucket/Workers R2 Storage Bucket Item
  Write`: passes;
- a `lifecycle` precondition on it naming
  `com.cloudflare.api.account/Workers R2 Storage Write`: passes;
- in company_r2_writers, `policy.effect == "allow" &&` dropped, the Bucket
  Item Write exclusion dropped, `"Workers R2 "` narrowed to
  `"Workers R2 Storage "`, `sort(` dropped, or the data source replaced with
  `[]`: each refused;
- the backup token's writers or group precondition made `true`, its provider
  and account left the Chuggy account's, its endpoint left the Chuggy
  account's, the old `postgres_backup` block kept beside it, or restore.yaml's
  `BUCKET` changed: each refused.

A case whose text is not found in the copy fails. The copy is made by content
and its files made writable, as the tree in the Nix store is read-only.

Exit 0 clean, 1 on a finding, 2 when neither tofu nor terraform is on PATH.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LAYER = Path("infra/cloudflare")
BACKUP = Path("cluster/aks/postgres-backup")
BUCKET_MANIFESTS = ("backup.yaml", "restore.yaml")
BUCKET_ENV = re.compile(r"\{\s*name:\s*BUCKET,\s*value:\s*([^\s,}]+)\s*\}")
WRITERS = "company_r2_writers"
TOKENS = ("data", ".", "cloudflare_account_tokens", ".", "company", ".", "result")
PRECONDITIONS = (
    'contains(keys(local.company_permission_groups), "com.cloudflare.api.account/Workers R2 Storage Write")',
    "length(local.company_r2_writers) == 0",
)
ENDPOINT = '"https://${local.company_account_id}.r2.cloudflarestorage.com"'
FIXTURE = {
    "backup": [("allow", ["Workers R2 Storage Bucket Item Write"])],
    "reader": [("allow", ["Workers R2 Storage Read", "Workers R2 Data Catalog Read",
                          "Workers R2 SQL Read", "Workers R2 Storage Metadata Read"])],
    "writer": [("allow", ["Email Sending Write", "Workers R2 Storage Write"])],
    "catalog": [("allow", ["Workers R2 Data Catalog Write"])],
    "unknown": [("allow", ["Workers R2 SQL Write"])],
    "second": [("allow", ["DNS Write"]), ("allow", ["Workers R2 Storage Write"])],
    "denied": [("deny", ["Workers R2 Storage Write"]), ("allow", ["DNS Write"])],
    "mail": [("allow", ["Email Sending Write"])],
}
WRITERS_EXPECTED = ["catalog", "second", "unknown", "writer"]
COMPANY_BLOCKS = ("company_claude_sessions", "kratos_courier", "company_dns")
WRITES_R2 = re.compile(r"Workers R2 .* Write")
OBJECTS_ONLY = "Workers R2 Storage Bucket Item Write"
ADMINISTRATOR = re.compile(r"cloudflare-token-admin(?:-[a-z0-9]+)*")
OPENERS = {"{": "}", "[": "]", "(": ")"}


class Unreadable(Exception):
    pass


class CannotRun(Exception):
    pass


class Token:
    def __init__(self, kind, text, start, end, depth, template=False):
        self.kind = kind  # ident, string, punct, newline, number
        self.text = text
        self.start = start
        self.end = end
        self.depth = depth  # 0 outside any template, n inside n of them
        self.template = template

    def is_(self, kind, text=None):
        return self.kind == kind and (text is None or self.text == text)


def lex(text, name):
    tokens = []
    end = lex_code(text, 0, 0, tokens, name, interpolation=False)
    assert end == len(text)
    return tokens


def line_of(text, index):
    return text.count("\n", 0, index) + 1


def lex_code(text, i, depth, tokens, name, interpolation):
    """Code from i, into tokens; inside a template, up to the `}` closing it."""
    braces = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\n":
            tokens.append(Token("newline", "\n", i, i + 1, depth))
            i += 1
        elif c in " \t\r":
            i += 1
        elif c == "#" or text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            close = text.find("*/", i + 2)
            if close < 0:
                raise Unreadable(f"{name}:{line_of(text, i)}: a comment is not closed")
            i = close + 2
        elif text.startswith("<<", i):
            raise Unreadable(f"{name}:{line_of(text, i)}: a heredoc, which this does not read")
        elif c == '"':
            i = lex_string(text, i, depth, tokens, name)
        elif c == "{":
            braces += 1
            tokens.append(Token("punct", c, i, i + 1, depth))
            i += 1
        elif c == "}":
            if interpolation and braces == 0:
                return i + 1
            braces -= 1
            tokens.append(Token("punct", c, i, i + 1, depth))
            i += 1
        elif c.isalpha() or c == "_":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_-"):
                j += 1
            tokens.append(Token("ident", text[i:j], i, j, depth))
            i = j
        elif c.isdigit():
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "."):
                j += 1
            tokens.append(Token("number", text[i:j], i, j, depth))
            i = j
        else:
            tokens.append(Token("punct", c, i, i + 1, depth))
            i += 1
    if interpolation:
        raise Unreadable(f"{name}: a template's `${{` or `%{{` is not closed")
    return i


def lex_string(text, i, depth, tokens, name):
    """The string opening at i, then the tokens of its templates, nested."""
    start = i
    at = len(tokens)
    tokens.append(None)  # the string itself, once read, ahead of its code
    pieces = []
    template = False
    i += 1
    n = len(text)
    while True:
        if i >= n or text[i] == "\n":
            raise Unreadable(f"{name}:{line_of(text, start)}: a string is not closed")
        c = text[i]
        if c == "\\":
            if i + 1 >= n:
                raise Unreadable(f"{name}:{line_of(text, start)}: a string is not closed")
            pieces.append({"n": "\n", "t": "\t", "r": "\r"}.get(text[i + 1], text[i + 1]))
            i += 2
        elif text.startswith("$${", i) or text.startswith("%%{", i):
            pieces.append(text[i + 1 : i + 3])
            i += 3
        elif text.startswith("${", i) or text.startswith("%{", i):
            # Its code is read as code, its strings each a string of their
            # own; what it makes of them is not resolved here.
            template = True
            pieces.append("${...}")
            i = lex_code(text, i + 2, depth + 1, tokens, name, interpolation=True)
        elif c == '"':
            tokens[at] = Token("string", "".join(pieces), start, i + 1, depth, template)
            return i + 1
        else:
            pieces.append(c)
            i += 1


class Layer:
    """A layer's files, each lexed, and its token blocks and locals."""

    def __init__(self, directory):
        self.findings = []
        self.files = {}
        self.texts = {}
        for path in sorted(directory.glob("*.tf")):
            text = path.read_text()
            self.texts[path.name] = text
            try:
                tokens = lex(text, path.name)
                top = [t for t in tokens if t.depth == 0]
                self.files[path.name] = (tokens, top, match(top, path.name, text))
            except Unreadable as error:
                self.findings.append(str(error))
        self.blocks = {}
        self.locals = {}
        self.resources = {}
        for name, (tokens, top, pairs) in self.files.items():
            for i in range(len(top) - 3):
                if (
                    top[i].is_("ident", "resource")
                    and top[i + 1].kind == "string"
                    and top[i + 2].kind == "string"
                    and top[i + 3].is_("punct", "{")
                ):
                    self.resources[(top[i + 1].text, top[i + 2].text)] = (name, i + 3, pairs[i + 3])
                if (
                    top[i].is_("ident", "resource")
                    and top[i + 1].is_("string", "cloudflare_account_token")
                    and top[i + 2].kind == "string"
                    and top[i + 3].is_("punct", "{")
                ):
                    block = top[i + 2].text
                    if block in self.blocks:
                        self.findings.append(f"{name}: cloudflare_account_token.{block} is declared twice")
                    self.blocks[block] = (name, i + 3, pairs[i + 3])
                if top[i].is_("ident", "locals") and top[i + 1].is_("punct", "{") and line_start(top, i):
                    for entry, span in attributes(top, i + 1, pairs[i + 1], pairs, name, self.findings).items():
                        if entry in self.locals:
                            self.findings.append(f"{name}: local.{entry} is declared twice")
                        self.locals[entry] = (name, span)

    def source(self, name, span):
        """The text of span of top, as written."""
        _, top, _ = self.files[name]
        return self.texts[name][top[span[0]].start : top[span[1] - 1].end]

    def inside(self, name, span):
        """Every token, at any depth, from the first of span to its last."""
        tokens, top, _ = self.files[name]
        first, last = top[span[0]].start, top[span[1] - 1].end
        return [t for t in tokens if first <= t.start and t.end <= last]


def line_start(top, i):
    return i == 0 or top[i - 1].kind == "newline"


def match(top, name, text):
    pairs = {}
    stack = []
    for i, t in enumerate(top):
        if t.kind == "punct" and t.text in OPENERS:
            stack.append(i)
        elif t.kind == "punct" and t.text in OPENERS.values():
            if not stack or OPENERS[top[stack[-1]].text] != t.text:
                raise Unreadable(f"{name}:{line_of(text, t.start)}: `{t.text}` closes nothing open")
            pairs[stack.pop()] = i
    if stack:
        raise Unreadable(f"{name}:{line_of(text, top[stack[-1]].start)}: `{top[stack[-1]].text}` is not closed")
    return pairs


def attributes(top, open_, close, pairs, name, findings):
    """A body's own `name = value` entries, by name, each to its value's span
    of top; a nested block's are not its."""
    found = {}
    i = open_ + 1
    while i < close:
        t = top[i]
        if t.kind == "newline":
            i += 1
            continue
        if t.kind == "ident" and i + 1 < close and top[i + 1].is_("punct", "="):
            j = i + 2
            while j < close and top[j].kind != "newline":
                j = pairs.get(j, j) + 1
            if j == i + 2:
                findings.append(f"{name}: `{t.text} =` has no value")
            if t.text in found:
                findings.append(f"{name}: `{t.text}` is set twice in one body")
            found[t.text] = (i + 2, j)
            i = j
            continue
        # A nested block, or what is no entry: to the end of its line.
        while i < close and top[i].kind != "newline":
            i = pairs.get(i, i) + 1
    return found


def nested(top, open_, close, pairs, kind):
    """A body's own nested blocks of a kind, each as (open, close) of top."""
    found = []
    i = open_ + 1
    while i < close:
        if top[i].kind == "newline":
            i += 1
            continue
        if top[i].is_("ident", kind) and i + 1 < close and top[i + 1].is_("punct", "{"):
            found.append((i + 1, pairs[i + 1]))
        while i < close and top[i].kind != "newline":
            i = pairs.get(i, i) + 1
    return found


def shape(tokens):
    return [(t.kind, t.text, t.template) for t in tokens if t.kind != "newline"]


def reads(tokens):
    """The locals a value reads, by name."""
    names = []
    for i in range(len(tokens) - 2):
        a, dot, b = tokens[i : i + 3]
        if a.is_("ident", "local") and dot.is_("punct", ".") and b.kind == "ident" and a.depth == dot.depth == b.depth:
            names.append(b.text)
    return names


def value(layer, name, span):
    _, top, _ = layer.files[name]
    return [(t.kind, t.text) for t in top[span[0] : span[1]]]


def holds(group):
    """Whether a group name, alone or after its scope, writes R2 beyond a
    bucket's objects."""
    name = group.rsplit("/", 1)[-1].strip()
    return bool(WRITES_R2.search(name)) and name != OBJECTS_ONLY


def check_tokens(layer):
    findings = []
    company = {}
    for block, (name, open_, close) in sorted(layer.blocks.items()):
        _, top, pairs = layer.files[name]
        own = attributes(top, open_, close, pairs, name, findings)
        provider = "provider" in own and value(layer, name, own["provider"]) == [
            ("ident", "cloudflare"), ("punct", "."), ("ident", "company")]
        account = "account_id" in own and value(layer, name, own["account_id"]) == [
            ("ident", "local"), ("punct", "."), ("ident", "company_account_id")]
        if provider != account:
            findings.append(
                f"{name}: cloudflare_account_token.{block} has "
                + ("provider = cloudflare.company without account_id = local.company_account_id" if provider
                   else "account_id = local.company_account_id without provider = cloudflare.company"))
        if provider or account:
            company[block] = (name, own)
    for block in COMPANY_BLOCKS:
        if block not in company:
            findings.append(f"cloudflare_account_token.{block} is not found as the company account's")
    for block, (name, own) in sorted(company.items()):
        if "policies" not in own:
            findings.append(f"{name}: cloudflare_account_token.{block} has no policies to read")
            continue
        values = [("its policies", layer.inside(name, own["policies"]))]
        seen = set()
        while values:
            where, tokens = values.pop(0)
            for t in tokens:
                if t.kind != "string":
                    continue
                if t.template and "Workers R2" in " ".join(t.text.split()):
                    findings.append(
                        f"{name}: cloudflare_account_token.{block} names Workers R2 in a template, {t.text!r}, in {where}")
                elif holds(t.text):
                    findings.append(f"{name}: cloudflare_account_token.{block} holds {t.text!r}, in {where}")
            for local in reads(tokens):
                if local in seen:
                    continue
                seen.add(local)
                if local not in layer.locals:
                    findings.append(f"{name}: cloudflare_account_token.{block} reads local.{local}, which is not found")
                    continue
                file, span = layer.locals[local]
                values.append((f"local.{local}", layer.inside(file, span)))
    return findings


def check_backup(root, layer):
    findings = []
    buckets = []
    for manifest in BUCKET_MANIFESTS:
        path = root / BACKUP / manifest
        if not path.is_file():
            findings.append(f"{BACKUP / manifest} is not found")
            continue
        lines = [line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")]
        named = [m for line in lines for m in BUCKET_ENV.findall(line)]
        if len(named) != 1:
            findings.append(f"{BACKUP / manifest} names {len(named)} BUCKETs, not one")
            continue
        buckets.append((manifest, named[0]))
    expected = [shape(lex(p, "precondition")) for p in PRECONDITIONS]
    for manifest, bucket in buckets:
        holders = []
        for block, (name, open_, close) in sorted(layer.blocks.items()):
            if any(t.kind == "string" and t.text.endswith(f"_default_{bucket}") for t in layer.inside(name, (open_, close + 1))):
                holders.append(block)
        if len(holders) != 1:
            findings.append(
                f"{manifest}'s BUCKET {bucket} is held by {len(holders)} cloudflare_account_token blocks, not one"
                + (f": {', '.join(holders)}" if holders else ""))
            continue
        block = holders[0]
        name, open_, close = layer.blocks[block]
        _, top, pairs = layer.files[name]
        own = attributes(top, open_, close, pairs, name, [])
        if "provider" not in own or value(layer, name, own["provider"]) != [
                ("ident", "cloudflare"), ("punct", "."), ("ident", "company")]:
            findings.append(f"{name}: cloudflare_account_token.{block}, {bucket}'s token, is not on provider = cloudflare.company")
        conditions = []
        for lo, lc in nested(top, open_, close, pairs, "lifecycle"):
            for po, pc in nested(top, lo, lc, pairs, "precondition"):
                attrs = attributes(top, po, pc, pairs, name, [])
                if "condition" in attrs:
                    conditions.append(shape(layer.inside(name, attrs["condition"])))
        for text, want in zip(PRECONDITIONS, expected):
            if want not in conditions:
                findings.append(f"{name}: cloudflare_account_token.{block}, {bucket}'s token, has no precondition `{text}`")
    endpoint = layer.resources.get(("azurerm_key_vault_secret", "postgres_backup_r2_endpoint"))
    if endpoint is None:
        findings.append("azurerm_key_vault_secret.postgres_backup_r2_endpoint is not found")
    else:
        name, open_, close = endpoint
        _, top, pairs = layer.files[name]
        own = attributes(top, open_, close, pairs, name, [])
        written = layer.source(name, own["value"]) if "value" in own else None
        if written != ENDPOINT:
            findings.append(f"{name}: postgres_backup_r2_endpoint's value is {written!r}, not {ENDPOINT}")
    return findings


def console():
    for tool in ("tofu", "terraform"):
        found = shutil.which(tool)
        if found:
            return found
    raise CannotRun("neither tofu nor terraform is on PATH")


def check_writers(layer):
    if WRITERS not in layer.locals:
        return [f"local.{WRITERS} is not found"]
    name, span = layer.locals[WRITERS]
    _, top, _ = layer.files[name]
    tokens = top[span[0] : span[1]]
    texts = [t.text for t in tokens]
    at = [i for i in range(len(texts) - len(TOKENS) + 1)
          if tuple(texts[i : i + len(TOKENS)]) == TOKENS and all(t.depth == 0 for t in tokens[i : i + len(TOKENS)])]
    if len(at) != 1:
        return [f"{name}: local.{WRITERS} reads {'.'.join(TOKENS[::2])} {len(at)} times, not once"]
    base = tokens[0].start
    text = layer.texts[name][base : tokens[-1].end]
    first, last = tokens[at[0]], tokens[at[0] + len(TOKENS) - 1]
    text = text[: first.start - base] + "var.tokens" + text[last.end - base :]
    tool = console()
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        (work / "main.tf").write_text(
            "variable \"tokens\" {\n"
            "  type = list(object({ name = string, policies = list(object({"
            " effect = string, permission_groups = list(object({ name = string })) })) }))\n"
            "}\n\n"
            f"locals {{\n  {WRITERS} = {text}\n}}\n")
        (work / "fixture.tfvars.json").write_text(json.dumps({"tokens": [
            {"name": token, "policies": [
                {"effect": effect, "permission_groups": [{"name": g} for g in groups]}
                for effect, groups in policies]}
            for token, policies in FIXTURE.items()]}))
        env = {"HOME": str(work), "PATH": os.environ.get("PATH", ""), "CHECKPOINT_DISABLE": "1",
               "TF_IN_AUTOMATION": "1", "NO_COLOR": "1"}
        run = subprocess.run(
            [tool, "console", "-var-file=fixture.tfvars.json"], cwd=work, env=env,
            input=f"jsonencode(local.{WRITERS})\n", capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        return [f"{name}: local.{WRITERS} does not evaluate: " + " ".join((run.stderr or run.stdout).split())]
    try:
        got = json.loads(json.loads(run.stdout.strip()))
    except ValueError:
        return [f"{name}: local.{WRITERS} gives what is not a list: {run.stdout.strip()!r}"]
    if got != WRITERS_EXPECTED:
        return [f"{name}: local.{WRITERS} gives {got} over the fixture, not {WRITERS_EXPECTED}"]
    return []


def check_administrators(directory):
    findings = []
    declared = set()
    for file in ("providers.tf", "variables.tf"):
        path = directory / file
        if not path.is_file():
            findings.append(f"{file} is not found")
            continue
        declared |= set(ADMINISTRATOR.findall(path.read_text()))
    script = directory / "admit-operators.sh"
    lines = re.findall(r'^administrators="([^"]*)"$', script.read_text(), re.M) if script.is_file() else []
    if len(lines) != 1:
        return findings + ["admit-operators.sh: no single `administrators=\"...\"` line is found"]
    admitted = {entry.split(":", 1)[0] for entry in lines[0].split()}
    for missing in sorted(declared - admitted):
        findings.append(f"admit-operators.sh: {missing} is read by a plan here and not admitted")
    for extra in sorted(admitted - declared):
        findings.append(f"admit-operators.sh: {extra} is admitted and named in neither providers.tf nor variables.tf")
    if not declared:
        findings.append("providers.tf and variables.tf name no token administrator")
    return findings


def check(root):
    directory = root / LAYER
    if not directory.is_dir():
        return [f"{directory} is not a directory"]
    layer = Layer(directory)
    return (layer.findings + check_tokens(layer) + check_backup(root, layer) + check_writers(layer)
            + check_administrators(directory))


KRATOS_GROUP = '''    permission_groups = [{ id = local.company_permission_groups["com.cloudflare.api.account/Email Sending Write"] }]
'''
KRATOS_RESOURCES = '''    resources = jsonencode({
      "com.cloudflare.api.account.${local.company_account_id}" = "*"
    })
  }]
'''
KRATOS_HEAD = '''resource "cloudflare_account_token" "kratos_courier" {
  provider   = cloudflare.company
'''


COMPANY = f"{LAYER}/company.tf"
HOSTING = f"{LAYER}/hosting-api.tf"
HOSTING_HEAD = '''resource "cloudflare_account_token" "hosting_api" {
  account_id = local.account_id
'''
BACKUP_TF = f"{LAYER}/postgres-backup.tf"
ADMIT = f"{LAYER}/admit-operators.sh"
RESTORE = f"{BACKUP}/restore.yaml"
OLD_TOKEN = '''resource "cloudflare_account_token" "postgres_backup" {
  account_id = local.account_id
  name       = "chuggy-postgres-backup"

  policies = [{
    effect = "allow"
    permission_groups = [{
      id = local.permission_groups["com.cloudflare.edge.r2.bucket/Workers R2 Storage Bucket Item Write"]
    }]
    resources = jsonencode({
      "com.cloudflare.edge.r2.bucket.${local.account_id}_default_chuggy-postgres-backups" = "*"
    })
  }]
}

'''
BACKUP_HEAD = '''resource "cloudflare_account_token" "postgres_backups" {
  provider   = cloudflare.company
  account_id = local.company_account_id
'''


def group(name):
    return KRATOS_GROUP.replace("com.cloudflare.api.account/Email Sending Write", name)


CASES = [
    ("Workers R2 Storage Write added to company_claude_sessions", COMPANY,
     '    "com.cloudflare.api.account" = [\n',
     '    "com.cloudflare.api.account" = [\n      "Workers R2 Storage Write",\n',
     "company_claude_sessions holds 'Workers R2 Storage Write'"),
    ("hosting_api moved into the company account", HOSTING,
     HOSTING_HEAD, HOSTING_HEAD.replace(
         "  account_id = local.account_id\n",
         "  provider   = cloudflare.company\n  account_id = local.company_account_id\n"),
     "hosting_api holds 'Workers R2 Storage Write', in local.hosting_api"),
    ("kratos_courier's group made Workers R2 Data Catalog Write", COMPANY,
     KRATOS_GROUP, group("com.cloudflare.api.account/Workers R2 Data Catalog Write"),
     "kratos_courier holds 'com.cloudflare.api.account/Workers R2 Data Catalog Write'"),
    ("kratos_courier's resources above its permission_groups, its group Storage Write", COMPANY,
     KRATOS_GROUP + KRATOS_RESOURCES,
     KRATOS_RESOURCES.replace("  }]\n", "") + group("com.cloudflare.api.account/Workers R2 Storage Write") + "  }]\n",
     "kratos_courier holds 'com.cloudflare.api.account/Workers R2 Storage Write'"),
    ("kratos_courier's group written as a template", COMPANY,
     KRATOS_GROUP, group('com.cloudflare.api.account/Workers R2 ${"Storage"} Write'),
     "kratos_courier names Workers R2 in a template"),
    ("kratos_courier's provider line dropped", COMPANY,
     KRATOS_HEAD, KRATOS_HEAD.replace("  provider   = cloudflare.company\n", ""),
     "kratos_courier has account_id = local.company_account_id without provider = cloudflare.company"),
    ("the company administrator dropped from admit-operators.sh", ADMIT,
     " cloudflare-token-admin-company:\"", '"',
     "cloudflare-token-admin-company is read by a plan here and not admitted"),
    ("kratos_courier's group made Workers R2 Storage Bucket Item Write", COMPANY,
     KRATOS_GROUP, group("com.cloudflare.edge.r2.bucket/Workers R2 Storage Bucket Item Write"),
     None),
    ("a precondition on kratos_courier naming Workers R2 Storage Write", COMPANY,
     KRATOS_HEAD,
     KRATOS_HEAD + '''
  lifecycle {
    precondition {
      condition     = !contains(keys(local.company_permission_groups), "com.cloudflare.api.account/Workers R2 Storage Write")
      error_message = "Not held."
    }
  }
''',
     None),
    ("company_r2_writers without its effect", COMPANY,
     'policy.effect == "allow" && anytrue', "anytrue",
     "company_r2_writers gives ['catalog', 'denied', 'second', 'unknown', 'writer']"),
    ("company_r2_writers without its Bucket Item Write exclusion", COMPANY,
     ' && group.name != "Workers R2 Storage Bucket Item Write"', "",
     "company_r2_writers gives ['backup', 'catalog', 'second', 'unknown', 'writer']"),
    ("company_r2_writers narrowed to Workers R2 Storage", COMPANY,
     'startswith(group.name, "Workers R2 ")', 'startswith(group.name, "Workers R2 Storage ")',
     "company_r2_writers gives ['second', 'writer']"),
    ("company_r2_writers unsorted", COMPANY,
     "company_r2_writers = sort([", "company_r2_writers = ([",
     "company_r2_writers gives ['writer', 'catalog', 'unknown', 'second']"),
    ("company_r2_writers reading [] for the company's tokens", COMPANY,
     "for token in data.cloudflare_account_tokens.company.result :", "for token in [] :",
     "company_r2_writers reads data.cloudflare_account_tokens.company.result 0 times"),
    ("the backup token's writers precondition made true", BACKUP_TF,
     "condition     = length(local.company_r2_writers) == 0", "condition     = true",
     "has no precondition `length(local.company_r2_writers) == 0`"),
    ("the backup token's group precondition made true", BACKUP_TF,
     'condition     = contains(keys(local.company_permission_groups), "com.cloudflare.api.account/Workers R2 Storage Write")',
     "condition     = true",
     "has no precondition `contains(keys(local.company_permission_groups)"),
    ("the backup token left on the default provider and the Chuggy account", BACKUP_TF,
     BACKUP_HEAD, BACKUP_HEAD.replace("  provider   = cloudflare.company\n", "").replace(
         "local.company_account_id", "local.account_id"),
     "chuggy-postgres-backups's token, is not on provider = cloudflare.company"),
    ("the backup's endpoint left on the Chuggy account", BACKUP_TF,
     "https://${local.company_account_id}.r2", "https://${local.account_id}.r2",
     "postgres_backup_r2_endpoint's value is"),
    ("the old postgres_backup token kept beside the new", BACKUP_TF,
     BACKUP_HEAD, OLD_TOKEN + BACKUP_HEAD,
     "is held by 2 cloudflare_account_token blocks, not one: postgres_backup, postgres_backups"),
    ("restore.yaml's BUCKET changed", RESTORE,
     "{ name: BUCKET, value: chuggy-postgres-backups }", "{ name: BUCKET, value: chuggy-postgres-restores }",
     "restore.yaml's BUCKET chuggy-postgres-restores is held by 0 cloudflare_account_token blocks"),
]


def copy(source, target):
    target.mkdir(parents=True)
    for path in source.iterdir():
        if path.is_dir():
            copy(path, target / path.name)
        elif path.is_file():
            (target / path.name).write_bytes(path.read_bytes())
            (target / path.name).chmod(0o644)


def run_cases(root):
    failures = []
    for title, file, old, new, expect in CASES:
        with tempfile.TemporaryDirectory() as work:
            copy(root / LAYER, Path(work) / LAYER)
            copy(root / BACKUP, Path(work) / BACKUP)
            path = Path(work) / file
            text = path.read_text()
            if old not in text:
                failures.append(f"case {title}: its text is not found in {file}")
                continue
            path.write_text(text.replace(old, new, 1))
            findings = check(Path(work))
            if expect is None and findings:
                failures.append(f"case {title}: refused, and it should pass: " + "; ".join(findings))
            elif expect is not None and not any(expect in f for f in findings):
                failures.append(
                    f"case {title}: not refused with {expect!r}: " + ("; ".join(findings) or "it passed"))
    return failures


def main():
    root = Path(sys.argv[1]).resolve()
    try:
        failures = check(root) + run_cases(root)
    except CannotRun as error:
        print(f"cloudflare-tokens: cannot run: {error}", file=sys.stderr)
        sys.exit(2)
    for failure in failures:
        print(failure, file=sys.stderr)
    if failures:
        sys.exit(1)
    print(f"cloudflare-tokens: the company account's tokens and {len(CASES)} cases hold")


if __name__ == "__main__":
    main()

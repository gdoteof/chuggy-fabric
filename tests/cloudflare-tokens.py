#!/usr/bin/env python3
"""Refuse a company-account Cloudflare token that may write R2 beyond a
bucket's objects, and an administrator admit-operators.sh does not admit.

    cloudflare-tokens.py <repository root>

It reads the Terraform under infra/cloudflare, and never runs it.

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

ADMINISTRATORS. The `cloudflare-token-admin(-x)` names in providers.tf and
variables.tf are exactly the Key Vault secrets in admit-operators.sh's
`administrators`, so no account is read by a plan whose administrator's
filter that script does not set.

THE CASES, each on a copy of the layer, after the tree, each refused with the
finding named or passing as given:

- Workers R2 Storage Write added to `company_claude_sessions`: refused;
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
  `com.cloudflare.api.account/Workers R2 Storage Write`: passes.

A case whose text is not found in the copy fails. The copy is made by content
and its files made writable, as the tree in the Nix store is read-only.

Exit 0 clean, 1 on a finding.
"""

import re
import sys
import tempfile
from pathlib import Path

LAYER = Path("infra/cloudflare")
COMPANY_BLOCKS = ("company_claude_sessions", "kratos_courier", "company_dns")
WRITES_R2 = re.compile(r"Workers R2 .* Write")
OBJECTS_ONLY = "Workers R2 Storage Bucket Item Write"
ADMINISTRATOR = re.compile(r"cloudflare-token-admin(?:-[a-z0-9]+)*")
OPENERS = {"{": "}", "[": "]", "(": ")"}


class Unreadable(Exception):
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
        for path in sorted(directory.glob("*.tf")):
            text = path.read_text()
            try:
                tokens = lex(text, path.name)
                top = [t for t in tokens if t.depth == 0]
                self.files[path.name] = (tokens, top, match(top, path.name, text))
            except Unreadable as error:
                self.findings.append(str(error))
        self.blocks = {}
        self.locals = {}
        for name, (tokens, top, pairs) in self.files.items():
            for i in range(len(top) - 3):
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
    return layer.findings + check_tokens(layer) + check_administrators(directory)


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


def group(name):
    return KRATOS_GROUP.replace("com.cloudflare.api.account/Email Sending Write", name)


CASES = [
    ("Workers R2 Storage Write added to company_claude_sessions", "company.tf",
     '    "com.cloudflare.api.account" = [\n',
     '    "com.cloudflare.api.account" = [\n      "Workers R2 Storage Write",\n',
     "company_claude_sessions holds 'Workers R2 Storage Write'"),
    ("kratos_courier's group made Workers R2 Data Catalog Write", "company.tf",
     KRATOS_GROUP, group("com.cloudflare.api.account/Workers R2 Data Catalog Write"),
     "kratos_courier holds 'com.cloudflare.api.account/Workers R2 Data Catalog Write'"),
    ("kratos_courier's resources above its permission_groups, its group Storage Write", "company.tf",
     KRATOS_GROUP + KRATOS_RESOURCES,
     KRATOS_RESOURCES.replace("  }]\n", "") + group("com.cloudflare.api.account/Workers R2 Storage Write") + "  }]\n",
     "kratos_courier holds 'com.cloudflare.api.account/Workers R2 Storage Write'"),
    ("kratos_courier's group written as a template", "company.tf",
     KRATOS_GROUP, group('com.cloudflare.api.account/Workers R2 ${"Storage"} Write'),
     "kratos_courier names Workers R2 in a template"),
    ("kratos_courier's provider line dropped", "company.tf",
     KRATOS_HEAD, KRATOS_HEAD.replace("  provider   = cloudflare.company\n", ""),
     "kratos_courier has account_id = local.company_account_id without provider = cloudflare.company"),
    ("the company administrator dropped from admit-operators.sh", "admit-operators.sh",
     " cloudflare-token-admin-company:\"", '"',
     "cloudflare-token-admin-company is read by a plan here and not admitted"),
    ("kratos_courier's group made Workers R2 Storage Bucket Item Write", "company.tf",
     KRATOS_GROUP, group("com.cloudflare.edge.r2.bucket/Workers R2 Storage Bucket Item Write"),
     None),
    ("a precondition on kratos_courier naming Workers R2 Storage Write", "company.tf",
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
]


def copy(source, target):
    target.mkdir(parents=True)
    for path in source.iterdir():
        if path.is_file():
            (target / path.name).write_bytes(path.read_bytes())
            (target / path.name).chmod(0o644)


def run_cases(root):
    failures = []
    for title, file, old, new, expect in CASES:
        with tempfile.TemporaryDirectory() as work:
            copy(root / LAYER, Path(work) / LAYER)
            path = Path(work) / LAYER / file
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
    findings = check(root)
    failures = findings + run_cases(root)
    for failure in failures:
        print(failure, file=sys.stderr)
    if failures:
        sys.exit(1)
    print(f"cloudflare-tokens: the company account's tokens and {len(CASES)} cases hold")


if __name__ == "__main__":
    main()

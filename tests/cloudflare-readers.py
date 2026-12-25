#!/usr/bin/env python3
"""Refuse a Cloudflare reader that could write, or reach more than its
provider does, a provider without one, and any token under infra/cloudflare
that may write tokens.

    cloudflare-readers.py <repository root>

The nightly drift check plans infra/cloudflare with the readers in place of
the token administrators and the zones' tokens. It reads the Terraform
there, as `terraform fmt` writes it, and never runs it.

READING. Each .tf file is read by a lexer. A string runs from its quote to
the one closing it; `${...}` or `%{...}` in it is code, which may hold strings
of its own; `$${`, `%%{` and a backslash escape are text. Comments are
blanked. A heredoc is a finding, as is a string, comment or bracket left
open. Blocks and their `name = value` entries are matched by their brackets
outside strings and comments. A value is compared as text, comments dropped
and each run of whitespace made one space.

EVERY PROVIDER HAS ITS READER. Each `provider "cloudflare"` names its
environment: `CLOUDFLARE_API_TOKEN` when it has no `api_token`, `TF_VAR_<v>`
for `api_token = var.<v>`. It signs in as a token administrator with no
`api_token` or a `<v>` ending `_token_admin`, and with a zone's token for a
`<v>` ending `_token`; any other `<v>` or `api_token` is a finding, as is one
environment name read by two providers.
readers.json, from which roll-tokens.py writes the readers' secret, names that
secret `cloudflare-token-readers`, which `local.token_secrets` declares, and
maps exactly those names, each to the `<x>` of a `cloudflare_account_token.<x>`,
no name and no `<x>` twice; each `<x>` is declared. An administrator's reader
is made through the provider its name is read by; a zone's through an
administrator's provider.

EVERY READER ONLY READS. Each reader has the `account_id` of the
administrator it is made through, `local.<p>account_id`. An administrator's
reader's `policies` are, as text, one entry:

    [{ effect = "allow"
       permission_groups = [for name in local.reader_permissions :
         { id = local.<p>permission_groups["com.cloudflare.api.account/${name}"] }]
       resources = jsonencode({ "com.cloudflare.api.account.${local.<p>account_id}" = "*" }) }]

where `<p>` is empty for the default provider and `<alias>_` for an alias. So
no second policy, no deny and no zone. A zone's reader's are one entry:

    [{ effect = "allow"
       permission_groups = [for name in local.zone_reader_permissions :
         { id = local.<p>permission_groups["com.cloudflare.api.account.zone/${name}"] }]
       resources = jsonencode({ "com.cloudflare.api.account.zone.${var.<p>zones["<zone>"]}" = "*" }) }]

where `<zone>` is a zone's name, quoted: so one zone, never every zone of the
account. Each reader's `condition` is the egress address alone:
`request_ip = { in = ["${data.azurerm_public_ip.egress.ip_address}/32"] }`.
`local.reader_permissions` and `local.zone_reader_permissions` are each
declared once, a list of plain strings each ending ` Read`.

NO TOKEN MADE HERE WRITES TOKENS. State holds the value each is made with until
it is rolled, so whoever read one that did could make any other. No string in any .tf here,
a template's included, names `API Tokens Write` or `API Tokens Edit`, and
none that holds a template names `API Tokens`, which this cannot resolve.

WHAT IT CANNOT SEE: that a group of a name it reads exists, does what its
name says, and lets the reader refresh everything a plan here refreshes
through its account's administrator, nor that a zone's reader reads the zone
its provider writes. That is the plan's to show.

THE CASES, (a) to (x), each on a copy of the layer, after the tree, each
refused with the finding named in CASES. A case whose
text is not found in the copy fails.

Exit 0 clean, 1 on a finding.
"""

import json
import re
import sys
import tempfile
from pathlib import Path

LAYER = Path("infra/cloudflare")
READERS_FILE = "readers.json"
SECRETS_LIST = "token_secrets"
SECRET_NAME = "cloudflare-token-readers"
WRITES_TOKENS = re.compile(r"API Tokens (?:Write|Edit)\b")
OPENERS = {"{": "}", "[": "]", "(": ")"}
EGRESS = 'request_ip = { in = ["${data.azurerm_public_ip.egress.ip_address}/32"] }'
PERMISSION_LISTS = ("reader_permissions", "zone_reader_permissions")
ZONE_NAME = '"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+"'


def policies(prefix):
    return " ".join(f'''[{{
        effect = "allow"
        permission_groups = [for name in local.reader_permissions : {{ id = local.{prefix}permission_groups["com.cloudflare.api.account/${{name}}"] }}]
        resources = jsonencode({{
          "com.cloudflare.api.account.${{local.{prefix}account_id}}" = "*"
        }})
      }}]'''.split())


def zone_policies(prefix):
    """A zone reader's policies as a pattern, `<zone>` any quoted zone name."""
    text = " ".join(f'''[{{
        effect = "allow"
        permission_groups = [for name in local.zone_reader_permissions : {{ id = local.{prefix}permission_groups["com.cloudflare.api.account.zone/${{name}}"] }}]
        resources = jsonencode({{
          "com.cloudflare.api.account.zone.${{var.{prefix}zones[<zone>]}}" = "*"
        }})
      }}]'''.split())
    return re.compile(re.escape(text).replace(re.escape("<zone>"), ZONE_NAME))


class Unreadable(Exception):
    pass


class Token:
    def __init__(self, kind, text, start, end, depth, template=False):
        self.kind = kind  # ident, string, punct, newline, number
        self.text = text
        self.start = start
        self.end = end
        self.depth = depth  # 0 outside any template
        self.template = template

    def is_(self, kind, text=None):
        return self.kind == kind and (text is None or self.text == text)


def line_of(text, index):
    return text.count("\n", 0, index) + 1


def lex_code(text, i, depth, tokens, blanks, name, interpolation):
    braces = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\n":
            tokens.append(Token("newline", c, i, i + 1, depth))
            i += 1
        elif c in " \t\r":
            i += 1
        elif c == "#" or text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            blanks.append((i, j))
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise Unreadable(f"{name}:{line_of(text, i)}: a comment is not closed")
            blanks.append((i, j + 2))
            i = j + 2
        elif text.startswith("<<", i):
            raise Unreadable(f"{name}:{line_of(text, i)}: a heredoc, which this does not read")
        elif c == '"':
            i = lex_string(text, i, depth, tokens, blanks, name)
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


def lex_string(text, i, depth, tokens, blanks, name):
    start = i
    at = len(tokens)
    tokens.append(None)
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
            template = True
            pieces.append("${...}")
            i = lex_code(text, i + 2, depth + 1, tokens, blanks, name, interpolation=True)
        elif c == '"':
            tokens[at] = Token("string", "".join(pieces), start, i + 1, depth, template)
            return i + 1
        else:
            pieces.append(c)
            i += 1


class File:
    def __init__(self, name, text):
        self.name = name
        self.tokens = []
        blanks = []
        lex_code(text, 0, 0, self.tokens, blanks, name, interpolation=False)
        chars = list(text)
        for first, last in blanks:
            chars[first:last] = " " * (last - first)
        self.code = "".join(chars)
        self.top = [t for t in self.tokens if t.depth == 0]
        self.pairs = {}
        stack = []
        for i, t in enumerate(self.top):
            if t.kind == "punct" and t.text in OPENERS:
                stack.append(i)
            elif t.kind == "punct" and t.text in OPENERS.values():
                if not stack or OPENERS[self.top[stack[-1]].text] != t.text:
                    raise Unreadable(f"{name}:{line_of(text, t.start)}: `{t.text}` closes nothing open")
                self.pairs[stack.pop()] = i
        if stack:
            raise Unreadable(f"{name}:{line_of(text, self.top[stack[-1]].start)}: a bracket is not closed")

    def blocks(self):
        """Each top-level block: its type, its labels and its body's brackets."""
        found = []
        i = 0
        while i < len(self.top):
            t = self.top[i]
            if t.kind == "ident" and (i == 0 or self.top[i - 1].kind == "newline"):
                j = i + 1
                while j < len(self.top) and self.top[j].kind == "string":
                    j += 1
                if j < len(self.top) and self.top[j].is_("punct", "{"):
                    found.append((t.text, [l.text for l in self.top[i + 1 : j]], j, self.pairs[j]))
                    i = self.pairs[j] + 1
                    continue
            i += 1
        return found

    def attributes(self, open_, close, findings):
        """A body's own `name = value` entries, each to its value's span."""
        found = {}
        i = open_ + 1
        while i < close:
            t = self.top[i]
            if t.kind == "newline":
                i += 1
                continue
            if t.kind == "ident" and i + 1 < close and self.top[i + 1].is_("punct", "="):
                j = i + 2
                while j < close and self.top[j].kind != "newline":
                    j = self.pairs.get(j, j) + 1
                if t.text in found:
                    findings.append(f"{self.name}: `{t.text}` is set twice in one body")
                found[t.text] = (i + 2, j)
                i = j
                continue
            while i < close and self.top[i].kind != "newline":
                i = self.pairs.get(i, i) + 1
        return found

    def text(self, span):
        """A value as text, comments dropped and whitespace made one space."""
        first, last = span
        if first >= last:
            return ""
        return " ".join(self.code[self.top[first].start : self.top[last - 1].end].split())


def provider_of(file, own):
    """The provider a block is made through: `cloudflare` or `cloudflare.<alias>`."""
    return file.text(own["provider"]) if "provider" in own else "cloudflare"


def once(pairs):
    """A JSON object, refused where it names a key twice."""
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("a key is named twice")
    return dict(pairs)


def read_readers(path, findings):
    """readers.json: the secret's name, and each environment name's token."""
    try:
        parsed = json.loads(path.read_text(), object_pairs_hook=once)
    except (OSError, ValueError) as error:
        findings.append(f"{path.name} cannot be read: {error}")
        return None, {}
    tokens = parsed.get("tokens") if isinstance(parsed, dict) and set(parsed) == {"secret", "tokens"} else None
    if not isinstance(tokens, dict) or not all(isinstance(block, str) for block in tokens.values()):
        findings.append(f"{path.name} is not a `secret` and its `tokens`, each name to a token's")
        return None, {}
    if parsed["secret"] != SECRET_NAME:
        findings.append(f"{path.name}'s secret is not named {SECRET_NAME}")
    for block in sorted({block for block in tokens.values() if list(tokens.values()).count(block) > 1}):
        findings.append(f"{path.name} gives cloudflare_account_token.{block} twice")
    return parsed["secret"], tokens


def check(root):
    directory = root / LAYER
    if not directory.is_dir():
        return [f"{directory} is not a directory"], []
    findings = []
    files = []
    for path in sorted(directory.glob("*.tf")):
        try:
            files.append(File(path.name, path.read_text()))
        except Unreadable as error:
            findings.append(str(error))

    providers = {}  # environment name -> (provider, prefix, administrator or not)
    tokens = {}  # block -> (file, own)
    secrets = []
    permissions = []
    for file in files:
        for kind, labels, open_, close in file.blocks():
            if kind == "provider" and labels == ["cloudflare"]:
                own = file.attributes(open_, close, findings)
                alias = None
                if "alias" in own:
                    value = file.text(own["alias"])
                    if not re.fullmatch(r'"[a-z][a-z0-9_]*"', value):
                        findings.append(f"{file.name}: a cloudflare provider's alias is {value}, not a plain name")
                        continue
                    alias = value.strip('"')
                where = f"cloudflare.{alias}" if alias else "cloudflare"
                if "api_token" not in own:
                    environment, administrator = "CLOUDFLARE_API_TOKEN", True
                else:
                    value = file.text(own["api_token"])
                    variable = re.fullmatch(r"var\.([a-z][a-z0-9_]*)", value)
                    if not variable or not variable.group(1).endswith(("_token_admin", "_token")):
                        findings.append(f"{file.name}: provider {where} signs in with {value}, "
                                        "neither a token administrator's nor a zone's token")
                        continue
                    environment = f"TF_VAR_{variable.group(1)}"
                    administrator = variable.group(1).endswith("_token_admin")
                if environment in providers:
                    findings.append(f"{file.name}: {environment} is read by two providers")
                    continue
                providers[environment] = (where, f"{alias}_" if alias else "", administrator)
            elif kind == "resource" and labels[:1] == ["cloudflare_account_token"] and len(labels) == 2:
                if labels[1] in tokens:
                    findings.append(f"{file.name}: cloudflare_account_token.{labels[1]} is declared twice")
                tokens[labels[1]] = (file, file.attributes(open_, close, findings))
            elif kind == "locals":
                own = file.attributes(open_, close, findings)
                for local in PERMISSION_LISTS:
                    if local in own:
                        permissions.append((local, file, own[local]))
                if SECRETS_LIST in own:
                    secrets.append((file, own[SECRETS_LIST]))

    administrators = {where: prefix for where, prefix, administrator in providers.values() if administrator}
    if not administrators:
        findings.append("no cloudflare provider signs in as a token administrator")

    # The permissions every reader holds: plain names, each a Read.
    for local in PERMISSION_LISTS:
        count = sum(1 for name, _, _ in permissions if name == local)
        if count != 1:
            findings.append(f"local.{local} is declared {count} times, not once")
    for local, file, (first, last) in permissions:
        value = file.top[first:last]
        inner = [t for t in value[1:-1] if t.kind != "newline"]
        if not (value and value[0].is_("punct", "[") and value[-1].is_("punct", "]")):
            findings.append(f"{file.name}: local.{local} is not a list")
            continue
        names = inner[0::2]
        commas = inner[1::2]
        if not names or any(t.kind != "string" or t.template for t in names) or any(
                not t.is_("punct", ",") for t in commas):
            findings.append(f"{file.name}: local.{local} is not a list of plain strings")
            continue
        for t in names:
            if not t.text.endswith(" Read"):
                findings.append(f"{file.name}: local.{local} holds {t.text!r}, which is not a Read")
        if any(t.depth for t in file.tokens if value[0].start <= t.start < value[-1].end):
            findings.append(f"{file.name}: local.{local} holds a template")

    # The secret, and through it the readers.
    secret, readers = read_readers(directory / READERS_FILE, findings)
    if len(secrets) != 1:
        findings.append(f"local.{SECRETS_LIST} is declared {len(secrets)} times, not once")
    for file, (first, last) in secrets:
        if secret not in [t.text for t in file.top[first:last] if t.kind == "string"]:
            findings.append(f"{file.name}: local.{SECRETS_LIST} does not declare {READERS_FILE}'s secret, {secret}")

    for key in sorted(set(providers) - set(readers)):
        findings.append(f"provider {providers[key][0]} reads {key}, and the secret {SECRET_NAME} has no reader for it")
    for key in sorted(set(readers) - set(providers)):
        findings.append(f"{READERS_FILE} names {key}, which no cloudflare provider reads")

    for key in sorted(set(readers) & set(providers)):
        block = readers[key]
        provider, prefix, administrator = providers[key]
        if block not in tokens:
            findings.append(f"cloudflare_account_token.{block}, {key}'s reader, is not declared")
            continue
        file, own = tokens[block]
        where = f"{file.name}: cloudflare_account_token.{block}"
        made = provider_of(file, own)
        if file.text(own.get("condition", (0, 0))) != "{ " + EGRESS + " }":
            findings.append(f"{where}'s condition is not the cluster's egress address alone")
        if administrator and made != provider:
            findings.append(f"{where} is made through {made}, not {provider}, which reads {key}")
            continue
        if not administrator and made not in administrators:
            findings.append(f"{where}, {provider}'s reader, is made through {made}, not a token administrator's provider")
            continue
        prefix = administrators[made]
        if file.text(own.get("account_id", (0, 0))) != f"local.{prefix}account_id":
            findings.append(f"{where}'s account_id is not local.{prefix}account_id")
        if administrator and file.text(own.get("policies", (0, 0))) != policies(prefix):
            findings.append(f"{where}'s policies are not one allow of local.reader_permissions on its own account")
        if not administrator and not zone_policies(prefix).fullmatch(file.text(own.get("policies", (0, 0)))):
            findings.append(f"{where}'s policies are not one allow of local.zone_reader_permissions on one zone")

    # No token here may write tokens.
    for file in files:
        for t in file.tokens:
            if t.kind != "string":
                continue
            if WRITES_TOKENS.search(t.text):
                findings.append(f"{file.name}:{line_of(file.code, t.start)}: {t.text!r} writes tokens")
            elif t.template and "API Tokens" in " ".join(t.text.split()):
                findings.append(f"{file.name}:{line_of(file.code, t.start)}: {t.text!r} names API Tokens in a template")

    return findings, sorted(readers)


READER_HEAD = '''resource "cloudflare_account_token" "reader_{0}" {{
  provider   = cloudflare.{0}
  account_id = local.{0}_account_id
'''
READER_HEAD_DNS = 'resource "cloudflare_account_token" "reader_company_dns" {'
EGRESS_IN = '''      in = ["${data.azurerm_public_ip.egress.ip_address}/32"]
'''
POLICY_COMPANY = '''    resources = jsonencode({
      "com.cloudflare.api.account.${local.company_account_id}" = "*"
    })
  }]
'''

def swap(old, new, anchor=None):
    """An edit replacing the first `old`, or the first after `anchor`; None
    when the text it needs is not found."""
    def edit(text):
        at = text.find(anchor) if anchor else 0
        if at < 0 or old not in text[at:]:
            return None
        return text[:at] + text[at:].replace(old, new, 1)
    return edit


SECOND_POLICY = POLICY_COMPANY.replace("  }]\n", '''    }, {
    effect            = "allow"
    permission_groups = [{ id = local.company_permission_groups["com.cloudflare.api.account.zone/DNS Write"] }]
    resources = jsonencode({
      "com.cloudflare.api.account.${local.company_account_id}" = { "com.cloudflare.api.account.zone.*" = "*" }
    })
  }]
''')

CASES = [
    ("(a) reader_permissions gains Workers Scripts Write", "readers.tf",
     swap('reader_permissions = ["Account API Tokens Read"]',
          'reader_permissions = ["Account API Tokens Read", "Workers Scripts Write"]'),
     "'Workers Scripts Write', which is not a Read"),
    ("(b) the secret drops TF_VAR_personal_token_admin", READERS_FILE,
     swap('    "TF_VAR_personal_token_admin": "reader_personal",\n', ""),
     "reads TF_VAR_personal_token_admin, and the secret"),
    ("(c) reader_personal loses its provider", "readers.tf",
     swap("  provider   = cloudflare.personal\n", "", READER_HEAD.format("personal")),
     "reader_personal is made through cloudflare, not cloudflare.personal"),
    ("(d) a third administrator with no reader", "providers.tf",
     swap('provider "azurerm" {',
          'provider "cloudflare" {\n  alias     = "third"\n  api_token = var.third_token_admin\n}\n\nprovider "azurerm" {'),
     "provider cloudflare.third reads TF_VAR_third_token_admin"),
    ("(e) reader admitted from the operators' addresses", "readers.tf",
     swap(EGRESS_IN, "      in = local.operator_ip_ranges\n", 'resource "cloudflare_account_token" "reader" {'),
     "reader's condition is not the cluster's egress address alone"),
    ("(f) reader_company's groups name DNS Write inline", "readers.tf",
     swap('local.company_permission_groups["com.cloudflare.api.account/${name}"]',
          'local.company_permission_groups["com.cloudflare.api.account.zone/DNS Write"]'),
     "reader_company's policies are not one allow"),
    ("(g) hosting-api's list gains Account API Tokens Write", "hosting-api.tf",
     swap('    "Account Analytics Read",\n', '    "Account Analytics Read",\n    "Account API Tokens Write",\n'),
     "'Account API Tokens Write' writes tokens"),
    ("(h) the secret named for one reader", READERS_FILE,
     swap(f'"{SECRET_NAME}"', '"cloudflare-token-reader"'),
     f"is not named {SECRET_NAME}"),
    ("(i) reader_company gains a zone DNS Write policy", "readers.tf",
     swap(POLICY_COMPANY, SECOND_POLICY, READER_HEAD.format("company")),
     "reader_company's policies are not one allow"),
    ("(j) reader_personal's resource is every zone", "readers.tf",
     swap('"com.cloudflare.api.account.${local.personal_account_id}" = "*"',
          '"com.cloudflare.api.account.zone.*" = "*"'),
     "reader_personal's policies are not one allow"),
    ("(k) reader_company's effect is deny", "readers.tf",
     swap('"allow"', '"deny"', READER_HEAD.format("company")),
     "reader_company's policies are not one allow"),
    ("(l) reader_company's account is the default's", "readers.tf",
     swap("  account_id = local.company_account_id\n", "  account_id = local.account_id\n",
          READER_HEAD.format("company")),
     "reader_company's account_id is not local.company_account_id"),
    ("(m) a zone's provider with no reader", "providers.tf",
     swap('provider "azurerm" {',
          'provider "cloudflare" {\n  alias     = "zone_dns"\n  api_token = var.zone_dns_token\n}\n\nprovider "azurerm" {'),
     f"provider cloudflare.zone_dns reads TF_VAR_zone_dns_token, and the secret {SECRET_NAME} has no reader for it"),
    ("(n) the secret drops TF_VAR_company_dns_token", READERS_FILE,
     swap(',\n    "TF_VAR_company_dns_token": "reader_company_dns"', ""),
     f"provider cloudflare.company_dns reads TF_VAR_company_dns_token, and the secret {SECRET_NAME} has no reader"),
    ("(o) zone_reader_permissions gains DNS Write", "readers.tf",
     swap('zone_reader_permissions = ["DNS Read"]', 'zone_reader_permissions = ["DNS Read", "DNS Write"]'),
     "local.zone_reader_permissions holds 'DNS Write', which is not a Read"),
    ("(p) reader_company_dns's resource is every zone of the account", "readers.tf",
     swap('"com.cloudflare.api.account.zone.${var.company_zones["chug.gy"]}" = "*"',
          '"com.cloudflare.api.account.${local.company_account_id}" = { "com.cloudflare.api.account.zone.*" = "*" }',
          READER_HEAD_DNS),
     "reader_company_dns's policies are not one allow of local.zone_reader_permissions on one zone"),
    ("(q) reader_company_dns admitted from the operators' addresses", "readers.tf",
     swap(EGRESS_IN, "      in = local.operator_ip_ranges\n", READER_HEAD_DNS),
     "reader_company_dns's condition is not the cluster's egress address alone"),
    ("(r) reader_company_dns made through cloudflare.company_dns", "readers.tf",
     swap("  provider   = cloudflare.company\n", "  provider   = cloudflare.company_dns\n", READER_HEAD_DNS),
     "reader_company_dns, cloudflare.company_dns's reader, is made through cloudflare.company_dns, "
     "not a token administrator's provider"),
    ("(s) reader_company_dns's account is the default's", "readers.tf",
     swap("  account_id = local.company_account_id\n", "  account_id = local.account_id\n", READER_HEAD_DNS),
     "reader_company_dns's account_id is not local.company_account_id"),
    ("(t) company_dns signs in with var.company_dns_key", "providers.tf",
     swap("  api_token = var.company_dns_token\n", "  api_token = var.company_dns_key\n"),
     "provider cloudflare.company_dns signs in with var.company_dns_key, "
     "neither a token administrator's nor a zone's token"),
    ("(u) one reader for two names", READERS_FILE,
     swap('"reader_company"', '"reader_personal"'),
     "gives cloudflare_account_token.reader_personal twice"),
    ("(v) a name no provider reads", READERS_FILE,
     swap("TF_VAR_company_dns_token", "TF_VAR_zone_dns_token"),
     f"{READERS_FILE} names TF_VAR_zone_dns_token, which no cloudflare provider reads"),
    ("(w) the secret is not declared", "secrets.tf",
     swap(f'    "{SECRET_NAME}",\n', ""),
     f"local.{SECRETS_LIST} does not declare {READERS_FILE}'s secret"),
    ("(x) a name twice", READERS_FILE,
     swap("TF_VAR_company_dns_token", "TF_VAR_company_token_admin"),
     "a key is named twice"),
]


def run_cases(root):
    failures = []
    for title, file, edit, expect in CASES:
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / LAYER
            target.mkdir(parents=True)
            for path in [*(root / LAYER).glob("*.tf"), root / LAYER / READERS_FILE]:
                (target / path.name).write_text(path.read_text())
            path = target / file
            changed = edit(path.read_text())
            if changed is None:
                failures.append(f"case {title}: its text is not found in {file}")
                continue
            path.write_text(changed)
            findings, _ = check(Path(work))
            if expect is None and findings:
                failures.append(f"case {title}: refused, and it should pass: " + "; ".join(findings))
            elif expect is not None and not any(expect in f for f in findings):
                failures.append(
                    f"case {title}: not refused with {expect!r}: " + ("; ".join(findings) or "it passed"))
    return failures


def main():
    root = Path(sys.argv[1]).resolve()
    findings, readers = check(root)
    failures = findings + run_cases(root)
    for failure in failures:
        print(failure, file=sys.stderr)
    if failures:
        sys.exit(1)
    print(f"cloudflare readers: {', '.join(readers)}, each made through its account's token administrator")


if __name__ == "__main__":
    main()

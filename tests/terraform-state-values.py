#!/usr/bin/env python3
"""Refuse Terraform under infra/ that puts a live credential in its state.

    terraform-state-values.py <repository root>

State keeps every attribute of a resource and every argument given one, and the
state account keeps every version. So in every .tf file under infra/:

- A CLOUDFLARE TOKEN'S VALUE IS READ BY NOTHING. A `cloudflare_account_token`
  is referred to by its `.id`, or whole as the `to` or `from` of an `import`,
  `moved` or `removed` block or in a `depends_on`, and in no other way: its
  `.value`, an index, a splat or the whole object is a finding. The value the
  token is made with is still in state, and is dead once
  infra/cloudflare/roll-tokens.py has rolled it; a copy would outlive that.
- NO PASSWORD IS GENERATED HERE. A `resource` of `random_password` or
  `random_string` is a finding; a `removed` block naming one is not.
- NO `administrator_password` IS GIVEN to a server.
- A LOG ANALYTICS WORKSPACE REFUSES ITS SHARED KEYS, which the provider reads
  into state: each sets `local_authentication_enabled = false`.

The files are read as text, so a comment that holds one is a finding too. A
`.tf.json` file is refused by terraform-pins.py.

WHAT IT CANNOT SEE: another resource's credential, which is review's to find.

THE CASES, each text added to the tree's own, are in CASES, each refused or
passing as given.

Exit 0 clean, 1 on a finding.
"""

import re
import sys
from pathlib import Path

TOKEN = re.compile(r"\bcloudflare_account_token\s*(?:\.\s*[\w-]+|\[)")
WHOLE = re.compile(r"^[ \t]*(?:to|from)[ \t]*=[ \t]*cloudflare_account_token\.[\w-]+[ \t]*$"
                   r"|\bdepends_on\s*=\s*\[[^\]]*\]", re.M)
IDENTIFIED = re.compile(r"\s*\.\s*id\b")
RANDOM = re.compile(r'\bresource\s+"?random_(?:password|string)\b')
PASSWORD = re.compile(r'\badministrator_password"?\s*[=:]')

WORKSPACE = re.compile(r'^resource "azurerm_log_analytics_workspace" .*?^}', re.M | re.S)
KEYS_REFUSED = re.compile(r"^  local_authentication_enabled\s*=\s*false$", re.M)


def check(files):
    findings = []
    for name, text in files.items():
        def refuse(at, message):
            findings.append(f"{name}:{text.count(chr(10), 0, at) + 1}: {message}")

        # Blanked and not cut, so that a finding's line is the file's.
        code = WHOLE.sub(lambda whole: re.sub(r"\S", " ", whole[0]), text)
        for reference in TOKEN.finditer(code):
            if not IDENTIFIED.match(code, reference.end()):
                refuse(reference.start(), f"`{reference[0]}` is read for more than its id: state would keep its value")
        for found in RANDOM.finditer(text):
            refuse(found.start(), "a random_password or random_string, whose value state keeps")
        for found in PASSWORD.finditer(text):
            refuse(found.start(), "an administrator_password, which state keeps")
        for workspace in WORKSPACE.finditer(text):
            if not KEYS_REFUSED.search(workspace[0]):
                refuse(workspace.start(), "a workspace that takes its shared keys, which state keeps")
    return findings


READ = "is read for more than its id"
KEYS = "a workspace that takes its shared keys"
WORKSPACE_WITH = 'resource "azurerm_log_analytics_workspace" "w" {\n%s}\n'
CASES = [
    ("a token's value", 'x = cloudflare_account_token.reader.value\n', READ),
    ("its hash", 'x = sha256(cloudflare_account_token.postgres_backups.value)\n', READ),
    ("its value in a template", 'x = "t ${cloudflare_account_token.reader.value}"\n', READ),
    ("its value by index", 'x = cloudflare_account_token.reader["value"]\n', READ),
    ("one of many's value", 'x = cloudflare_account_token.many["a"].value\n', READ),
    ("every one's value", 'x = values(cloudflare_account_token.many)[*].value\n', READ),
    ("the whole token", 'x = jsonencode(cloudflare_account_token.reader)\n', READ),
    ("its id", 'x = cloudflare_account_token.reader.id\n', None),
    ("a token waited on", 'depends_on = [cloudflare_account_token.reader]\n', None),
    ("a token forgotten", 'removed {\n  from = cloudflare_account_token.old\n}\n', None),
    ("a password made", 'resource "random_password" "p" {\n  length = 32\n}\n', "a random_password"),
    ("a string made", 'resource "random_string" "p" {\n  length = 32\n}\n', "a random_password or random_string"),
    ("a password forgotten", 'removed {\n  from = random_password.p\n}\n', None),
    ("a password given", 'administrator_password = var.p\n', "an administrator_password"),
    ("a workspace that says nothing of its keys", WORKSPACE_WITH % "", KEYS),
    ("one that takes them", WORKSPACE_WITH % "  local_authentication_enabled = true\n", KEYS),
    ("one that refuses them in a comment", WORKSPACE_WITH % "  # local_authentication_enabled = false\n", KEYS),
    ("one that refuses them", WORKSPACE_WITH % "  local_authentication_enabled = false\n", None),
]


def main():
    root = Path(sys.argv[1]).resolve()
    files = {str(path.relative_to(root)): path.read_text()
             for path in sorted((root / "infra").rglob("*.tf")) if ".terraform" not in path.parts}
    failures = check(files)
    if not any("cloudflare_account_token" in text for text in files.values()):
        failures.append("no .tf file under infra/ declares a cloudflare_account_token")
    if not any(WORKSPACE.search(text) for text in files.values()):
        failures.append("no .tf file under infra/ declares an azurerm_log_analytics_workspace")
    for title, planted, expect in CASES:
        findings = [finding for finding in check(files | {"infra/planted.tf": planted})
                    if finding.startswith("infra/planted.tf:")]
        if expect is None and findings:
            failures.append(f"case {title}: refused, and it should pass: {'; '.join(findings)}")
        elif expect is not None and not any(expect in finding for finding in findings):
            failures.append(f"case {title}: not refused with {expect!r}")
    for failure in failures:
        print(f"terraform state values: {failure}", file=sys.stderr)
    if failures:
        sys.exit(1)
    print(f"terraform state values: {len(files)} files under infra/ and {len(CASES)} cases hold")


if __name__ == "__main__":
    main()

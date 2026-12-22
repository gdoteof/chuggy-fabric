#!/usr/bin/env python3
"""Render the `azure-settings` ConfigMap from `terraform output -json`.

    terraform -chdir=infra/azure output -json | python3 cluster/aks/settings.py

Every layer under cluster/aks/flux/ substitutes `${NAME}` from that ConfigMap
after it is rendered, so a value only Terraform knows reaches a manifest
without being written in this public repository. SETTINGS below is the whole
of what it carries, each variable with the output it is read from, and the
table in README.md under "The AKS cluster" is the same list:
tests/aks-entry-point.py holds the two to each other.

AN OUTPUT THAT IS MISSING, EMPTY, NOT A STRING OR SENSITIVE IS REFUSED. A
missing one would be substituted empty into every manifest that names it, and
a sensitive one is a credential, which goes in a Secret and not in a
ConfigMap. Every refusal is reported, not the first.

Exit 0 with the ConfigMap on stdout, 1 on a refusal, 2 when the input is not
`terraform output -json`.
"""

import json
import sys

NAME = "azure-settings"
NAMESPACE = "flux-system"

SETTINGS = {
    "REGISTRY_LOGIN_SERVER": "registry_login_server",
    "KEY_VAULT_URI": "key_vault_uri",
    "BLOB_ENDPOINT": "storage_blob_endpoint",
    "POSTGRES_HOST": "postgres_fqdn",
    "EXTERNAL_SECRETS_CLIENT_ID": "external_secrets_client_id",
    "STORAGE_ACCOUNT_NAME": "storage_account_name",
    "LOKI_CLIENT_ID": "loki_client_id",
    "SUBSCRIPTION_ID": "subscription_id",
    "TOKEN_MINTER_CLIENT_ID": "token_minter_client_id",
    "BUILD_PUSH_CLIENT_ID": "build_push_client_id",
    "RELEASE_PUBLISH_CLIENT_ID": "release_publish_client_id",
    "SPEND_CHECK_CLIENT_ID": "spend_check_client_id",
    "LOGS_INGESTION_ENDPOINT": "logs_ingestion_endpoint",
    "SPEND_CHECK_RULE_ID": "spend_check_rule_id",
    "REGISTRY_FRONT_CLIENT_ID": "registry_front_client_id",
    "POSTGRES_BACKUP_CLIENT_ID": "postgres_backup_client_id",
    "POSTGRES_BACKUP_RULE_ID": "postgres_backup_rule_id",
    "DRIFT_RULE_ID": "drift_rule_id",
    "AZURE_APPLIER_CLIENT_ID": "azure_applier_client_id",
    "CLOUDFLARE_PLANNER_CLIENT_ID": "cloudflare_planner_client_id",
    "CHUG_BUILDER_CLIENT_ID": "chug_builder_client_id",
    "CHUG_CLIENT_ID": "chug_client_id",
}


def render(outputs):
    """The ConfigMap, and the refusals that stop it."""
    refusals = []
    data = {}
    for variable, output in SETTINGS.items():
        entry = outputs.get(output)
        if not isinstance(entry, dict):
            refusals.append(f"{variable}: no output `{output}`")
        elif entry.get("sensitive"):
            refusals.append(f"{variable}: output `{output}` is sensitive")
        elif not isinstance(entry.get("value"), str) or not entry["value"]:
            refusals.append(f"{variable}: output `{output}` is not a non-empty string")
        else:
            data[variable] = entry["value"]
    if refusals:
        return None, refusals
    lines = [
        "apiVersion: v1",
        "kind: ConfigMap",
        "metadata:",
        f"  name: {NAME}",
        f"  namespace: {NAMESPACE}",
        "data:",
    ]
    # A JSON string is a YAML double-quoted scalar, so no value is read as
    # anything but the string it is.
    lines += [f"  {variable}: {json.dumps(value)}" for variable, value in data.items()]
    return "\n".join(lines) + "\n", []


def main():
    try:
        outputs = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"cannot run: stdin is not JSON: {error}", file=sys.stderr)
        return 2
    if not isinstance(outputs, dict):
        print("cannot run: stdin is not an object of outputs", file=sys.stderr)
        return 2
    configmap, refusals = render(outputs)
    for refusal in refusals:
        print(f"refused: {refusal}", file=sys.stderr)
    if refusals:
        return 1
    sys.stdout.write(configmap)
    return 0


if __name__ == "__main__":
    sys.exit(main())

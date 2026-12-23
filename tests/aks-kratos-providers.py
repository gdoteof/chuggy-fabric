#!/usr/bin/env python3
"""Refuse an AKS render whose Kratos signs in with other than GitHub and then
Google, each behind the registration gate, or a gtr render with a second provider.

    aks-kratos-providers.py <repository root>
"""

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release_layer = load("aks_release_layer", "aks-release-layer.py")
kratos_github = load("kratos_github", "kratos-github.py")

PREFIX = "SELFSERVICE_METHODS_OIDC_CONFIG_PROVIDERS_"
FIELD = re.compile(PREFIX + r"(0|[1-9][0-9]*)_([A-Z_]+)")
HOSTS = re.compile(
    r"SELFSERVICE_(DEFAULT_BROWSER_RETURN_URL|ALLOWED_RETURN_URLS|FLOWS_[A-Z]+_UI_URL"
    r"|FLOWS_LOGOUT_AFTER_DEFAULT_BROWSER_RETURN_URL|METHODS_PASSKEY_CONFIG_RP_(ID|ORIGINS))"
)
SECRET = "kratos-google"
GITHUB_SECRET = {"secretKeyRef": {"name": "kratos-github-app-portal-client", "key": "client-secret"}}
MAPPER = "oidc.google.jsonnet"
GOOGLE = {
    "id": "google",
    "provider": "google",
    "label": "Google",
    "client_id": "478491109032-t5uvv924kh6uhlvevcqh1bc3h14055oe.apps.googleusercontent.com",
    "client_secret": {"secretKeyRef": {"name": SECRET, "key": "client-secret"}},
    "mapper_url": f"file:///etc/config/{MAPPER}",
    "scope": ["email"],
}
CALLBACK = "https://id.chug.gy/self-service/methods/oidc/callback/google"
ACCOUNT = {"iss": "https://accounts.google.com", "sub": "110169484474386276334"}
ADDRESS = "someone@example.com"
MAPPED = {
    "identity": {
        "traits": {"email": ADDRESS},
        "verified_addresses": [{"via": "email", "value": ADDRESS}],
        "metadata_admin": {"google_id": ACCOUNT["sub"], "google_email": ADDRESS},
    }
}
UNMAPPED = (
    ("an address Google did not verify", {"email": ADDRESS, "email_verified": False}),
    ("an address Google says nothing of", {"email": ADDRESS}),
    ("no address", {}),
    ("no address and a claim that it is verified", {"email_verified": True}),
)


def stop(message):
    raise SystemExit(f"aks kratos providers: {message}")


def server(documents):
    deployment = kratos_github.one(documents, "Deployment", "kratos", "ory")
    return deployment, kratos_github.container(deployment, "kratos")


def signing_in(documents):
    """The providers Kratos makes of its document and its environment."""
    deployment, entry = server(documents)
    _, _, document = kratos_github.config_document(documents, deployment, entry)
    if entry.get("envFrom"):
        stop("the kratos container takes variables by envFrom, whose names no render shows")
    providers = [dict(p) for p in document["selfservice"]["methods"]["oidc"]["config"]["providers"]]
    if any("client_secret" in provider for provider in providers):
        stop("a provider in kratos.yaml carries its client_secret, a credential in Git")
    given = {}
    for item in entry.get("env") or []:
        if not any(kratos_github.under(item["name"], s) for s in ("selfservice", "ciphers")):
            continue
        field = FIELD.fullmatch(item["name"])
        if item["name"] in given or not (field or HOSTS.fullmatch(item["name"])):
            stop(f"the kratos container sets {item['name']} twice, or over what kratos.yaml says")
        given[item["name"]] = item
        if not field:
            continue
        index, key = int(field.group(1)), field.group(2).lower()
        if key == "client_secret" and "value" in item:
            stop(f"{item['name']} is a literal, a credential in Git")
        while len(providers) <= index:
            providers.append({})
        value = item["valueFrom"] if "valueFrom" in item else item.get("value")
        providers[index][key] = json.loads(value) if key == "scope" else value
    return providers


def ids(providers, wanted):
    found = [provider.get("id") for provider in providers]
    if found != wanted:
        stop(f"Kratos signs in with {found}, not {wanted}")


def names_secret(value):
    if isinstance(value, dict):
        return any(
            (key in ("name", "secretName") and inner == SECRET) or names_secret(inner)
            for key, inner in value.items()
        )
    return isinstance(value, list) and any(names_secret(inner) for inner in value)


def aks(documents):
    deployment, entry = server(documents)
    providers = signing_in(documents)
    ids(providers, ["github", "google"])
    github, google = providers
    if github["provider"] != "github-app" or github.get("client_secret") != GITHUB_SECRET:
        stop(f"GitHub is {github}, not a github-app with its own Secret")
    if google != GOOGLE:
        wrong = {key: google.get(key) for key in GOOGLE.keys() | google.keys() if google.get(key) != GOOGLE.get(key)}
        stop(f"Google is given {wrong}, not {({key: GOOGLE.get(key) for key in wrong})}")
    base = [item.get("value") for item in entry["env"] if item["name"] == "SERVE_PUBLIC_BASE_URL"]
    callback = f"{base[0]}self-service/methods/oidc/callback/{google['id']}" if len(base) == 1 else None
    if callback != CALLBACK:
        stop(f"Google is sent back to {callback}, not {CALLBACK}")

    for document in documents:
        spec = document.get("spec") or {}
        if document.get("kind") == "CronJob":
            spec = spec["jobTemplate"]["spec"]
        pod = spec if document.get("kind") == "Pod" else (spec.get("template") or {}).get("spec") or {}
        held = copy.deepcopy(pod)
        if document is deployment:
            for box in held["containers"]:
                if box["name"] == "kratos":
                    box["env"] = [i for i in box["env"] if i["name"] != f"{PREFIX}1_CLIENT_SECRET"]
        if names_secret(held):
            stop(f"{document['kind']} {document['metadata']['name']} reads {SECRET}, which Kratos's server alone reads")

    path, data, document = kratos_github.config_document(documents, deployment, entry)
    if document["selfservice"]["methods"]["oidc"].get("enabled") is not True:
        stop("kratos.yaml does not enable the oidc method")
    kratos_github.registration(documents, deployment, path, data, document)

    key, text = kratos_github.mounted(google["mapper_url"], path, data, "Google's mapper")
    evaluate = lambda said, claims: kratos_github.evaluated(
        text, "--ext-code-file", "claims", {**ACCOUNT, **claims}, f"{key} against an account with {said}"
    )
    mapped = evaluate("a verified address", {"email": ADDRESS, "email_verified": True})
    if mapped != MAPPED:
        stop(f"{key} maps a verified address to {mapped}, not {MAPPED}")
    for said, claims in UNMAPPED:
        try:
            mapped = evaluate(said, claims)
        except SystemExit:
            continue
        stop(f"{key} maps an account with {said} to {mapped}, and an identity would be made of it")


def gtr(documents):
    ids(signing_in(documents), ["github"])


# --- broken copies ----------------------------------------------------------


def variables(documents):
    return server(documents)[1]["env"]


def variable(documents, field):
    return next(item for item in variables(documents) if item["name"] == f"{PREFIX}1_{field}")


def config(documents):
    deployment, _ = server(documents)
    volumes = deployment["spec"]["template"]["spec"]["volumes"]
    (name,) = [v["configMap"]["name"] for v in volumes if v["name"] == "config"]
    return kratos_github.one(documents, "ConfigMap", name, "ory")["data"]


def edited(change):
    """A breakage of kratos.yaml, by a change to the document."""

    def edit(documents):
        data = config(documents)
        document = yaml.safe_load(data["kratos.yaml"])
        change(document)
        data["kratos.yaml"] = yaml.safe_dump(document)

    return edit


def third(documents):
    for item in [i for i in variables(documents) if i["name"].startswith(f"{PREFIX}1_")]:
        variables(documents).append({**item, "name": item["name"].replace("_1_", "_2_")})
    next(i for i in variables(documents) if i["name"] == f"{PREFIX}2_ID")["value"] = "gitlab"


def swapped(documents):
    data = config(documents)
    document = yaml.safe_load(data["kratos.yaml"])
    listed = document["selfservice"]["methods"]["oidc"]["config"]["providers"]
    github = listed[0]
    listed[0] = {key: value for key, value in GOOGLE.items() if key != "client_secret"}
    data["kratos.yaml"] = yaml.safe_dump(document)
    for key, value in github.items():
        item = variable(documents, key.upper())
        item["value"] = json.dumps(value) if key == "scope" else value
    zero = next(i for i in variables(documents) if i["name"] == f"{PREFIX}0_CLIENT_SECRET")
    one = variable(documents, "CLIENT_SECRET")
    zero["valueFrom"], one["valueFrom"] = one["valueFrom"], zero["valueFrom"]


def literal(documents):
    item = variable(documents, "CLIENT_SECRET")
    del item["valueFrom"]
    item["value"] = "stand-in"


def told(name, value):
    return lambda documents: variables(documents).append({"name": name, "value": value})


def given(field, value):
    return lambda documents: variable(documents, field).update(value=value)


def to_the_courier(documents):
    courier = kratos_github.one(documents, "Deployment", "kratos-courier", "ory")
    courier["spec"]["template"]["spec"]["containers"][0]["env"].append(copy.deepcopy(variable(documents, "CLIENT_SECRET")))


def unverified(documents):
    data = config(documents)
    kept = data[MAPPER].replace("\n  && claims.email_verified == true", "")
    if kept == data[MAPPER]:
        stop(f"{MAPPER} is not written as the broken copy of it expects")
    data[MAPPER] = kept


def hooks(document):
    return document["selfservice"]["flows"]["registration"]["after"]["oidc"]["hooks"]


AKS_BROKEN = (
    ("a third provider", third, "signs in with ['github', 'google', 'gitlab']"),
    ("the two swapped", swapped, "signs in with ['google', 'github']"),
    ("the secret written in Git", literal, "a credential in Git"),
    ("the secret given to the courier", to_the_courier, "kratos-courier reads kratos-google"),
    ("another id", given("ID", "google-1"), "signs in with ['github', 'google-1']"),
    ("another client", given("CLIENT_ID", "another"), "Google is given {'client_id'"),
    ("a wider scope", given("SCOPE", '["email", "profile"]'), "Google is given {'scope'"),
    ("the mapper not mounted", lambda d: config(d).pop(MAPPER), "not a file of the ConfigMap"),
    ("a mapper that takes an unverified address", unverified, "Google did not verify"),
    ("the gate removed", edited(lambda d: hooks(d).pop(0)), "not one web_hook to the plane's gate"),
    ("the gate last", edited(lambda d: hooks(d).reverse()), "not one web_hook to the plane's gate"),
    ("the gate replaced by a variable", told("SELFSERVICE_FLOWS_REGISTRATION_AFTER_OIDC_HOOKS", "[]"), "over what kratos.yaml says"),
)


def second(documents):
    for key, value in GOOGLE.items():
        told_as = {"valueFrom": value} if key == "client_secret" else {"value": json.dumps(value) if key == "scope" else value}
        variables(documents).append({"name": f"{PREFIX}1_{key.upper()}", **told_as})


GTR_BROKEN = (("Google on gtr", second, "signs in with ['github', 'google']"),)


def held(check, documents, broken):
    check(documents)
    for breakage, change, reason in broken:
        copied = copy.deepcopy(documents)
        change(copied)
        try:
            check(copied)
        except SystemExit as refusal:
            if reason not in str(refusal):
                stop(f"the broken copy `{breakage}` is refused for something else: {refusal}")
            print(f"{breakage}: {refusal}")
        else:
            stop(f"the broken copy `{breakage}` is not refused")


layers = [d for d in release_layer.kustomize(ROOT / "cluster" / "aks" / "flux") if d["kind"] == "Kustomization"]
rendered = [document for layer in layers for document in release_layer.render(ROOT, layer)]
held(aks, rendered, AKS_BROKEN)
held(gtr, release_layer.kustomize(ROOT / "cluster" / "apps"), GTR_BROKEN)

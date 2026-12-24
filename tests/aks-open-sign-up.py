#!/usr/bin/env python3
"""Refuse an AKS tree whose sign-up is open, or that would open it wrongly.

    aks-open-sign-up.py <repository root>

THE SWITCH IS ONE LINE, AND IT IS OFF. cluster/aks/ory/open-sign-up/ is a
component, and naming it after `over-gtr` in cluster/aks/ory/kustomization.yaml
is the whole of opening sign-up. The live kustomization does not name it, and
what it renders carries none of it: no variable, no file, no view, and a
refused registration still sent to the console. gtr's render carries none
either. The change that opens sign-up changes this check with it.

WHAT IS HELD OF THE OPEN STATE is the render of a copy of the tree with that
line added, against the live render:

  - It differs in Kratos's server, its courier, the self-service UI and the
    two ConfigMaps they mount, and in nothing else, so the rate limits are the
    same in both states. Each of the three differs by the variables or the
    mount below alone. The registration page's variable is one
    cluster/aks/ory/aks.yaml sets too, so a component applied before it would open all but that.
  - Registration by password and by passkey sends the gate what it always
    refuses. Registration by code skips the gate, and by a provider skips it
    only for an identity all of whose addresses, one at least, are verified.
    Each method's hook is the gate's, held by tests/kratos-github.py, and only
    its body is changed.
  - The bodies, the schema and the variables are held whole. The profile
    method is off, and so is recovery.
  - The server, which queues mail, and the courier, which sends it, name the
    same templates, which print the code and the minutes it lasts and nothing
    else. A template that read the identity could mail what an attacker posted.
  - Every file Kratos is told to read is one of the ConfigMap it mounts.
  - The two views are held to the image and the path as tests/ory-ui-view.py
    holds the others. The login view is gtr's, comments apart, but for the
    sign-up link it shows and the script it adds.

Each of these is then run on a copy broken in that way, and has to refuse it.

WHAT THIS CANNOT SEE. No check here runs Kratos, so none holds that Kratos
does as these variables say: that no identity is stored before the right code,
or that a body raising `cancel` skips its hook. Nor whether a view is right for
the image it names, which takes a browser.
"""

import copy
import importlib.util
import json
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release_layer = load("aks_release_layer", "aks-release-layer.py")
kratos_github = load("kratos_github", "kratos-github.py")
ory_ui_view = load("ory_ui_view", "ory-ui-view.py")

LAYER = Path("cluster", "aks", "ory")
COMPONENTS = "\ncomponents:\n  - over-gtr\n"
OPENED = COMPONENTS + "  - open-sign-up\n"

MOUNT = "file:///etc/config/"
PAGE = "SELFSERVICE_FLOWS_REGISTRATION_UI_URL"
CLOSED_PAGE = "https://app.chug.gy/invite"
BODY = "SELFSERVICE_FLOWS_REGISTRATION_AFTER_{}_HOOKS_0_CONFIG_BODY"
SERVER = {
    PAGE: "https://id.chug.gy/registration",
    "SELFSERVICE_FLOWS_REGISTRATION_STYLE": "unified",
    "IDENTITY_SCHEMAS_0_URL": MOUNT + "identity.code.schema.json",
    "SELFSERVICE_METHODS_CODE_PASSWORDLESS_ENABLED": "true",
    "SELFSERVICE_METHODS_CODE_CONFIG_LIFESPAN": "10m",
    "SELFSERVICE_METHODS_CODE_CONFIG_MISSING_CREDENTIAL_FALLBACK_ENABLED": "true",
    BODY.format("CODE"): MOUNT + "pass.jsonnet",
    BODY.format("OIDC"): MOUNT + "address.refusal.jsonnet",
    "SELFSERVICE_METHODS_PROFILE_ENABLED": "false",
}
MAIL = {
    f"COURIER_TEMPLATES_{flow.upper()}_CODE_VALID_EMAIL_{part}": f"{MOUNT}sign-in-code.{flow}.{file}.gotmpl"
    for flow in ("registration", "login")
    for part, file in (("SUBJECT", "subject"), ("BODY_HTML", "body"), ("BODY_PLAINTEXT", "body.plaintext"))
}
CODE = {"registration": "{{ .RegistrationCode }}", "login": "{{ .LoginCode }}"}
MINUTES = "{{ .ExpiresInMinutes }}"

# What each registering method's hook sends, whole.
PASS = "function(ctx) error 'cancel'\n"
ADDRESS_REFUSAL = """function(ctx)
  if std.length(ctx.identity.verifiable_addresses) > 0
     && std.length([a for a in ctx.identity.verifiable_addresses if !a.verified]) == 0
  then error 'cancel'
  else { token: '' }
"""
BODIES = {
    "password": kratos_github.REFUSAL_BODY,
    "passkey": kratos_github.REFUSAL_BODY,
    "code": PASS,
    "oidc": ADDRESS_REFUSAL,
}
VERIFIED = {"value": "one@example.com", "via": "email", "verified": True}
UNVERIFIED = {"value": "two@example.com", "via": "email", "verified": False}
# An identity's addresses, and whether its provider's sign-up skips the gate.
ADDRESSES = (
    ("a verified address", [VERIFIED], True),
    ("an unverified address", [UNVERIFIED], False),
    ("a verified address and an unverified one", [VERIFIED, UNVERIFIED], False),
    ("no address", [], False),
)

CONFIG = "kratos-config"
VIEWS = "ory-ui-views"
REGISTRATION_VIEW = "registration.hbs"
CONFIG_FILES = {
    value.removeprefix(MOUNT) for value in [*SERVER.values(), *MAIL.values()] if value.startswith(MOUNT)
}
REGISTRATION = ory_ui_view.View(
    path="/usr/src/app/views/registration.hbs",
    elsewhere=(
        "At another path it does not draw the registration page, which is then the image's own: "
        "a password form and a passkey button that the gate always refuses."
    ),
    look=(
        "The view hides two of the registration card's forms by how that image draws them, so "
        "drive a sign-up by code under the new image first, with a wrong code before the right "
        "one, and see one E-Mail field, no password and no passkey, and Enter send the code."
    ),
)
# The script both views carry: a wrong code's card draws `Resend code` first,
# which is the button Enter would press.
SCRIPT = """
  document.querySelectorAll('button[name="resend"]').forEach((r) => {
    const go = r.form && r.form.querySelector('button[name="method"]');
    if (go && r.compareDocumentPosition(go) & Node.DOCUMENT_POSITION_FOLLOWING) r.before(go);
  });
"""
STYLE = """
  #signup form:has(input[name="password"]),
  #signup form[data-testid="passkey-flow"] { display: none; }
  #signup [data-testid="ui/message/4190001"] { font-size: 0; }
  #signup [data-testid="ui/message/4190001"]::after {
    content: "Verify your email address there first, or sign up with a code.";
    font-size: 0.875rem;
  }
"""
SIGN_UP_LINK = ',\n  div:has(> div > a[data-testid="signup-link"])'
LOGIN_ELEMENT = "\n</div>\n"

HASH = re.compile(r"-[a-z0-9]{10}$")


def stop(message):
    raise SystemExit(f"aks open sign-up: {message}")


def opened_tree(into):
    """A copy of the tree's manifests with the switch's one line added."""
    shutil.copytree(ROOT / "cluster", Path(into, "cluster"))
    kustomization = Path(into, LAYER, "kustomization.yaml")
    text = kustomization.read_text()
    if text.count(COMPONENTS) != 1 or OPENED in text:
        stop(
            f"{LAYER}/kustomization.yaml does not list the component over-gtr alone: "
            "open-sign-up is named after it to open sign-up, and is not named while it is closed"
        )
    kustomization.chmod(0o644)
    kustomization.write_text(text.replace(COMPONENTS, OPENED))
    return Path(into, LAYER)


def deployment(documents, name):
    return kratos_github.one(documents, "Deployment", name, "ory")


def box(documents, name):
    containers = deployment(documents, name)["spec"]["template"]["spec"]["containers"]
    if len(containers) != 1:
        stop(f"Deployment {name} runs {len(containers)} containers, not one")
    return containers[0]


def environment(documents, name):
    items = box(documents, name)["env"]
    given = {item["name"]: item.get("value", item.get("valueFrom")) for item in items}
    if len(given) != len(items):
        stop(f"Deployment {name} is given a variable twice")
    return given


def generated(documents, name):
    """The data of the ConfigMap generated as NAME."""
    found = [d for d in documents if d["kind"] == "ConfigMap" and HASH.sub("", d["metadata"]["name"]) == name]
    if len(found) != 1:
        stop(f"found {len(found)} ConfigMaps {name}, not one")
    return found[0]["data"]


def difference(found, wanted):
    return {key: found.get(key) for key in found.keys() | wanted.keys() if found.get(key) != wanted.get(key)}


# --- closed ------------------------------------------------------------------


def closed(documents, where):
    """None of the switch, in a render of AKS's Ory or of gtr's."""
    for name in ("kratos", "kratos-courier"):
        if name == "kratos-courier" and where == "gtr":
            continue
        carried = sorted(set(environment(documents, name)) & (set(SERVER) - {PAGE} | set(MAIL)))
        if carried:
            stop(f"{where}: sign-up is closed, and {name} is given {carried[0]} and {len(carried) - 1} more of the switch")
    if environment(documents, "kratos").get(PAGE) not in (None, CLOSED_PAGE):
        stop(f"{where}: sign-up is closed, and a refused registration is not sent to {CLOSED_PAGE}")
    files = set(generated(documents, CONFIG)) & CONFIG_FILES | set(generated(documents, VIEWS)) & {REGISTRATION_VIEW}
    if files:
        stop(f"{where}: sign-up is closed, and {sorted(files)} are mounted")


# --- open --------------------------------------------------------------------


def bodies(documents, plane):
    """What each registering method's hook sends, as Kratos reads the document
    and then its variables; and the hook itself, the gate's."""
    server = deployment(documents, "kratos")
    path, data, document = kratos_github.config_document(documents, server, box(documents, "kratos"))
    given = environment(documents, "kratos")
    url, _, _ = kratos_github.gate(plane)
    methods = document["selfservice"]["methods"]
    after = document["selfservice"]["flows"]["registration"]["after"]
    registering = {m for m in kratos_github.REGISTERING if not kratos_github.off(m, methods.get(m) or {})}
    if registering != set(BODIES) or set(after) != set(BODIES):
        stop(f"the methods that register are {sorted(registering)}, hooked {sorted(after)}, not {sorted(BODIES)}")
    for method, wanted in BODIES.items():
        hooks = after[method]["hooks"]
        reference = given.get(BODY.format(method.upper()), hooks[0]["config"]["body"])
        key, text = kratos_github.mounted(reference, path, data, f"the body of the {method} hook")
        if method == "oidc":
            provider_body(key, text)
        if text != wanted:
            stop(f"registration by {method} sends the gate {key}, {text!r}, not {wanted!r}")
        # The rest of the hook, as closed: the gate's URL, POST, and
        # `response.parse`, which sends it before an identity is stored.
        kratos_github.hooked(hooks, method, url, path, data)
        if method == "code" and not cancelled(text, {}, key):
            stop(f"{key} does not skip the gate, and nobody signs up by code")
    return path, data, document, given


def cancelled(text, context, described):
    """Whether a body skips its hook. Any other failure is refused."""
    try:
        sent = kratos_github.evaluated(text, "--tla-code-file", "ctx", context, described)
    except SystemExit as failure:
        if kratos_github.CANCEL in str(failure):
            return True
        raise
    if sent != {"token": ""}:
        stop(f"{described} sends the gate {sent}, not an empty token, which it always refuses")
    return False


def provider_body(key, text):
    for said, addresses, through in ADDRESSES:
        described = f"{key} against an identity with {said}"
        skips = cancelled(text, {"identity": {"verifiable_addresses": addresses}}, described)
        if skips != through:
            stop(f"{described} {'skips the gate' if skips else 'asks the gate, which refuses it'}")


def schema(data):
    """gtr's schema, its e-mail an identifier of the code method."""
    wanted = json.loads(data["identity.default.schema.json"])
    wanted["properties"]["traits"]["properties"]["email"]["ory.sh/kratos"]["credentials"]["code"] = {
        "identifier": True,
        "via": "email",
    }
    if json.loads(data["identity.code.schema.json"]) != wanted:
        stop("identity.code.schema.json is not gtr's identity.default.schema.json with the e-mail a code's identifier")


def mail(data):
    for variable, reference in MAIL.items():
        key = reference.removeprefix(MOUNT)
        code = CODE[key.split(".")[1]]
        actions = re.findall(r"\{\{.*?\}\}", data[key], re.DOTALL)
        stray = set(actions) - {code, MINUTES}
        if code not in actions or stray or data[key].count("{{") != len(actions):
            stop(f"{key} prints {actions}, and a sign-in mail prints {code} and {MINUTES} alone")


def files(value):
    """Every file a document or a variable names."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [found for inner in value for found in files(inner)]
    return [value] if isinstance(value, str) and value.startswith("file:") else []


def views(documents, gtr):
    try:
        ory_ui_view.held(documents, {**ory_ui_view.VIEWS, REGISTRATION_VIEW: REGISTRATION}, SCRIPT)
    except ory_ui_view.Refused as refusal:
        stop(str(refusal))
    data = generated(documents, VIEWS)
    text = data[REGISTRATION_VIEW]
    if ory_ui_view.SCRIPT.findall(text) != [SCRIPT]:
        stop(f"{REGISTRATION_VIEW} does not carry the script that puts the button Enter presses first, alone")
    if re.findall(r"<style>(.*?)</style>", text, re.DOTALL) != [STYLE]:
        stop(f"{REGISTRATION_VIEW}'s rules are not the ones that hide the forms the gate refuses and word its refusal")
    bare = lambda view: re.sub(r"\n\s*\n", "\n", re.sub(r"\s*\{\{!.*?\}\}", "", view, flags=re.DOTALL))
    wanted = bare(generated(gtr, VIEWS)["login.hbs"])
    if wanted.count(SIGN_UP_LINK) != 1 or wanted.count(LOGIN_ELEMENT) != 1:
        stop("gtr's login.hbs is not written as this check reads it")
    wanted = wanted.replace(SIGN_UP_LINK, "").replace(LOGIN_ELEMENT, f"{LOGIN_ELEMENT}<script>{SCRIPT}</script>\n")
    if bare(data["login.hbs"]) != wanted:
        stop("the open login.hbs is not gtr's with the sign-up link shown and the script added after its element")


def rest(documents):
    """Everything the switch does not touch, by what it is named."""
    kept = {}
    for document in copy.deepcopy(documents):
        name = document["metadata"]["name"]
        if document["kind"] == "ConfigMap":
            name = HASH.sub("", name)
            document["metadata"]["name"] = name
            if name == CONFIG:
                document["data"] = {k: v for k, v in document["data"].items() if k not in CONFIG_FILES}
            if name == VIEWS:
                document["data"] = {k: v for k, v in document["data"].items() if k not in ("login.hbs", REGISTRATION_VIEW)}
        if document["kind"] == "Deployment" and name in ("kratos", "kratos-courier", "ory-ui"):
            pod = document["spec"]["template"]["spec"]
            container = pod["containers"][0]
            switched = {**SERVER, **MAIL}
            container["env"] = sorted((i for i in container["env"] if i["name"] not in switched), key=lambda i: i["name"])
            container["volumeMounts"] = [m for m in container["volumeMounts"] if m.get("subPath") != REGISTRATION_VIEW]
            for volume in pod["volumes"]:
                if "configMap" in volume:
                    volume["configMap"]["name"] = HASH.sub("", volume["configMap"]["name"])
        kept[(document["kind"], document["metadata"].get("namespace"), name)] = document
    return kept


def opened(documents, live, plane, gtr):
    _, data, document, given = bodies(documents, plane)
    if given.get("SELFSERVICE_METHODS_PROFILE_ENABLED") != "false":
        stop("the profile method is on, and an address changed there is a way to sign in that nobody proved")
    if document["selfservice"]["flows"]["recovery"].get("enabled") is not False:
        stop("recovery is on")
    server, courier = given, environment(documents, "kratos-courier")
    templates = lambda variables: {k: v for k, v in variables.items() if k.startswith("COURIER_TEMPLATES_")}
    if templates(server) != templates(courier):
        stop(f"the server and the courier render different mail: {difference(templates(server), templates(courier))}")
    for name, found, wanted in (
        ("kratos", server, {**environment(live, "kratos"), **SERVER, **MAIL}),
        ("kratos-courier", courier, {**environment(live, "kratos-courier"), **MAIL}),
    ):
        if found != wanted:
            stop(f"{name} is given {difference(found, wanted)}, not {difference(wanted, found)}")
    for reference in files(document) + files(server) + files(courier):
        if reference.removeprefix(MOUNT) not in data:
            stop(f"Kratos is told to read {reference}, which is not mounted")
    schema(data)
    mail(data)
    views(documents, gtr)
    was, now = rest(live), rest(documents)
    changed = sorted(f"{key[0]} {key[2]}" for key in was.keys() | now.keys() if was.get(key) != now.get(key))
    if changed:
        stop(f"opening sign-up changes {changed} otherwise than by the switch")


# --- broken copies -----------------------------------------------------------


def told(name, value, where="kratos"):
    """NAME set to VALUE on a container, over what it had or beside it."""

    def edit(documents):
        env = box(documents, where)["env"]
        env[:] = [item for item in env if item["name"] != name] + [{"name": name, "value": value}]

    return edit


def untold(name, where="kratos"):
    def edit(documents):
        env = box(documents, where)["env"]
        env[:] = [item for item in env if item["name"] != name]

    return edit


def written(name, file, old, new):
    """OLD made NEW in a file of the ConfigMap generated as NAME."""

    def edit(documents):
        data = generated(documents, name)
        if old not in data[file]:
            stop(f"{file} is not written as the broken copy of it expects: it has no {old!r}")
        data[file] = data[file].replace(old, new)

    return edit


def unmounted(documents):
    mounts = box(documents, "ory-ui")["volumeMounts"]
    mounts[:] = [m for m in mounts if m.get("subPath") != REGISTRATION_VIEW]


def limit_off(documents):
    documents[:] = [d for d in documents if d["metadata"]["name"] != "ory-id-login"]


IMAGE = "46a7bac1ad0c67c692b37d0380613fd4618fd751afac2c5314aa8d3ae77ef1f0"
OPEN_BROKEN = (
    ("the code body used for password", told(BODY.format("PASSWORD"), MOUNT + "pass.jsonnet"), "registration by password sends"),
    ("the code body used for passkey", told(BODY.format("PASSKEY"), MOUNT + "pass.jsonnet"), "registration by passkey sends"),
    ("the provider body used for code", told(BODY.format("CODE"), MOUNT + "address.refusal.jsonnet"), "registration by code sends"),
    ("the code body used for providers", told(BODY.format("OIDC"), MOUNT + "pass.jsonnet"), "an unverified address skips the gate"),
    ("the closed body left on code", untold(BODY.format("CODE")), "registration by code sends"),
    ("the address refusal inverted", written(CONFIG, "address.refusal.jsonnet", ") == 0", ") > 0"), "a verified address asks the gate"),
    ("an identity with no address let through", written(CONFIG, "address.refusal.jsonnet", ") > 0", ") >= 0"), "no address skips the gate"),
    ("one verified address enough", written(CONFIG, "address.refusal.jsonnet", "if !a.verified]) == 0", "if a.verified]) > 0"), "an unverified one skips the gate"),
    ("a password's hook sent after the identity is stored", written(CONFIG, "kratos.yaml", "parse: true", "parse: false"), "does not set response.parse"),
    ("the profile method left on", untold("SELFSERVICE_METHODS_PROFILE_ENABLED"), "the profile method is on"),
    ("recovery turned on", told("SELFSERVICE_FLOWS_RECOVERY_ENABLED", "true"), "SELFSERVICE_FLOWS_RECOVERY_ENABLED"),
    ("recovery turned on in the document", written(CONFIG, "kratos.yaml", "recovery:\n      enabled: false", "recovery:\n      enabled: true"), "recovery is on"),
    ("a registration still sent to the console", told(PAGE, CLOSED_PAGE), CLOSED_PAGE),
    ("a longer code", told("SELFSERVICE_METHODS_CODE_CONFIG_LIFESPAN", "1h"), "SELFSERVICE_METHODS_CODE_CONFIG_LIFESPAN"),
    ("a template the courier is not told", untold(next(iter(MAIL)), "kratos-courier"), "render different mail"),
    ("a template neither is told", lambda d: [untold(next(iter(MAIL)), w)(d) for w in ("kratos", "kratos-courier")], "COURIER_TEMPLATES_REGISTRATION_CODE_VALID_EMAIL_SUBJECT"),
    ("a template not mounted", lambda d: generated(d, CONFIG).pop("sign-in-code.login.body.gotmpl"), "is not mounted"),
    ("a template that prints the identity", written(CONFIG, "sign-in-code.login.body.gotmpl", MINUTES, "{{ .Identity }}"), "prints"),
    ("a schema without the code", written(CONFIG, "identity.code.schema.json", '"code"', '"totp"'), "identity.code.schema.json is not"),
    ("a schema under another $id", written(CONFIG, "identity.code.schema.json", "id.vteng.io", "id.chug.gy"), "identity.code.schema.json is not"),
    ("the registration view not mounted", unmounted, "mount of registration.hbs"),
    ("the registration view read against another image", written(VIEWS, REGISTRATION_VIEW, IMAGE, "0" * 64), "registration.hbs was read against"),
    ("the login view read against another image", written(VIEWS, "login.hbs", IMAGE, "0" * 64), "login.hbs was read against"),
    ("the password form shown", written(VIEWS, REGISTRATION_VIEW, 'form:has(input[name="password"])', "form.none"), "registration.hbs's rules"),
    ("the registration script changed", written(VIEWS, REGISTRATION_VIEW, "r.before(go)", "go.click()"), "registration.hbs does not carry the script"),
    ("a login script that presses more", written(VIEWS, "login.hbs", "r.before(go)", "go.click()"), "login.hbs carries 2 scripts"),
    ("the sign-up link hidden", written(VIEWS, "login.hbs", 'div:has(> a[data-testid="forgot-password-link"])', 'div:has(> a[data-testid="forgot-password-link"])' + SIGN_UP_LINK), "the open login.hbs is not gtr's"),
    ("a rate limit taken off with it", limit_off, "changes ['Ingress ory-id-login']"),
)


def refused(check, documents, broken):
    check(documents)
    for breakage, change, reason in broken:
        copied = copy.deepcopy(documents)
        change(copied)
        try:
            check(copied)
        except SystemExit as refusal:
            if reason not in str(refusal):
                stop(f"the broken copy `{breakage}` is refused for something else: {refusal}")
            print(f"{breakage}: {str(refusal)[:200]}")
        else:
            stop(f"the broken copy `{breakage}` is not refused")


def main():
    layers = {
        d["metadata"]["name"]: d
        for d in release_layer.kustomize(ROOT / "cluster" / "aks" / "flux")
        if d["kind"] == "Kustomization"
    }
    if layers["ory"]["spec"]["path"] != f"./{LAYER}":
        stop(f"the ory layer applies {layers['ory']['spec']['path']}, not ./{LAYER}")
    with tempfile.TemporaryDirectory() as tree, ThreadPoolExecutor(4) as pool:
        live = pool.submit(release_layer.render, ROOT, layers["ory"])
        plane = pool.submit(release_layer.render, ROOT, layers["chuggy"])
        gtr = pool.submit(release_layer.kustomize, ROOT / "cluster" / "apps")
        closed(live.result(), "AKS")
        switched = release_layer.kustomize(opened_tree(tree))
        live, plane, gtr = live.result(), plane.result(), gtr.result()

    named = lambda documents: documents.__setitem__(slice(None), copy.deepcopy(switched))
    page = lambda documents: told(PAGE, SERVER[PAGE])(documents)
    one = lambda documents: told(*next(item for item in SERVER.items() if item[0] != PAGE))(documents)
    refused(
        lambda documents: closed(documents, "AKS"),
        live,
        (
            ("the component named in the live kustomization", named, "sign-up is closed, and kratos is given"),
            ("the registration page opened alone", page, f"is not sent to {CLOSED_PAGE}"),
        ),
    )
    refused(lambda documents: closed(documents, "gtr"), gtr, (("the switch on gtr", one, "gtr: sign-up is closed"),))
    refused(lambda documents: opened(documents, live, plane, gtr), switched, OPEN_BROKEN)


main()

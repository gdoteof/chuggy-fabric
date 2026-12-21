#!/usr/bin/env python3
"""Ask chuggy which Delete and Replace subjects an Admin approved at the run's
commit, and keep its answer for guard.py.

    APPROVALS=<address> COMMIT=<hash> BEARER=<file> ANSWER=<file> \\
        python3 -I -B approvals.py

The step `approvals` of the Task `apply-azure` runs this between `plan` and
`guard` (run.yaml); guard.py reads what it keeps, and decides whether that is
an answer at all.

IT ALWAYS ENDS 0, an exception included. An unanswered question approves
nothing, which the guard already refuses every Delete and Replace on, and a
step that failed here would stop the creates and updates it lets pass.

ANSWER IS REMOVED FIRST, so an answer an earlier attempt left is never read as
this one's. With no ANSWER, nothing is asked.

NOTHING IS ASKED WHEN a value is not what it must be: COMMIT a full lowercase
hash of forty; APPROVALS an https address of a host, an optional port and a
path, with no query, fragment or user; and the bearer readable at BEARER and,
with its spaces, tabs, CRs and LFs dropped, which is what chuggy reads of its
own copy, one or more printable ASCII characters. A vertical tab or a
non-breaking space is not dropped, and refuses it.

THE QUESTION is `GET <APPROVALS>/<COMMIT>`, the bearer as `Authorization:
Bearer`, `Accept: application/json` and `User-Agent: chuggy-azure-apply`, all
three unredirected headers, through an opener that uses no proxy, follows no
redirect and adds no default header, so the bearer goes to the one host,
encrypted. The user agent is the step's own because Cloudflare's Browser
Integrity Check at chug.gy refuses urllib's default (error 1010). Each attempt
is bounded by TIMEOUT seconds. A transport error or a 503, chuggy's
`ApprovalsUnavailable`, is asked again, WAIT seconds apart, ATTEMPTS times in
all; any other answer is final, since a 404, a 400 or a 401 does not change by
asking twice. The step is so bounded whether chuggy is there or not.

ONLY A 200 IS KEPT, at ANSWER, created exclusively and mode 0600, and only
where its body is at most ANSWER_MAX bytes. Nothing of it is read here.

WHAT IS PRINTED, each line beginning `approvals: `, names the status, or
nothing, and the length of what was kept; of an exception only its type. NEVER
THE BEARER OR THE BODY: an answer is somebody else's bytes, and the log is not
where they go.

tests/azure-apply-steps.py holds every rule here.
"""

import http.client
import os
import re
import sys
import time
import urllib.error
import urllib.request

TIMEOUT = 10
ATTEMPTS = 3
WAIT = 5
ANSWER_MAX = 1 << 20
USER_AGENT = "chuggy-azure-apply"

_COMMIT = re.compile(r"[0-9a-f]{40}")
_ADDRESS = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~-]+)+")
_TOKEN = re.compile(rb"[\x21-\x7e]+")
_BLANKS = b" \t\r\n"


def say(line):
    print(f"approvals: {line}", flush=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follows nothing: a redirect is answered as the status it is."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def build_opener():
    """An opener with no proxy, no redirect and no default header. Given a
    subclass of the redirect handler, build_opener leaves out its stock one."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    opener.addheaders = []
    return opener


def bearer(path):
    """The token at `path` without its blanks, or None."""
    try:
        with open(path, "rb") as file:
            raw = file.read()
    except OSError:
        return None
    token = raw.translate(None, _BLANKS)
    if not _TOKEN.fullmatch(token):
        return None
    return token.decode("ascii")


def ask(request, open_url):
    """(status, body) of one attempt; body only for a 200, None where it is
    longer than ANSWER_MAX. A transport error is raised."""
    try:
        with open_url(request, timeout=TIMEOUT) as response:
            status = response.status
            if status != 200:
                return status, None
            body = response.read(ANSWER_MAX + 1)
            return status, (body if len(body) <= ANSWER_MAX else None)
    except urllib.error.HTTPError as error:
        error.close()
        return error.code, None


def keep(path, body):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(body)
    except BaseException:
        os.unlink(path)
        raise


def main(environ, open_url=None, sleep=time.sleep):
    try:
        answer = environ.get("ANSWER")
        if not answer:
            say("no ANSWER is given, so nothing is asked")
            return 0
        try:
            os.unlink(answer)
        except FileNotFoundError:
            pass

        commit = environ.get("COMMIT") or ""
        address = environ.get("APPROVALS") or ""
        if not _COMMIT.fullmatch(commit):
            say("COMMIT is not a full lowercase hash, so nothing is asked")
            return 0
        if not _ADDRESS.fullmatch(address):
            say("APPROVALS is not an https address of a path alone, so nothing is asked")
            return 0
        token = bearer(environ.get("BEARER") or "")
        if token is None:
            say("no bearer can be read at BEARER, so nothing is asked")
            return 0

        if open_url is None:
            open_url = build_opener().open
        request = urllib.request.Request(f"{address}/{commit}", method="GET")
        request.add_unredirected_header("Authorization", f"Bearer {token}")
        request.add_unredirected_header("Accept", "application/json")
        request.add_unredirected_header("User-Agent", USER_AGENT)

        status, body = None, None
        for attempt in range(1, ATTEMPTS + 1):
            if attempt > 1:
                sleep(WAIT)
            try:
                status, body = ask(request, open_url)
            except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
                say(f"attempt {attempt} of {ATTEMPTS}: {type(error).__name__}")
                status, body = None, None
                continue
            if status != 503:
                break
            say(f"attempt {attempt} of {ATTEMPTS}: chuggy answered 503")

        if status == 200 and body is None:
            say(f"chuggy answered 200 of more than {ANSWER_MAX} bytes, so nothing is approved")
            return 0
        if status != 200:
            say(f"chuggy answered {status if status is not None else 'nothing'}, so nothing is approved")
            return 0
        keep(answer, body)
        say(f"chuggy answered 200, {len(body)} bytes, kept for the guard")
        return 0
    except Exception as error:
        say(f"{type(error).__name__}, so nothing is approved")
        return 0


if __name__ == "__main__":
    sys.exit(main(os.environ))

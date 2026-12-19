"""Opt-in discovery via a separate GitHub branch. No credentials in the record."""
import base64
import json
import re
import subprocess
import time

ENDPOINT = "repos/abhimanyusk13/kumar-handshake-demo/contents/session.json"
BRANCH = "live-status"


def _gh(*args, payload=None):
    result = subprocess.run(["gh","api","--hostname","github.com",*args],
                            input=payload, capture_output=True, text=True,
                            timeout=15, check=True)
    return json.loads(result.stdout)


def announce(host, duration):
    if not re.fullmatch(r"[a-z0-9-]+\.trycloudflare\.com",host):
        raise ValueError("Invalid quick tunnel hostname")
    previous = _gh(f"{ENDPOINT}?ref={BRANCH}")["sha"]
    result = _update(host, int(time.time())+duration, previous)
    return result["content"]["sha"]


def retire(sha):
    # Optimistic concurrency. Do not overwrite a newer session from another Mac.
    _update(None,0,sha)


def _update(host,expires,sha):
    record = json.dumps(dict(v=1,host=host,expires=expires))+"\n"
    data = dict(branch=BRANCH, sha=sha,
                message="Open temporary live session" if host else "Set session offline",
                content=base64.b64encode(record.encode()).decode())
    return _gh("--method","PUT",ENDPOINT,"--input","-",payload=json.dumps(data))

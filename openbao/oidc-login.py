#!/usr/bin/env python3
"""Renew the keyring's OpenBao admin token without a browser. Run on John's workstation (a user-owned tailnet device).

tsidp identifies the caller by its tailnet device, so the OIDC flow (role person, redirect http://localhost:8250/oidc/callback,
the same as `bao login -method=oidc`) completes headlessly. With the 8-hour login (admin through group admins) it mints a
fresh periodic admin token (720h, as configure.py --issue-infra-token) into the keyring (service openbao host
secrets.jsksell.com purpose infra-token). Nothing secret is printed. Use when the infra-token has lapsed (403).
"""
import http.server, json, secrets, subprocess, sys, threading, urllib.error, urllib.parse, urllib.request

ADDR = "https://secrets.jsksell.com/v1/"
REDIRECT = "http://localhost:8250/oidc/callback"
nonce = secrets.token_urlsafe(16)
got = {}


def bao(method, path, body=None, token=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["X-Vault-Token"] = token
    r = urllib.request.Request(ADDR + path, method=method, data=json.dumps(body).encode() if body else None, headers=h)
    try:
        return json.load(urllib.request.urlopen(r, timeout=30))
    except urllib.error.HTTPError as e:
        sys.exit(f"OpenBao {method} {path.split('?')[0]}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        got.update({k: v[0] for k, v in q.items()})
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 8250), H)
threading.Thread(target=srv.handle_request, daemon=True).start()
url = bao("POST", "auth/oidc/oidc/auth_url", {"role": "person", "redirect_uri": REDIRECT, "client_nonce": nonce})["data"]["auth_url"]
if not url:
    sys.exit("OpenBao returned no auth_url (redirect URI not allowed?)")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if newurl.startswith(REDIRECT):
            urllib.request.urlopen(newurl, timeout=10).read()  # hand the code to the local listener
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


opener = urllib.request.build_opener(NoRedirect)
try:
    resp = opener.open(url, timeout=30)
    if not got:
        sys.exit(f"tsidp did not redirect back (HTTP {resp.status}); it may want an interactive step")
except urllib.error.HTTPError as e:
    if not got:
        sys.exit(f"tsidp: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")
if "code" not in got:
    sys.exit(f"callback without a code: {sorted(got)} {got.get('error', '')} {got.get('error_description', '')}")
q = urllib.parse.urlencode({"state": got["state"], "code": got["code"], "client_nonce": nonce})
auth = bao("GET", f"auth/oidc/oidc/callback?{q}")["auth"]
login = auth["client_token"]
minted = bao("POST", "auth/token/create-orphan", {"policies": ["admin"], "period": "720h", "display_name": "infra-automation",
                                                  "meta": {"purpose": "John's infra automation (configure.py, ESO setup)"}}, token=login)
tok = minted["auth"]["client_token"]
subprocess.run(["secret-tool", "store", "--label", "OpenBao infra-token (secrets.jsksell.com)", "service", "openbao",
                "host", "secrets.jsksell.com", "purpose", "infra-token"], input=tok, text=True, check=True)
me = bao("GET", "auth/token/lookup-self", token=tok)["data"]
print("stored a periodic admin token in the keyring:", {"policies": me.get("policies"), "expires": me.get("expire_time")})

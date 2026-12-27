"""Krillion leaderboard web server: the podium page plus an "Add result" form.

Runs on the Pi behind a Cloudflare Tunnel (krillion.yardenmizrahi.com).
Only the Python standard library is used.

    python3 server.py --set-passcode     # once: choose the passcode friends will use
    python3 server.py                    # serve on 127.0.0.1:8790

Settings (environment variables):
    KRILLION_HOST   default 127.0.0.1 (only the tunnel on this machine can reach it)
    KRILLION_PORT   default 8790
    KRILLION_DATA   folder holding scores.csv, config.json and backups/ (default: this folder)
"""
import datetime as dt
import getpass
import hashlib
import hmac
import html
import json
import os
import secrets
import shutil
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import add
import build

HERE = Path(__file__).parent
DATA = Path(os.environ.get("KRILLION_DATA", HERE))
CONFIG = DATA / "config.json"
BACKUPS = DATA / "backups"
add.SCORES = DATA / "scores.csv"

COOKIE = "krillion_auth"
COOKIE_DAYS = 365
MAX_BODY = 4096
MAX_NAME = 30
MAX_FAILS, FAIL_WINDOW = 5, 15 * 60  # wrong passcodes per IP per 15 minutes

lock = threading.Lock()   # one writer at a time
fails = {}                # ip -> [timestamps of wrong passcodes]


# ---------- passcode & cookie ----------

def hash_passcode(passcode, salt):
    return hashlib.scrypt(passcode.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def load_config():
    if not CONFIG.exists():
        sys.exit(f"No passcode set yet. Run: python3 {Path(__file__).name} --set-passcode")
    return json.loads(CONFIG.read_text())


def set_passcode():
    first = getpass.getpass("New passcode for adding results: ")
    if len(first) < 4:
        sys.exit("Use at least 4 characters.")
    if getpass.getpass("Again: ") != first:
        sys.exit("They don't match; nothing changed.")
    salt = secrets.token_bytes(16)
    cfg = {
        "salt": salt.hex(),
        "hash": hash_passcode(first, salt),
        # A new secret also logs out every browser that remembered the old passcode.
        "cookie_secret": secrets.token_hex(32),
    }
    CONFIG.write_text(json.dumps(cfg, indent=2))
    CONFIG.chmod(0o600)
    print(f"Saved to {CONFIG}. Restart the server if it's running.")


def passcode_ok(cfg, passcode):
    return hmac.compare_digest(hash_passcode(passcode, bytes.fromhex(cfg["salt"])), cfg["hash"])


def cookie_value(cfg):
    return hmac.new(bytes.fromhex(cfg["cookie_secret"]), b"krillion-ok", "sha256").hexdigest()


# ---------- pages ----------

def page_shell(title, body):
    """Wrap body in the leaderboard's look (same <head> and styles)."""
    tpl = (HERE / "template.html").read_text(encoding="utf-8")
    head = tpl.split("<body>")[0].replace("<title>Krillion Leaderboard</title>", f"<title>{html.escape(title)}</title>")
    return f"{head}<body>{body}</body>\n</html>\n"


def flash_html(kind, text):
    return f'<div class="flash {kind}" role="status">{text}</div>' if text else ""


def add_page(players, remembered, form=None, flash="", kind=""):
    form = form or {}
    picked = form.get("player", "")
    opts = '<option value="">Choose…</option>' + "".join(
        f'<option value="{html.escape(p)}"{" selected" if p == picked else ""}>{html.escape(p)}</option>'
        for p in players
    ) + f'<option value="__new__"{" selected" if picked == "__new__" else ""}>Someone new…</option>'
    passcode = "" if remembered else """
      <label>Passcode
        <input type="password" name="passcode" autocomplete="current-password" required>
        <span class="hint">This browser remembers it after the first time.</span>
      </label>"""
    replace = """
      <label class="check"><input type="checkbox" name="replace" value="1"> Replace the score that's already there</label>""" \
        if kind == "warn" else ""
    body = f"""
  <header>
    <h1><span class="krill">🦐</span> Add a result</h1>
    <p class="range">Paste it exactly as Krillion shares it.</p>
  </header>
  {flash_html(kind, flash)}
  <form class="add" method="post" action="/add">
    <label>Result
      <textarea name="result" required maxlength="500" placeholder="Krillion #155 🦐&#10;235&#10;&#10;🐟⬛🦑🐟⬛🐟🏮">{html.escape(form.get("result", ""))}</textarea>
    </label>
    <label>Whose result?
      <select name="player" required>{opts}</select>
    </label>
    <label>New player's name <span class="hint">(only for "Someone new")</span>
      <input type="text" name="new_name" maxlength="{MAX_NAME}" value="{html.escape(form.get("new_name", ""))}" dir="auto">
    </label>{passcode}{replace}
    <div class="row">
      <a class="btn ghost" href="/">← Leaderboard</a>
      <button class="btn" type="submit">Add result</button>
    </div>
  </form>"""
    return page_shell("Add a result · Krillion", body)


# ---------- adding a result ----------

class Rejected(Exception):
    """Show the form again with this message."""
    def __init__(self, msg, kind="err"):
        super().__init__(msg)
        self.kind = kind


def clean_name(raw):
    name = " ".join("".join(ch for ch in raw if ch.isprintable()).split())
    if not name:
        raise Rejected("Type the new player's name.")
    if len(name) > MAX_NAME:
        raise Rejected(f"Names can be at most {MAX_NAME} characters.")
    if name == "__new__":
        raise Rejected("Pick a real name.")
    return name


def backup_today():
    """Keep one copy of scores.csv per day before the first change of that day."""
    BACKUPS.mkdir(exist_ok=True)
    target = BACKUPS / f"scores-{dt.date.today()}.csv"
    if not target.exists() and add.SCORES.exists():
        shutil.copy2(add.SCORES, target)


def add_result(form):
    """Validate and save. Returns a success message (HTML-safe)."""
    try:
        puzzle, stated, emojis, catches = add.parse_result(form.get("result", "").splitlines())
    except ValueError as e:
        raise Rejected(f"Couldn't read that result: {html.escape(str(e))}. Paste the whole Krillion message.")

    with lock:
        rows = add.read_rows()
        players = add.players_in(rows)
        picked = form.get("player", "")
        if picked == "__new__":
            name = clean_name(form.get("new_name", ""))
            name = next((p for p in players if p.lower() == name.lower()), name)
        elif picked in players:
            name = picked
        else:
            raise Rejected("Choose whose result this is.")

        newest = add.puzzle_for(rows, dt.date.today())
        if puzzle > newest + 1:  # +1: time zones; tomorrow's puzzle may be out already somewhere
            raise Rejected(f"Krillion #{puzzle} isn't out yet (today is about #{newest}).")
        if puzzle < 1:
            raise Rejected("That puzzle number doesn't look right.")

        existing = [r for r in rows if int(r["puzzle"]) == puzzle and r["player"] == name]
        if existing and form.get("replace") != "1":
            raise Rejected(
                f"{html.escape(name)} already has {html.escape(existing[0]['score'])} for #{puzzle}. "
                "Tick “Replace” below to swap it for this one.", kind="warn")

        backup_today()
        add.put(rows, set(players), puzzle, name, emojis, catches)
        add.write_rows(rows)

    msg = f"Added Krillion #{puzzle} for <b>{html.escape(name)}</b>: {emojis}."
    if stated is not None and stated != emojis:
        msg += f" (The message said {stated}, but the emojis add up to {emojis}, so I used {emojis}.)"
    return msg


# ---------- HTTP ----------

class Handler(BaseHTTPRequestHandler):
    server_version = "Krillion"
    cfg = None

    # Cloudflare passes the visitor's address; the tunnel itself connects from localhost.
    def client_ip(self):
        if self.client_address[0] in ("127.0.0.1", "::1"):
            return self.headers.get("CF-Connecting-IP", self.client_address[0])
        return self.client_address[0]

    def remembered(self):
        jar = SimpleCookie(self.headers.get("Cookie", ""))
        got = jar[COOKIE].value if COOKIE in jar else ""
        return hmac.compare_digest(got, cookie_value(self.cfg))

    def send_html(self, body, status=200, extra_headers=()):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, where, extra_headers=()):
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path == "/":
            actions = '<br><a class="btn" href="/add">+ Add a result</a>'
            with lock:
                page, _ = build.render(add.SCORES, extra_header=actions)
            self.send_html(page)
        elif url.path == "/add":
            with lock:
                players = add.players_in(add.read_rows())
            ok = q.get("ok", [""])[0]
            self.send_html(add_page(players, self.remembered(), flash=html.escape(ok)))
        elif url.path == "/healthz":
            self.send_html("ok")
        else:
            self.send_html(page_shell("Not found", '<header><h1>Not found</h1><a class="btn" href="/">Leaderboard</a></header>'), 404)

    def do_POST(self):
        if urlparse(self.path).path != "/add":
            return self.send_html("Not found", 404)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self.send_html("Too much data", 413)
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

        with lock:
            players = add.players_in(add.read_rows())
        remembered = self.remembered()
        set_cookie = ()

        def again(msg, kind="err", status=400):
            self.send_html(add_page(players, remembered, form, msg, kind), status)

        if not remembered:
            ip, now = self.client_ip(), time.time()
            recent = [t for t in fails.get(ip, []) if now - t < FAIL_WINDOW]
            fails[ip] = recent
            if len(recent) >= MAX_FAILS:
                return again("Too many wrong passcodes. Try again in 15 minutes.", status=429)
            if not passcode_ok(self.cfg, form.get("passcode", "")):
                recent.append(now)
                return again("Wrong passcode.", status=403)
            fails.pop(ip, None)
            set_cookie = (("Set-Cookie",
                           f"{COOKIE}={cookie_value(self.cfg)}; Max-Age={COOKIE_DAYS * 86400}; "
                           "Path=/; HttpOnly; Secure; SameSite=Strict"),)
            remembered = True

        try:
            msg = add_result(form)
        except Rejected as e:
            return self.send_html(add_page(players, remembered, form, str(e), e.kind), 400, set_cookie)
        # Plain text for the redirect; it is escaped again when shown.
        plain = html.unescape(msg.replace("<b>", "").replace("</b>", ""))
        self.redirect("/add?" + urlencode({"ok": plain}), set_cookie)

    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.client_ip()} {fmt % args}\n")


def main():
    if "--set-passcode" in sys.argv:
        return set_passcode()
    Handler.cfg = load_config()
    if not add.SCORES.exists():
        sys.exit(f"Missing {add.SCORES}")
    host = os.environ.get("KRILLION_HOST", "127.0.0.1")
    port = int(os.environ.get("KRILLION_PORT", "8790"))
    print(f"Krillion leaderboard on http://{host}:{port}  (data: {DATA})", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()

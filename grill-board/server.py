#!/usr/bin/env python3
"""grill-board: one site for every grilling session on this machine.

A session is a folder, `<project>/.grill/<topic>/`, that the agent fills with `round-1.html`,
`round-2.html`, ... Each file is a fragment: the decisions of one round. The board wraps a fragment
in the shared page (static/), keeps every earlier round readable, and stores what the user sends in
a log the agent reads with `grill wait`.

Runs as one long-lived process (systemd/grill-board.service). No client ever starts, replaces or
stops it, so two agents can never restart each other's pages.

    GET  /                      home: every session, your turn first, settled ones folded
    GET  /api/sessions          the same as JSON
    GET  /events                server-sent events: `rev` whenever anything changes
    GET  /s/<id>/               a session's page (?r=N one round, ?view=all no deck, ?next=1 the
                                unpublished next.html, for `grill shot`)
    GET  /s/<id>/<file>         a file from the session folder (images beside the rounds)
    GET  /api/s/<id>/state      round, turn and the signature of the round on screen
    POST /api/s/<id>/send       the page: answers, comments, chat
    GET  /api/s/<id>/wait       the CLI: user entries after ?after=SEQ, long-polled
    POST /api/s/<id>/agent      the CLI: one line from the agent about a round, shown above it
    POST /api/open              the CLI: register a folder (idempotent), set its title
    POST /api/s/<id>/settle     the CLI: the spec is confirmed; the session folds away
    POST /api/s/<id>/forget     the CLI: drop a session from the board (its folder stays)

Reached over the tailnet through `tailscale serve`, so it trusts nothing about who asks: only a
folder named .grill/<topic> can be registered, nothing whose path has a dot-part is ever served,
and a request must name this board in its Host header (no DNS rebinding from a web page).
"""
import hashlib
import html
import json
import mimetypes
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
STATE = Path(os.environ.get("GRILL_STATE") or Path.home() / ".local/state/grill-board")
PORT = int(os.environ.get("GRILL_PORT") or 4389)
# Origins a browser may post from, besides one whose host matches the request's Host header.
PUBLIC = [o for o in (os.environ.get("GRILL_PUBLIC") or "").split(",") if o]
ROUND_FILE = re.compile(r"^round-(\d+)\.html$")
WAIT_MAX = 25  # seconds one wait request holds; the CLI asks again


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def num(q, key, default=0):
    """An integer query parameter; a bad one is a 400, not a dropped connection."""
    raw = (q.get(key) or [str(default)])[0] or str(default)
    if not raw.lstrip("-").isdigit():
        raise BadRequest(f"{key} must be a number")
    return int(raw)


class BadRequest(Exception):
    pass


def session_id(folder):
    return hashlib.sha1(str(Path(folder).resolve()).encode()).hexdigest()[:12]


class Store:
    """Registry and logs, behind one lock. `rev` goes up on every change; waiters are woken."""

    def __init__(self, root):
        self.root = Path(root)
        (self.root / "logs").mkdir(parents=True, exist_ok=True)
        self.cond = threading.Condition()
        self.rev = 0
        self.sessions = {}
        reg = self.root / "registry.json"
        if reg.exists():
            try:
                self.sessions = json.loads(reg.read_text())
            except ValueError:
                print(f"registry.json does not parse; starting empty ({reg})", file=sys.stderr)
        self.logs = {}
        self.sigs = {}
        self.waiting = {}  # session id -> open `grill wait` requests

    # -- persistence --------------------------------------------------------------------------
    def _save(self):
        tmp = self.root / "registry.json.tmp"
        tmp.write_text(json.dumps(self.sessions, indent=1))
        tmp.replace(self.root / "registry.json")

    def _log(self, sid):
        if sid not in self.logs:
            entries = []
            path = self.root / "logs" / f"{sid}.jsonl"
            if path.exists():
                for line in path.read_text().splitlines():
                    try:
                        entries.append(json.loads(line))
                    except ValueError:
                        pass
            self.logs[sid] = entries
        return self.logs[sid]

    def _append(self, sid, entry):
        log = self._log(sid)
        entry = {"seq": (log[-1]["seq"] + 1) if log else 1, "at": now(), **entry}
        log.append(entry)
        with open(self.root / "logs" / f"{sid}.jsonl", "a") as f:
            f.write(json.dumps(entry) + "\n")
        return entry

    def _bump(self):
        self.rev += 1
        self.cond.notify_all()

    # -- rounds on disk ------------------------------------------------------------------------
    @staticmethod
    def rounds(folder):
        found = {}
        try:
            for e in os.scandir(folder):
                m = ROUND_FILE.match(e.name)
                if m:
                    found[int(m.group(1))] = e.stat().st_mtime_ns
        except OSError:
            pass
        return found

    def scan(self):
        """Called every second: a new or rewritten round file is a change."""
        with self.cond:
            changed = False
            for sid, s in self.sessions.items():
                if (s.get("status") == "settled" and sid in self.sigs) or not os.path.isdir(s["dir"]):
                    continue
                sig = json.dumps(sorted(self.rounds(s["dir"]).items()))
                if self.sigs.get(sid) != sig:
                    self.sigs[sid] = sig
                    changed = True
            if changed:
                self._bump()

    # -- views ---------------------------------------------------------------------------------
    def view(self, sid):
        s = self.sessions[sid]
        rounds = self.rounds(s["dir"])
        current = max(rounds) if rounds else 0
        log = self._log(sid)
        sent = {e["round"] for e in log if e.get("kind") == "send"}
        decided = {e["q"] for e in log if e.get("kind") == "answer" and (e.get("picked") or e.get("note"))}
        agent = [e for e in log if e.get("kind") == "agent"]
        last = agent[-1] if agent else {}
        if s.get("status") == "settled":
            turn = "settled"
        elif not current or current in sent:
            turn = "claude"
        else:
            turn = "you"
        return {
            "id": sid,
            "title": s.get("title") or Path(s["dir"]).name,
            "project": s.get("project", ""),
            "dir": s["dir"],
            "rounds": sorted(rounds),
            "round": current,
            "sig": str(rounds.get(current, 0)),
            "turn": turn,
            "decided": len(decided),
            "agent_line": last.get("text", ""),
            "agent_round": last.get("round", 0),
            "last_seq": log[-1]["seq"] if log else 0,
            "has_next": os.path.isfile(os.path.join(s["dir"], "next.html")),
            "created": s.get("created", ""),
            "updated": max([s.get("updated", "")] + [e["at"] for e in log[-1:]]),
            "settled_at": s.get("settled_at", ""),
            "agent_waiting": self.waiting.get(sid, 0) > 0,
            "url": f"/s/{sid}/",
        }

    def all_views(self):
        """Every session whose folder still exists: a deleted folder leaves the board."""
        with self.cond:
            return [self.view(sid) for sid, s in self.sessions.items() if os.path.isdir(s["dir"])]

    # -- writes --------------------------------------------------------------------------------
    def open(self, folder, title, project):
        folder = str(Path(folder).resolve())
        sid = session_id(folder)
        with self.cond:
            s = self.sessions.setdefault(sid, {"dir": folder, "created": now(), "status": "open"})
            if title:
                s["title"] = title
            if project:
                s["project"] = project
            s["updated"] = now()
            self._save()
            self._bump()
        return sid

    def settle(self, sid, reopen=False):
        with self.cond:
            s = self.sessions[sid]
            s["status"] = "open" if reopen else "settled"
            s["settled_at"] = "" if reopen else now()
            s["updated"] = now()
            self._save()
            self._bump()

    def agent_line(self, sid, text, rnd):
        with self.cond:
            self._append(sid, {"kind": "agent", "round": rnd, "text": text[:2000]})
            self._bump()

    def forget(self, sid):
        with self.cond:
            self.sessions.pop(sid, None)
            self.sigs.pop(sid, None)
            self._save()
            self._bump()

    def send(self, sid, body):
        """One batch from the page. A batch with answers closes its round for the user."""
        rnd = int(body.get("round") or 0)
        added = []
        with self.cond:
            if body.get("answers") is not None:
                # Answers go to a published round, once: a second copy (another tab, a preview of the
                # next round) would wake the agent with answers it already has or cannot place.
                log = self._log(sid)
                if rnd not in self.rounds(self.sessions[sid]["dir"]):
                    raise Refused(f"round {rnd} is not published")
                if any(e.get("kind") == "send" and e.get("round") == rnd for e in log):
                    raise Refused(f"round {rnd} was already sent")
            for a in body.get("answers") or []:
                added.append(self._append(sid, {
                    "kind": "answer", "round": rnd, "q": str(a.get("q", ""))[:40],
                    "title": str(a.get("title", ""))[:200],
                    "picked": [str(p)[:500] for p in a.get("picked") or []][:20],
                    "note": str(a.get("note", ""))[:8000],
                    "assumptions": {str(k)[:60]: str(v)[:200] for k, v in (a.get("assumptions") or {}).items()},
                    **({"build": True} if a.get("build") is True else {}),  # the spec's "confirm and build"
                }))
            for c in body.get("comments") or []:
                added.append(self._append(sid, {
                    "kind": "comment", "round": rnd, "label": str(c.get("label", ""))[:300],
                    "target": str(c.get("target", ""))[:300], "text": str(c.get("text", ""))[:8000],
                }))
            if str(body.get("chat") or "").strip():
                added.append(self._append(sid, {"kind": "chat", "round": rnd, "text": str(body["chat"])[:8000]}))
            if body.get("answers") is not None and body.get("final"):
                skipped = [str(q)[:40] for q in body.get("skipped") or []]
                added.append(self._append(sid, {"kind": "send", "round": rnd, "skipped": skipped}))
            if added:
                self.sessions[sid]["updated"] = now()
                self._save()
                self._bump()
        return added

    def user_entries(self, sid, after):
        return [e for e in self._log(sid) if e["seq"] > after and e.get("kind") != "agent"]

    def thread(self, sid):
        """The conversation beside the rounds: Claude's lines, the user's messages, and each send."""
        with self.cond:
            return [{k: e.get(k) for k in ("seq", "at", "kind", "round", "text", "skipped") if k in e}
                    for e in self._log(sid) if e.get("kind") in ("agent", "chat", "send")]

    def round_answers(self, sid, rnd):
        with self.cond:
            return [e for e in self._log(sid) if e.get("round") == rnd and e.get("kind") in ("answer", "comment", "chat")]


class Refused(Exception):
    """A request the board understood and will not carry out (409)."""


STORE = None


def page_shell(v, body, *, embed=False, view="", rnd=0):
    """The page around one round's fragment. Assets come from /static; the fragment is trusted
    (the agent on this machine wrote it) and goes in as it is."""
    t = html.escape(v["title"])
    data = json.dumps({"id": v["id"], "round": rnd, "current": v["round"], "sig": v["sig"],
                       "turn": v["turn"], "decided": v["decided"], "embed": embed, "view": view,
                       "rounds": v["rounds"], "title": v["title"]}).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}</title>
<link rel="icon" href="/static/icon.svg">
<link rel="preload" href="/static/fonts/newsreader.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/static/fonts/atkinson-next.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/static/board.css">
</head>
<body class="{'embed' if embed else ''}">
<script id="grill-data" type="application/json">{data}</script>
<div id="app">{body}</div>
<script type="module" src="/static/round.js"></script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "grill-board"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet; errors still go to stderr
        pass

    # -- helpers -------------------------------------------------------------------------------
    def reply(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, code, obj):
        self.reply(code, json.dumps(obj), "application/json")

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2_000_000:
            raise ValueError("body too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def known_host(self):
        """The Host header must name this board: loopback, the address in GRILL_PUBLIC, or a
        Tailscale name (*.ts.net, which only Tailscale hands out). That stops a web page that
        rebinds its own name to 127.0.0.1 from reading the board."""
        host = self.headers.get("Host", "")
        allowed = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"} | {urlparse(o).netloc for o in PUBLIC}
        allowed |= {h.rsplit(":", 1)[0] for h in allowed if h.endswith(":443")}
        name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
        return host in allowed or name.endswith(".ts.net")

    def unknown_host(self):
        host = self.headers.get("Host", "")
        msg = (f"grill-board does not answer to the host name {host!r}. Open it through Tailscale "
               f"(tailscale serve), or add that address to GRILL_PUBLIC in ~/.config/grill-board/env "
               f"and restart the board (systemctl --user restart grill-board).")
        print(msg, file=sys.stderr)
        return msg

    def same_origin(self):
        """A browser post must come from this board. Header-less (CLI) requests pass."""
        origin = self.headers.get("Origin") or ""
        if not origin:
            return True
        host = urlparse(origin).netloc
        return host == self.headers.get("Host", "") or origin in PUBLIC or host in (
            f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def session(self, sid):
        with STORE.cond:
            return STORE.view(sid) if sid in STORE.sessions else None

    # -- routes --------------------------------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.known_host():
            return self.reply(421, self.unknown_host(), "text/plain; charset=utf-8")
        try:
            self.get()
        except BadRequest as e:
            self.json(400, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def get(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        parts = [unquote(p) for p in url.path.split("/") if p]
        if not parts:
            return self.reply(200, (STATIC / "home.html").read_bytes())
        if parts[0] == "static" and len(parts) >= 2:  # static/fonts/... too; static() refuses dot-parts and ../
            return self.static(STATIC, "/".join(parts[1:]))
        if parts == ["health"]:
            return self.json(200, {"app": "grill-board", "rev": STORE.rev, "public": PUBLIC[0] if PUBLIC else ""})
        if parts == ["api", "sessions"]:
            return self.json(200, {"rev": STORE.rev, "sessions": STORE.all_views()})
        if parts == ["events"]:
            return self.events()
        if parts[0] == "api" and len(parts) == 4 and parts[1] == "s":
            v = self.session(parts[2])
            if not v:
                return self.json(404, {"error": "no such session"})
            if parts[3] == "state":
                return self.json(200, v)
            if parts[3] == "wait":
                return self.wait(parts[2], num(q, "after"))
            if parts[3] == "answers":
                return self.json(200, STORE.round_answers(parts[2], num(q, "r")))
            if parts[3] == "thread":
                return self.json(200, STORE.thread(parts[2]))
        if parts[0] == "s" and len(parts) >= 2:
            v = self.session(parts[1])
            if not v:
                return self.reply(404, "<h1>No such session</h1><p><a href='/'>All sessions</a></p>")
            if len(parts) == 2:
                if not url.path.endswith("/"):
                    return self.reply(301, "", extra={"Location": f"/s/{parts[1]}/"})
                return self.page(v, q)
            return self.static(Path(v["dir"]), "/".join(parts[2:]))
        self.reply(404, "not found", "text/plain")

    def do_POST(self):
        url = urlparse(self.path)
        parts = [unquote(p) for p in url.path.split("/") if p]
        if not self.known_host():
            return self.json(421, {"error": self.unknown_host()})
        if not self.same_origin():
            return self.json(403, {"error": "foreign origin"})
        try:
            body = self.body()
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
        except ValueError as e:
            return self.json(400, {"error": str(e)})
        if parts == ["api", "open"]:
            folder = Path(str(body.get("dir", ""))).resolve()
            if not folder.is_dir():
                return self.json(400, {"error": f"not a folder: {folder}"})
            if folder.parent.name != ".grill" or folder.name.startswith("."):
                return self.json(400, {"error": f"a session folder is .grill/<topic>, not {folder}"})
            sid = STORE.open(folder, str(body.get("title", "")).strip(), str(body.get("project", "")).strip())
            return self.json(200, self.session(sid))
        if len(parts) == 4 and parts[:2] == ["api", "s"]:
            sid = parts[2]
            if not self.session(sid):
                return self.json(404, {"error": "no such session"})
            if parts[3] == "send":
                try:
                    added = STORE.send(sid, body)
                except Refused as e:
                    return self.json(409, {"error": str(e)})
                except (TypeError, ValueError, AttributeError) as e:
                    return self.json(400, {"error": f"bad send: {e}"})
                return self.json(200, {"ok": True, "seq": [e["seq"] for e in added]})
            if parts[3] == "agent":
                try:
                    rnd = int(body.get("round") or 0)
                except (TypeError, ValueError):
                    return self.json(400, {"error": "round must be a number"})
                STORE.agent_line(sid, str(body.get("text", "")), rnd)
                return self.json(200, {"ok": True})
            if parts[3] == "forget":
                STORE.forget(sid)
                return self.json(200, {"ok": True})
            if parts[3] == "settle":
                STORE.settle(sid, reopen=bool(body.get("reopen")))
                return self.json(200, self.session(sid))
        self.json(404, {"error": "not found"})

    # -- pieces --------------------------------------------------------------------------------
    def static(self, root, rel):
        root = root.resolve()
        if any(p.startswith(".") for p in Path(rel).parts):  # .cursor, .shots, and never ../ or a dotfile
            return self.reply(404, "not found", "text/plain")
        try:
            target = (root / rel).resolve()
        except OSError:
            return self.reply(404, "not found", "text/plain")
        if root not in target.parents or not target.is_file() or target.name.startswith("."):
            return self.reply(404, "not found", "text/plain")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        self.reply(200, target.read_bytes(), ctype)

    def page(self, v, q):
        rnd = num(q, "r", v["round"])
        embed = "embed" in q
        nxt = Path(v["dir"]) / "next.html"
        if "next" in q and nxt.is_file():  # the agent's unpublished round, for `grill shot`
            rnd = v["round"] + 1
            body = nxt.read_text(errors="replace")
            v = {**v, "round": rnd, "turn": "you", "sig": "next", "rounds": v["rounds"] + [rnd]}
        elif rnd and rnd in v["rounds"]:
            body = (Path(v["dir"]) / f"round-{rnd}.html").read_text(errors="replace")
        else:
            body = '<p class="empty">The first round is not written yet. This page shows it when it is.</p>'
        return self.reply(200, page_shell(v, body, embed=embed, view=(q.get("view") or [""])[0], rnd=rnd))

    def wait(self, sid, after):
        deadline = time.time() + WAIT_MAX
        with STORE.cond:
            STORE.waiting[sid] = STORE.waiting.get(sid, 0) + 1
            try:
                while True:
                    got = STORE.user_entries(sid, after)
                    left = deadline - time.time()
                    if got or left <= 0:
                        break
                    STORE.cond.wait(left)
            finally:
                STORE.waiting[sid] -= 1
        self.json(200, {"entries": got, "view": self.session(sid)})

    def events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        seen = -1
        try:
            while True:
                with STORE.cond:
                    if STORE.rev == seen:
                        STORE.cond.wait(15)
                    rev = STORE.rev
                if rev != seen:
                    self.wfile.write(f"data: {rev}\n\n".encode())
                    seen = rev
                else:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        self.close_connection = True


def watcher():
    while True:
        try:
            STORE.scan()
        except Exception as e:  # keep watching; one bad folder must not stop the board
            print(f"scan: {e}", file=sys.stderr)
        time.sleep(1)


def main():
    global STORE
    STORE = Store(STATE)
    STORE.scan()
    threading.Thread(target=watcher, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    srv.daemon_threads = True
    print(f"grill-board on http://127.0.0.1:{PORT} (state {STATE})", file=sys.stderr)
    srv.serve_forever()


if __name__ == "__main__":
    main()

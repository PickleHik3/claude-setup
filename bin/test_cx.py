#!/usr/bin/env python3
"""Tests for bin/cx, with a fake codex (CX_CODEX); the real one is never run."""
import importlib.machinery
import importlib.util
import base64
import http.server
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import socket
import threading
import urllib.error
import urllib.request
import zlib
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

HERE = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("cx", str(HERE / "cx"))
spec = importlib.util.spec_from_loader("cx", loader)
cx = importlib.util.module_from_spec(spec)
loader.exec_module(cx)

FAKE = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
open(os.environ["FAKE_ARGS"], "w").write(" ".join(args) + "\\n" + sys.stdin.read())
mode = os.environ.get("FAKE_MODE", "ok")
if mode == "limit":
    sys.stderr.write("ERROR: You've hit your usage limit. Try again later.\\n")
    sys.exit(1)
if mode == "fail":
    sys.stderr.write("boom\\n")
    sys.exit(2)
out = args[args.index("-o") + 1]
open(out, "w").write("VERDICT: merge\\n[minor] a:1 - x - y\\nCould not run builds.\\n")
"""

FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
lib = "CLAUDE_CONFIG_DIR" in os.environ
who = "lib" if lib else "own"
d = os.environ["FAKE_CLAUDE_DIR"]
open(os.path.join(d, "calls"), "a").write(who + "\\n")
open(os.path.join(d, "env-" + who), "w").write(json.dumps(dict(os.environ)))
open(os.path.join(d, "args-" + who), "w").write(json.dumps(sys.argv[1:]) + "\\n" + sys.stdin.read())
mode = os.environ.get("FAKE_CLAUDE_" + who.upper(), "ok")
if mode == "limit":
    print(json.dumps({"type": "result", "is_error": True,
                      "result": "You've hit your 5-hour limit \\u00b7 resets 3:20pm (UTC)"}))
    sys.exit(1)
if mode == "fail":
    sys.stderr.write("boom\\n")
    sys.exit(2)
if mode == "auth":
    print(json.dumps({"type": "result", "is_error": True, "result": "Not logged in - Please run /login"}))
    sys.exit(1)
text = "VERDICT: merge\\n[minor] a:1 - x - y\\n"
if mode == "preamble":
    text = "Let me look at the diff.\\n\\n" + text
if mode == "echo":
    text = "VERDICT: merge|fix-first|reject\\n"
if mode == "noverdict":
    text = "Looks fine to me.\\n"
if mode == "fenced":
    text = "Format:\\n```\\nVERDICT: merge\\n```\\nVERDICT: fix-first\\n[major] a:1 - x - y\\n"
print(json.dumps({"type": "result", "is_error": False, "result": text,
                  "total_cost_usd": 0.12, "duration_ms": 3456}))
"""

FAKE_SSH = """#!/bin/sh
# fake ssh: skip -o options, take the host, run the rest locally
while [ "$1" = "-o" ]; do shift 2; done
host=$1; shift
[ "$host" = FAIL ] && { echo "Connection timed out" >&2; exit 255; }
exec sh -c "$*"
"""

FAKE_ADB = """#!/bin/sh
shift 2
case "$1" in
  shell) shift; exec sh -c "$*" ;;
  pull) cp "$2" "$3" ;;
esac
"""

def tiny_png(w=4, h=2):
    def chunk(t, d):
        c = t + d
        return len(d).to_bytes(4, "big") + c + (zlib.crc32(c) & 0xFFFFFFFF).to_bytes(4, "big")
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class FakeNano(http.server.BaseHTTPRequestHandler):
    mode = "ok"
    requests = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeNano.requests.append((dict(self.headers), body))
        if FakeNano.mode == "429":
            code, out = 429, {"error": {"message": "slow down"}}
        elif FakeNano.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        elif FakeNano.mode == "garbage":
            raw = b"<html>oops</html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        elif FakeNano.mode == "jpeg":
            code, out = 200, {"data": [{"b64_json": base64.b64encode(FakeNano.jpg).decode()}], "requestId": "r"}
        elif FakeNano.mode == "longleak":
            code, out = 400, {"error": {"message": "x" * 290 + "Bearer test-key tail"}}
        elif FakeNano.mode == "quotatext":
            raw = b"Daily quota exceeded"
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        elif FakeNano.mode == "longquota":
            code, out = 400, {"error": {"message": "x" * 400 + " daily quota exceeded"}}
        elif FakeNano.mode == "shape":
            code, out = 200, {"data": ["x"]}
        elif FakeNano.mode == "junk":
            code, out = 200, {"data": [{"b64_json": base64.b64encode(b"not an image").decode()},
                                       {"b64_json": base64.b64encode(tiny_png()).decode()}], "requestId": "r"}
        elif FakeNano.mode == "envelope":
            code, out = 200, {"error": {"message": "Daily quota exceeded"}}
        elif FakeNano.mode == "leak":
            code, out = 400, {"error": {"message": "bad auth Bearer test-key / test-key"}}
        elif FakeNano.mode == "short":
            code, out = 200, {"data": [{"b64_json": base64.b64encode(tiny_png()).decode()}], "requestId": "r"}
        elif FakeNano.mode == "error":
            code, out = 400, {"error": {"message": "bad prompt"}}
        else:
            code, out = 200, {"data": [{"b64_json": base64.b64encode(tiny_png()).decode()}
                                       for _ in range(body["n"])], "requestId": "req-1"}
        raw = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.d)]))
        fake = self.d / "fakecodex"
        fake.write_text(FAKE)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        env = {"CX_CODEX": str(fake), "CX_STATE": str(self.d / "state"),
               "CODEX_HOME": str(self.d / "home"), "FAKE_ARGS": str(self.d / "args"),
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        fc = self.d / "fakeclaude"
        fc.write_text(FAKE_CLAUDE)
        fc.chmod(fc.stat().st_mode | stat.S_IEXEC)
        (self.d / "fc").mkdir()
        env.update({"CX_CLAUDE": str(fc), "FAKE_CLAUDE_DIR": str(self.d / "fc")})
        self.saved = dict(os.environ)
        (self.d / "lib").mkdir()
        orig_lib = cx.CLAUDE_LIB_DIR
        cx.CLAUDE_LIB_DIR = str(self.d / "lib")
        self.addCleanup(lambda: setattr(cx, "CLAUDE_LIB_DIR", orig_lib))
        for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
            os.environ.pop(k, None)
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
        os.environ.update(env)
        for k in ("FAKE_MODE", "FAKE_CLAUDE_LIB", "FAKE_CLAUDE_OWN"):
            os.environ.pop(k, None)
        self.addCleanup(self._restore)
        self.wt = self.d / "wt"
        subprocess.run(["git", "init", "-q", str(self.wt)], check=True)
        subprocess.run(["git", "-C", str(self.wt), "commit", "-q", "--allow-empty", "-m", "a"], check=True)
        self.brief = self.d / "brief.md"
        self.brief.write_text("do the thing\n")

    def nano(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), FakeNano)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        FakeNano.mode, FakeNano.requests = "ok", []
        orig_url = cx.NANO_URL
        cx.NANO_URL = "http://127.0.0.1:%d/v1/images/generations" % srv.server_port
        self.addCleanup(lambda: setattr(cx, "NANO_URL", orig_url))
        os.environ["NANOGPT_API_KEY"] = "test-key"

    def _restore(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def run_cx(self, *argv):
        o, e = io.StringIO(), io.StringIO()
        with redirect_stdout(o), redirect_stderr(e):
            rc = cx.main(list(argv))
        return rc, o.getvalue(), e.getvalue()

    def sha(self):
        return subprocess.run(["git", "-C", str(self.wt), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()

    def session(self, five, seven):
        p = self.d / "home" / "sessions" / "2026" / "a.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        ev = {"timestamp": "2026-12-02T10:00:00Z", "payload": {"rate_limits": {
            "primary": {"used_percent": five, "window_minutes": 300, "resets_at": 1900000000},
            "secondary": {"used_percent": seven, "window_minutes": 10080, "resets_at": 1900500000}}}}
        p.write_text(json.dumps(ev) + "\n")

    def test_newest_snapshot_across_files(self):
        home = self.d / "home" / "sessions"
        home.mkdir(parents=True)
        old = home / "old.jsonl"
        ev = {"timestamp": "2026-12-02T06:24:43Z", "payload": {"rate_limits": {
            "primary": {"used_percent": 100.0, "window_minutes": 300, "resets_at": 1900000000}}}}
        old.write_text(json.dumps(ev) + "\n")
        os.utime(old, (1, 1))
        for i in range(12):
            (home / ("new%d.jsonl" % i)).write_text('{"type":"x"}\n')
        five, seven = cx.read_limits()
        self.assertEqual(five, (100.0, 1900000000))
        self.assertIsNone(seven)

    def test_past_reset_counts_as_zero(self):
        self.session(100, 100)
        p = self.d / "home" / "sessions" / "2026" / "a.jsonl"
        p.write_text(p.read_text().replace("1900000000", "1000000000"))
        five, seven = cx.read_limits()
        self.assertEqual(five[0], 0)
        self.assertEqual(seven[0], 100)

    def test_limit_regex(self):
        for s in ["You've hit your usage limit", "usage limit reached", "5-hour limit reached",
                  "limit reached | resets 3pm", "You've hit your 5-hour limit \u00b7 resets 3:20pm (UTC)", "API Error: 429", "429 Too Many Requests",
                  "rate_limit_error", "quota exceeded"]:
            self.assertTrue(cx.LIMIT_RE.search(s), s)
        for s in ["fixes #429", "limit reached in the loop counter", "the limit is 5",
                  "retry with backoff", "see issue 429"]:
            self.assertFalse(cx.LIMIT_RE.search(s), s)

    def test_rate_limits_parsing(self):
        self.session(12.5, 40)
        five, seven = cx.read_limits()
        self.assertEqual(five, (12.5, 1900000000))
        self.assertEqual(seven, (40, 1900500000))
        rc, out, _ = self.run_cx("limits", "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["seven_day"]["used_percent"], 40)

    def test_review_ok_writes_stamp(self):
        self.session(10, 10)
        rc, out, err = self.run_cx("review", str(self.wt), "--base", "HEAD",
                                   "--brief", str(self.brief), "--out", str(self.d / "o"))
        self.assertEqual(rc, 0, err)
        self.assertTrue(out.strip().endswith("review.md"))
        stamp = json.loads((self.d / "state" / "stamps" / self.sha()).read_text())
        self.assertEqual((stamp["kind"], stamp["verdict"]), ("review", "merge"))
        args = (self.d / "args").read_text()
        self.assertIn("exec review -c", args)
        self.assertNotIn("--base", args)
        self.assertIn("git diff HEAD...HEAD", args)
        self.assertIn("read-only", args)
        self.assertIn("do the thing", args)
        self.assertIn("Do NOT run gradle", args)

    def review(self):
        return self.run_cx("review", str(self.wt), "--base", "HEAD", "--out", str(self.d / "o"))

    def calls(self):
        try:
            return (self.d / "fc" / "calls").read_text().split()
        except OSError:
            return []

    def stamp(self):
        return json.loads((self.d / "state" / "stamps" / self.sha()).read_text())

    def test_review_codex_ok_no_claude(self):
        self.session(10, 10)
        rc, out, _ = self.review()
        self.assertEqual(rc, 0)
        self.assertIn("reviewer: codex", out)
        self.assertEqual(self.stamp()["reviewer"], "codex")
        self.assertEqual(self.calls(), [])

    def test_review_codex_limit_then_lib_ok(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        rc, out, err = self.review()
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.calls(), ["lib"])
        self.assertIn("reviewer: claude_lib (%s %s)" % (cx.REVIEW_CLAUDE_MODEL, cx.REVIEW_CLAUDE_EFFORT), out)
        st = self.stamp()
        self.assertTrue(st["reviewer"].startswith("claude_lib"))
        self.assertEqual(st["verdict"], "merge")
        self.assertTrue(out.strip().endswith("review.md"))
        meta = json.loads((self.d / "o" / "meta.json").read_text())
        self.assertEqual(meta["attempts"][0]["cost_usd"], 0.12)
        argv, prompt = (self.d / "fc" / "args-lib").read_text().split("\n", 1)
        argv = json.loads(argv)
        self.assertIn("--no-session-persistence", argv)
        self.assertNotIn("Bash(git:*)", argv)
        self.assertIn("--restricted", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        allowed = argv[argv.index("--allowedTools") + 1:]
        for c in ("commit", "reset", "checkout", "push", "stash", "add", "rebase"):
            self.assertFalse([t for t in allowed if t.startswith("Bash(git %s" % c)], c)
        self.assertIn("Bash(git diff:*)", allowed)
        self.assertIn("Read,Grep,Glob,Bash", argv)
        self.assertIn("git diff HEAD...HEAD", prompt)

    def test_review_lib_limited_then_own_ok(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "limit"
        rc, out, _ = self.review()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls(), ["lib", "own"])
        self.assertIn("reviewer: claude_own", out)
        self.assertTrue(self.stamp()["reviewer"].startswith("claude_own"))

    def test_review_all_limited_exits_75(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = os.environ["FAKE_CLAUDE_OWN"] = "limit"
        rc, out, _ = self.review()
        self.assertEqual(rc, 75)
        self.assertEqual(self.calls(), ["lib", "own"])
        self.assertIn("codex limit:", out)
        self.assertIn("claude_lib limit:", out)
        self.assertIn("claude_own limit:", out)
        self.assertIn("code-review", out)
        self.assertIn("cx stamp", out)
        self.assertFalse((self.d / "state" / "stamps" / self.sha()).exists())

    def test_review_lib_failure_stops_chain(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "fail"
        rc, _, _ = self.review()
        self.assertEqual(rc, 1)
        self.assertEqual(self.calls(), ["lib"])

    def test_review_no_verdict_is_failure(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "noverdict"
        rc, _, _ = self.review()
        self.assertEqual(rc, 1)
        self.assertEqual(self.calls(), ["lib"])

    def test_review_preamble_cut(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "preamble"
        rc, _, _ = self.review()
        self.assertEqual(rc, 0)
        text = (self.d / "o" / "review.md").read_text()
        self.assertTrue(text.startswith("VERDICT: merge"), text)
        self.assertNotIn("Let me look", text)

    def test_review_claude_ambiguous_verdict(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "echo"
        rc, _, _ = self.review()
        self.assertEqual(rc, 1)
        self.assertFalse((self.d / "state" / "stamps" / self.sha()).exists())
        self.assertEqual(cx.verdict_of(self.d / "o" / "review.md") if (self.d / "o" / "review.md").exists() else "", "")

    def test_review_lib_unavailable_then_own_ok(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "auth"
        rc, out, _ = self.review()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls(), ["lib", "own"])
        self.assertIn("reviewer: claude_own", out)

    def test_review_lib_dir_missing_skips_lib(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        cx.CLAUDE_LIB_DIR = str(self.d / "nolib")
        rc, out, _ = self.review()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls(), ["own"])
        self.assertIn("skipped", out)

    def test_review_claude_missing_binary_is_all_out(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["CX_CLAUDE"] = str(self.d / "no-such-claude")
        rc, out, err = self.review()
        self.assertEqual(rc, 75)
        self.assertNotIn("Traceback", err)
        self.assertIn("not found", out)

    def test_review_claude_ignores_fenced_verdict(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "fenced"
        rc, _, _ = self.review()
        self.assertEqual(rc, 0)
        self.assertTrue((self.d / "o" / "review.md").read_text().startswith("VERDICT: fix-first"))

    def test_review_reused_out_keeps_old_report(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        self.assertEqual(self.review()[0], 0)
        os.environ["FAKE_CLAUDE_LIB"] = os.environ["FAKE_CLAUDE_OWN"] = "limit"
        self.assertEqual(self.review()[0], 75)
        kept = list((self.d / "o").glob("review.*.md"))
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0].read_text().startswith("VERDICT: merge"))
        self.assertFalse((self.d / "o" / "review.md").exists())

    def test_review_reused_out_after_claude(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        self.assertEqual(self.review()[0], 0)
        os.environ["FAKE_CLAUDE_LIB"] = os.environ["FAKE_CLAUDE_OWN"] = "limit"
        rc, _, _ = self.review()
        self.assertEqual(rc, 75)

    def test_review_claude_env(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "limit"
        os.environ["FAKE_CLAUDE_LIB"] = "limit"
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "cli"
        os.environ["CLAUDECODE"] = "1"
        os.environ["ANTHROPIC_API_KEY"] = "k"
        os.environ["CLAUDE_CONFIG_DIR"] = "/leak"
        rc, _, _ = self.review()
        self.assertEqual(rc, 0)
        lib = json.loads((self.d / "fc" / "env-lib").read_text())
        own = json.loads((self.d / "fc" / "env-own").read_text())
        bad = lambda e: [k for k in e if k.startswith(("CLAUDE", "ANTHROPIC_"))]
        self.assertEqual(bad(lib), ["CLAUDE_CONFIG_DIR"])
        self.assertEqual(lib["CLAUDE_CONFIG_DIR"], str(self.d / "lib"))
        self.assertEqual(bad(own), [])

    def test_review_precheck_limited_codex_goes_to_claude(self):
        self.session(99, 10)
        rc, out, _ = self.review()
        self.assertEqual(rc, 0)
        self.assertFalse((self.d / "args").exists())
        self.assertEqual(self.calls(), ["lib"])

    def test_review_precheck_and_all_claude_limited(self):
        self.session(99, 10)
        os.environ["FAKE_CLAUDE_LIB"] = os.environ["FAKE_CLAUDE_OWN"] = "limit"
        rc, out, _ = self.review()
        self.assertEqual(rc, 75)
        self.assertIn("codex limit: 5-hour 99% resets", out)
        self.assertFalse((self.d / "args").exists())

    def test_other_failure_exits_1(self):
        self.session(10, 10)
        os.environ["FAKE_MODE"] = "fail"
        rc, _, _ = self.run_cx("review", str(self.wt), "--base", "HEAD", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)

    def test_asset_queued_on_limit(self):
        self.session(10, 99)
        rc, out, _ = self.run_cx("asset", str(self.wt), str(self.brief), "--base", "HEAD", "--out", str(self.d / "o"))
        self.assertEqual(rc, 75)
        q = (self.d / "o" / "QUEUED").read_text()
        self.assertIn(str(self.brief), q)
        self.assertIn("resets", q)
        self.assertNotIn("fallback", out)
        self.assertFalse((self.d / "args").exists())

    def test_asset_ok_stamps_asset(self):
        self.session(10, 10)
        rc, _, err = self.run_cx("asset", str(self.wt), str(self.brief), "--base", "HEAD", "--out", str(self.d / "o"))
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads((self.d / "state" / "stamps" / self.sha()).read_text())["kind"], "asset")
        self.assertIn("workspace-write", (self.d / "args").read_text())

    def test_device_ok(self):
        self.session(10, 10)
        rc, out, err = self.run_cx("device", str(self.brief), "--out", str(self.d / "o"))
        self.assertEqual(rc, 0, err)
        meta = json.loads((self.d / "o" / "meta.json").read_text())
        self.assertEqual((meta["model"], meta["effort"], meta["exit"]), (cx.DEVICE_MODEL, cx.DEVICE_EFFORT, 0))
        self.assertIn("danger-full-access", (self.d / "args").read_text())

    def test_asset_on_unreviewed_branch_writes_no_stamp(self):
        self.session(10, 10)
        sub = lambda *a: subprocess.run(["git", "-C", str(self.wt)] + list(a), check=True, capture_output=True)
        sub("branch", "basept")
        sub("commit", "-q", "--allow-empty", "-m", "unreviewed code")
        rc, out, err = self.run_cx("asset", str(self.wt), str(self.brief), "--base", "basept",
                                   "--out", str(self.d / "o"))
        self.assertEqual(rc, 0, err)
        self.assertIn("still needs `cx review`", out)
        self.assertFalse((self.d / "state" / "stamps" / self.sha()).exists())

    def test_stamp_review_needs_verdict(self):
        rep = self.d / "r.md"
        rep.write_text("x\n")
        rc, _, _ = self.run_cx("stamp", str(self.wt), "--report", str(rep))
        self.assertEqual(rc, 1)

    def test_bad_base_exits_1(self):
        self.session(10, 10)
        rc, _, err = self.run_cx("review", str(self.wt), "--base", "nope", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("does not resolve", err)
        self.assertFalse((self.d / "o").exists())

    def test_null_error_is_not_an_error_event(self):
        p = self.d / "e.jsonl"
        p.write_text('{"type":"item.completed","error":null,"text":"usage limit reached"}\n'
                     '{"type":"turn.failed","error":{"message":"hit your usage limit"}}\n')
        self.assertEqual(cx.event_errors(p).count("\n"), 0)
        self.assertIn("usage limit", cx.event_errors(p))
        self.assertEqual(cx.parse_iso("2026-12-02T06:24:43Z"), 1796192683)

    def test_stamp_by_hand(self):
        rep = self.d / "r.md"
        rep.write_text("VERDICT: fix-first\n")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "s1"
        rc, _, _ = self.run_cx("stamp", str(self.wt), "--report", str(rep), "--verdict", "fix-first")
        self.assertEqual(rc, 0)
        rec = json.loads((self.d / "state" / "stamps" / self.sha()).read_text())
        self.assertEqual((rec["verdict"], rec["session"]), ("fix-first", "s1"))
        rc, _, _ = self.run_cx("stamp", str(self.wt), "--kind", "skip")
        self.assertEqual(rc, 1)
        rc, _, _ = self.run_cx("stamp", str(self.wt), "--kind", "skip", "--reason", "docs only")
        self.assertEqual(rc, 0)

    def test_each_round_keeps_its_own_report(self):
        rep = self.d / "r.md"
        shas = []
        for verdict in ("fix-first", "merge"):
            shas.append(self.commit("app/a.java", verdict))
            rep.write_text("VERDICT: %s\n" % verdict)
            self.assertEqual(self.run_cx("stamp", str(self.wt), "--report", str(rep), "--verdict", verdict)[0], 0)
        kept = [(self.d / "state" / "reports" / (s + ".md")).read_text() for s in shas]
        self.assertEqual(kept, ["VERDICT: fix-first\n", "VERDICT: merge\n"])

    # ---- small stamps ----
    def commit(self, path, text, *more):
        f = self.wt / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text) if isinstance(text, bytes) else f.write_text(text)
        for args in (["add", "-A"], ["commit", "-qm", path]):
            subprocess.run(["git", "-C", str(self.wt), "-c", "user.name=t", "-c", "user.email=t@t"] + args,
                           check=True, capture_output=True)
        return self.sha()

    def reviewed(self, verdict="merge"):
        rep = self.d / "r.md"
        rep.write_text("VERDICT: %s\n" % verdict)
        self.assertEqual(self.run_cx("stamp", str(self.wt), "--report", str(rep), "--verdict", verdict)[0], 0)
        return self.sha()

    def small(self):
        rc, _, err = self.run_cx("stamp", str(self.wt), "--kind", "small", "--reason", "x")
        return rc, err

    def test_small_stamp_needs_a_merge_review_behind_it(self):
        self.commit("app/a.java", "a\n")
        rc, err = self.small()
        self.assertEqual(rc, 1)
        self.assertIn("no review yet", err)
        self.reviewed("fix-first")
        self.commit("app/a.java", "b\n")
        rc, err = self.small()
        self.assertEqual(rc, 1)
        self.assertIn("said fix-first", err)
        self.assertFalse((self.d / "state" / "stamps" / self.sha()).exists())

    def test_small_stamp_takes_docs_tests_and_a_few_lines(self):
        base = self.reviewed()
        self.commit("docs/a.txt", "x\n" * 500)
        self.commit("AGENTS.md", "x\n" * 500)
        self.commit("app/src/test/java/ATest.java", "x\n" * 500)
        self.commit("app/src/main/A.java", "x\n" * 30)
        self.assertEqual(self.small(), (0, ""))
        st = self.stamp()
        self.assertEqual(st["kind"], "small")
        self.assertIn(base[:12], st["reason"])
        self.assertTrue(cx.stamp_accepts(self.sha()))

    def test_small_stamps_add_up_from_the_reviewed_commit(self):
        self.reviewed()
        self.commit("app/A.java", "x\n" * 20)
        self.assertEqual(self.small()[0], 0)
        self.commit("app/B.java", "x\n" * 20)
        rc, err = self.small()
        self.assertEqual(rc, 1)
        self.assertIn("40 lines", err)

    def test_small_stamp_refuses_binaries_moves_and_merges(self):
        self.commit("app/big.java", "x\n" * 40)
        self.reviewed()
        base = self.sha()
        g = lambda *a: subprocess.run(["git", "-C", str(self.wt), "-c", "user.name=t", "-c", "user.email=t@t"] + list(a),
                                      check=True, capture_output=True)
        self.commit("app/i.png", b"\0\1\2")
        self.assertIn("binary", self.small()[1])
        g("reset", "-q", "--hard", base)
        g("mv", "app/big.java", "app/moved.java")
        g("commit", "-qm", "move")
        self.assertIn("80 lines", self.small()[1])
        g("reset", "-q", "--hard", base)
        g("checkout", "-q", "-b", "side")
        self.commit("docs/s.md", "x\n")
        g("checkout", "-q", "-")
        self.commit("docs/t.md", "x\n")
        g("merge", "-q", "--no-ff", "side", "-m", "m")
        self.assertIn("merged in", self.small()[1])

    def test_small_stamp_goes_by_the_branchs_own_last_review(self):
        self.reviewed()
        self.commit("app/A.java", "x\n")
        self.reviewed("fix-first")
        subprocess.run(["git", "-C", str(self.wt), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--amend", "-m", "amended"], check=True, capture_output=True)
        self.assertIn("took out the reviewed commit", self.small()[1])
        self.reviewed()
        subprocess.run(["git", "-C", str(self.wt), "checkout", "-q", "-b", "other"], check=True, capture_output=True)
        self.commit("app/B.java", "x\n")
        self.assertIn("no review yet", self.small()[1])

    def test_small_stamp_counts_what_agents_run_on(self):
        for path in ("skills/a/SKILL.md", "agents/a.md", "resources/agent-skills/a/b.md", "bin/cx-prompts/a.md"):
            self.assertFalse(cx.is_docs_or_test(path), path)
        for path in ("docs/agents/testing.md", "README.md", "app/src/test/skills.md"):
            self.assertTrue(cx.is_docs_or_test(path), path)

    def test_small_stamp_leaves_a_review_as_it_is(self):
        self.reviewed()
        self.assertEqual(self.small()[0], 0)
        self.assertEqual(self.stamp()["kind"], "review")

    # ---- manual route ----
    def manual_brief(self, section=True):
        b = self.d / "mbrief.md"
        b.write_text("## Goal\nx\n\n" + ("## Prompt for manual generation\nDraw a red fox, #ff0000.\n\n" if section else "")
                     + "## Method\nm\n")
        return b

    def test_manual_writes_meta_and_prints_prompt(self):
        t0 = int(time.time())
        rc, out, err = self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "HEAD",
                                   "--manual", "--out", str(self.d / "o"))
        self.assertEqual(rc, 0, err)
        self.assertIn("Draw a red fox, #ff0000.", out)
        self.assertNotIn("## Method", out)
        self.assertIn("cx collect %s" % (self.d / "o"), out)
        self.assertGreaterEqual(json.loads((self.d / "o" / "meta.json").read_text())["requested_at"], t0)
        self.assertFalse((self.d / "args").exists())
        self.assertFalse((self.d / "state" / "stamps").exists())

    def test_manual_needs_section(self):
        rc, _, err = self.run_cx("asset", str(self.wt), str(self.manual_brief(False)), "--base", "HEAD",
                                 "--manual", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("Prompt for manual generation", err)

    # ---- NanoGPT ----
    def test_image_writes_files_and_counts(self):
        self.nano()
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--model", "chroma", "--size", "512x512",
                                   "--n", "2", "--out", str(self.d / "o"))
        self.assertEqual(rc, 0, err)
        self.assertIn("chroma-2.png\t4x2", out)
        self.assertTrue((self.d / "o" / "generated" / "chroma-1.png").is_file())
        meta = json.loads((self.d / "o" / "meta.json").read_text())
        self.assertEqual((meta["model"], meta["size"], meta["n"], meta["requestId"]),
                         ("chroma", "512x512", 2, "req-1"))
        self.assertEqual(meta["prompt"], "Draw a red fox, #ff0000.")
        hdr, body = FakeNano.requests[0]
        self.assertEqual(hdr["Authorization"], "Bearer test-key")
        self.assertEqual(body["prompt"], "Draw a red fox, #ff0000.")
        self.assertEqual(body["response_format"], "b64_json")
        rc, out, _ = self.run_cx("limits")
        self.assertIn("nanogpt images today: 2/100", out)

    def test_image_default_model_and_size_fallback(self):
        self.nano()
        rc, out, _ = self.run_cx("image", str(self.manual_brief()), "--size", "2000x1000", "--out", str(self.d / "o"))
        self.assertEqual(rc, 0)
        self.assertIn("not supported by qwen-image; using 1024x576", out)
        self.assertEqual(FakeNano.requests[0][1]["model"], "qwen-image")
        self.assertEqual(FakeNano.requests[0][1]["size"], "1024x576")

    def test_image_pick_size(self):
        self.assertEqual(cx.nano_pick_size("hidream", "1000x1000")[0], (1024, 1024))
        self.assertEqual(cx.nano_pick_size("chroma", "1024x1024"), ((1024, 1024), ""))

    def test_image_429_and_http_error(self):
        self.nano()
        FakeNano.mode = "429"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 76)
        self.assertIn("nanogpt daily limit", err)
        FakeNano.mode = "error"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("bad prompt", err)
        self.assertEqual(cx.nano_used(), 0)

    def test_image_daily_budget(self):
        self.nano()
        f = cx.nano_state_file()
        f.parent.mkdir(parents=True)
        f.write_text('{"count": 99}')
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--n", "2", "--out", str(self.d / "o"))
        self.assertEqual(rc, 76)
        self.assertIn("1 left", err)
        self.assertEqual(FakeNano.requests, [])

    def test_image_envelope_quota_on_200(self):
        self.nano()
        FakeNano.mode = "envelope"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 76)
        self.assertEqual(cx.nano_used(), 0)

    def test_image_redacts_key(self):
        self.nano()
        FakeNano.mode = "leak"
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertNotIn("test-key", out + err)
        self.assertIn("<redacted>", err)

    def test_image_short_batch_fails_but_keeps_images(self):
        self.nano()
        FakeNano.mode = "short"
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--n", "3", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("incomplete batch", err)
        self.assertIn("qwen-image-1.png", out)
        self.assertEqual(cx.nano_used(), 1)

    def test_image_bad_size(self):
        self.nano()
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--size", "0x512", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("positive", err)
        self.assertEqual(FakeNano.requests, [])

    def test_limits_json_has_nanogpt(self):
        self.session(12.5, 40)
        rc, out, _ = self.run_cx("limits", "--json")
        j = json.loads(out)
        self.assertEqual(j["nanogpt"]["cap"], 100)
        self.assertEqual(j["nanogpt"]["used"], 0)
        self.assertEqual(j["five_hour"]["used_percent"], 12.5)

    def test_nano_reservation_is_exclusive(self):
        f = self.d / "state" / "nano" / "x.json"
        res = []
        ts = [threading.Thread(target=lambda: res.append(cx.nano_adjust(f, 1, 5)[0])) for _ in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sum(res), 5)
        cx.nano_adjust(f, -2)
        self.assertEqual(cx.nano_used(f), 3)

    def test_asset_fallback_failure_still_queues(self):
        self.session(10, 99)
        b = self.manual_brief()
        os.environ["NANOGPT_API_KEY"] = "k"
        orig_open = urllib.request.OpenerDirector.open

        def boom(*a, **k):
            raise urllib.error.URLError("connection refused")
        urllib.request.OpenerDirector.open = boom
        self.addCleanup(lambda: setattr(urllib.request.OpenerDirector, "open", orig_open))
        rc, out, _ = self.run_cx("asset", str(self.wt), str(b), "--base", "HEAD", "--out", str(self.d / "o"))
        self.assertEqual(rc, 75)
        self.assertTrue((self.d / "o" / "QUEUED").is_file())
        self.assertIn("fallback failed", out)
        orig = cx.nano_generate
        cx.nano_generate = lambda *a, **k: 1 / 0
        self.addCleanup(lambda: setattr(cx, "nano_generate", orig))
        rc, out, _ = self.run_cx("asset", str(self.wt), str(b), "--base", "HEAD", "--out", str(self.d / "o2"))
        self.assertEqual(rc, 75)
        self.assertTrue((self.d / "o2" / "QUEUED").is_file())
        self.assertIn("skipped (ZeroDivisionError)", out)

    def test_image_malformed_key(self):
        self.nano()
        os.environ["NANOGPT_API_KEY"] = "bad key\x01"
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("malformed", err)
        self.assertNotIn("bad key", out + err)
        self.assertEqual(FakeNano.requests, [])

    def test_image_request_exception_is_local_message(self):
        self.nano()
        os.environ["NANOGPT_API_KEY"] = "k\u00e9y"  # not latin-1 safe in a header on some paths
        orig = urllib.request.OpenerDirector.open

        def boom(*a, **k):
            raise ValueError("bad header test-key")
        urllib.request.OpenerDirector.open = boom
        self.addCleanup(lambda: setattr(urllib.request.OpenerDirector, "open", orig))
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("request failed (ValueError)", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(cx.nano_used(), 0)

    def test_image_invalid_response_shape(self):
        self.nano()
        FakeNano.mode = "shape"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("invalid response", err)
        self.assertIn("outcome unknown; counted 1", err)
        self.assertEqual(cx.nano_used(), 1)

    def test_image_unreadable_body_and_timeout_keep_charge(self):
        self.nano()
        FakeNano.mode = "garbage"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--n", "2", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertEqual(cx.nano_used(), 2)
        orig = urllib.request.OpenerDirector.open

        def slow(*a, **k):
            raise socket.timeout("timed out")
        urllib.request.OpenerDirector.open = slow
        self.addCleanup(lambda: setattr(urllib.request.OpenerDirector, "open", orig))
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o2"))
        self.assertEqual(rc, 1)
        self.assertIn("outcome unknown", err)
        self.assertEqual(cx.nano_used(), 3)

    def test_image_out_lock_busy(self):
        self.nano()
        import fcntl
        out = self.d / "o"
        out.mkdir()
        with open(out / ".cx-image.lock", "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(out))
        self.assertEqual(rc, 1)
        self.assertIn("another cx image is using this --out", err)
        self.assertEqual(FakeNano.requests, [])

    def test_decode_structural(self):
        enc = lambda b: {"b64_json": base64.b64encode(b).decode()}
        png = tiny_png()
        self.assertEqual(cx.nano_decode(enc(png + b"x"))[0], "")  # no closing IEND
        self.assertEqual(cx.nano_decode(enc(png[:-12]))[0], "")
        webp = b"RIFF" + (4 + 8 + 10 - 0).to_bytes(4, "little") + b"WEBPVP8X" + (10).to_bytes(4, "little") \
            + b"\0\0\0\0" + (99).to_bytes(3, "little") + (49).to_bytes(3, "little")
        self.assertEqual(cx.nano_decode(enc(webp))[0], "webp")
        self.assertEqual(cx.nano_decode(enc(webp + b"\0"))[0], "")  # RIFF size field wrong

    def test_save_converts_with_magick_or_keeps_native(self):
        import shutil as sh
        magick = sh.which("magick")
        if not magick:
            self.skipTest("no magick")
        src = self.d / "s.png"
        src.write_bytes(tiny_png(8, 4))
        jpg = subprocess.run([magick, str(src), "jpg:-"], capture_output=True).stdout
        gen = self.d / "g"
        gen.mkdir()
        ext, raw = cx.nano_decode({"b64_json": base64.b64encode(jpg).decode()})
        self.assertEqual(ext, "jpg")
        f = cx.nano_save(gen, "m", 1, ext, raw, magick)
        self.assertEqual((f.name, cx.image_size(f)), ("m-1.png", (8, 4)))
        self.assertEqual(sorted(p.name for p in gen.iterdir()), ["m-1.png"])
        self.assertIsNone(cx.nano_save(gen, "m", 3, ext, b"junk", magick))

    def test_image_no_magick_makes_jpeg_unusable(self):
        import shutil as sh
        magick = sh.which("magick")
        if not magick:
            self.skipTest("no magick")
        self.nano()
        src = self.d / "s.png"
        src.write_bytes(tiny_png(8, 4))
        FakeNano.jpg = subprocess.run([magick, str(src), "jpg:-"], capture_output=True).stdout
        FakeNano.mode = "jpeg"
        orig = cx.shutil.which
        cx.shutil.which = lambda n: None
        self.addCleanup(lambda: setattr(cx.shutil, "which", orig))
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("ImageMagick needed to convert jpg to PNG", err)
        self.assertEqual(out.strip(), "")
        self.assertEqual(cx.nano_used(), 1)

    def test_image_redacts_before_truncating_and_hides_nonjson(self):
        self.nano()
        FakeNano.mode = "longleak"
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertNotIn("test-ke", out + err)
        FakeNano.mode = "garbage"
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o2"))
        self.assertIn("non-JSON body (17 bytes)", err)
        self.assertNotIn("oops", err)

    def test_http_429_without_readable_body_and_quota_on_nonjson_200(self):
        self.nano()
        FakeNano.mode = "429"
        class Bad(urllib.error.HTTPError):
            def read(self, *a):
                raise OSError("reset")
        orig = urllib.request.OpenerDirector.open

        def boom(*a, **k):
            raise Bad("u", 429, "x", {}, io.BytesIO(b""))
        urllib.request.OpenerDirector.open = boom
        rc, _, _ = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 76)
        self.assertEqual(cx.nano_used(), 0)
        urllib.request.OpenerDirector.open = orig
        FakeNano.mode = "quotatext"
        rc, _, _ = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o2"))
        self.assertEqual(rc, 76)
        self.assertEqual(cx.nano_used(), 0)

    def test_interrupt_after_send_keeps_charge(self):
        self.nano()
        orig = urllib.request.OpenerDirector.open

        def ctrlc(*a, **k):
            raise KeyboardInterrupt
        urllib.request.OpenerDirector.open = ctrlc
        self.addCleanup(lambda: setattr(urllib.request.OpenerDirector, "open", orig))
        with self.assertRaises(KeyboardInterrupt):
            self.run_cx("image", str(self.manual_brief()), "--n", "2", "--out", str(self.d / "o"))
        self.assertEqual(cx.nano_used(), 2)

    def test_asset_interrupt_in_fallback_still_queues(self):
        self.session(10, 99)
        orig = cx.nano_generate

        def ctrlc(*a, **k):
            raise KeyboardInterrupt
        cx.nano_generate = ctrlc
        self.addCleanup(lambda: setattr(cx, "nano_generate", orig))
        with self.assertRaises(KeyboardInterrupt):
            self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "HEAD", "--out", str(self.d / "o"))
        self.assertTrue((self.d / "o" / "QUEUED").is_file())

    def test_manual_prompt_ends_at_any_heading_or_rule(self):
        for tail in ("### Notes\nsecret", "# Title\nsecret", "---\nsecret", "## Method\nsecret"):
            got = cx.manual_prompt("## Prompt for manual generation\nA fox #ff0000.\n\n" + tail)
            self.assertEqual(got, "A fox #ff0000.", tail)

    def test_counter_unreadable_refuses(self):
        self.nano()
        f = cx.nano_state_file()
        f.parent.mkdir(parents=True)
        for i, bad in enumerate(("garbage", '{"count": -3}', '{"count": "5"}', "[]", '{"count": true}')):
            f.write_text(bad)
            rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / ("o%d" % i)))
            self.assertEqual(rc, 1, bad)
            self.assertIn("usage counter unreadable: " + f.name, err)
        self.assertEqual(FakeNano.requests, [])
        f.unlink()
        self.assertEqual(cx.nano_count(f), 0)

    def test_quota_in_long_body_beyond_display_cut(self):
        self.nano()
        FakeNano.mode = "longquota"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 76)
        self.assertEqual(cx.nano_used(), 0)

    def test_png_needs_idat_and_sane_lengths(self):
        enc = lambda b: {"b64_json": base64.b64encode(b).decode()}
        png = tiny_png()
        self.assertEqual(cx.nano_decode(enc(png))[0], "png")
        ihdr_end = 8 + 12 + 13
        no_idat = png[:ihdr_end] + png[-12:]
        self.assertEqual(cx.nano_decode(enc(no_idat))[0], "")
        liar = png[:ihdr_end] + (10 ** 6).to_bytes(4, "big") + png[ihdr_end + 4:]
        self.assertEqual(cx.nano_decode(enc(liar))[0], "")

    def test_asset_bad_base_sends_nothing(self):
        self.nano()
        self.session(10, 99)
        rc, _, err = self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "nosuchref",
                                 "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertEqual(FakeNano.requests, [])
        self.assertFalse((self.d / "o" / "QUEUED").exists())

    def test_decode_rejects_truncated_and_keeps_format(self):
        enc = lambda b: {"b64_json": base64.b64encode(b).decode()}
        self.assertEqual(cx.nano_decode(enc(tiny_png()))[0], "png")
        self.assertEqual(cx.nano_decode(enc(tiny_png()[:20])), ("", b""))
        self.assertEqual(cx.nano_decode(enc(b"\xff\xd8\xff\xe0\x00\x02"))[0], "")
        self.assertEqual(cx.nano_decode("x"), ("", b""))

    def test_image_refuses_redirect(self):
        self.nano()
        FakeNano.mode = "redirect"
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("HTTP 302", err)
        self.assertEqual(len(FakeNano.requests), 1)
        self.assertEqual(cx.nano_used(), 0)

    def test_image_unusable_payload_is_charged_not_listed(self):
        self.nano()
        FakeNano.mode = "junk"
        rc, out, err = self.run_cx("image", str(self.manual_brief()), "--n", "2", "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("not a usable image", err)
        self.assertIn("qwen-image-1.png", out)
        self.assertEqual(len(list((self.d / "o" / "generated").iterdir())), 1)
        self.assertEqual(cx.nano_used(), 2)

    def test_image_refuses_populated_out(self):
        self.nano()
        out = self.d / "o"
        self.assertEqual(self.run_cx("image", str(self.manual_brief()), "--out", str(out))[0], 0)
        rc, _, err = self.run_cx("image", str(self.manual_brief()), "--out", str(out))
        self.assertEqual(rc, 1)
        self.assertIn("empty --out", err)
        self.assertEqual(len(FakeNano.requests), 1)

    def test_make_out_default_is_unique(self):
        a = cx.make_out("image", "b", None)
        b = cx.make_out("image", "b", None)
        self.assertNotEqual(a, b)

    def test_image_needs_section(self):
        self.nano()
        rc, _, err = self.run_cx("image", str(self.manual_brief(False)), "--out", str(self.d / "o"))
        self.assertEqual(rc, 1)
        self.assertIn("Prompt for manual generation", err)

    def test_asset_on_codex_limit_generates_via_nano(self):
        self.nano()
        self.session(10, 99)
        rc, out, _ = self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "HEAD",
                                 "--out", str(self.d / "o"))
        self.assertEqual(rc, 75)
        self.assertEqual(len(list((self.d / "o" / "generated").glob("*.png"))), 2)
        self.assertIn("generated via NanoGPT", out)
        self.assertTrue((self.d / "o" / "QUEUED").is_file())

    def test_asset_no_nano(self):
        self.nano()
        self.session(10, 99)
        rc, _, _ = self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "HEAD",
                               "--no-nano", "--out", str(self.d / "o"))
        self.assertEqual(rc, 75)
        self.assertEqual(FakeNano.requests, [])
        self.assertFalse((self.d / "o" / "generated").exists())

    def fake_remote(self):
        for name, body in (("fakessh", FAKE_SSH), ("fakeadb", FAKE_ADB)):
            f = self.d / name
            f.write_text(body)
            f.chmod(f.stat().st_mode | stat.S_IEXEC)
            os.environ["CX_" + name[4:].upper()] = str(f)
        roots = {}
        for n in ("a", "b", "c"):
            (self.d / n).mkdir()
            roots[n] = self.d / n
        os.environ["CX_IMAGE_SOURCES"] = json.dumps({
            "laptop": {"kind": "ssh", "host": "h", "dirs": [[str(roots["a"]), 1]]},
            "desktop": {"kind": "ssh", "host": "FAIL", "dirs": [[str(roots["b"]), 1]]},
            "pong": {"kind": "adb", "serial": "s", "dirs": [[str(roots["c"]), 2]]}})
        return roots

    def put(self, path, age, data=b"\x89PNG\r\n\x1a\n" + bytes(8) + (3).to_bytes(4, "big") + (2).to_bytes(4, "big")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        t = time.time() - age
        os.utime(path, (t, t))

    def test_collect_filters_sorts_and_skips(self):
        roots = self.fake_remote()
        a, c = roots["a"], roots["c"]
        self.put(a / "new1.png", 100)
        self.put(a / "old.png", 5000)
        self.put(a / "notes.txt", 10)
        self.put(a / ".hidden.png", 10)
        self.put(a / "page_files" / "x.png", 10)
        self.put(a / "Screenshots" / "shot.png", 10)
        self.put(c / "Sub" / "newest.png", 20)
        self.put(c / ".thumbnails" / "t.png", 10)
        out = self.d / "o"
        out.mkdir()
        since = str(int(time.time()) - 600)
        rc, so, err = self.run_cx("collect", str(out), "--since", since, "--count", "5")
        self.assertEqual(rc, 0, err)
        lines = [l for l in so.splitlines() if "\t" in l]
        self.assertEqual([l.split("\t")[0] for l in lines], ["pong", "laptop"])
        self.assertIn("3x2", lines[0])
        self.assertIn("source desktop: could not scan", so)
        self.assertEqual(sorted(p.name for p in (out / "collected").iterdir()),
                         ["laptop-new1.png", "pong-newest.png"])
        rc, so, _ = self.run_cx("collect", str(out), "--since", since)  # count 1
        self.assertEqual([l.split("\t")[0] for l in so.splitlines() if "\t" in l], ["pong"])

    def test_collect_none_and_default_cutoff(self):
        roots = self.fake_remote()
        out = self.d / "o"
        rc, _, _ = self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "HEAD",
                               "--manual", "--out", str(out))
        self.assertEqual(rc, 0)
        self.put(roots["a"] / "before.png", 3600)
        self.put(roots["a"] / "justbefore.png", 30)
        rc, so, _ = self.run_cx("collect", str(out), "--from", "laptop")
        self.assertEqual(rc, 1)
        self.assertIn("no new image yet on laptop", so)
        self.put(roots["a"] / "after.png", -2)
        rc, so, _ = self.run_cx("collect", str(out), "--from", "laptop")
        self.assertEqual(rc, 0)
        self.assertIn("after.png", so)
        self.assertNotIn("before.png", so)
        self.assertNotIn("justbefore.png", so)

    def test_verdict_of_codex_json_review(self):
        self.assertEqual(cx.verdict_of(HERE / "fixtures" / "codex-review-p2.json"), "merge")
        j = self.d / "r.json"

        def put(findings, overall=None):
            data = {"findings": findings}
            if overall:
                data["overall_correctness"] = overall
            j.write_text(json.dumps(data))
            return cx.verdict_of(j)
        self.assertEqual(put([{"title": "[P2] x", "priority": 2}, {"title": "[P1] y", "priority": 1}],
                             "patch is correct"), "fix-first")
        self.assertEqual(put([{"title": "[P0] x", "priority": 0}]), "fix-first")
        self.assertEqual(put([{"title": "x"}]), "fix-first")
        self.assertEqual(put([{"title": "x", "priority": "2"}]), "fix-first")
        self.assertEqual(put([{"priority": 3}], "patch is incorrect"), "merge")
        self.assertEqual(put([], "patch is correct"), "merge")
        self.assertEqual(put([], "patch is incorrect"), "fix-first")
        self.assertEqual(put([], "unsure"), "")
        j.write_text("VERDICT: merge\n" + json.dumps({"findings": [{"priority": 1}]}))
        self.assertEqual(cx.verdict_of(j), "merge")

    def test_verdict_of_malformed_json_review(self):
        j = self.d / "m.json"

        def put(data):
            j.write_text(json.dumps(data))
            return cx.verdict_of(j)
        self.assertEqual(put({"findings": [{"priority": 4}]}), "fix-first")
        self.assertEqual(put({"findings": [{"priority": -1}]}), "fix-first")
        self.assertEqual(put({"findings": [{"priority": True}]}), "fix-first")
        self.assertEqual(put({"findings": [{"priority": 2.0, "title": "x"}]}), "fix-first")
        self.assertEqual(put({"findings": [{"priority": "3"}]}), "fix-first")
        self.assertEqual(put({"findings": "none", "overall_correctness": "patch is correct"}), "")
        self.assertEqual(put({"findings": None, "overall_correctness": "patch is correct"}), "")
        self.assertEqual(put({"findings": {}, "overall_correctness": "patch is correct"}), "")

    def test_verdict_of_ignores_fenced_priority_examples(self):
        f = self.d / "fenced.md"
        f.write_text("Fix before merging: x\n\nExample format:\n```\n- [P2] nit - a.py:1-1\n```\n")
        self.assertEqual(cx.verdict_of(f), "fix-first")
        f.write_text("Summary.\n~~~\nNo issues found.\n- [P1] x\n~~~\n- [P3] nit - b.py:2-2\n")
        self.assertEqual(cx.verdict_of(f), "merge")
        f.write_text("```\n- [P1] x\n```\n- [P2] nit - b.py:2-2\n")
        self.assertEqual(cx.verdict_of(f), "merge")

    def test_verdict_of_mixed_fence_markers(self):
        f = self.d / "mixed.md"
        f.write_text("Summary.\n````\n~~~\n- [P2] example\n```\n- [P2] still inside\n````\n- [P1] real - a.py:1-1\n")
        self.assertEqual(cx.verdict_of(f), "fix-first")
        f.write_text("Summary.\n```\n~~~\n- [P1] example\n~~~\n```\n- [P2] real - a.py:1-1\n")
        self.assertEqual(cx.verdict_of(f), "merge")

    def test_verdict_of_low_priority_markdown_without_heading(self):
        low = self.d / "nohead.md"
        low.write_text("Fix before merging: x\n\n- [P2] nit - a.py:1-1\n  x\n- [P3] nit - b.py:2-2\n")
        self.assertEqual(cx.verdict_of(low), "merge")
        low.write_text("Notes\n\n* [P3] nit - b.py:2-2\n")
        self.assertEqual(cx.verdict_of(low), "merge")
        low.write_text("- [P1] bad - a.py:1-1\n- [P2] nit - b.py:2-2\n")
        self.assertEqual(cx.verdict_of(low), "fix-first")

    def test_verdict_of_codex_builtin_review(self):
        self.assertEqual(cx.verdict_of(HERE / "fixtures" / "codex-review-p1.md"), "fix-first")
        low = self.d / "low.md"
        low.write_text("No issues found.\n")
        self.assertEqual(cx.verdict_of(low), "merge")
        low.write_text("Some free text about the diff.\nNothing else.\n")
        self.assertEqual(cx.verdict_of(low), "")
        low.write_text("Looks fine.\n\nFull review comments:\n\n- [P2] nit - a.py:1-1\n  x\n- [P3] nit - b.py:2-2\n")
        self.assertEqual(cx.verdict_of(low), "merge")
        low.write_text("Fix before merging: x\n")
        self.assertEqual(cx.verdict_of(low), "fix-first")
        # P2/P3-only findings mean merge even under a "Fix before merging" summary.
        low.write_text("Fix before merging: x\n\nFull review comments:\n\n- [P2] nit - a.py:1-1\n  x\n")
        self.assertEqual(cx.verdict_of(low), "merge")
        low.write_text("intro\nVERDICT: reject\n- [P2] x\n")
        self.assertEqual(cx.verdict_of(low), "reject")
        low.write_text("")
        self.assertEqual(cx.verdict_of(low), "")
        self.assertEqual(cx.verdict_of(self.d / "missing.md"), "")
        # Ambiguous reports approve nothing.
        low.write_text("I did not find any way to verify correctness.\n")
        self.assertEqual(cx.verdict_of(low), "")
        low.write_text("Summary.\n\nFull review comments:\n\n(none listed)\n")
        self.assertEqual(cx.verdict_of(low), "")
        low.write_text("The patch looks correct.\n")
        self.assertEqual(cx.verdict_of(low), "merge")

    def test_collect_cutoff_exact_dirs_and_names(self):
        roots = self.fake_remote()
        os.environ["CX_IMAGE_SOURCES"] = json.dumps({
            "pong": {"kind": "adb", "serial": "s", "dirs": [
                [str(roots["c"] / "nodir"), 2], [str(roots["c"] / "P"), 2]]}})
        self.put(roots["c"] / "P" / "x" / "i.png", 30)
        self.put(roots["c"] / "P" / "y" / "i.png", 20)
        self.put(roots["c"] / "P" / "old.png", 130)
        out = self.d / "o"
        out.mkdir()
        rc, so, _ = self.run_cx("collect", str(out), "--since", str(int(time.time()) - 100), "--count", "5")
        self.assertEqual(rc, 0)
        self.assertIn("could not scan", so)
        self.assertNotIn("old.png", so)
        self.assertEqual(sorted(p.name for p in (out / "collected").iterdir()), ["pong-i-2.png", "pong-i.png"])

    def test_collect_resolves_pong_with_ad(self):
        roots = self.fake_remote()
        ad = self.d / "fakead"
        ad.write_text("#!/bin/sh\n[ \"$1 $2 $3\" = '-s pong serial' ] && echo 10.0.0.5:5555\n")
        ad.chmod(0o755)
        os.environ["CX_AD"] = str(ad)
        os.environ["CX_IMAGE_SOURCES"] = json.dumps({
            "pong": {"kind": "adb", "target": "pong", "dirs": [[str(roots["c"]), 1]]}})
        self.put(roots["c"] / "a.png", 5)
        out = self.d / "o"
        out.mkdir()
        rc, so, _ = self.run_cx("collect", str(out), "--since", str(int(time.time()) - 100))
        self.assertEqual(rc, 0, so)
        self.assertIn("pong\t", so)

    def test_collect_copy_failure_exits_1(self):
        roots = self.fake_remote()
        os.environ["CX_IMAGE_SOURCES"] = json.dumps({
            "pong": {"kind": "adb", "serial": "s", "dirs": [[str(roots["c"]), 1]]}})
        self.put(roots["c"] / "a.png", 5)
        (self.d / "fakeadb").write_text(FAKE_ADB.replace('cp "$2" "$3"', "exit 1"))
        out = self.d / "o"
        out.mkdir()
        rc, so, _ = self.run_cx("collect", str(out), "--since", str(int(time.time()) - 100))
        self.assertEqual(rc, 1)

    def test_manual_prints_quoted_out(self):
        rc, out, _ = self.run_cx("asset", str(self.wt), str(self.manual_brief()), "--base", "HEAD",
                                 "--manual", "--out", str(self.d / "o p"))
        self.assertIn("cx collect '%s'" % (self.d / "o p"), out)

    def test_collect_count_counts_copies_and_keeps_old_files(self):
        roots = self.fake_remote()
        os.environ["CX_IMAGE_SOURCES"] = json.dumps({
            "pong": {"kind": "adb", "serial": "s", "dirs": [[str(roots["c"]), 3]]}})
        self.put(roots["c"] / "a.png", 5)
        self.put(roots["c"] / "d1" / "d2" / "b.png", 10)
        out = self.d / "o"
        (out / "collected").mkdir(parents=True)
        (out / "collected" / "pong-a.png").write_text("earlier")
        (self.d / "fakeadb").write_text(FAKE_ADB.replace('pull) cp', 'pull) case "$2" in *a.png) exit 1;; esac; cp'))
        rc, so, _ = self.run_cx("collect", str(out), "--since", str(int(time.time()) - 100))
        self.assertEqual(rc, 0, so)
        self.assertIn("b.png", so)
        self.assertEqual((out / "collected" / "pong-a.png").read_text(), "earlier")
        (self.d / "fakeadb").write_text(FAKE_ADB)
        rc, so, _ = self.run_cx("collect", str(out), "--since", str(int(time.time()) - 100))
        self.assertTrue((out / "collected" / "pong-a-2.png").exists())

    def test_collect_skips_file_changed_since_listing(self):
        roots = self.fake_remote()
        src = {"kind": "ssh", "host": "h", "dirs": [[str(roots["a"]), 1]]}
        f = roots["a"] / "x.png"
        self.put(f, 5)
        dest = self.d / "x.out"
        with self.assertRaises(OSError):
            cx.fetch(src, str(f), dest, int(time.time()) + 100)
        cx.fetch(src, str(f), dest, int(time.time()) - 100)
        self.assertTrue(dest.exists())

    def test_scan_error_carries_no_stderr(self):
        roots = self.fake_remote()
        found, errs = cx.list_source({"kind": "ssh", "host": "h", "dirs": [[str(roots["a"] / "nope"), 1]]}, 0)
        self.assertEqual(errs, [str(roots["a"] / "nope")])

    def test_image_size(self):
        png = self.d / "t.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(8) + (640).to_bytes(4, "big") + (480).to_bytes(4, "big"))
        self.assertEqual(cx.image_size(png), (640, 480))
        jpg = self.d / "t.jpg"
        jpg.write_bytes(b"\xff\xd8\xff\xe0\x00\x04ab" + b"\xff\xc0\x00\x0b\x08" + (300).to_bytes(2, "big")
                        + (400).to_bytes(2, "big") + b"\x01\x01\x11\x00")
        self.assertEqual(cx.image_size(jpg), (400, 300))
        webp = self.d / "t.webp"
        webp.write_bytes(b"RIFF" + bytes(4) + b"WEBPVP8X" + bytes(4) + bytes(4)
                         + (99).to_bytes(3, "little") + (49).to_bytes(3, "little"))
        self.assertEqual(cx.image_size(webp), (100, 50))
        junk = self.d / "j.png"
        junk.write_bytes(b"nope")
        self.assertIsNone(cx.image_size(junk))


if __name__ == "__main__":
    unittest.main()

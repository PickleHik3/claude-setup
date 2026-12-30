#!/usr/bin/env python3
"""Tests for bin/leftovers, with a fake gh that keeps the issue in a file; GitHub is never asked."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "leftovers"
GH = """#!/usr/bin/env python3
import json, os, sys, time
store = os.environ["FAKE_ISSUE"]
if sys.argv[2] == "view":
    body = open(store).read()
    time.sleep(0.05)
    print(json.dumps({"title": "Small leftovers", "url": "https://x/7",
                      "state": os.environ.get("FAKE_STATE", "OPEN"), "body": body}))
else:
    body = sys.stdin.read()
    time.sleep(0.05)
    open(store, "w").write(body + os.environ.get("FAKE_AFTER", ""))
    open(store + ".edits", "a").write("x")
"""
BODY = """What small work left behind.

Related: #522.

## App drawer

- [ ] **Opens again by itself.** Seen twice:

  ```
  a log line
  ```

- [x] **Letters are cut.** Fixed.

## Dock

- [x] **Only item here.** Fixed.

## Kept for later

<details>
<summary><b>Rare or edge cases</b> (2)</summary>

- [ ] **Dock:** a second button takes its place.
- [x] **Dock:** gone.

</details>
"""


class Leftovers(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        (self.d / "bin").mkdir()
        (self.d / "bin/gh").write_text(GH)
        (self.d / "bin/gh").chmod(0o755)
        self.issue = self.d / "issue"
        self.issue.write_text(BODY)
        self.repo = self.d / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "claude.leftoversIssue", "7"], check=True)
        self.env = dict(os.environ, PATH="%s:%s" % (self.d / "bin", os.environ["PATH"]),
                        FAKE_ISSUE=str(self.issue), XDG_STATE_HOME=str(self.d / "state"),
                        CLAUDE_CODE_SESSION_ID="me")

    def start(self, *args, add=None, **env):
        p = subprocess.Popen([str(TOOL), *args] + (["--add", "-"] if add is not None else []), cwd=self.repo,
                             env=dict(self.env, **env), text=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p.stdin.write(json.dumps(add) if add is not None else "")
        p.stdin.close()
        return p

    def go(self, *args, fails=False, **kw):
        p = self.start(*args, **kw)
        out, err = p.stdout.read(), p.stderr.read()
        p.stdout.close(), p.stderr.close()
        self.assertEqual(p.wait() != 0, fails, out + err)
        return out + err

    def new(self, area="Dock", kind="normal", text="**New.** Shows."):
        return [{"area": area, "kind": kind, "text": text}]

    def edits(self):
        f = Path(str(self.issue) + ".edits")
        return len(f.read_text()) if f.exists() else 0

    def test_places_each_kind_and_clears_ticked(self):
        self.go("update", add=self.new("App  Drawer", text="**A.** One.") + self.new("Dictation", text="**B.** Two.")
                + self.new("Dock", "rare", "third.") + self.new("Dock", "code", "no test."))
        self.assertEqual(self.issue.read_text(), """What small work left behind.

Related: #522.

## App drawer

- [ ] **Opens again by itself.** Seen twice:

  ```
  a log line
  ```
- [ ] **A.** One.

## Dictation

- [ ] **B.** Two.

## Kept for later

<details>
<summary><b>Rare or edge cases</b> (2)</summary>

- [ ] **Dock:** a second button takes its place.
- [ ] **Dock:** third.

</details>

<details>
<summary><b>Code and missing tests</b> (1)</summary>

- [ ] **Dock:** no test.

</details>
""")
        self.assertEqual(self.edits(), 1)

    def test_starts_an_empty_issue(self):
        self.issue.write_text("")
        self.go("update", add=self.new(kind="rare", text="x y.") + self.new(text="**N.** z\nmore"))
        body = self.issue.read_text()
        self.assertLess(body.index("## Dock"), body.index("## Kept for later"))
        self.assertIn("- [ ] **N.** z\n  more\n", body)
        self.assertIn("(1)</summary>\n\n- [ ] **Dock:** x y.\n\n</details>", body)

    def test_same_item_twice_is_one(self):
        self.go("update", add=self.new())
        self.assertIn("already listed", self.go("update", add=self.new(text="**new** shows")))
        self.assertEqual(self.issue.read_text().count("New."), 1)
        self.assertEqual(self.edits(), 1)

    def test_done_removes_the_whole_item(self):
        self.go("update", "--done", "opens again by ITSELF")
        self.assertNotIn("a log line", self.issue.read_text())
        self.assertNotIn("## App drawer", self.issue.read_text())

    def test_done_must_name_one_item(self):
        for words in ("nowhere", "a", "Letters are cut"):
            self.assertIn("not in one", self.go("update", "--done", words, fails=True))
        self.assertEqual(self.issue.read_text(), BODY)

    def test_private_text_bad_kind_and_missing_field_are_refused(self):
        for bad in (self.new(text="see /home/me/x"), self.new(text="at 100.64.0.1"), self.new(text="a@b.co"),
                    self.new(kind="big"), [{"area": "Dock", "text": "x"}], {"area": "Dock"}, ["x"]):
            self.go("update", add=bad, fails=True)
        self.assertEqual(self.edits(), 0)

    def test_dry_run_writes_nothing(self):
        self.assertIn("**New.**", self.go("update", "--dry-run", add=self.new()))
        self.assertEqual(self.issue.read_text(), BODY)

    def test_sessions_at_once_lose_nothing(self):
        runs = [self.start("update", add=self.new(text="**Item %d.** x" % n)) for n in range(6)]
        for p in runs:
            err = p.stderr.read()
            p.stdout.close(), p.stderr.close()
            self.assertEqual(p.wait(), 0, err)
        self.assertEqual([n for n in range(6) if "Item %d." % n not in self.issue.read_text()], [])

    def test_a_write_that_did_not_hold_fails(self):
        self.assertIn("changed under", self.go("update", add=self.new(), FAKE_AFTER="other", fails=True))

    def test_closed_or_unnamed_issue(self):
        self.assertIn("is closed", self.go("show", FAKE_STATE="CLOSED", fails=True))
        subprocess.run(["git", "-C", str(self.repo), "config", "--unset", "claude.leftoversIssue"], check=True)
        self.assertIn("claude.leftoversIssue", self.go("show", fails=True))

    def test_reviews_are_this_sessions(self):
        s = self.d / "state/cx/stamps"
        s.mkdir(parents=True)
        for sha, who in (("a", "me"), ("b", "other")):
            (s / sha).write_text(json.dumps({"session": who, "copy": "/r/%s.md" % sha, "branch": "f",
                                             "time": "t", "verdict": "merge"}))
        (s / "c").write_text(json.dumps({"session": "me", "kind": "small", "branch": "f"}))
        self.assertEqual(self.go("reviews"), "f\tt\tmerge\t/r/a.md\n")


if __name__ == "__main__":
    unittest.main()

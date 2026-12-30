#!/usr/bin/env python3
"""Tests for bin/leftovers, with a fake gh that keeps the issue in a file; GitHub is never asked."""
import importlib.machinery
import importlib.util
import json
import os
import random
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "leftovers"
loader = importlib.machinery.SourceFileLoader("leftovers", str(TOOL))
leftovers = importlib.util.module_from_spec(importlib.util.spec_from_loader("leftovers", loader))
loader.exec_module(leftovers)
GH = """#!/usr/bin/env python3
import json, os, sys, time
store = os.environ["FAKE_ISSUE"]
if sys.argv[2] == "view":
    open(store + ".views", "a").write("x")
    if os.environ.get("FAKE_RACE") and len(open(store + ".views").read()) == 2:
        open(store, "a").write(os.environ["FAKE_RACE"])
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

- [ ] Dock: a second button takes its place.
- [x] Dock: gone.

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
                        FAKE_ISSUE=str(self.issue), HOME=str(self.d),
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

- [ ] Dock: a second button takes its place.
- [ ] Dock: third.

</details>

<details>
<summary><b>Code and missing tests</b> (1)</summary>

- [ ] Dock: no test.

</details>
""")
        self.assertEqual(self.edits(), 1)

    def test_starts_an_empty_issue(self):
        self.issue.write_text("")
        self.go("update", add=self.new(kind="rare", text="x y.") + self.new(text="**N.** z\nmore"))
        body = self.issue.read_text()
        self.assertLess(body.index("## Dock"), body.index("## Kept for later"))
        self.assertIn("- [ ] **N.** z\n  more\n", body)
        self.assertIn("(1)</summary>\n\n- [ ] Dock: x y.\n\n</details>", body)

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
        self.assertIn("not in one", self.go("update", "--done", "a", fails=True))
        self.assertEqual(self.issue.read_text(), BODY)

    def test_private_text_bad_kind_and_missing_field_are_refused(self):
        for bad in (self.new(text="see /home/me/x"), self.new(text="at 100.64.0.1"), self.new(text="a@b.co"),
                    self.new(kind="big"), [{"area": "Dock", "text": "x"}], {"area": "Dock"}, ["x"]):
            self.go("update", add=bad, fails=True)
        self.assertEqual(self.edits(), 0)
        self.go("update", add=self.new(text="`this@Pane.view`, kotlin@1.9, 127.0.0.1")[0])
        self.assertEqual(self.edits(), 1)

    def body_after(self, body, *args, **kw):
        self.issue.write_text(body)
        self.out = self.go("update", *args, **kw)
        return self.issue.read_text()

    def test_an_open_item_under_a_ticked_one_stays(self):
        body = "## Dock\n\n- [x] **Polish**\n  - [ ] shadow is cut\n  - [x] glass\n"
        self.assertEqual(self.body_after(body), body)
        self.assertIn("kept, ticked with an open item", self.out)
        self.assertIn("open items under it", self.go("update", "--done", "shadow is cut", fails=True))
        body = body.replace("- [x] **P", "- [ ] **P")
        self.issue.write_text(body)
        self.assertIn("open items under it", self.go("update", "--done", "glass", fails=True))
        self.assertEqual(self.issue.read_text(), body)

    def test_an_item_goes_with_its_unindented_lines(self):
        body = "## Dock\n\n- [ ] A.\n- [x] B is cut\nwhen the keyboard is open.\n\n  more\n- [ ] C.\n\nA remark.\n"
        self.assertEqual(self.body_after(body), "## Dock\n\n- [ ] A.\n- [ ] C.\n\nA remark.\n")

    def test_where_an_item_ends(self):
        for after in ("---", "* * *", " - B", " - [ ] B", "> quote", "### Sub", "<!-- note -->", '<img src="x">'):
            self.assertEqual(self.body_after("## Dock\n\n- [ ] A.\n- [x] gone\n%s\n" % after),
                             "## Dock\n\n- [ ] A.\n%s\n" % after)
        for own in ("#522 has it", "<kbd>K</kbd> too", "-- so"):
            self.assertEqual(self.body_after("- [ ] A.\n- [x] gone\n%s\n" % own), "- [ ] A.\n")
        self.assertEqual(self.body_after("- [x] Log:\n\n  ```\n  x\n  ```\nNote for the rest.\n"), "Note for the rest.\n")

    def test_code_blocks_of_every_shape(self):
        body = "````\n```\n- [x] example\n```\n````\n\n```one line```\n\n## Dock\n\n- [ ] A.\n"
        self.assertEqual(self.body_after(body + "- [x] gone\n", add=self.new(text="N.")), body + "- [ ] N.\n")
        self.issue.write_text("```\nopen\n")
        self.assertIn("never closed", self.go("update", add=self.new(), fails=True))

    def test_done_needs_words_and_words_beside_the_count_stay(self):
        for words in ("", "**"):
            self.assertIn("needs words", self.go("update", "--done", words, fails=True))
        body = self.body_after(BODY.replace("(2)</summary>", "(2), oldest first</summary>"))
        self.assertIn("<b>Rare or edge cases</b> (1), oldest first</summary>", body)

    def test_what_is_written_by_hand_stays(self):
        body = ("## Ideas\n\n## Log\n\n```\n## not a heading\n- [x] not an item\n\n\n\nend\n```\n\n\n\nTwo blanks above.\n\n"
                "## Dock\n\n<details>\n\nBy hand.\n\n</details>\n")
        self.assertEqual(self.body_after(body, add=self.new(text="N.")), body + "\n- [ ] N.\n")

    def test_same_words_in_another_area_are_another_item(self):
        body = self.body_after("", add=self.new("Dock", "code", "No test.") + self.new("Drawer", "code", "No test.")
                               + self.new("Dock", "normal", "No test."))
        self.assertIn("- [ ] Dock: No test.\n- [ ] Drawer: No test.\n\n</details>", body)
        self.assertEqual(body.count("No test."), 2)

    def test_a_fold_mended_by_hand(self):
        body = self.body_after(BODY.replace("</details>", "</details> \n\nEnd."), add=self.new(kind="rare", text="N."))
        self.assertIn("- [ ] Dock: N.\n\n</details> \n\nEnd.\n", body)
        self.issue.write_text(BODY.replace("</details>", ""))
        self.assertIn("no </details>", self.go("update", add=self.new(kind="rare"), fails=True))

    def test_done_that_is_gone_or_ticked_does_not_stop_the_rest(self):
        for words in ("nowhere", "Letters are cut"):
            self.assertIn("**New.**", self.body_after(BODY, "--done", words, add=self.new()))
            self.assertIn("no open item has: " + words, self.out)

    def test_random_issues_lose_only_what_is_ticked(self):
        parts = ["- [ ] keep", "- [ ] keep\n  keep\n\n  ```\n  keep\n  ```", "- [x] gone", "- [x] gone\ngone\n\n  gone",
                 "- [X] gone\n  - [x] gone\n\tgone", "- [x] keep\n  - [ ] keep", "## head", "### keep", "keep\nkeep",
                 "- keep\n  - [x] keep", "* [x] keep", "```\nkeep\n\n\n- [x] keep\n## keep\n```", "> - [x] keep",
                 "<details>\n<summary>keep</summary>\n\n- [ ] keep\n- [x] gone\n\n</details>"]
        for seed in range(3000):
            r, n = random.Random(seed), iter(range(10 ** 6))
            body = ""
            for part in r.choices(parts, k=r.randint(0, 12)):
                # Plain text on the line after an item is the item's; any other part starts something new.
                body += r.choice(("\n", "\n\n") if part != "keep\nkeep" else ("\n\n",)) + part
            body = re.sub(r"keep|gone|head", lambda m: "%s%d." % (m.group(), next(n)), body)
            add = [{"area": r.choice(("Dock", "Drawer")), "kind": r.choice(("normal", "rare", "code")), "text": "new%d" % k}
                   for k in range(r.randint(0, 4))]
            new, _ = leftovers.change(body, add, [])
            self.assertEqual(re.findall(r"keep\d+", new), re.findall(r"keep\d+", body), body)
            self.assertNotIn("gone", new, body)
            for head, under in re.findall(r"^## (head\d+\.)$(.*?)(?=^## head|\Z)", body, re.M | re.S):
                if "keep" in under or not under.strip():
                    self.assertIn(head, new, body)
            self.assertEqual([len(re.findall(r"\bnew%d\b" % k, new)) for k in range(len(add))], [1] * len(add), body)
            self.assertEqual(leftovers.change(new, add, [])[0], new, body)

    def test_an_edit_made_meanwhile_is_kept(self):
        body = self.body_after(BODY, add=self.new(), FAKE_RACE="\nBy hand.\n")
        self.assertIn("By hand.", body)
        self.assertIn("**New.**", body)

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
        self.assertIn("changed right after", self.go("update", add=self.new(), FAKE_AFTER="other", fails=True))

    def test_closed_or_unnamed_issue(self):
        self.assertIn("is closed", self.go("show", FAKE_STATE="CLOSED", fails=True))
        subprocess.run(["git", "-C", str(self.repo), "config", "--unset", "claude.leftoversIssue"], check=True)
        self.assertIn("claude.leftoversIssue", self.go("show", fails=True))

    def test_reviews_are_this_sessions(self):
        s = self.d / ".local/state/cx/stamps"
        s.mkdir(parents=True)
        for sha, who in (("a", "me"), ("b", "other")):
            (s / sha).write_text(json.dumps({"session": who, "copy": "/r/%s.md" % sha, "branch": "f",
                                             "time": "t", "verdict": "merge"}))
        (s / "c").write_text(json.dumps({"session": "me", "kind": "small", "branch": "f"}))
        self.assertEqual(self.go("reviews"), "f\tt\tmerge\t/r/a.md\n")


if __name__ == "__main__":
    unittest.main()

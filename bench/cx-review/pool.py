#!/usr/bin/env python3
"""pool.py CASE: pool every finding of every finished run of the case plus Codex's, anonymised.
Writes runs/CASE/pool.json (what the judge sees) and runs/CASE/pool-key.json (private: id -> source)."""
import glob, json, os, random, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SEV = {"P0": "blocker", "P1": "major", "P2": "minor", "P3": "minor"}
LINE = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?`?\[(blocker|major|minor)\]`?\s*(.*\S)\s*$", re.I)
LOC = re.compile(r"([\w./-]+\.\w+:\d+(?:-\d+)?)")
# Absolute paths name the reviewer (Codex cites its worktree, a bench clone names its config):
# cut them to repo-relative in locations and text alike, so the judge stays blind.
# Worktrees under .claude/worktrees, bench clones, and the repo or any directory beside it (sibling worktrees).
REPO = os.environ.get("BENCH_REPO", "")
WORK = os.path.abspath(os.path.expanduser(os.environ.get("BENCH_WORK", "~/.cache/cx-review-bench")))
ABS = re.compile("|".join([r"/\S*/(?:\.claude/worktrees|cx-review-bench)/[^/\s]+/",
                           re.escape(WORK) + r"/[^/\s]+/"] + (
    [re.escape(os.path.dirname(os.path.abspath(REPO))) + r"/[^/\s]+/"] if REPO else [])))


def rel(t):
    return ABS.sub("", t)


def parse_run(text):
    out = []
    for ln in text.splitlines():
        m = LINE.match(ln)
        if m:
            body = m.group(2)
            loc = LOC.search(body)
            out.append({"sev": m.group(1).lower(), "loc": loc.group(1) if loc else "", "text": body})
    return out


def main(case):
    cases = json.load(open(HERE + "/cases.json"))
    c = next(x for x in cases if x["id"] == case)
    base = HERE + "/runs/" + case
    items = []
    for f in c["codex_findings"]:
        txt = f["title"] + (" - " + f["body"] if f["body"] else "")
        items.append(("codex", {"sev": SEV[f["sev"]], "loc": rel(f["loc"]), "text": rel(txt)}))
    nruns = 0
    for d in sorted(glob.glob(base + "/*-r[0-9]*")):
        if not os.path.exists(d + "/status") or open(d + "/status").read().strip() != "ok":
            continue
        nruns += 1
        for f in parse_run(open(d + "/review.md").read()):
            f["loc"], f["text"] = rel(f["loc"]), rel(f["text"])
            items.append((os.path.basename(d), f))
    random.Random("pool:" + case).shuffle(items)
    pool, key = [], {}
    for i, (src, f) in enumerate(items, 1):
        fid = "F%03d" % i
        pool.append(dict(id=fid, **f))
        key[fid] = src
    json.dump({"case": case, "base": c["base"], "head": c["head"], "findings": pool},
              open(base + "/pool.json", "w"), indent=1)
    json.dump(key, open(base + "/pool-key.json", "w"), indent=1)
    print("%s: %d findings from %d runs + Codex" % (case, len(pool), nruns))


if __name__ == "__main__":
    main(sys.argv[1])

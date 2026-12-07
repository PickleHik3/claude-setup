#!/usr/bin/env python3
"""Pick benchmark cases from past Codex reviews (cx state) of worker branches of the repo in BENCH_REPO.
Writes cases.json: 5 largest fix-first reviews with a P0/P1 finding + 1 large merge review with none.
cases.json holds local paths and review text: it stays out of git. Only read-only git commands run."""
import glob, json, os, re, subprocess

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".local/state/cx")
REPO = os.environ.get("BENCH_REPO") or exit("set BENCH_REPO to the repo whose past reviews become cases")
# A review counts when its worktree path contains this (default: the repo's directory name, which also
# matches worktrees under it or beside it).
MATCH = os.environ.get("BENCH_MATCH") or os.path.basename(os.path.abspath(REPO))
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_LINES = int(os.environ.get("CASE_MAX_LINES", "6000"))
HEXRE = re.compile(r"[0-9a-f]{7,40}")


def g(*a):
    r = subprocess.run(["git", "-C", REPO] + list(a), capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def first_log(jsonl):
    """(base arg, [commit abbrevs printed by the first `git log --oneline BASE..HEAD`])"""
    for line in open(jsonl):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        it = e.get("item", {})
        if e.get("type") != "item.completed" or it.get("type") != "command_execution":
            continue
        m = re.search(r"git log --oneline (\S+?)\.\.HEAD", it.get("command", ""))
        if m:
            out = it.get("aggregated_output", "")
            return m.group(1), re.findall(r"^([0-9a-f]{7,12}) \S", out, re.M)
    return None, []


def find_base(arg, head, shas):
    if arg and HEXRE.fullmatch(arg):
        rc, full = g("rev-parse", "--verify", "--quiet", arg + "^{commit}")
        if rc == 0:
            return full
    # oldest printed commit (an ancestor of all other printed ones) -> its parent
    cands = []
    for s in shas:
        rc, full = g("rev-parse", "--verify", "--quiet", s + "^{commit}")
        if rc == 0 and g("merge-base", "--is-ancestor", full, head)[0] == 0:
            cands.append(full)
    for c in cands:
        if all(g("merge-base", "--is-ancestor", c, o)[0] == 0 for o in cands):
            rc, p = g("rev-parse", "--verify", "--quiet", c + "^")
            if rc == 0:
                return p
    if arg:
        rc, mb = g("merge-base", arg, head)
        if rc == 0 and mb != head:
            return mb
    return None


def parse_findings(text):
    out, cur = [], None
    for ln in text.splitlines():
        m = re.match(r"^- \[(P[0-3])\] (.+?)(?: [—-] (\S+:\d+(?:-\d+)?))?\s*$", ln)
        if m:
            cur = {"sev": m.group(1), "title": m.group(2), "loc": m.group(3) or "", "body": ""}
            out.append(cur)
        elif cur and ln.startswith("  "):
            cur["body"] += ln.strip() + " "
        elif ln.strip() == "":
            continue
        else:
            cur = None
    for f in out:
        f["body"] = f["body"].strip()
    return out


def stat(base, head):
    rc, o = g("diff", "--shortstat", base + "..." + head)
    m = lambda w: int((re.search(r"(\d+) " + w, o) or [0, 0])[1])
    return {"files": m("file"), "ins": m("insertion"), "del": m("deletion"),
            "lines": m("insertion") + m("deletion")}


def main():
    rows = []
    for sf in sorted(glob.glob(STATE + "/stamps/*")):
        head = os.path.basename(sf)
        try:
            d = json.load(open(sf))
        except ValueError:
            continue
        if d.get("kind") != "review" or MATCH not in d.get("worktree", ""):
            continue
        rep = d.get("report", "")
        if "/state/cx/review/" not in rep or not os.path.exists(rep):
            continue
        folder = os.path.dirname(rep)
        if not os.path.exists(folder + "/codex.jsonl") or g("cat-file", "-e", head + "^{commit}")[0] != 0:
            continue
        arg, shas = first_log(folder + "/codex.jsonl")
        base = find_base(arg, head, shas)
        if not base or g("cat-file", "-e", base + "^{commit}")[0] != 0:
            continue
        text = open(rep).read()
        fs = parse_findings(text)
        st = stat(base, head)
        if st["lines"] == 0:
            continue
        summ = next((l for l in text.splitlines() if l.strip()), "")
        rows.append({
            "id": "%s-%s" % (re.sub(r"[^A-Za-z0-9]+", "-", d.get("branch", "x")).strip("-")[:40], head[:7]),
            "base": base, "head": head, "branch": d.get("branch"), "base_arg": arg,
            "diff": st, "codex_verdict": d["verdict"], "codex_findings": fs,
            "codex_p01": sum(f["sev"] in ("P0", "P1") for f in fs), "codex_summary": summ,
            "brief": None, "source": folder})
    rows.sort(key=lambda r: -r["diff"]["lines"])
    seen, uniq = set(), []
    for r in rows:
        if r["head"] not in seen:
            seen.add(r["head"])
            uniq.append(r)
    # Over MAX_LINES a diff is not reviewable in the run cap (merged-in branches inflate it), and
    # re-reviews of one branch are near-identical: keep the largest eligible review per branch.
    elig = [r for r in uniq if r["diff"]["lines"] <= MAX_LINES]
    ob = set()
    one = []
    for r in elig:
        if r["branch"] not in ob:
            ob.add(r["branch"])
            one.append(r)
    ff = [r for r in one if r["codex_verdict"] == "fix-first" and r["codex_p01"] > 0]
    mg = [r for r in one if r["codex_verdict"] == "merge" and r["codex_p01"] == 0]
    chosen = ff[:5] + mg[:1]
    json.dump(chosen, open(HERE + "/cases.json", "w"), indent=2)

    def line(tag, r):
        print("%-6s %-48s %6d lines %3d files  codex %s P0/P1=%d total=%d" % (
            tag, r["id"], r["diff"]["lines"], r["diff"]["files"], r["codex_verdict"],
            r["codex_p01"], len(r["codex_findings"])))
    for r in chosen:
        line("PICK", r)
    for r in ff[5:10]:
        line("runner", r)
    for r in mg[1:4]:
        line("runner", r)
    print("eligible fix-first: %d, merge: %d (of %d reviews with a recoverable range)" % (len(ff), len(mg), len(uniq)))


main()

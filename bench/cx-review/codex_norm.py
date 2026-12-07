#!/usr/bin/env python3
"""codex_norm.py [RUN_DIR ...]: turn fresh `codex exec review` runs into the bench's review format.

`codex exec review` ignores the prompt's output format and writes its own list:
"- [P1] title — /abs/path:12-14" with an indented body. For each runs/*/codex-*-r*/ whose
codex-final.md has no VERDICT line, write review.md as "VERDICT: fix-first|merge" (fix-first when
any P0/P1, the rule cx uses) plus one "[blocker|major|minor] loc - title - body" line per finding,
and mark the run ok. Runs with an empty final message stay as run.sh left them. Idempotent.
With RUN_DIRs only those runs are normalised (run.sh passes its own, so parallel runs never
rewrite each other's meta.json); with none, every Codex run."""
import glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SEV = {"P0": "blocker", "P1": "major", "P2": "minor", "P3": "minor"}
HEAD = re.compile(r"^- \[(P[0-3])\] (.+?)(?: [—-] (\S+:\d+(?:-\d+)?))?\s*$")


def parse(text):
    out, cur = [], None
    for ln in text.splitlines():
        m = HEAD.match(ln)
        if m:
            cur = {"sev": m.group(1), "title": m.group(2), "loc": m.group(3) or "", "body": ""}
            out.append(cur)
        elif cur and ln.startswith("  "):
            cur["body"] += ln.strip() + " "
        elif ln.strip():
            cur = None
    return out


def main():
    dirs = [os.path.abspath(a).rstrip("/") for a in sys.argv[1:]] or sorted(glob.glob(HERE + "/runs/*/codex-*-r[0-9]*"))
    for d in dirs:
        final = d + "/codex-final.md"
        if not os.path.exists(final) or not os.path.exists(d + "/meta.json"):
            continue  # still running
        text = open(final, errors="replace").read()
        if not text.strip() or re.search(r"^VERDICT:", text, re.M):
            continue
        fs = parse(text)
        verdict = "fix-first" if any(f["sev"] in ("P0", "P1") for f in fs) else "merge"
        lines = ["VERDICT: " + verdict]
        for f in fs:
            body = (" - " + f["body"].strip()) if f["body"].strip() else ""
            lines.append("[%s] %s - %s%s" % (SEV[f["sev"]], f["loc"] or "(no location)", f["title"], body))
        open(d + "/review.md", "w").write("\n".join(lines) + "\n")
        m = json.load(open(d + "/meta.json"))
        if m.get("rc") != 0:
            continue  # a failed or timed-out run keeps its status
        m.update(status="ok", usage_limit=False, format="codex-p-list", findings=len(fs))
        json.dump(m, open(d + "/meta.json", "w"), indent=1)
        open(d + "/status", "w").write("ok\n")
        print("%s: %s, %d findings" % (os.path.relpath(d, HERE), verdict, len(fs)))


if __name__ == "__main__":
    main()

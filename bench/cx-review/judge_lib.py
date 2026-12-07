#!/usr/bin/env python3
"""Helpers for judge.sh.
  judge_lib.py prompt CASE        print the judge prompt
  judge_lib.py check CASE FILE    extract + validate the judge's JSON from FILE (result text); on success
                                  write runs/CASE/judgement.json, else exit 1 with the reason on stderr."""
import hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def judgement_name():
    """judgement, or judgement-TAG for a second judge (BENCH_JUDGE_TAG, e.g. fable)."""
    tag = os.environ.get("BENCH_JUDGE_TAG", "")
    return "judgement-" + tag if tag else "judgement"

PROMPT = """You are the adjudicator for a blind code-review benchmark. Several independent reviewers
reviewed the same change. Their findings are pooled below with anonymous ids; you do not know and must
not guess who wrote what. The change is `git diff {base}...HEAD` in the current directory (HEAD is
checked out). Each finding has a claimed severity and location, which can be wrong.

Do this:
1. Group findings that describe the same underlying problem (same defect, even if worded or located
   differently). Every finding id belongs to exactly one group.
2. For each group, check the claim against the actual code with git and file reads. Do NOT run
   builds, tests, gradle or anything that writes. Decide:
   - "real": the problem exists in the changed code and matters.
   - "not-real": the claim is wrong, already handled, outside the diff's responsibility, or a
     misreading. Missing-test and style remarks count as real only if the omission is concrete and
     the reviewer named the test or rule.
   - "unsure": you could not settle it from the code.
3. For real groups give the severity you judge, independent of what reviewers claimed:
   blocker (breaks behaviour, data loss, crash, security), major (wrong in a reachable scenario or
   a missing piece of the brief/rules), minor (small, cosmetic or hardening).
4. Give a one-line reason with path:line evidence.

Output: strict JSON only, no prose, no code fence, exactly this shape:
{{"groups":[{{"members":["F001","F007"],"verdict":"real","severity":"major","reason":"..."}}]}}
"severity" is null unless verdict is "real".

Pooled findings:
{pool}
"""


def prompt(case):
    p = json.load(open("%s/runs/%s/pool.json" % (HERE, case)))
    # Codex's original findings keep their location apart from the text; reviewers' lines carry it inline.
    lines = ["%s [%s] %s%s" % (f["id"], f["sev"], f["loc"] + " - " if f.get("loc") and f["loc"] not in f["text"] else "",
                               f["text"]) for f in p["findings"]]
    return PROMPT.format(base=p["base"], pool="\n".join(lines))


def pool_sha(case):
    return hashlib.sha256(open("%s/runs/%s/pool.json" % (HERE, case), "rb").read()).hexdigest()


def check(case, path):
    p = json.load(open("%s/runs/%s/pool.json" % (HERE, case)))
    ids = {f["id"] for f in p["findings"]}
    text = open(path).read().strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j < i:
        return "no JSON object in output"
    try:
        d = json.loads(text[i:j + 1])
    except ValueError as e:
        return "invalid JSON: %s" % e
    seen = []
    for g in d.get("groups", []):
        if g.get("verdict") not in ("real", "not-real", "unsure"):
            return "bad verdict %r" % g.get("verdict")
        if g["verdict"] == "real" and g.get("severity") not in ("blocker", "major", "minor"):
            return "real group without valid severity: %r" % g.get("members")
        if g["verdict"] != "real":
            g["severity"] = None
        if not isinstance(g.get("members"), list) or not g["members"] or not isinstance(g.get("reason"), str):
            return "group missing members or reason"
        seen += g["members"]
    if sorted(seen) != sorted(ids):
        return "ids not covered exactly once (missing %s, extra/dup %s)" % (
            sorted(ids - set(seen))[:5], sorted(x for x in set(seen) if seen.count(x) > 1 or x not in ids)[:5])
    d["pool_sha256"] = pool_sha(case)  # score.py and agree.py skip a judgement made for another pool
    json.dump(d, open("%s/runs/%s/%s.json" % (HERE, case, judgement_name()), "w"), indent=1)
    return None


if __name__ == "__main__":
    if sys.argv[1] == "prompt":
        print(prompt(sys.argv[2]))
    else:
        err = check(sys.argv[2], sys.argv[3])
        if err:
            print(err, file=sys.stderr)
            sys.exit(1)

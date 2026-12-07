#!/usr/bin/env python3
"""agree.py [TAG]: compare the Opus judgement (judgement.json) with a second judge's (judgement-TAG.json,
default fable) finding by finding.

Prints overall agreement on real / not-real / unsure, Cohen's kappa, and per reviewer family (Opus,
Sonnet, Codex) the share of its findings each judge called real. Self-preference by the Opus judge
would show as a larger Opus-minus-second-judge gap on Opus-written findings than on the others."""
import glob, hashlib, json, os, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
TAG = sys.argv[1] if len(sys.argv) > 1 else "fable"


def verdicts(path):
    J = json.load(open(path))
    return {m: g["verdict"] for g in J["groups"] for m in g["members"]}


def family(src):
    if src == "codex" or src.startswith("codex-"):
        return "codex"
    return "opus" if "opus" in src else "sonnet" if "sonnet" in src else "other"


def main():
    pairs, fam = [], defaultdict(lambda: Counter())
    cases = 0
    for d in sorted(glob.glob(HERE + "/runs/*/")):
        a, b, k = d + "judgement.json", d + "judgement-%s.json" % TAG, d + "pool-key.json"
        if not (os.path.exists(a) and os.path.exists(b) and os.path.exists(k)):
            continue
        pool = hashlib.sha256(open(d + "pool.json", "rb").read()).hexdigest()
        if any(json.load(open(x)).get("pool_sha256") != pool for x in (a, b)):
            print("skip %s: a judgement was made for another pool" % os.path.basename(d.rstrip("/")))
            continue
        cases += 1
        va, vb, key = verdicts(a), verdicts(b), json.load(open(k))
        for fid, src in key.items():
            x, y = va.get(fid), vb.get(fid)
            if x is None or y is None:
                continue
            pairs.append((x, y))
            f = fam[family(src)]
            f["n"] += 1
            f["opus_real"] += x == "real"
            f["second_real"] += y == "real"
    if not pairs:
        print("no case has both judgements")
        return
    n = len(pairs)
    agree = sum(x == y for x, y in pairs) / n
    ca, cb = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    pe = sum(ca[v] * cb[v] for v in set(ca) | set(cb)) / (n * n)
    kappa = (agree - pe) / (1 - pe) if pe < 1 else 1.0
    print("cases %d, findings %d: agreement %.0f%%, Cohen's kappa %.2f" % (cases, n, 100 * agree, kappa))
    print("verdict counts  opus judge %s  |  %s judge %s" % (dict(ca), TAG, dict(cb)))
    print("cross table (opus judge -> %s judge): %s" % (TAG, dict(Counter("%s->%s" % p for p in pairs if p[0] != p[1]))))
    print("\n| findings by | n | real per Opus judge | real per %s judge | gap |" % TAG)
    print("|---|---|---|---|---|")
    for name in ("codex", "opus", "sonnet"):
        f = fam[name]
        if f["n"]:
            o, s = 100.0 * f["opus_real"] / f["n"], 100.0 * f["second_real"] / f["n"]
            print("| %s | %d | %.0f%% | %.0f%% | %+.0f pts |" % (name, f["n"], o, s, o - s))


if __name__ == "__main__":
    main()

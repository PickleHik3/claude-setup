#!/usr/bin/env python3
"""Scores every judged case (runs/CASE/judgement.json) per config and writes results.md.
Per config, over cases and repeats: real groups found (by severity), recall against the union of real
groups, false findings (in not-real groups), verdict correctness, median/total cost, time, tokens.
Codex is one more reviewer (reference row, no cost)."""
import glob, hashlib, json, os, re, statistics as st
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SEVS = ("blocker", "major", "minor")
TAG = os.environ.get("BENCH_JUDGE_TAG", "")  # score a second judge's judgement-TAG.json into results-TAG.md
JUDGEMENT = "judgement-%s.json" % TAG if TAG else "judgement.json"
RESULTS = "results-%s.md" % TAG if TAG else "results.md"


def med(v):
    return st.median(v) if v else 0


def main():
    cases = {c["id"]: c for c in json.load(open(HERE + "/cases.json"))}
    acc = defaultdict(lambda: {"runs": 0, "failed": 0, "real": {s: 0 for s in SEVS}, "recall": [], "false": 0,
                               "unsure": 0, "findings": 0, "vok": 0, "vn": 0, "cost": [], "wall": [], "tok": [],
                               "turns": [], "hi": 0, "hi_real": 0})
    judged = []
    for cid, c in cases.items():
        base = HERE + "/runs/" + cid
        if not os.path.exists(base + "/" + JUDGEMENT):
            continue
        judged.append(cid)
        J = json.load(open(base + "/" + JUDGEMENT))
        if J.get("pool_sha256") != hashlib.sha256(open(base + "/pool.json", "rb").read()).hexdigest():
            print("skip %s: %s was made for another pool (re-judge it)" % (cid, JUDGEMENT))
            judged.pop()
            continue
        K = json.load(open(base + "/pool-key.json"))
        sev_of = {f["id"]: f["sev"] for f in json.load(open(base + "/pool.json"))["findings"]}
        grp = {}  # finding id -> group index
        for i, g in enumerate(J["groups"]):
            for m in g["members"]:
                grp[m] = i
        real = {i for i, g in enumerate(J["groups"]) if g["verdict"] == "real"}
        truth = "fix-first" if any(J["groups"][i]["severity"] in ("blocker", "major") for i in real) else "merge"
        by_src = defaultdict(list)
        for fid, src in K.items():
            by_src[src].append(fid)
        # failed or non-ok runs
        for d in sorted(glob.glob(base + "/*-r[0-9]*")):
            m = json.load(open(d + "/meta.json")) if os.path.exists(d + "/meta.json") else None
            if m and m["status"] != "ok":
                acc[(m["model"], m["effort"])]["failed"] += 1
        srcs = set(by_src)
        for d in sorted(glob.glob(base + "/*-r[0-9]*")):
            if os.path.exists(d + "/status") and open(d + "/status").read().strip() == "ok":
                srcs.add(os.path.basename(d))
        for src in srcs:
            if src == "codex":
                key, verdict, m = ("codex", "reference"), c["codex_verdict"], None
            else:
                d = base + "/" + src
                m = json.load(open(d + "/meta.json"))
                key = (m["model"], m["effort"])
                first = open(d + "/review.md").readline()
                v = re.match(r"\s*VERDICT:\s*(merge|fix-first|reject)\b", first, re.I)
                verdict = "merge" if v and v.group(1).lower() == "merge" else "fix-first"  # reject counts as fix-first
            a = acc[key]
            a["runs"] += 1
            hit = {grp[f] for f in by_src.get(src, [])} & real
            for i in hit:
                a["real"][J["groups"][i]["severity"]] += 1
            a["recall"].append(len(hit) / len(real) if real else 1.0)
            fs = by_src.get(src, [])
            a["findings"] += len(fs)
            a["false"] += sum(J["groups"][grp[f]]["verdict"] == "not-real" for f in fs)
            a["unsure"] += sum(J["groups"][grp[f]]["verdict"] == "unsure" for f in fs)
            # Findings the reviewer itself called blocker/major (P0/P1 for Codex): the ones that send
            # a worker back. hi_real = those the judge called real (at any severity).
            hi = [f for f in fs if sev_of.get(f) in ("blocker", "major")]
            a["hi"] += len(hi)
            a["hi_real"] += sum(J["groups"][grp[f]]["verdict"] == "real" for f in hi)
            a["vn"] += 1
            a["vok"] += verdict == truth
            if m:
                a["cost"].append(m.get("cost_usd") or 0)
                a["wall"].append(m.get("wall_s") or 0)
                a["turns"].append(m.get("num_turns") or 0)
                t = m["tokens"]
                a["tok"].append(sum(t.values()))
    rows = sorted(acc.items(), key=lambda kv: (kv[0][0] == "codex", kv[0]))
    L = ["# cx review benchmark results", "",
         "Cases judged: %s" % (", ".join(judged) or "none"), "",
         "Real = judged real by the blind Opus judge; recall = real groups found / all real groups in the case "
         "(mean over runs). False = findings in not-real groups. Verdict ok = matches truth (fix-first if any real "
         "blocker/major, else merge). Cost/time/tokens are per run (median) and total.", "",
         "Precision = findings in real groups / all findings. Major+ precision = of the findings the reviewer "
         "itself rated blocker/major (Codex P0/P1), the share judged real. Codex reports no dollar cost.", "",
         "| config | runs (failed) | real: blocker/major/minor | recall | false | unsure | findings | precision | major+ claimed | major+ precision | verdict ok | cost med | cost total | time med s | time total s | tokens med | tokens total |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (model, effort), a in rows:
        name = ("Codex (original reviews)" if effort == "reference" else
                "%s %s" % ("Codex" if model == "codex" else model, effort))
        has = bool(a["cost"])
        paid = has and model != "codex"
        pct = lambda n, d: "%.0f%%" % (100.0 * n / d) if d else "-"
        L.append("| %s | %d (%d) | %d/%d/%d | %.0f%% | %d | %d | %d | %s | %d | %s | %d/%d | %s | %s | %s | %s | %s | %s |" % (
            name, a["runs"], a["failed"], a["real"]["blocker"], a["real"]["major"], a["real"]["minor"],
            100 * (sum(a["recall"]) / len(a["recall"]) if a["recall"] else 0), a["false"], a["unsure"], a["findings"],
            pct(a["findings"] - a["false"] - a["unsure"], a["findings"]), a["hi"], pct(a["hi_real"], a["hi"]),
            a["vok"], a["vn"],
            "$%.2f" % med(a["cost"]) if paid else "-", "$%.2f" % sum(a["cost"]) if paid else "-",
            "%.0f" % med(a["wall"]) if has else "-", "%.0f" % sum(a["wall"]) if has else "-",
            "%.0f" % med(a["tok"]) if has else "-", "%.0f" % sum(a["tok"]) if has else "-"))
    open(HERE + "/" + RESULTS, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


main()

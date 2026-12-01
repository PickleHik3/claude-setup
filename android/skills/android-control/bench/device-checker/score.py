#!/usr/bin/env python3
"""Score device-checker bench runs: score.py [OUT_DIR]. One line per run, best first.

Reads each run folder's answers.json (else the JSON in final.json), meta.json, ad.jsonl and
codex.jsonl; compares the answers with truth.json beside this file.
"""
import json
import pathlib
import sys

here = pathlib.Path(__file__).resolve().parent
truth = {k: v for k, v in json.loads((here / "truth.json").read_text()).items() if not k.startswith("_")}
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path.home() / "reports/device-checker-bench")


def load(path):
    try:
        text = path.read_text().strip()
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1])
    except Exception:
        return None


def judge(rule, got):
    if got is None or got == "not_verified":
        return "skip"
    try:
        if "equals" in rule:
            want = rule["equals"]
            if isinstance(want, str):
                return "ok" if str(got).strip().lower() == want else "wrong"
            return "ok" if got == want else "wrong"
        if "equals_ci" in rule:
            return "ok" if str(got).strip().lower() == rule["equals_ci"] else "wrong"
        if "near" in rule:
            return "ok" if abs(float(got) - rule["near"]) <= rule["tol"] else "wrong"
    except Exception:
        return "wrong"
    return "wrong"


def tokens(path):
    total = {"input": 0, "cached": 0, "output": 0}
    try:
        for line in path.read_text().splitlines():
            try:
                usage = json.loads(line).get("usage")
            except Exception:
                continue
            if isinstance(usage, dict):
                total["input"] += usage.get("input_tokens", 0)
                total["cached"] += usage.get("cached_input_tokens", 0)
                total["output"] += usage.get("output_tokens", 0)
    except Exception:
        pass
    return total


rows = []
for run in sorted(p for p in out.iterdir() if p.is_dir()):
    meta = load(run / "meta.json") or {}
    answers = load(run / "answers.json") or load(run / "final.json") or {}
    marks = {k: judge(rule, answers.get(k)) for k, rule in truth.items()}
    ad = []
    try:
        ad = [json.loads(line) for line in (run / "ad.jsonl").read_text().splitlines() if line.strip()]
    except Exception:
        pass
    tok = tokens(run / "codex.jsonl")
    rows.append({
        "run": run.name,
        "ok": sum(v == "ok" for v in marks.values()),
        "wrong": sum(v == "wrong" for v in marks.values()),
        "skip": sum(v == "skip" for v in marks.values()),
        "wall_min": round(meta.get("wall_s", 0) / 60, 1),
        "exit": meta.get("exit"),
        "ad_calls": len(ad),
        "ad_failed": sum(1 for a in ad if a.get("exit")),
        "ad_min": round(sum(a.get("ms", 0) for a in ad) / 60000, 1),
        "tok_in": tok["input"], "tok_cached": tok["cached"], "tok_out": tok["output"],
        "missed": [k for k, v in marks.items() if v != "ok"],
    })

rows.sort(key=lambda r: (-r["ok"], r["wrong"], r["wall_min"]))
print(f"{'run':46} ok wrong skip  wall  ad calls(fail)  ad min   tok in/out")
for r in rows:
    print(f"{r['run'][:46]:46} {r['ok']:2} {r['wrong']:5} {r['skip']:4} {r['wall_min']:5} "
          f"{r['ad_calls']:6}({r['ad_failed']:3}) {r['ad_min']:7}   {r['tok_in']}/{r['tok_out']}")
    if r["missed"]:
        print(f"{'':46} missed: {', '.join(r['missed'])}")
(out / "scores.json").write_text(json.dumps(rows, indent=1))

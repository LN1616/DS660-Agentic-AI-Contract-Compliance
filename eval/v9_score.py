"""Score the V9 evaluation (docs/EVALUATION_PROTOCOL_V9.md) -> outputs/eval_v9/v9_results.json.

Inputs only: saved system outputs on the last set (outputs/eval_v9 = V9 agent, eval_v9_v8 = V8 agent,
eval_v9_v5 = V5 + H agent and single call), CUAD master_clauses.csv, eval/cuad_rule_map.yaml.
Same scoring functions as eval/final_score.py and eval/v8_score.py. Nothing judged by hand.
  python -m eval.v9_score            write the results file
  python -m eval.v9_score --check    rebuild from raw files and compare with the saved file (exit 1 on any difference)
"""
import json
import sys

import numpy as np

from src import config
from eval import final_score as fs
from eval.v8_score import mcnemar, type_any

ROOT = config.ROOT / "outputs"
OUT = ROOT / "eval_v9" / "v9_results.json"
SOURCES = [("eval_v9", "agent", "V9 agent"), ("eval_v9_v8", "agent", "V8 agent"),
           ("eval_v9_v5", "agent", "V5 + H agent"), ("eval_v9_v5", "single", "single call")]
N_LAST = 33
PAIRS = [("V9 agent", "V8 agent"), ("V9 agent", "V5 + H agent"), ("V9 agent", "single call"), ("V8 agent", "V5 + H agent")]


def load():
    recs = []
    for folder, mdir, label in SOURCES:
        for f in sorted((ROOT / folder / mdir).glob("run*/*.json")):
            r = json.loads(f.read_text(encoding="utf-8"))
            if r["set"] == "last":
                r["method"] = label
                recs.append(r)
    return recs


def main(check=False):
    recs = load()
    cells, crows, spans = fs.build_cells(recs)
    done = {}
    for c in crows:
        done.setdefault((c["method"], c["run"]), set()).add(c["contract"])
    missing = {f"{label}|run{k}": f"{len(done.get((label, k), ()))}/{N_LAST}"
               for _, _, label in SOURCES for k in (1, 2, 3) if len(done.get((label, k), ())) != N_LAST}
    summary = {}
    for _, _, m in SOURCES:
        cs = [c for c in cells if c["method"] == m]
        cr = [c for c in crows if c["method"] == m]
        if not cr:
            continue
        runs = sorted({c["run"] for c in cr})
        per_run = {k: fs.metrics([c for c in cs if c["run"] == k], [c for c in cr if c["run"] == k]) for k in runs}
        mean = {}
        for k in per_run[runs[0]]:
            vals = [per_run[r][k] for r in runs if isinstance(per_run[r][k], (int, float))]
            mean[k] = {"mean": float(np.mean(vals)), "min": float(min(vals)), "max": float(max(vals))} if vals else None
        by_cat = {}
        for c in cs:
            if c["cat"]:
                d = by_cat.setdefault(c["cat"], {"scored": 0, "correct": 0, "present": 0, "found_present": 0,
                                                 "absent": 0, "found_absent": 0})
                d["scored"] += 1
                d["correct"] += c["correct"]
                d["present"] += c["present"]
                d["found_present"] += c["present"] and c["found"]
                d["absent"] += not c["present"]
                d["found_absent"] += (not c["present"]) and c["found"]
        summary[f"last|{m}"] = {"set": "last", "method": m, "runs": runs, "per_run": per_run, "mean": mean,
                                "pooled": fs.metrics(cs, cr), "ci_acc": fs.boot_ci(cs), "stability": fs.stability(cs),
                                "by_category": by_cat}
    tests = [mcnemar(cells, a, b, "last") for a, b in PAIRS]
    res = {"protocol": "docs/EVALUATION_PROTOCOL_V9.md", "commits": sorted({r["commit"] for r in recs}),
           "model": sorted({r["model"] for r in recs}), "dates": sorted({r["date"][:10] for r in recs}),
           "missing": missing, "summary": summary, "type_any": type_any(recs), "mcnemar": tests,
           "contracts": crows, "cells": cells, "spans": spans}
    fresh_json = json.loads(json.dumps(res, ensure_ascii=False))
    if check:
        saved = json.loads(OUT.read_text(encoding="utf-8"))
        diff = [k for k in sorted(set(saved) | set(fresh_json)) if saved.get(k) != fresh_json.get(k)]
        if diff or missing:
            print("RECOMPUTE MISMATCH in:", diff, "missing:", missing)
            raise SystemExit(1)
        print(f"recompute identical: {len(fresh_json['cells'])} cells, {len(fresh_json['contracts'])} contract runs")
        return res
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print("missing:", missing or "none")
    for k, v in summary.items():
        p, mn = v["pooled"], v["mean"]
        print(f"{k:22} acc {mn['acc']['mean']:.3f} ({mn['acc']['min']:.3f}-{mn['acc']['max']:.3f}) CI {[round(x, 3) for x in v['ci_acc']]} "
              f"rec {p['recall']:.2f} prec {p['precision']:.2f} real {p['quote_real']:.2f} gold {p['on_gold'] or 0:.2f} "
              f"stab {v['stability']['rate'] or 0:.2f} type {mn['type_acc']['mean']:.2f} thb {p['thb']:.2f} sec {p['sec']:.0f}")
    for t in tests:
        print("mcnemar", t)
    return res


if __name__ == "__main__":
    main(check="--check" in sys.argv)

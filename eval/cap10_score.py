"""Score the V10 evaluation (docs/EVALUATION_PROTOCOL_V10.md) -> outputs/eval_v10/v10_results.json.

Inputs only: saved system outputs on the cap10 set (outputs/eval_v10/agent = V10 agent, outputs/eval_v10_v9/agent =
V9 agent, outputs/eval_v10_v9/single = single call), CUAD master_clauses.csv, eval/cuad_rule_map.yaml.
Same scoring functions as eval/final_score.py. Nothing judged by hand.
Primary: liability cells (CUAD Cap On Liability + Uncapped Liability). Secondary: all scored cells.
  python -m eval.cap10_score            write the results file
  python -m eval.cap10_score --check    rebuild from raw files and compare with the saved file (exit 1 on any difference)
"""
import json
import sys

import numpy as np

from src import config
from eval import final_score as fs
from eval.v8_score import mcnemar, type_any

ROOT = config.ROOT / "outputs"
OUT = ROOT / "eval_v10" / "v10_results.json"
SET = "cap10"
SOURCES = [("eval_v10", "agent", "V10 agent"), ("eval_v10_v9", "agent", "V9 agent"), ("eval_v10_v9", "single", "single call")]
N_SET = 41
LIABILITY = {"Cap On Liability", "Uncapped Liability"}
PAIRS = [("V10 agent", "V9 agent"), ("V10 agent", "single call"), ("V9 agent", "single call")]


def load():
    recs = []
    for folder, mdir, label in SOURCES:
        for f in sorted((ROOT / folder / mdir).glob("run*/*.json")):
            r = json.loads(f.read_text(encoding="utf-8"))
            if r["set"] == SET:
                r["method"] = label
                recs.append(r)
    return recs


def summarise(cells, crows):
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
        summary[m] = {"method": m, "runs": runs, "per_run": per_run, "mean": mean, "pooled": fs.metrics(cs, cr),
                      "ci_acc": fs.boot_ci(cs), "stability": fs.stability(cs), "by_category": by_cat}
    return summary


def main(check=False):
    recs = load()
    cells, crows, spans = fs.build_cells(recs)
    done = {}
    for c in crows:
        done.setdefault((c["method"], c["run"]), set()).add(c["contract"])
    missing = {f"{label}|run{k}": f"{len(done.get((label, k), ()))}/{N_SET}"
               for _, _, label in SOURCES for k in (1, 2, 3) if len(done.get((label, k), ())) != N_SET}
    liab = [c for c in cells if c.get("cat") in LIABILITY]
    res = {"protocol": "docs/EVALUATION_PROTOCOL_V10.md", "commits": sorted({r["commit"] for r in recs}),
           "model": sorted({r["model"] for r in recs}), "dates": sorted({r["date"][:10] for r in recs}),
           "missing": missing,
           "primary_liability": {"summary": summarise(liab, crows), "mcnemar": [mcnemar(liab, a, b, SET) for a, b in PAIRS]},
           "all_rules": {"summary": summarise(cells, crows), "mcnemar": [mcnemar(cells, a, b, SET) for a, b in PAIRS]},
           "type_any": type_any(recs), "contracts": crows, "cells": cells, "spans": spans}
    fresh_json = json.loads(json.dumps(res, ensure_ascii=False))
    if check:
        saved = json.loads(OUT.read_text(encoding="utf-8"))
        diff = [k for k in sorted(set(saved) | set(fresh_json)) if saved.get(k) != fresh_json.get(k)]
        if diff or missing:
            print("CHECK FAILED", diff, missing)
            sys.exit(1)
        print("CHECK OK: saved results equal a rebuild from the raw files")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fresh_json, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", OUT, "missing:", missing or "none")


if __name__ == "__main__":
    main(check="--check" in sys.argv)

"""Score the V8 evaluation (docs/EVALUATION_PROTOCOL_V8.md) -> outputs/eval_v8/v8_results.json.

Inputs only: saved system outputs (outputs/eval_v8 = V8 agent on fresh/dev/long; outputs/eval_v5_fresh = V5 + H agent and
single call on fresh; outputs/final_eval = V5 + H agent and single call on dev/long from 30 Nov, reference only), CUAD
master_clauses.csv, eval/cuad_rule_map.yaml. Same scoring functions as eval/final_score.py. Nothing judged by hand.
  python -m eval.v8_score            write the results file
  python -m eval.v8_score --check    rebuild from raw files and compare with the saved file (exit 1 on any difference)
"""
import json
import sys

import numpy as np
from scipy.stats import binomtest

from src import config
from eval import final_score as fs

ROOT = config.ROOT / "outputs"
OUT = ROOT / "eval_v8" / "v8_results.json"
SOURCES = [  # (folder, method folder, system label, sets kept)
    ("eval_v8", "agent", "V8 agent", {"fresh", "dev", "long"}),
    ("eval_v5_fresh", "agent", "V5 + H agent", {"fresh"}),
    ("eval_v5_fresh", "single", "single call", {"fresh"}),
    ("final_eval", "agent", "V5 + H agent (30 Nov)", {"dev", "long"}),
    ("final_eval", "single", "single call (30 Nov)", {"dev", "long"}),
]
EXPECTED = {("V8 agent", "fresh"): 30, ("V8 agent", "dev"): 6, ("V8 agent", "long"): 4,
            ("V5 + H agent", "fresh"): 30, ("single call", "fresh"): 30}


def load():
    recs = []
    for folder, mdir, label, sets in SOURCES:
        for f in sorted((ROOT / folder / mdir).glob("run*/*.json")):
            r = json.loads(f.read_text(encoding="utf-8"))
            if r["set"] in sets:
                r["method"] = label  # the scoring functions group by "method"
                recs.append(r)
    return recs


def type_any(recs):
    """M1 for V8: CUAD folder type among the library types it applied."""
    out = {}
    for r in recs:
        truth = fs.MAP["type_folders"].get(fs.pdf_path(r["contract"]).parent.name, fs.pdf_path(r["contract"]).parent.name)
        lt = r["profile"].get("library_types") or [r["profile"]["contract_type"]]
        out.setdefault((r["set"], r["method"]), []).append(truth in lt)
    return {f"{s}|{m}": float(np.mean(v)) for (s, m), v in out.items()}


def majority_by_column(cells, method, st):
    """Cell = (contract, CUAD column): a result 'found' it if any applied rule mapped to that column has a quote."""
    per = {}
    for c in cells:
        if c["cat"] and c["method"] == method and c["set"] == st:
            k = (c["contract"], c["cat"], c["run"])
            per[k] = per.get(k, False) or c["found"]
            per[(c["contract"], c["cat"], "present")] = c["present"]
    votes = {}
    for (f, cat, run), v in per.items():
        if run != "present":
            votes.setdefault((f, cat), []).append(v)
    return {k: (sum(v) * 2 > len(v)) == per[(k[0], k[1], "present")] for k, v in votes.items()}


def mcnemar(cells, a, b, st):
    A, B = majority_by_column(cells, a, st), majority_by_column(cells, b, st)
    keys = sorted(set(A) & set(B))
    x = sum(A[k] and not B[k] for k in keys)
    y = sum(B[k] and not A[k] for k in keys)
    return {"a": a, "b": b, "set": st, "cells": len(keys), "a_only_right": x, "b_only_right": y,
            "both_right": sum(A[k] and B[k] for k in keys), "both_wrong": sum(not A[k] and not B[k] for k in keys),
            "p_value": float(binomtest(min(x, y), x + y, 0.5).pvalue) if x + y else 1.0}


def main(check=False):
    recs = load()
    cells, crows, spans = fs.build_cells(recs)
    done = {}
    for c in crows:
        done.setdefault((c["method"], c["set"], c["run"]), set()).add(c["contract"])
    complete = {f"{m}|{s}|run{k}": len(v) for (m, s, k), v in sorted(done.items())}
    missing = {f"{m}|{s}|run{k}": f"{len(done.get((m, s, k), ()))}/{n}" for (m, s), n in EXPECTED.items()
               for k in (1, 2, 3) if len(done.get((m, s, k), ())) != n}
    summary = {}
    for st in ("fresh", "dev", "long"):
        for m in sorted({c["method"] for c in crows if c["set"] == st}):
            cs = [c for c in cells if c["set"] == st and c["method"] == m]
            cr = [c for c in crows if c["set"] == st and c["method"] == m]
            runs = sorted({c["run"] for c in cr})
            per_run = {k: fs.metrics([c for c in cs if c["run"] == k], [c for c in cr if c["run"] == k]) for k in runs}
            mean = {}
            for k in per_run[runs[0]]:
                vals = [per_run[r][k] for r in runs if isinstance(per_run[r][k], (int, float))]
                mean[k] = {"mean": float(np.mean(vals)), "min": float(min(vals)), "max": float(max(vals))} if vals else None
            by_cat = {}
            for c in cs:
                if c["cat"]:
                    d = by_cat.setdefault(c["cat"], {"scored": 0, "correct": 0, "present": 0, "found_present": 0})
                    d["scored"] += 1
                    d["correct"] += c["correct"]
                    d["present"] += c["present"]
                    d["found_present"] += c["present"] and c["found"]
            summary[f"{st}|{m}"] = {"set": st, "method": m, "runs": runs, "per_run": per_run, "mean": mean,
                                    "pooled": fs.metrics(cs, cr), "ci_acc": fs.boot_ci(cs), "stability": fs.stability(cs),
                                    "by_category": by_cat}
    tests = [mcnemar(cells, "V8 agent", "V5 + H agent", "fresh"), mcnemar(cells, "V8 agent", "single call", "fresh"),
             mcnemar(cells, "V5 + H agent", "single call", "fresh")]
    res = {"protocol": "docs/EVALUATION_PROTOCOL_V8.md", "commits": sorted({r["commit"] for r in recs}),
           "model": sorted({r["model"] for r in recs}), "dates": sorted({r["date"][:10] for r in recs}),
           "complete": complete, "missing": missing, "summary": summary, "type_any": type_any(recs),
           "mcnemar": tests, "contracts": crows, "cells": cells, "spans": spans}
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
        print(f"{k:34} acc {mn['acc']['mean']:.3f} ({mn['acc']['min']:.3f}-{mn['acc']['max']:.3f}) CI {[round(x, 3) for x in v['ci_acc']]} "
              f"rec {p['recall']:.2f} prec {p['precision']:.2f} real {p['quote_real']:.2f} gold {p['on_gold'] or 0:.2f} "
              f"stab {v['stability']['rate'] or 0:.2f} type {mn['type_acc']['mean']:.2f} thb {p['thb']:.2f} sec {p['sec']:.0f}")
    print("type (CUAD type among applied types):", {k: round(v, 3) for k, v in res["type_any"].items()})
    for t in tests:
        print("mcnemar", t)
    return res


if __name__ == "__main__":
    main(check="--check" in sys.argv)

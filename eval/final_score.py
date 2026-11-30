"""Score the final evaluation (docs/EVALUATION_PROTOCOL.md) -> outputs/final_eval/final_results.json.

Inputs are only: the saved system outputs (outputs/final_eval/<method>/run<k>/*.json, produced by Gemini through
the release pipeline), CUAD master_clauses.csv, and eval/cuad_rule_map.yaml (fixed before the runs).
Nothing is judged by hand. Every number shown in the hubs is read from final_results.json.
"""
import json
import sys
from pathlib import Path

import numpy as np
import yaml
from rapidfuzz import fuzz
from scipy.stats import binomtest

from src import config
from eval.cuad import gold_spans, pdf_path
from eval.final_eval import OUT, contracts

MAP = yaml.safe_load((config.ROOT / "eval" / "cuad_rule_map.yaml").read_text(encoding="utf-8"))
REAL, GOLD = 88, 80          # M3, M4 thresholds (protocol section 4)
THB = 33.0
SEED, BOOT = 42, 10_000
SETS = ("test", "dev", "long")
METHODS = ("agent", "single")


def ws(s):
    return " ".join((s or "").split())


def align(quote, spans):
    """Whole-quote score (M4) plus character ranges of every ' / '-separated part that matches a span (highlighting)."""
    q = ws(quote)
    whole = max(fuzz.partial_ratio(q.lower(), s.lower()) for s in spans)
    hits, pos = [], 0
    for part in q.split(" / "):
        start = q.index(part, pos)
        pos = start + len(part)
        for i, s in enumerate(spans):
            a = fuzz.partial_ratio_alignment(part.lower(), s.lower())
            if a.score >= GOLD:
                hits.append({"span": i, "q": [start + a.src_start, start + a.src_end], "g": [a.dest_start, a.dest_end]})
    return round(whole, 1), hits


def load_records():
    recs = []
    for method in METHODS:
        for f in sorted((OUT / method).glob("run*/*.json")):
            recs.append(json.loads(f.read_text(encoding="utf-8")))
    return recs


def build_cells(recs):
    """One row per applied rule per saved result."""
    cells, contracts_rows, spans_store = [], [], {}
    for r in recs:
        f = r["contract"]
        truth = MAP["type_folders"].get(pdf_path(f).parent.name, pdf_path(f).parent.name)
        prof = r["profile"]
        contracts_rows.append({"set": r["set"], "contract": f, "method": r["method"], "run": r["run"],
                               "cuad_type": truth, "detected": prof["contract_type"], "type_source": prof.get("type_source"),
                               "type_correct": prof["contract_type"] == truth, "n_rules": len(r["rules"]),
                               "rule_origin": r["rule_origin"], "sec": r["sec"], "usd": r["cost_usd"]})
        by_id = {x["finding"]["policy_id"]: x for x in r["report"]["findings"]}
        for rule in r["rules"]:
            x = by_id.get(rule["id"])
            fd = x["finding"] if x else {}
            cat = MAP["mapped"].get(rule["title"])
            quote = ws(fd.get("extracted_text", ""))
            row = {"set": r["set"], "contract": f, "method": r["method"], "run": r["run"], "rule_id": rule["id"],
                   "rule": rule["title"], "if_absent": rule["if_absent"], "cat": cat, "answered": bool(x),
                   "status": fd.get("compliance_status", "NONE"), "quote": quote,
                   "page": x.get("verified_page") if x else None, "reason": (fd.get("issue_description") or "")[:500],
                   "qscore": x.get("quote_score") if x else None}
            if cat:
                key = f"{f}||{cat}"
                if key not in spans_store:
                    spans_store[key] = [ws(s) for s in gold_spans(f, cat)]
                spans = spans_store[key]
                row["present"] = bool(spans)
                row["found"] = bool(quote)
                row["correct"] = row["found"] == row["present"]
                row["quote_real"] = (row["qscore"] or 0) >= REAL if quote else None
                if quote and spans:
                    row["gold_score"], row["hits"] = align(quote, spans)
                    row["on_gold"] = row["gold_score"] >= GOLD
                else:
                    row["gold_score"], row["hits"], row["on_gold"] = None, [], None
            cells.append(row)
    return cells, contracts_rows, spans_store


def rate(num, den):
    return num / den if den else None


def metrics(cells, crows):
    s = [c for c in cells if c["cat"]]
    pres = [c for c in s if c["present"]]
    found = [c for c in s if c["found"]]
    real = [c for c in cells if c.get("quote_real") is not None]
    gold = [c for c in s if c.get("on_gold") is not None]
    n = len(crows)
    return {
        "contracts": n,
        "type_acc": rate(sum(c["type_correct"] for c in crows), n),
        "scored": len(s), "correct": sum(c["correct"] for c in s), "acc": rate(sum(c["correct"] for c in s), len(s)),
        "recall": rate(sum(c["found"] for c in pres), len(pres)), "present": len(pres),
        "precision": rate(sum(c["present"] for c in found), len(found)), "found": len(found),
        "quote_real": rate(sum(c["quote_real"] for c in real), len(real)), "quotes": len(real),
        "on_gold": rate(sum(c["on_gold"] for c in gold), len(gold)), "gold_n": len(gold),
        "unscored": sum(1 for c in cells if not c["cat"]),
        "thb": rate(sum(c["usd"] for c in crows) * THB, n), "sec": rate(sum(c["sec"] for c in crows), n),
    }


def boot_ci(cells, key="correct"):
    """95% CI of scored-cell accuracy, resampling contracts (all runs of a contract move together)."""
    by = {}
    for c in cells:
        if c["cat"]:
            by.setdefault(c["contract"], []).append(c[key])
    names = list(by)
    if not names:
        return None
    rng = np.random.default_rng(SEED)
    sums = np.array([sum(by[k]) for k in names], float)
    lens = np.array([len(by[k]) for k in names], float)
    idx = rng.integers(0, len(names), size=(BOOT, len(names)))
    vals = sums[idx].sum(1) / lens[idx].sum(1)
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def stability(cells):
    """M5: share of (contract, rule) cells scored in all runs that give the same found/not-found answer every run."""
    by = {}
    for c in cells:
        if c["cat"]:
            by.setdefault((c["contract"], c["rule"]), {})[c["run"]] = c["found"]
    full = [v for v in by.values() if len(v) == 3]
    return {"cells": len(full), "same": sum(len(set(v.values())) == 1 for v in full),
            "rate": rate(sum(len(set(v.values())) == 1 for v in full), len(full))}


def majority(cells, method):
    by = {}
    for c in cells:
        if c["cat"] and c["method"] == method:
            by.setdefault((c["contract"], c["rule"]), []).append(c["correct"])
    return {k: sum(v) * 2 > len(v) for k, v in by.items()}


def mcnemar(cells):
    a, s = majority(cells, "agent"), majority(cells, "single")
    keys = sorted(set(a) & set(s))
    b = sum(a[k] and not s[k] for k in keys)   # agent right, single wrong
    c = sum(s[k] and not a[k] for k in keys)   # single right, agent wrong
    p = binomtest(min(b, c), b + c, 0.5).pvalue if b + c else 1.0
    return {"cells": len(keys), "agent_only_right": b, "single_only_right": c,
            "both_right": sum(a[k] and s[k] for k in keys), "both_wrong": sum(not a[k] and not s[k] for k in keys),
            "p_value": float(p)}


def summarise(cells, crows):
    out = {}
    for st in SETS:
        for m in METHODS:
            cs = [c for c in cells if c["set"] == st and c["method"] == m]
            cr = [c for c in crows if c["set"] == st and c["method"] == m]
            if not cr:
                continue
            runs = sorted({c["run"] for c in cr})
            per_run = {k: metrics([c for c in cs if c["run"] == k], [c for c in cr if c["run"] == k]) for k in runs}
            keys = [k for k in per_run[runs[0]] if isinstance(per_run[runs[0]][k], (int, float)) or per_run[runs[0]][k] is None]
            agg = {}
            for k in keys:
                vals = [per_run[r][k] for r in runs if per_run[r][k] is not None]
                agg[k] = {"mean": float(np.mean(vals)) if vals else None,
                          "min": float(min(vals)) if vals else None, "max": float(max(vals)) if vals else None}
            pooled = metrics(cs, cr)
            by_cat = {}
            for c in cs:
                if c["cat"]:
                    d = by_cat.setdefault(c["cat"], {"scored": 0, "correct": 0, "present": 0, "found_present": 0})
                    d["scored"] += 1
                    d["correct"] += c["correct"]
                    d["present"] += c["present"]
                    d["found_present"] += c["present"] and c["found"]
            out[f"{st}|{m}"] = {"set": st, "method": m, "runs": runs, "per_run": per_run, "mean": agg,
                                "pooled": pooled, "ci_acc": boot_ci(cs), "stability": stability(cs), "by_category": by_cat}
    return out


def main(check: bool = False):
    """check=True: rebuild everything from the raw files and compare with the saved final_results.json
    (exit 1 on any difference) — an independent recompute check. Writes nothing."""
    recs = load_records()
    cells, crows, spans = build_cells(recs)
    expected = {(s, f) for s, f in contracts()}
    done = {}
    for c in crows:
        done.setdefault((c["method"], c["run"]), set()).add((c["set"], c["contract"]))
    complete = {f"{m}|run{k}": len(v & expected) for (m, k), v in sorted(done.items())}
    summary = summarise(cells, crows)
    tests = {st: mcnemar([c for c in cells if c["set"] == st]) for st in SETS}
    res = {"protocol": "docs/EVALUATION_PROTOCOL.md", "commit": recs[0]["commit"] if recs else None,
           "model": recs[0]["model"] if recs else None, "dates": sorted({r["date"][:10] for r in recs}),
           "complete": complete, "expected_per_run": len(expected), "summary": summary, "mcnemar": tests,
           "contracts": crows, "cells": cells, "spans": spans, "rule_map": MAP["mapped"]}
    path = OUT / "final_results.json"
    if check:
        saved = json.loads(path.read_text(encoding="utf-8"))
        fresh = json.loads(json.dumps(res, ensure_ascii=False))
        diff = [k for k in sorted(set(saved) | set(fresh)) if saved.get(k) != fresh.get(k)]
        if diff:
            print("RECOMPUTE MISMATCH in:", diff)
            raise SystemExit(1)
        print(f"recompute identical: {len(fresh['cells'])} cells, {len(fresh['contracts'])} contract runs, summary + tests match")
        return res
    path.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print("complete:", complete, "of", len(expected))
    for k, v in summary.items():
        p, mn = v["pooled"], v["mean"]
        print(f"{k:14} type {mn['type_acc']['mean']:.2f}  acc {mn['acc']['mean']:.3f} ({mn['acc']['min']:.3f}-{mn['acc']['max']:.3f}) "
              f"CI {v['ci_acc']}  recall {p['recall']}  prec {p['precision']}  real {p['quote_real']}  gold {p['on_gold']}  "
              f"stab {v['stability']['rate']}  thb {p['thb']:.2f}  sec {p['sec']:.0f}")
    print("mcnemar", tests)
    print(path, path.stat().st_size)
    return res


if __name__ == "__main__":
    main(check="--check" in sys.argv)

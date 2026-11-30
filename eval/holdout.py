"""Holdout test: the release agent on CUAD contracts it was never developed on.

Selection (reproducible, random_state=42):
  CUAD contracts filed by CUAD under the contract types Service, Supply, Outsourcing,
  Maintenance, Manufacturing or Consulting (CUAD's own type folders), 3-40 pages,
  excluding the 6-contract dev set and the 10 longest contracts (long-contract test).

For every contract x rule the row keeps: the agent's status, quote, page and reason,
plus the CUAD expert answer (present / absent and the exact spans), so every row can be
checked by hand against CUAD master_clauses.csv.

Usage:  python -m eval.holdout select [n]        # list the chosen contracts, no API call
        python -m eval.holdout run [n]           # real API, release agent; resumes finished contracts
        python -m eval.holdout run-single [n]    # real API, single-call method on the same contracts
        python -m eval.holdout score             # rows -> outputs/holdout/holdout_rows.csv + summary
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd
import pdfplumber
from rapidfuzz import fuzz

from src import config
from eval.cuad import available, gold_spans, master, pdf_path
from eval.offline_check import DEV_SET
from eval.long_offline_check import LP  # Windows long-path prefix

OUT = config.ROOT / "outputs" / "holdout"
KINDS = {"Service", "Supply", "Outsourcing", "Maintenance", "Manufacturing", "Consulting Agreements"}  # CUAD type folders
SEED = 42
MIN_PAGES, MAX_PAGES = 3, 40
GOLD_MATCH = 80  # same threshold as compare_versions: our quote vs a CUAD expert span


def long_path(fname: str) -> Path:
    return Path(LP + str(pdf_path(fname).resolve()))


def pages_of(fname: str) -> int:
    with pdfplumber.open(long_path(fname)) as pdf:
        return len(pdf.pages)


def eligible() -> pd.DataFrame:
    """Every CUAD contract of the chosen types and length that is not in the development or long sets."""
    from eval.long_offline_check import longest
    skip = set(DEV_SET) | set(longest(10))
    names = sorted(f for f in available(master().Filename.tolist())
                   if f not in skip and pdf_path(f).parent.name in KINDS)
    rows = []
    for f in names:
        try:
            rows.append({"contract": f, "cuad_type": pdf_path(f).parent.name, "pages": pages_of(f)})
        except Exception as e:  # unreadable PDF: leave it out, say so
            print(f"skip unreadable {f[:60]}: {e}")
    df = pd.DataFrame(rows)
    return df[(df.pages >= MIN_PAGES) & (df.pages <= MAX_PAGES)]


def select(n: int) -> pd.DataFrame:
    df = eligible()
    pick = df.sample(n=min(n, len(df)), random_state=SEED).reset_index(drop=True)
    print(f"eligible {len(df)} -> picked {len(pick)}")
    return pick


def run(n: int, single: bool = False):
    """single=True runs the single-call method (SC2 code, same release commit) instead of the agent."""
    from src.agent import review
    from src.baseline import review_single_call
    from src.document import ContractDocument
    from src.ingest import extract_pages
    from src.trace import Trace
    config.OUTPUT_DIR = OUT
    config.TRACE_DIR = OUT / "traces"
    config.TRACE_DIR.mkdir(parents=True, exist_ok=True)
    config.EVAL_NO_FALLBACK = True  # one model for the whole test
    rep_dir = OUT / ("reports_single" if single else "reports")
    rep_dir.mkdir(parents=True, exist_ok=True)
    pick = select(n)
    pick.to_csv(OUT / "selection.csv", index=False)
    rules = config.load_playbook()
    for i, f in enumerate(pick.contract, 1):
        stem = Path(f).stem
        dst = rep_dir / f"{stem[:60]}.json"
        if dst.exists():
            print(f"[{i}/{len(pick)}] skip (done) {f[:60]}")
            continue
        doc = ContractDocument(stem, extract_pages(long_path(f), use_vision=False))
        trace = Trace(f"holdout_{'B2' if single else 'A1'}_{stem[:20]}")
        t0 = time.time()
        rep = review_single_call(long_path(f), doc, rules, trace) if single else review(doc, rules, trace)
        trace.save()
        meta = {"contract": f, "sec": time.time() - t0, "cost_usd": trace.totals["cost_usd"],
                "tokens_in": trace.totals.get("tokens_in"), "model": config.MODEL,
                "system": "single call" if single else "agent"}
        dst.write_text(json.dumps({"meta": meta, "report": json.loads(rep.model_dump_json())}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        print(f"[{i}/{len(pick)}] done {time.time() - t0:.0f}s {meta['cost_usd']:.4f} USD  {f[:60]}", flush=True)


def score():
    rules = {r["id"]: r for r in config.load_playbook()}
    rows = []
    for p in sorted((OUT / "reports").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        f, rep = d["meta"]["contract"], d["report"]
        by_id = {x["finding"]["policy_id"]: x for x in rep["findings"]}
        for rid, rule in rules.items():
            spans = gold_spans(f, rule["cuad_category"])
            x = by_id.get(rid)
            fd = x["finding"] if x else {}
            pred = fd.get("compliance_status", "NONE")
            quote = (fd.get("extracted_text") or "").strip()
            gradable = rule["if_absent"] == "MISSING"
            correct = (bool(spans) != (pred == "MISSING")) if (gradable and x) else None
            on_gold = (max(fuzz.partial_ratio(quote.lower(), " ".join(s.split()).lower()) for s in spans) >= GOLD_MATCH
                       if (quote and spans) else None)
            rows.append({
                "contract": f, "rule": rid, "rule_title": rule["title"], "cuad_category": rule["cuad_category"],
                "cuad_present": bool(spans), "cuad_spans": json.dumps(spans, ensure_ascii=False),
                "agent_status": pred, "agent_quote": quote, "agent_page": x.get("verified_page") if x else None,
                "agent_reference": fd.get("clause_reference", ""), "agent_reason": fd.get("issue_description", ""),
                "verified": x.get("verified") if x else None, "quote_score": x.get("quote_score") if x else None,
                "gradable": gradable, "presence_correct": correct, "quote_on_cuad_span": on_gold,
                "sec": d["meta"]["sec"], "cost_usd": d["meta"]["cost_usd"],
            })
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "holdout_rows.csv", index=False, encoding="utf-8-sig")
    g = df[df.presence_correct.notna()]
    q = df[df.quote_on_cuad_span.notna()]
    per_c = df.drop_duplicates("contract")
    summary = {
        "contracts": int(df.contract.nunique()),
        "gradable_cells": int(len(g)), "presence_correct": int(g.presence_correct.astype(bool).sum()),
        "quotes_found_in_pdf": f"{int((df.quote_score.fillna(0) >= 88).sum())}/{int((df.agent_quote != '').sum())}",
        "quotes_on_cuad_span": f"{int(q.quote_on_cuad_span.astype(bool).sum())}/{len(q)}",
        "sec_per_contract": round(per_c.sec.mean(), 1), "usd_per_contract": round(per_c.cost_usd.mean(), 4),
        "usd_total": round(per_c.cost_usd.sum(), 3),
    }
    (OUT / "holdout_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return df


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "select"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    if cmd == "select":
        print(select(n).to_string())
    elif cmd == "run":
        run(n)
    elif cmd == "run-single":
        run(n, single=True)
    else:
        score()

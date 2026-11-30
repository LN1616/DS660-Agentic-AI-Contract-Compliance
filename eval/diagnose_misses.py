"""Why the agent misses clauses (final evaluation, V5 + H, no API): replays each miss offline.

Agent miss = CUAD marks the clause, the agent gave no quote. Each miss gets one cause:
  A never surfaced by its searches · B surfaced by a search, never read · C read the passage, still no quote.
Usage:  python -m eval.diagnose_misses
"""
import collections
import json
import re
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from eval.final_eval import long_path
from src.document import ContractDocument, normalize
from src.ingest import extract_pages

R = json.loads(Path("outputs/final_eval/final_results.json").read_text(encoding="utf-8"))
RAW = {}
for f in Path("outputs/final_eval").glob("*/run*/*.json"):
    d = json.loads(f.read_text(encoding="utf-8"))
    RAW[(d["method"], d["run"], d["contract"])] = d


@lru_cache(maxsize=64)
def doc(fname):
    p = long_path(fname)
    return ContractDocument(p.stem, extract_pages(p, use_vision=False))


def span_passages(fname, spans):
    D = doc(fname)
    out = set()
    for p in D.passages:
        t = normalize(p.text)
        for s in spans:
            if fuzz.partial_ratio(normalize(s)[:200], t) >= 85:
                out.add(p.pid if hasattr(p, "pid") else p.id)
    return out


def finding(c):
    rep = RAW[(c["method"], c["run"], c["contract"])]["report"]
    return next((x for x in rep["findings"] if x["finding"]["policy_id"] == c.get("rule_id", "")), None) or \
        next((x for x in rep["findings"] if x["finding"]["clause_category"] and False), None)


def main():
    cells = R["cells"]
    rule_id = {}
    for (m, k, f), d in RAW.items():
        for r in d["rules"]:
            rule_id[(m, k, f, r["title"])] = r["id"]
    cause = collections.Counter()
    by_cat = collections.defaultdict(collections.Counter)
    by_set = collections.defaultdict(collections.Counter)
    budget = collections.Counter()
    examples = collections.defaultdict(list)
    for c in cells:
        if c["method"] != "agent" or not c["cat"] or not c["present"] or c["found"]:
            continue
        rid = rule_id[(c["method"], c["run"], c["contract"], c["rule"])]
        rep = RAW[(c["method"], c["run"], c["contract"])]["report"]
        x = next(z for z in rep["findings"] if z["finding"]["policy_id"] == rid)
        spans = R["spans"][f'{c["contract"]}||{c["cat"]}']
        target = span_passages(c["contract"], spans)
        D = doc(c["contract"])
        surfaced, read = set(), set()
        for t in x.get("trajectory") or []:
            if t["tool"] == "search_contract":
                try:
                    surfaced |= {h["passage_id"] for h in D.search(t["arg"])}
                except Exception:
                    pass
            if t["tool"] == "read_passage":
                read.add(t["arg"])
        for tc in x.get("tool_calls") or []:
            m = re.match(r"read_passage\((P\d+)\)", tc)
            if m:
                read.add(m.group(1))
        if not target:
            k = "X span not located in extracted text"
        elif target & read:
            k = "C read the passage, still no quote"
        elif target & surfaced:
            k = "B surfaced by search, never read"
        else:
            k = "A never surfaced by its searches"
        cause[k] += 1
        by_cat[c["cat"]][k] += 1
        by_set[c["set"]][k] += 1
        budget[k] += x.get("steps", 0) >= 10
        if len(examples[k]) < 3:
            examples[k].append((c["set"], c["contract"][:40], c["rule"], x["finding"]["compliance_status"],
                                [t["arg"] for t in (x.get("trajectory") or []) if t["tool"] == "search_contract"][:4],
                                spans[0][:160], (x["finding"]["issue_description"] or "")[:160]))
    print("AGENT MISSES (CUAD present, no quote), all sets, 3 runs:", sum(cause.values()))
    for k, v in cause.most_common():
        print(f"  {v:3d}  {k}   (hit 10-step budget: {budget[k]})")
    print("\nby set:", {s: dict(v) for s, v in by_set.items()})
    print("\nby CUAD column:")
    for cat, v in sorted(by_cat.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"  {cat:28s} {dict(v)}")
    for k, ex in examples.items():
        print(f"\nEXAMPLES {k}:")
        for e in ex:
            print("  -", e[0], e[1], "|", e[2], "|", e[3], "| searches:", e[4])
            print("     CUAD:", e[5])
            print("     agent reason:", e[6])


if __name__ == "__main__":
    main()

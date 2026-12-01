"""Why V8 claims clauses CUAD does not mark (V8 evaluation, no API).

False claim = the system quoted a clause for a rule, CUAD's column for that rule is empty.
For each: the verdict given, and whether the quote is text CUAD filed under ANOTHER substantive column
(metadata columns such as parties, names and dates are excluded: party names appear inside almost any clause).
Usage:  python -m eval.diagnose_false_claims [system]      (default "V8 agent")
"""
import ast
import collections
import json
import sys
from pathlib import Path

from rapidfuzz import fuzz

from eval.cuad import master
from src.document import normalize

META = {"Filename", "Document Name", "Parties", "Agreement Date", "Effective Date", "Expiration Date",
        "Renewal Term", "Notice Period To Terminate Renewal", "Governing Law"}
KEEP_FOR = {"Renewal Term": {"Expiration Date", "Renewal Term", "Notice Period To Terminate Renewal"}}


def other_columns(row, quote, own):
    """Substantive CUAD columns whose marked text matches the quote (score >= 80)."""
    hits = []
    q = normalize(quote)[:400]
    for col, raw in row.items():
        if col.endswith("-Answer") or col == own or (col in META and col not in KEEP_FOR.get(own, set())):
            continue
        if not isinstance(raw, str) or not raw.startswith("["):
            continue
        try:
            spans = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            continue
        best = max((fuzz.partial_ratio(q, normalize(s)) for s in spans if isinstance(s, str) and len(s) > 25), default=0)
        if best >= 80:
            hits.append(col)
    return hits


def main(system="V8 agent"):
    R = json.loads(Path("outputs/eval_v8/v8_results.json").read_text(encoding="utf-8"))
    m = master()
    fc = [c for c in R["cells"] if c["method"] == system and c["cat"] and not c["present"] and c["found"]]
    print(f"{system}: {len(fc)} false claims (all sets, 3 runs)\n")
    by_cat = collections.defaultdict(collections.Counter)
    status = collections.defaultdict(collections.Counter)
    examples = collections.defaultdict(list)
    for c in fc:
        row = m[m.Filename == c["contract"]].iloc[0]
        cols = other_columns(row, c["quote"], c["cat"])
        key = ", ".join(cols) if cols else "not marked by CUAD under any column"
        by_cat[c["cat"]][key] += 1
        status[c["cat"]][c["status"]] += 1
        if len(examples[c["cat"]]) < 4 and c["contract"] not in [e[0] for e in examples[c["cat"]]]:
            examples[c["cat"]].append((c["contract"], c["set"], c["status"], c["quote"][:260], (c["reason"] or "")[:200]))
    for cat in sorted(by_cat, key=lambda k: -sum(by_cat[k].values())):
        n = sum(by_cat[cat].values())
        print(f"== {cat}: {n} · verdicts {dict(status[cat])}")
        for k, v in by_cat[cat].most_common():
            print(f"     {v:3d}  quote is CUAD: {k}")
        for f, st, s, q, r in examples[cat]:
            print(f"   - [{st}] {f[:45]} · {s}\n       quote: {q}\n       reason: {r}")
        print()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "V8 agent")

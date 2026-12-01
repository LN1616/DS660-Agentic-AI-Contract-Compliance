"""Final evaluation (docs/EVALUATION_PROTOCOL.md): the app's default pipeline on 40 CUAD contracts.

  run agent|single [runs=3]   real API; profile -> library rules -> review; resumable (skips saved results)
  score                       -> outputs/final_eval/final_results.json, the single source of all reported numbers

One saved file per method / run / contract: outputs/final_eval/<method>/run<k>/<contract stem>.json
holding the profile, the rules applied, the full report, time, cost and the code commit.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from src import config
from eval.cuad import pdf_path
from eval.offline_check import DEV_SET
from eval.long_offline_check import LP, longest

# One evaluation = one folder. Defaults = the V5 + H final evaluation (30 Nov); later systems set these in the environment:
#   EVAL_NAME  output folder under outputs/      EVAL_COMMIT  frozen commit (src/, data/, app.py must match)
#   EVAL_SETS  which contract sets, e.g. "fresh"  EVAL_LABEL   system name stored in every result (e.g. "V8")
OUT = config.ROOT / "outputs" / os.getenv("EVAL_NAME", "final_eval")
COMMIT = os.getenv("EVAL_COMMIT", "0f86395")
SETS = os.getenv("EVAL_SETS", "test,dev,long").split(",")
LABEL = os.getenv("EVAL_LABEL", "V5 + H")
RUNS = 3


def fresh_set(n: int = 30) -> list[str]:
    """Second test set: n contracts drawn (random_state=42) from the same eligible pool as the first test set,
    excluding every contract used before (first test set, development set, long set)."""
    from eval.holdout import eligible
    used = set(pd.read_csv(config.ROOT / "outputs" / "holdout" / "selection.csv").contract) | set(DEV_SET) | set(longest(10))
    pool = eligible()
    pool = pool[~pool.contract.isin(used)]
    return pool.sample(n=min(n, len(pool)), random_state=42).contract.tolist()


def last_set() -> list[str]:
    """Third test set: EVERY remaining eligible contract never used before (first test set, fresh set, dev, long)."""
    from eval.holdout import eligible
    used = (set(pd.read_csv(config.ROOT / "outputs" / "holdout" / "selection.csv").contract) | set(fresh_set())
            | set(DEV_SET) | set(longest(10)))
    pool = eligible()
    return sorted(pool[~pool.contract.isin(used)].contract)


CAP_FOLDERS = ("Service", "Supply", "Outsourcing", "Maintenance", "Hosting", "Transportation")  # library types with liability rules


def cap10_set() -> list[str]:
    """V10 test set: EVERY CUAD contract never used by any evaluation (first, fresh, last, dev, the 10 longest)
    whose CUAD folder is a contract type that carries the liability rules, with at least 3 pages. No sampling."""
    from eval.holdout import available, master, pages_of
    used = (set(pd.read_csv(config.ROOT / "outputs" / "holdout" / "selection.csv").contract) | set(fresh_set())
            | set(last_set()) | set(DEV_SET) | set(longest(10)))
    out = []
    for f in sorted(available(master().Filename.tolist())):
        if f not in used and pdf_path(f).parent.name in CAP_FOLDERS and pages_of(f) >= 3:
            out.append(f)
    return out


def contracts() -> list[tuple[str, str]]:
    """(set, CUAD filename) for the chosen sets, in a fixed order."""
    out = []
    for s in SETS:
        if s == "test":
            out += [("test", f) for f in pd.read_csv(config.ROOT / "outputs" / "holdout" / "selection.csv").contract]
        elif s == "dev":
            out += [("dev", f) for f in DEV_SET]
        elif s == "long":
            out += [("long", f) for f in longest(4)]
        elif s == "fresh":
            out += [("fresh", f) for f in fresh_set()]
        elif s == "last":
            out += [("last", f) for f in last_set()]
        elif s == "long9":  # docs/EVALUATION_PROTOCOL_LONG9.md: lengths 5-10, never run through the system before
            out += [("long9", f) for f in longest(10)[4:]]
        elif s == "long9_smoke":  # cost measurement only, on a long contract already used in development
            out += [("long9_smoke", longest(4)[1])]
        elif s == "cap10":  # docs/EVALUATION_PROTOCOL_V10.md: every never-used contract that gets the liability rules
            out += [("cap10", f) for f in cap10_set()]
        elif s == "cap10_smoke":  # cost measurement only, on a contract already used (long9, Azul: both liability rules)
            out += [("cap10_smoke", longest(10)[8])]
    return out


def result_path(folder: Path, fname: str) -> Path:
    """One file per contract. Usually the first 60 characters of the name; when another contract already owns that
    file (some CUAD names share their first 60 characters), a short hash of the full name is added."""
    p = folder / f"{Path(fname).stem[:60]}.json"
    if p.exists() and json.loads(p.read_text(encoding="utf-8")).get("contract") != fname:
        p = folder / f"{Path(fname).stem[:50]}_{hashlib.sha1(fname.encode('utf-8')).hexdigest()[:8]}.json"
    return p


def long_path(fname: str) -> Path:
    return Path(LP + str(pdf_path(fname).resolve()))


def raw_parts(resp) -> list[dict]:
    """What Gemini actually returned: text and tool calls of the first candidate."""
    out = []
    try:
        for part in resp.candidates[0].content.parts or []:
            if getattr(part, "function_call", None):
                out.append({"tool_call": part.function_call.name, "args": dict(part.function_call.args or {})})
            elif getattr(part, "text", None):
                out.append({"text": part.text})
    except Exception as e:  # noqa: BLE001 - evidence capture must never break the run
        out.append({"capture_error": f"{type(e).__name__}: {e}"})
    return out


def make_trace_class():
    """Trace that also keeps every raw Gemini response (evaluation only; src/ is not changed)."""
    from src.trace import Trace

    class RawTrace(Trace):
        def call(self, fn, label, retries=4, model=None):
            resp = super().call(fn, label, retries=retries, model=model)
            self.records.append({"type": "gemini_raw", "label": label, "parts": raw_parts(resp),
                                 "response_id": getattr(resp, "response_id", None)})
            return resp
    return RawTrace


def check_code():
    """Refuse to run unless the system under test is exactly the release commit."""
    r = subprocess.run(["git", "diff", "--quiet", COMMIT, "--", "src", "data", "app.py"], cwd=config.ROOT)
    if r.returncode != 0:
        sys.exit(f"src/, data/ or app.py differ from {COMMIT}: not the system under test")


def run(method: str, runs: int = RUNS, only: int | None = None):
    from src.agent import review
    from src.baseline import review_single_call
    from src.criteria import context_line, criteria_for, load_library, profile_contract
    from src.document import ContractDocument
    from src.ingest import extract_pages
    Trace = make_trace_class()
    check_code()
    config.EVAL_NO_FALLBACK = True
    lib = load_library()
    items = contracts()
    for k in ([only] if only else range(1, runs + 1)):
        d = OUT / method / f"run{k}"
        config.TRACE_DIR = d / "traces"
        config.TRACE_DIR.mkdir(parents=True, exist_ok=True)
        for i, (set_id, f) in enumerate(items, 1):
            dst = result_path(d, f)
            if dst.exists():
                continue
            pdf = long_path(f)
            doc = ContractDocument(pdf.stem, extract_pages(pdf, use_vision=False))
            trace = Trace(f"final_{method}_r{k}_{pdf.stem[:20]}")
            t0 = time.time()
            for attempt in range(3):  # a crashed call (network) is retried; the answer itself is never re-asked here
                try:
                    profile = profile_contract(doc, trace, "th")
                    active, origin = criteria_for(profile, lib, trace, "th", general_ids=None)
                    ctx = context_line(profile)
                    rep = (review(doc, active, trace, lang="th", context=ctx) if method == "agent"
                           else review_single_call(pdf, doc, active, trace, lang="th", context=ctx))
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"  retry {attempt + 1} {type(e).__name__}: {str(e)[:120]}", flush=True)
                    doc.reset()
                    time.sleep(20)
            else:
                print(f"!! failed {f[:60]}", flush=True)
                continue
            trace.save()
            rec = {"set": set_id, "contract": f, "method": method, "run": k, "commit": COMMIT, "model": config.MODEL,
                   "system": LABEL, "release": config.release_name(),
                   "date": time.strftime("%Y-%m-%d %H:%M"), "sec": time.time() - t0,
                   "cost_usd": trace.totals["cost_usd"], "tokens_in": trace.totals.get("tokens_in"),
                   "profile": profile.model_dump(), "rule_origin": origin,
                   "rules": [{k2: r.get(k2) for k2 in ("id", "title", "if_absent", "source")} for r in active],
                   "report": json.loads(rep.model_dump_json())}
            dst.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{method} run{k} [{i}/{len(items)}] {time.time() - t0:.0f}s {rec['cost_usd']:.4f} USD "
                  f"{profile.contract_type}/{profile.type_source} {len(active)} rules  {f[:50]}", flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        run(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else RUNS)
    elif cmd == "run-one":  # one run number, so the 3 runs can go in parallel processes
        run(sys.argv[2], only=int(sys.argv[3]))
    elif cmd == "score":
        from eval.final_score import main
        main()

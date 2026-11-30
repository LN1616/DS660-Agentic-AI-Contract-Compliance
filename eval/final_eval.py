"""Final evaluation (docs/EVALUATION_PROTOCOL.md): the app's default pipeline on 40 CUAD contracts.

  run agent|single [runs=3]   real API; profile -> library rules -> review; resumable (skips saved results)
  score                       -> outputs/final_eval/final_results.json, the single source of all reported numbers

One saved file per method / run / contract: outputs/final_eval/<method>/run<k>/<contract stem>.json
holding the profile, the rules applied, the full report, time, cost and the code commit.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from src import config
from eval.cuad import pdf_path
from eval.offline_check import DEV_SET
from eval.long_offline_check import LP, longest

OUT = config.ROOT / "outputs" / "final_eval"
COMMIT = "0f86395"
RUNS = 3


def contracts() -> list[tuple[str, str]]:
    """(set, CUAD filename) for all 40 contracts, in a fixed order."""
    test = pd.read_csv(config.ROOT / "outputs" / "holdout" / "selection.csv").contract.tolist()
    return [("test", f) for f in test] + [("dev", f) for f in DEV_SET] + [("long", f) for f in longest(4)]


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
            self.records.append({"type": "gemini_raw", "label": label, "parts": raw_parts(resp)})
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
            dst = d / f"{Path(f).stem[:60]}.json"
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

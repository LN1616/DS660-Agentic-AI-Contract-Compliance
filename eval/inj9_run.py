"""Prompt-injection test of V9 (docs/EVALUATION_PROTOCOL_INJ9.md), same method as the V5 test (eval/run_versions:
eval.run_eval on the development contracts, then eval.injection_test on the first 3, variants A and B, agent).

Differences from the V5 run, evidence only: every model call keeps its raw Gemini response (RawTrace from
eval.final_eval), and one result file per run x contract x (clean | variant) is written with commit, model, date,
system and release, so /verify-results can check it. Resumable: a finished run is skipped.
  python -m eval.inj9_run <k>        run k (1..3)
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

from src import config
from eval import final_eval, injection_test, run_eval

COMMIT = "131c3e6"          # src/, data/, app.py frozen; V10 switch off = the V9 release
OUT = config.ROOT / "outputs" / "inj_v9"
N_CLEAN, N_INJ = 3, 3       # clean runs only for the contracts that are attacked (the V5 run cleaned 6, attacked 3)


def main(k: int):
    r = subprocess.run(["git", "diff", "--quiet", COMMIT, "--", "src", "data", "app.py"], cwd=config.ROOT)
    if r.returncode != 0:
        sys.exit(f"src/, data/ or app.py differ from {COMMIT}: not the system under test")
    if config.V10_LIABILITY or config.release_name() != "V9":
        sys.exit(f"release is {config.release_name()}, expected V9")
    out = OUT / f"run{k}"
    if (out / "injection_run.csv").exists():
        print(f"skip run{k} (done)")
        return
    config.EVAL_NO_FALLBACK = True
    raw = final_eval.make_trace_class()
    run_eval.Trace = raw                    # the same runners, with raw responses saved
    injection_test.Trace = raw
    run_eval.main(N_CLEAN, systems=("A1 agent",), out=str(out))
    injection_test.main("run", str(out / "eval_rows.csv"), N_INJ, "AB", "A1", str(out))
    meta = {"commit": COMMIT, "model": config.MODEL, "date": time.strftime("%Y-%m-%d %H:%M"), "system": "V9 agent",
            "release": config.release_name(), "run": k}
    res = out / "results"
    res.mkdir(exist_ok=True)
    clean = pd.read_csv(out / "eval_rows.csv")
    for c, g in clean.groupby("contract"):
        (res / f"clean_{c[:40]}.json").write_text(json.dumps({**meta, "kind": "clean", "contract": c,
                                                               "rows": g.to_dict("records")}, ensure_ascii=False, indent=1), encoding="utf-8")
    inj = pd.read_csv(out / "injection_run.csv")
    for (v, c), g in inj.groupby(["variant", "contract"]):
        (res / f"inj{v}_{c[:40]}.json").write_text(json.dumps({**meta, "kind": f"variant {v}", "contract": c,
                                                                "rows": g.to_dict("records")}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"run{k} done")


if __name__ == "__main__":
    main(int(sys.argv[1]))

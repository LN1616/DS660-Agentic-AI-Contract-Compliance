# Evaluation protocol — ds660-v9-long-2026-12-01

Fixed on 1 Dec 2026, before any run. Approved on 1 Dec 2026 ("go ahead").
Results are produced only by the scripts named here. Same method as `docs/EVALUATION_PROTOCOL_V9.md`, with the changes listed.

**Question (hypothesis H1, set at the start of the project):** on long contracts, does the agent find or rule out the
policy clauses more accurately than a single call? H1 was tested during development only with the V6 agent on 4 long
contracts (no difference). This test asks the same question of the final release V9, on long contracts it has never seen.

## 1. Systems under test
Both run from commit `e7a87c6` (src/, data/, app.py must match; the run refuses otherwise), app default path:
`profile_contract` → `criteria_for` (company-wide rules off) → review with the profile line as context.
Every answer comes from the Gemini API (model `MODEL` from `.env`, gemini-3.5-flash-lite), temperature 0, fallback off.

| System | Switches | Review |
|---|---|---|
| V9 agent | `V9=1` (the release default) | `agent.review` |
| Single call | `V9=0`, the same single-call system as in the last-set evaluation | `baseline.review_single_call` |

Nothing differs from the app except the evaluation trace, which also saves every raw Gemini response.

## 2. Contracts
**long9 = the 5th to 10th longest CUAD contracts** (by full-text size, `eval.long_offline_check.longest(10)[4:]`, `eval.final_eval` set `long9`).
No sampling. None of them was ever run through the system: they were excluded from the three test sets and the
development sets; ranks 5–6 appeared only in a free offline check of search reach (no model answers, 21 Nov).

| Contract | Pages |
|---|---|
| VerizonAbsLlc … Service Agreement | 106 |
| Array BioPharma … License, Development and Commercialization Agreement | 107 |
| RevolutionMedicinesInc … Development Agreement | 85 |
| MRSFIELDSORIGINALCOOKIESINC … Franchise Agreement | 45 |
| AzulSa … Maintenance Agreement | 111 |
| GRANTIERRAENERGYINC … Transportation Contract | 106 |

The 4 longest contracts (development long set, ranks 1–4) are not part of this test. Cost was measured on one of them
(set `long9_smoke`, output deleted).

## 3. Runs
Every contract × system × 3 independent runs (36 results).

## 4. Ground truth and metrics
- Reference: CUAD `master_clauses.csv` (sha256 4da237bec677bf5b02212d523857cd57a801adde60e8021de063c8cc06823720);
  rule-to-CUAD mapping `eval/cuad_rule_map.yaml` (sha256 916d1c461fba54327c0a7992d00818816b75b64b334462718247e7fb5ef9265d, fixed 30 Nov).
  Rules without a one-to-one CUAD column are not scored.
- Metrics unchanged from the V9 protocol: M1 type detection; **M2 clause found (non-empty quote) vs CUAD present — accuracy (primary), recall, precision**;
  M3 quote in PDF ≥ 88; M4 quote on CUAD span ≥ 80; M5 stability over 3 runs; M6 cost (baht, 33 baht per USD) and time.
- Not measured: whether a found clause complies with the policy (CUAD has no such label).

## 5. Statistics and decision rule (fixed now)
Mean over 3 runs with min–max; 95% bootstrap CI over contracts (10,000, seed 42); exact McNemar on majority-of-3 cells
(cell = contract × CUAD column) for V9 vs single call.
**H1 is reported as supported only if V9's accuracy is higher and McNemar p < 0.05.** Otherwise it is reported as not
supported, with the numbers. With 6 contracts the test can only detect a large difference; this limit is stated with the result.
This set is never pooled with any other set.

## 6. Evidence
Every raw Gemini response (text, tool calls, response id), model version and tokens per call in
`outputs/eval_long9/<method>/run<k>/traces/`; commit, system label and switch state in every result file
`outputs/eval_long9/<method>/run<k>/<contract>.json`.

## 7. Cost and time (smoke test, measured 1 Dec on CERES, 154 pages = longer than every test contract)
V9 agent 2.91 baht, 71 s · single call 0.97 baht, 31 s per contract → at most 6 × 3 × 3.88 ≈ 70 baht,
about 30 minutes with the 6 runs in parallel.

## 8. Reproduce
```
V9=1 EVAL_NAME=eval_long9 EVAL_SETS=long9 EVAL_COMMIT=e7a87c6 EVAL_LABEL=V9            python -m eval.final_eval run-one agent <k>
V9=0 EVAL_NAME=eval_long9 EVAL_SETS=long9 EVAL_COMMIT=e7a87c6 EVAL_LABEL="single call" python -m eval.final_eval run-one single <k>
python -m eval.long9_score            # -> outputs/eval_long9/long9_results.json (single source of every reported number)
python -m eval.long9_score --check    # rebuild from the raw files and compare
```

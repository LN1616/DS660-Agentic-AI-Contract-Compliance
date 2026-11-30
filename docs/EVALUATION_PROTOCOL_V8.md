# Evaluation protocol — V8 harness on a second test set

Fixed on 1 Dec 2026, before any run of this evaluation. Results are produced only by the scripts named here.
Follows the same method as `docs/EVALUATION_PROTOCOL.md` (V5 + H final evaluation, 30 Nov 2026), with the changes listed.

## 1. Systems under test
All three run from commit `9dd7bea` (src/, data/, app.py must match; the run refuses otherwise), app default path:
`profile_contract` → `criteria_for` (company-wide rules off) → review with the profile line as context.

| System | Switches | Review |
|---|---|---|
| V8 agent | `V8=1` (open types, first pass, locate-then-judge, enforced reading) | `agent.review` |
| V5 + H agent | all V8 switches off (same code path as the released V5 + H; offline tests confirm prompts and rules unchanged) | `agent.review` |
| Single call | all V8 switches off | `baseline.review_single_call` |

Model `MODEL` from `.env` (gemini-3.5-flash-lite), temperature 0, fallback off, report language Thai.

## 2. V8 changes (built from the 30 Nov results; none uses the second test set)
1. Open type detection: the model states the type in its own words and lists 1–3 library types; a title that names types decides them (a mixed title gives each).
2. First pass: one call over the whole contract proposes candidate passages for every rule.
3. Locate then judge: each mapped rule gets CUAD's published definition of its topic (`data/rule_topics.yaml`); a clause on the topic that fails the policy is judged, not called MISSING.
4. Enforced reading: "no clause" is accepted only after every candidate is read, and a "no clause" that contradicts the first pass is sent back once.
Development used the 30 Nov results (test, development and long sets). Those contracts are therefore no longer unseen.

## 3. Contracts
| Set | Contracts | Role | Systems |
|---|---|---|---|
| Fresh test | 30, drawn with `random_state=42` from the same eligible pool as the first test set (CUAD Service, Supply, Outsourcing, Maintenance, Manufacturing, Consulting; 3–40 pages), excluding every contract used before (`eval.final_eval.fresh_set`) | **Headline.** Never seen during development of any version. | all three |
| Development | 6 (`DEV_SET`) | in-sample check of V8 | V8 agent; V5 + H from the 30 Nov final evaluation for reference |
| Long | 4 longest CUAD contracts | stress test | V8 agent; V5 + H from 30 Nov for reference |

## 4. Runs
Every contract × system × 3 independent runs.

## 5. Ground truth and metrics
Unchanged from `docs/EVALUATION_PROTOCOL.md` section 4: CUAD `master_clauses.csv`; rule-to-CUAD mapping `eval/cuad_rule_map.yaml` (unchanged, fixed 30 Nov); M1 type detection (V8: also counted correct when the CUAD type is among its library types, reported separately); M2 clause found (non-empty quote) vs CUAD present, with accuracy, recall, precision; M3 quote in PDF ≥ 88; M4 quote on CUAD span ≥ 80; M5 stability over 3 runs; M6 cost and time.

## 6. Statistics
Mean over 3 runs with min–max; 95% bootstrap CI over contracts (10,000, seed 42); exact McNemar on majority-of-3 cells for V8 vs V5 + H agent and V8 vs single call on the fresh test set (cells = same contract and same CUAD column). Sets never pooled.

## 7. Evidence
Every raw Gemini response (text, tool calls, response id), model version and tokens per call; commit, system label and switch state in every result file.

## 8. Cost and time (smoke test 1 Dec, measured)
V8 agent 1.66 baht per short contract (60 s); V5 + H agent 1.28 baht (56 s); single call 0.25 baht (12 s).
Estimate: fresh test 30 × 3 × (1.66 + 1.28 + 0.25) ≈ 290 baht; V8 on development + long ≈ 65 baht; total ≈ 350 baht, about 2 hours with parallel runs.

## 9. Reproduce
```
V8=1 EVAL_NAME=eval_v8 EVAL_SETS=fresh,dev,long EVAL_COMMIT=9dd7bea EVAL_LABEL=V8 python -m eval.final_eval run-one agent <k>
EVAL_NAME=eval_v5_fresh EVAL_SETS=fresh EVAL_COMMIT=9dd7bea EVAL_LABEL="V5 + H" python -m eval.final_eval run-one agent <k>
EVAL_NAME=eval_v5_fresh EVAL_SETS=fresh EVAL_COMMIT=9dd7bea EVAL_LABEL="single call" python -m eval.final_eval run single
python -m eval.v8_score            # -> outputs/eval_v8/v8_results.json (single source of every reported number)
```

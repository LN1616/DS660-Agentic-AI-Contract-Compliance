# Evaluation protocol — V9 on the last unseen test set

Fixed on 1 Dec 2026, before any run of this evaluation. Results are produced only by the scripts named here.
Same method as `docs/EVALUATION_PROTOCOL.md` and `docs/EVALUATION_PROTOCOL_V8.md`, with the changes listed.

## 1. Systems under test
All four run from commit `1c9dcc6` (src/, data/, app.py must match; the run refuses otherwise), app default path:
`profile_contract` → `criteria_for` (company-wide rules off) → review with the profile line as context.
Every answer is produced by the Gemini API (model `MODEL` from `.env`, gemini-3.5-flash-lite), temperature 0, fallback off.

| System | Switches | Review |
|---|---|---|
| V9 agent | `V9=1` (all V8 parts + clause_on_topic field, MISSING-with-quote send-back, independent topic check) | `agent.review` |
| V8 agent | `V8=1` | `agent.review` |
| V5 + H agent | all switches off (= the current app release) | `agent.review` |
| Single call | all switches off | `baseline.review_single_call` |

## 2. V9 changes (built from V8's results on the fresh test set; none uses the last set)
1. Required field `clause_on_topic`: is the quoted text itself a clause on the rule's topic? If false, the code clears the quote and sets the rule's no-clause status.
2. A finding marked MISSING that still quotes a clause is sent back once.
3. One short independent call per found clause asks only whether the quoted text is itself a clause on the topic (CUAD definition); "no" sends the finding back once.
Development used the first test set, the fresh test set, the development set and the long set. Only the last set is unseen.

## 3. Contracts
**Last set: all 33 remaining contracts** of the same eligible pool (CUAD Service, Supply, Outsourcing, Maintenance, Manufacturing, Consulting; 3–40 pages) that were never used before by any version (`eval.final_eval.last_set`). No sampling: every remaining contract is used. This is the last unseen set of this pool.

## 4. Runs
Every contract × system × 3 independent runs.

## 5. Ground truth and metrics
Unchanged: CUAD `master_clauses.csv`; rule-to-CUAD mapping `eval/cuad_rule_map.yaml` (fixed 30 Nov); M1 type detection (also counted when the CUAD type is among the applied library types); M2 clause found (non-empty quote) vs CUAD present, with accuracy, recall, precision; M3 quote in PDF ≥ 88; M4 quote on CUAD span ≥ 80; M5 stability over 3 runs; M6 cost and time.

## 6. Statistics
Mean over 3 runs with min–max; 95% bootstrap CI over contracts (10,000, seed 42); exact McNemar on majority-of-3 cells (cell = contract × CUAD column) for V9 vs V8, V9 vs V5 + H, V9 vs single call, V8 vs V5 + H.
Primary question: does V9 have higher precision than V8 without a lower recall, and is its accuracy different from the others?

## 7. Evidence
Every raw Gemini response (text, tool calls, response id), model version and tokens per call; commit, system label and switch state in every result file.

## 8. Cost and time (smoke tests, measured)
V9 1.64 · V8 1.70 · V5 + H 1.24 · single call 0.22 baht per contract → 33 × 3 × 4.80 ≈ 475 baht, about 2 hours with parallel runs.

## 9. Reproduce
```
V9=1 EVAL_NAME=eval_v9      EVAL_SETS=last EVAL_COMMIT=1c9dcc6 EVAL_LABEL=V9          python -m eval.final_eval run-one agent <k>
V8=1 EVAL_NAME=eval_v9_v8   EVAL_SETS=last EVAL_COMMIT=1c9dcc6 EVAL_LABEL=V8          python -m eval.final_eval run-one agent <k>
     EVAL_NAME=eval_v9_v5   EVAL_SETS=last EVAL_COMMIT=1c9dcc6 EVAL_LABEL="V5 + H"    python -m eval.final_eval run-one agent <k>
     EVAL_NAME=eval_v9_v5   EVAL_SETS=last EVAL_COMMIT=1c9dcc6 EVAL_LABEL="single call" python -m eval.final_eval run single
python -m eval.v9_score            # -> outputs/eval_v9/v9_results.json (single source of every reported number)
```

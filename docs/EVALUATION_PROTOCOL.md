# Final evaluation protocol

Fixed on 30 Nov 2026, before any run of this evaluation. Results are produced only by the scripts named here.

## 1. System under test
- Code: commit `0f86395` (release: harness V5 + H). The run refuses to start if `src/`, `data/` or `app.py` differ from that commit.
- Pipeline: the app's default path, unchanged.
  1. `criteria.profile_contract`: contract type from the 25 CUAD types. When the title names a type, code decides (title rule); otherwise the model decides.
  2. `criteria.criteria_for`: the rules for that type from `data/policy_library.yaml`. Company-wide rules off (the app's default).
  3. Review with the profile line as context: `agent.review` (agent) or `baseline.review_single_call` (single call).
- Model `MODEL` from `.env`, temperature 0, fallback model disabled (`EVAL_NO_FALLBACK`), report language Thai.

## 2. Contracts (CUAD v1, 40 in total, reported as three separate sets)
| Set | Contracts | Role |
|---|---|---|
| Test | 30, drawn with `random_state=42` from CUAD type folders Service, Supply, Outsourcing, Maintenance, Manufacturing, Consulting; 3-40 pages; not in the other two sets (`eval/holdout.py select`) | Headline result. Never used during development. |
| Development | 6 (`eval.offline_check.DEV_SET`) | Used while building the system: in-sample, reported separately. |
| Long | the 4 longest CUAD contracts (75-154 pages) | Stress test. |

## 3. Runs
Every contract x method (agent, single call) x 3 independent runs. Same inputs every run.

## 4. Ground truth and what is scored
CUAD `master_clauses.csv`: for each contract and clause type, the text spans marked by the annotators (empty = clause absent).

**M1 Type detection.** Detected type = CUAD type folder of the contract (mapping in `eval/cuad_rule_map.yaml`). Reported separately for title-rule and model decisions.

**M2 Clause detection.** For every applied rule mapped to one CUAD clause type (`eval/cuad_rule_map.yaml`, fixed before running):
- system "found the clause" = its finding has a non-empty quote (`extracted_text`);
- CUAD "clause present" = at least one span.
Scored as accuracy, recall (present clauses found) and precision (found clauses that CUAD marks). Unmapped rules are counted and shown, not scored.

**M3 Quote is real.** Quote matches the contract PDF text with fuzzy score >= 88 (the system's own verifier measure).

**M4 Quote on the expert span.** For found clauses CUAD marks: partial-ratio score between the quote and the best CUAD span >= 80.

**M5 Run-to-run stability.** Share of scored cells with the same M2 answer in all 3 runs.

**M6 Cost and time.** Seconds and baht (33 THB/USD) per contract, from the trace.

Not scored: whether a found clause is COMPLIANT / DEVIATED / VIOLATED against the company policy. CUAD has no such label.

## 5. Statistics
- Each metric: mean over the 3 runs, with min-max.
- 95% confidence interval: bootstrap over contracts (10,000 resamples, seed 42), cells of a contract resampled together.
- Agent vs single call (test set, M2): exact McNemar test on the same cells, using each cell's majority answer over 3 runs.
- Test, development and long sets are never pooled into one headline number.

## 6. Reproduce
```
python -m eval.final_eval run agent        # 40 contracts x 3 runs, resumable
python -m eval.final_eval run single
python -m eval.final_eval score            # -> outputs/final_eval/final_results.json (single source of all numbers)
```

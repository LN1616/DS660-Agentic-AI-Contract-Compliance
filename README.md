# Contract Compliance Agent

An AI agent that reviews a supplier contract against a company procurement policy and reports, for each policy rule, whether the contract is COMPLIANT, DEVIATED, VIOLATED or MISSING the clause. Every quoted clause is checked against the source PDF before it reaches the report.

## How it works

```
PDF ─► ingest (text / table / scan) ─► passages + search index
                                             │
        for each policy rule:                ▼
        Gemini ──search_contract / read_passage──► tool results ──┐
          ▲                                                       │
          └──────── submit_finding ─► VERIFIER ───────────────────┘
                                       1 quote really in the PDF?            (code)
                                       2 candidate passages read before MISSING? (code)
                                       3 quote itself a clause on the topic? (code, model's flag)
                                       4 no MISSING together with a quote?   (code)
                                       5 separate topic check of the quote   (one short model call)
                                       fail → reason sent back (max 4)
                                       pass → finding
```

| Part | File | Role |
|---|---|---|
| Ingestion | `src/ingest.py` | pdfplumber for text and tables, vision model for scanned pages |
| Document tools | `src/document.py` | splits the contract into passages, TF-IDF search, quote matching |
| Agent + harness | `src/agent.py` | tool loop per rule, step budget, verifier, send-back |
| Baseline | `src/baseline.py` | the original single-call version, for comparison |
| Schema | `src/schemas.py` | Pydantic output contract |
| Trace | `src/trace.py` | tokens, latency and cost of every call → `traces/` |
| Policy | `data/policy_library.yaml` | company rules per contract type (25 CUAD types); `data/policy_playbook.yaml` = the fixed 5-rule file used by the development tests |

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
pip install -r requirements.txt
copy .env.example .env            # then paste your key from https://aistudio.google.com/apikey
```

The CUAD dataset is expected at `../CUAD_v1/CUAD_v1/` (set `CUAD_DIR` in `.env` to change it).

## Setup step by step (Windows)

1. In a terminal:
   ```bash
   cd D:\
   git clone https://github.com/LN1616/DS660-Agentic-AI-Contract-Compliance.git
   cd DS660-Agentic-AI-Contract-Compliance
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```
   Clone into a short path such as `D:\` (Streamlit fails to install in very long folder paths).
2. Create your own free key at https://aistudio.google.com/apikey and paste it into `.env` (`GEMINI_API_KEY=...`). Never commit or share the key.
3. Optional: put the CUAD folder (`CUAD_v1/CUAD_v1/` with `full_contract_pdf/` and `master_clauses.csv`) anywhere and set `CUAD_DIR=` in `.env`. Without it the app still works with uploaded PDFs; the evaluation scripts need it.
4. Check and run:
   ```bash
   python check_api.py
   streamlit run app.py
   ```

## Run

```bash
python -m eval.offline_check            # no API key needed: retrieval + verifier sanity on 6 CUAD contracts
python -m eval.test_harness_offline     # no API key needed: agent loop with a scripted fake model

python run_review.py --cuad FUSION              # agent on one CUAD contract
python run_review.py --cuad FUSION --baseline   # single-call baseline, same contract
python -m eval.run_eval 6                       # baseline vs agent on 6 contracts → outputs/eval_summary.csv
```

### Comparing harness versions

Every version (single call SC1–SC2, agent V1–V7) is re-run from its own commit under one fixed test, 3 times, and scored by the same code. Protocol, metric definitions and the rule for calling a difference real: [docs/EVALUATION.md](docs/EVALUATION.md). Results and each version's harness steps: [docs/version_results.md](docs/version_results.md).

```bash
python -m eval.run_versions 3      # each commit in eval/versions.py, 3 runs → outputs/versions/<commit>/run<k>/
python -m eval.compare_versions    # mean and min–max per version → docs/version_results.md
```
Long contracts (the 4 longest CUAD contracts, 75–154 pages):

```bash
VERSIONS_LONG=1 VERSIONS_SYSTEMS=A1 python -m eval.run_versions 3 <commit>   # → outputs/versions_long/<commit>/run<k>/
```

Offline tests (no API key): `eval.test_harness_offline`, `eval.test_parallel_offline`, `eval.test_failure_offline`,
`eval.test_v6_offline`, `eval.test_package_h_offline`.

## Interface

```bash
pip install streamlit
streamlit run app.py          # opens http://localhost:8501
```

Pick a CUAD sample or upload a PDF, choose the policy rules, choose Agent or Baseline, then press the analyse button. The page shows the agent's progress, risk counts, an executive summary in Thai, a filterable findings table, the verifier result and quoted text for each rule, legal approval for high-risk items, and an Excel download.

On Windows, if `pip install streamlit` fails with "filename too long", create the virtual environment in a short path (for example `D:\venvs\cca`).

## Release: V9

The app runs **V9** (since 1 Dec 2026). V9 = the V5 harness and package H, plus:

| Part | What it does | Switch |
|---|---|---|
| Open contract-type detection | the model names the type in its own words and lists 1–3 library types; a title that names types decides them; a mixed contract gets each type's rules | `V8_TYPES` |
| First pass | one call over the whole contract points at candidate passages for every rule | `V8_CANDIDATES` |
| Locate, then judge | each rule gets its topic definition (CUAD's published category definitions, `data/rule_topics.yaml`); a clause on the topic that fails the policy is judged, not called missing | `V8_LOCATE` |
| Enforced reading | "no clause" is accepted only after every candidate passage is read | `V8_ENFORCE` |
| clause_on_topic | the finding states whether the quote is itself a clause on the topic; if not, the code clears the quote and uses the rule's no-clause status | `V9_TOPIC_FLAG` |
| Consistency | MISSING together with a quote is sent back | `V9_CONSISTENCY` |
| Topic check | one short independent call per found clause: is the quoted text itself a clause on the topic? | `V9_TOPIC_CHECK` |

`V9=0` in `.env` switches all of these off (= the earlier release V5 + H); `V9=0` with `V8=1` gives V8.
The V6 and V7 features (`V6_TOOLS`, `CROSS_CHECK`, `V7_MISSING_PROMPT`) stay off: measured no more accurate, more expensive.

Prompt and model-call design: [docs/PROMPT_DESIGN.md](docs/PROMPT_DESIGN.md).

## Final evaluation (real pipeline, CUAD, 3 runs per system)

The app's own pipeline (type detection → library rules → review) on CUAD contracts, Gemini gemini-3.5-flash-lite,
3 independent runs per contract and system. Scored only by code against CUAD `master_clauses.csv`: a rule mapped to one
CUAD column (`eval/cuad_rule_map.yaml`, fixed before any run) is "found" when the system quotes a clause, and CUAD
"present" when its annotators marked text. Every protocol was written before its run
([V5 + H](docs/EVALUATION_PROTOCOL.md), [V8](docs/EVALUATION_PROTOCOL_V8.md), [V9](docs/EVALUATION_PROTOCOL_V9.md)).
Each test set was unseen by the versions tested on it; the sets are never pooled.

**Last test set: every remaining eligible contract (33), never used before by any version — all four systems on the same contracts.**

| System | Clause found / absent matches CUAD (mean of 3 runs) | Recall | Precision | Quote in PDF | Same in 3 runs | Baht · seconds per contract |
|---|---|---|---|---|---|---|
| V9 agent | **87.3%** (86%–88%, CI 81%–93%) | 91% | 80% | 100% | 94% | 1.72 · 61 s |
| V8 agent | **82.3%** (81%–84%, CI 75%–89%) | 90% | 73% | 96% | 88% | 1.49 · 55 s |
| V5 + H agent | **83.3%** (82%–84%, CI 77%–89%) | 77% | 83% | 99% | 91% | 1.18 · 53 s |
| single call | **76.5%** (74%–78%, CI 70%–83%) | 90% | 66% | 93% | 88% | 0.22 · 12 s |

Exact McNemar on the same cells: V9 vs single call p < 0.001 · V9 vs V8 p = 0.15 ·
V9 vs V5 + H p = 0.66. V9 is significantly better than the single call; its lead over the other
agents is not significant on 33 contracts.

**Second test set (30 contracts, unseen by V8; V9 was designed from these results).**

| System | Clause found / absent matches CUAD (mean of 3 runs) | Recall | Precision | Quote in PDF | Same in 3 runs | Baht · seconds per contract |
|---|---|---|---|---|---|---|
| V8 agent | **80.1%** (79%–82%, CI 74%–86%) | 90% | 67% | 95% | 85% | 1.70 · 61 s |
| V5 + H agent | **78.1%** (75%–80%, CI 72%–84%) | 62% | 73% | 97% | 87% | 1.24 · 56 s |
| single call | **77.6%** (77%–78%, CI 72%–83%) | 93% | 63% | 97% | 90% | 0.22 · 12 s |

**First test set (30 contracts, unseen by V5 + H; V8 was designed from these results).**

| System | Clause found / absent matches CUAD (mean of 3 runs) | Recall | Precision | Quote in PDF | Same in 3 runs | Baht · seconds per contract |
|---|---|---|---|---|---|---|
| V5 + H agent | **82.4%** (81%–84%, CI 77%–88%) | 70% | 82% | 100% | 87% | 1.28 · 56 s |
| single call | **83.1%** (82%–84%, CI 78%–88%) | 96% | 71% | 95% | 91% | 0.25 · 12 s |

Recall = clauses CUAD marks that the system found; precision = clauses the system found that CUAD marks. Not measured:
whether a found clause complies with the company policy (CUAD has no such label), so those verdicts still need a person.
Reproduce: `python -m eval.final_score --check`, `python -m eval.v8_score --check`, `python -m eval.v9_score --check`
recompute every number above from the saved system outputs. The V5 + H runs need `V9=0` now that V9 is the default.

## Development history (fixed rule file, 6 short and 4 long contracts)

| | Single call (SC2) | Agent (V5) |
|---|---|---|
| Clause present / absent correct, 6 short CUAD contracts (of 24) | 21.0 (21–21) | 21.0 (20–22) |
| Same, 4 long CUAD contracts, 75–154 pages (of 16) | 10.7 (10–11) | 9.7 (9–10)¹ |
| Quotes found in the PDF, long contracts | 89% | 100%¹ |
| Fooled by a fake legal notice planted in the contract (of 15) | 3.3 | 0 |
| Seconds / baht per short contract | 14 s · 0.18 | 32 s · 0.68 |

¹ long-contract agent numbers are V6 (V5 tools + long-contract tools); V5 itself was not run on the long set.
No version is clearly more accurate than another (run ranges overlap). What the agent adds is evidence that can be
checked (every quote is verified against the PDF), resistance to instructions hidden in the contract, and wrong
answers flagged for a person instead of passed silently. Full tables: [docs/version_results.md](docs/version_results.md).

| Check | Result |
|---|---|
| Retrieval: CUAD gold clause in top-5 of one search (21 rule × contract pairs) | 95% (76% before fixing heading detection) |
| Verifier finds CUAD gold quotes in PDF text | 95% (39/41) |

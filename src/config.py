"""Settings and the shared Gemini client."""
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

MODEL = os.getenv("MODEL", "gemini-3.8-flash")
VISION_MODEL = os.getenv("VISION_MODEL", MODEL)
PRICE_IN_PER_M = float(os.getenv("PRICE_IN_PER_M", "0.30"))
PRICE_OUT_PER_M = float(os.getenv("PRICE_OUT_PER_M", "2.50"))

MAX_STEPS = int(os.getenv("MAX_STEPS", "10"))      # LLM calls allowed per policy rule (contracts up to LONG_FROM_PAGES)
# Call budget scaled by contract length: +1 call per PAGES_PER_EXTRA_STEP pages beyond LONG_FROM_PAGES, at most MAX_STEPS_LONG
LONG_FROM_PAGES = int(os.getenv("LONG_FROM_PAGES", "30"))
PAGES_PER_EXTRA_STEP = int(os.getenv("PAGES_PER_EXTRA_STEP", "7"))
# Off by default (= MAX_STEPS): tested 21 Nov at 16, budget hits 10/16 -> 4/16 but presence 9 -> 8/16, cost +36%,
# and wrong answers passed the verifier instead of being flagged. Set e.g. 16 to switch it on.
MAX_STEPS_LONG = int(os.getenv("MAX_STEPS_LONG", "10"))
MAX_REJECTIONS = int(os.getenv("MAX_REJECTIONS", "2"))  # verifier send-backs per rule
PARALLEL_RULES = int(os.getenv("PARALLEL_RULES", "5"))  # rules checked at the same time (1 = one after another)
CALL_TIMEOUT_MS = int(os.getenv("CALL_TIMEOUT_MS", "120000"))  # one AI call; a dropped connection otherwise hangs
MIN_CALL_GAP = float(os.getenv("MIN_CALL_GAP", "4.5"))  # seconds between AI calls (free tier ~15 requests/min)
# V5 harness
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "")  # used when MODEL still fails after RETRIES_BEFORE_FALLBACK; "" = off
RETRIES_BEFORE_FALLBACK = int(os.getenv("RETRIES_BEFORE_FALLBACK", "2"))
CONTEXT_BUDGET_CHARS = int(os.getenv("CONTEXT_BUDGET_CHARS", "16000"))  # ~4,000 tokens of conversation per rule
CHECKPOINT_DIR = Path(os.getenv("CHECKPOINT_DIR", ROOT / "outputs" / "checkpoints"))

# Release switches (22 Nov): the app runs the measured V5 harness. V6 long-contract tools (follow_reference,
# lookup_definition, search page 2), the V6 cross-check reviewer and the V7 MISSING wording are kept but OFF:
# 3 runs on every version showed the same accuracy at higher cost (V6 0.86, V7 0.88 vs V5 0.68 baht per contract).
V6_TOOLS = os.getenv("V6_TOOLS") == "1"
CROSS_CHECK = os.getenv("CROSS_CHECK") == "1"
V7_MISSING_PROMPT = os.getenv("V7_MISSING_PROMPT") == "1"

# V8 (1 Dec 2026), built from the final evaluation's measured weaknesses. Each part has its own switch so its effect
# can be measured alone; V8=1 turns all of them on. Off by default until measured on a fresh test set.
#   V8_TYPES      open type detection: own-words type + 1-3 library types (a mixed contract gets both rule sets)
#   V8_CANDIDATES first pass over the whole contract proposes candidate passages for every rule
#   V8_LOCATE     locate-then-judge: a clause on the topic that fails the policy is judged, never MISSING;
#                 each rule gets its topic definition (CUAD's published category definitions)
#   V8_ENFORCE    code-enforced reading: every candidate must be read before "no clause" is accepted, and a
#                 "no clause" answer that contradicts the first pass is sent back once
# RELEASE = V9 (on by default since 1 Dec 2026, after the evaluation on the last unseen test set:
# docs/EVALUATION_PROTOCOL_V9.md). V9=0 switches V9 and V8 off = the earlier release V5 + H; V9=0 V8=1 gives V8.
_V9 = os.getenv("V9", "1") == "1"   # V9 builds on V8: V9 also turns every V8 part on
_V8 = os.getenv("V8") == "1" or _V9
V8_TYPES = _V8 or os.getenv("V8_TYPES") == "1"
V8_CANDIDATES = _V8 or os.getenv("V8_CANDIDATES") == "1"
V8_LOCATE = _V8 or os.getenv("V8_LOCATE") == "1"
V8_ENFORCE = _V8 or os.getenv("V8_ENFORCE") == "1"
MAX_CANDIDATES = int(os.getenv("MAX_CANDIDATES", "6"))  # per rule, from the first pass

# V9 (1 Dec 2026), built from V8's measured false claims (eval/diagnose_false_claims.py): the agent quoted OTHER
# clauses as evidence that the topic clause is absent. On by default (release V9).
#   V9_TOPIC_FLAG   required field clause_on_topic; false -> the code clears the quote and uses the rule's no-clause status
#   V9_CONSISTENCY  MISSING together with a quote is a contradiction -> sent back once
#   V9_TOPIC_CHECK  one short call per found clause: is the quoted text itself a clause on the topic? no -> sent back once
V9_TOPIC_FLAG = _V9 or os.getenv("V9_TOPIC_FLAG") == "1"
V9_CONSISTENCY = _V9 or os.getenv("V9_CONSISTENCY") == "1"
V9_TOPIC_CHECK = _V9 or os.getenv("V9_TOPIC_CHECK") == "1"

# V10 (2 Dec 2026), built from V9's errors on the liability rules in already-seen test sets (last set, long9):
# the agent read "cap" as a money amount only (missed exclusions of damage types, sole remedy, limited recourse) and
# quoted the cap clause or an indemnity as an "uncapped" exception. V10 = V9 + liability topic definitions and search
# words from data/rule_topics_v10.yaml. Off by default until measured on contracts it has never seen.
V10_LIABILITY = _V9 and os.getenv("V10") == "1"


def release_name() -> str:
    """Shown in the app: V5 + H by default, plus any measured extra that is switched on."""
    v8 = [n for on, n in ((V8_TYPES, "types"), (V8_CANDIDATES, "candidates"), (V8_LOCATE, "locate"), (V8_ENFORCE, "enforce")) if on]
    v9 = [n for on, n in ((V9_TOPIC_FLAG, "topic flag"), (V9_CONSISTENCY, "consistency"), (V9_TOPIC_CHECK, "topic check")) if on]
    if len(v8) == 4 and len(v9) == 3:
        return "V10" if V10_LIABILITY else "V9"
    if len(v8) == 4 and not v9:
        return "V8"
    extra = [name for on, name in ((V6_TOOLS, "V6 tools"), (CROSS_CHECK, "cross-check"), (V7_MISSING_PROMPT, "V7 prompt")) if on]
    extra += [f"V8 {n}" for n in v8] + [f"V9 {n}" for n in v9]
    return "V5 + H" + ("".join(f" + {e}" for e in extra))

# Package H (model-call settings). While measuring, a fallback model would mix two models into one run ("lock
# the provider"): eval.run_versions sets EVAL_NO_FALLBACK=1. The app keeps the fallback.
EVAL_NO_FALLBACK = os.getenv("EVAL_NO_FALLBACK") == "1"
# What each model family accepts and how big its input window is ("check modality before sending").
# First matching prefix wins. An unknown model is treated as text-only with a small window, so a model swap
# (package F) fails safe: the single call sends extracted text instead of the PDF, scanned pages are skipped with a note.
MODEL_CAPS = [
    ("gemini-", {"inputs": {"text", "pdf", "image"}, "context": 1_048_576}),
    ("gemma-", {"inputs": {"text", "image"}, "context": 128_000}),
]
UNKNOWN_MODEL_CAPS = {"inputs": {"text"}, "context": 32_000}
PREFLIGHT_MAX_SHARE = float(os.getenv("PREFLIGHT_MAX_SHARE", "0.9"))  # refuse a request above 90% of the window


def model_caps(model: str) -> dict:
    for prefix, caps in MODEL_CAPS:
        if model.lower().startswith(prefix):
            return caps
    return UNKNOWN_MODEL_CAPS


def accepts(model: str, kind: str) -> bool:
    """kind: 'text' | 'pdf' | 'image'."""
    return kind in model_caps(model)["inputs"]

CUAD_DIR = Path(os.getenv("CUAD_DIR", ROOT.parent / "CUAD_v1" / "CUAD_v1"))
PLAYBOOK_PATH = ROOT / "data" / "policy_playbook.yaml"
OUTPUT_DIR = ROOT / "outputs"
TRACE_DIR = ROOT / "traces"

_client = None


def client():
    """Create the Gemini client once. Fails with a clear message if no key is set."""
    global _client
    if _client is None:
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Copy .env.example to .env and paste a key "
                "from https://aistudio.google.com/apikey"
            )
        from google import genai
        from google.genai import types
        _client = genai.Client(http_options=types.HttpOptions(timeout=CALL_TIMEOUT_MS))
    return _client


def load_playbook(path: Path = PLAYBOOK_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["rules"]

"""V8 offline test (no API): each V8 part behaves as designed on a real contract with a scripted fake model.

1 types      title 'Manufacturing and Supply Agreement' -> both types; merged rules have no duplicate titles
2 topics     mapped rules get their CUAD topic definition; the task note carries topic + locate-then-judge + candidates
3 candidates first pass keeps only passage ids that exist
4 enforce    "no clause" with unread candidates -> sent back; after reading -> challenged once by the first pass;
             second "no clause" -> accepted (no endless loop)
5 V8 off     V5 prompt and rules unchanged
Usage:  python -m eval.test_v8_offline
"""
import importlib
import json
import os
from types import SimpleNamespace

from google.genai import types

FNAME = "FUSIONPHARMACEUTICALSINC_06_05_2020-EX-10.17-Supply Agreement - FUSION.PDF"


def fresh(v8: bool):
    os.environ["V8"] = "1" if v8 else ""
    os.environ["V9"] = "0"  # V8 alone (V9 would switch V8 on as well)
    from src import config
    importlib.reload(config)
    from src import criteria, agent
    importlib.reload(criteria)
    importlib.reload(agent)
    return config, criteria, agent


def usage():
    return SimpleNamespace(prompt_token_count=1000, candidates_token_count=100, thoughts_token_count=0)


class FakeModels:
    """Scripted: returns tool calls in order; or a JSON text answer for the first-pass call."""
    def __init__(self, script):
        self.script, self.seen = list(script), []

    def generate_content(self, model, contents, config):
        if isinstance(contents, str):  # first pass (whole contract in one prompt)
            kind, payload = self.script.pop(0)
            assert kind == "json", kind
            return SimpleNamespace(parsed=None, text=json.dumps(payload),
                                   candidates=[SimpleNamespace(content=None, finish_reason="STOP")], usage_metadata=usage())
        for p in contents[-1].parts or []:
            if p.function_response:
                self.seen.append(p.function_response.response["result"])
        name, args = self.script.pop(0)
        part = types.Part(function_call=types.FunctionCall(name=name, args=args))
        return SimpleNamespace(candidates=[SimpleNamespace(content=types.Content(role="model", parts=[part]))],
                               usage_metadata=usage())


def no_clause(rule_id):
    return {"policy_id": rule_id, "clause_category": "x", "clause_reference": "Not found", "extracted_text": "",
            "compliance_status": "MISSING", "risk_level": "HIGH", "issue_description": "ทดสอบ",
            "action_required": "ทดสอบ", "suggested_redline": "test"}


def main():
    # ---- 5 V8 off: nothing changes
    config, criteria, agent = fresh(False)
    lib = criteria.load_library()
    prof = criteria.ContractProfile(contract_type="Supply", subject="s", our_party="a", counterparty="b")
    rules5, _ = criteria.criteria_for(prof, lib, None)
    assert all("topic" not in r for r in rules5), "V8 off must not add topics"
    from src.document import ContractDocument
    from src.ingest import extract_pages
    from eval.cuad import pdf_path
    doc = ContractDocument(FNAME, extract_pages(pdf_path(FNAME), use_vision=False))
    assert agent.v8_task_note(rules5[0], doc) == "", "V8 off must not change the task prompt"

    # ---- 1 types
    config, criteria, agent = fresh(True)
    assert criteria.title_types("MANUFACTURING AND SUPPLY AGREEMENT") == ["Manufacturing", "Supply"]
    assert criteria.title_types("Master Services Agreement") == ["Service"]
    lib = criteria.load_library()
    prof = criteria.ContractProfile(contract_type="Manufacturing", subject="s", our_party="a", counterparty="b",
                                    library_types=["Manufacturing", "Supply"])
    rules, origin = criteria.criteria_for(prof, lib, None)
    titles = [r["title"].lower() for r in rules]
    assert origin == "library" and len(titles) == len(set(titles)), "merged rules must not repeat a title"
    assert {r["library_type"] for r in rules} == {"Manufacturing", "Supply"}, "both types' rules applied"
    assert [r["id"] for r in rules] == [f"P-{i:02d}" for i in range(1, len(rules) + 1)], "ids renumbered"

    # title decides when it names types; the model's list only when the title names none
    from src.trace import Trace
    ans = {"contract_type_text": "Supply agreement", "library_types": ["Supply", "Manufacturing"],
           "subject": "s", "our_party": "a", "counterparty": "b"}
    config._client = SimpleNamespace(models=FakeModels([("json", ans)]))
    p1 = criteria._profile_v8(doc, Trace("t"), "th", "SUPPLY AGREEMENT", "Supply", "x", [])
    assert p1.library_types == ["Supply"] and p1.type_source == "title", p1.library_types
    ans2 = {**ans, "contract_type_text": "Liquidity maintenance agreement", "library_types": ["Maintenance", "Other"]}
    config._client = SimpleNamespace(models=FakeModels([("json", ans2)]))
    p2 = criteria._profile_v8(doc, Trace("t"), "th", "COMPLETION AND LIQUIDITY AGREEMENT", None, "x", [])
    assert p2.library_types == ["Maintenance"] and p2.contract_type_text.startswith("Liquidity"), p2.library_types

    # ---- 2 topics + task note
    cap = next(r for r in rules if r["title"] == "Limitation of liability cap")
    assert cap["topic"].startswith("A cap on liability"), "CUAD topic definition attached"
    ren = next(r for r in rules if r["title"] == "Prohibition of automatic renewal")
    assert "initial term" in ren["not_topic"]

    # ---- 3 candidates: invalid ids dropped
    real = [p.id for p in doc.passages][:3]
    fake = FakeModels([("json", {"rules": [{"rule_id": cap["id"], "passage_ids": real[:2] + ["P99999", " "]}]})])
    config._client = SimpleNamespace(models=fake)
    from src.trace import Trace
    tr = Trace("offline_v8")
    cands = agent.propose_candidates(doc, [cap], tr)
    assert cands[cap["id"]] == real[:2], cands

    # ---- 4 enforce: unread -> sent back; read -> challenged once; again -> accepted
    rule = {**cap, "fp_candidates": real[:2], "candidates": real[:2]}
    note = agent.v8_task_note(rule, doc)
    assert "Topic of this rule" in note and "LOCATE" in note and real[0] in note, note
    script = [("submit_finding", no_clause(rule["id"]))]                        # unread candidates -> sent back
    script += [("read_passage", {"passage_id": p}) for p in
               list(dict.fromkeys(real[:2] + doc.ranked_ids(f"{rule['title']} " + " ".join(rule["keywords"]), k=3)))]
    script += [("submit_finding", no_clause(rule["id"])),                       # first pass disagrees -> challenged
               ("submit_finding", no_clause(rule["id"]))]                       # second time -> accepted
    fake = FakeModels(script)
    config._client = SimpleNamespace(models=fake)
    doc.reset()
    res = agent.check_rule(rule, doc, Trace("offline_v8_enforce"))
    rejected = [r["rejected"] for r in fake.seen if isinstance(r, dict) and "rejected" in r]
    assert len(rejected) == 2, rejected
    assert "Before concluding" in rejected[0] and "first pass" in rejected[1], rejected
    assert res.verified and res.finding.compliance_status == "MISSING" and res.rejections == 2, res
    print("PASS: types merge · CUAD topics · candidate ids checked · enforce read + one challenge · V8 off unchanged")


if __name__ == "__main__":
    main()

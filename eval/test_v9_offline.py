"""V9 offline test (no API): each V9 part behaves as designed on a real contract with a scripted fake model.

1 V9 off     answer schema and task note exactly as V8 / V5
2 topic flag clause_on_topic=false + a quote + VIOLATED -> code clears the quote and uses the rule's no-clause status
3 consistency MISSING with a quote -> sent back once
4 topic check a found clause the independent check rejects -> sent back once; the agent's corrected answer is accepted
Usage:  python -m eval.test_v9_offline
"""
import importlib
import json
import os
from types import SimpleNamespace

from eval.test_v8_offline import FNAME, FakeModels


def fresh(v9: bool):
    os.environ["V9"] = "1" if v9 else "0"
    os.environ["V8"] = ""
    from src import config, schemas, criteria, agent
    for mod in (config, schemas, criteria, agent):
        importlib.reload(mod)
    return config, schemas, criteria, agent


def finding(rule_id, status, quote, on_topic):
    f = {"policy_id": rule_id, "clause_category": "x", "clause_reference": "s", "extracted_text": quote,
         "compliance_status": status, "risk_level": "HIGH", "issue_description": "ทดสอบ", "action_required": "ทดสอบ",
         "suggested_redline": "test"}
    if on_topic is not None:
        f["clause_on_topic"] = on_topic
    return f


def main():
    from src.document import ContractDocument
    from src.ingest import extract_pages
    from src.trace import Trace
    from eval.cuad import pdf_path
    doc = ContractDocument(FNAME, extract_pages(pdf_path(FNAME), use_vision=False))

    # ---- 1 V9 off: nothing changes
    config, schemas, criteria, agent = fresh(False)
    assert "clause_on_topic" not in json.dumps(schemas.finding_json_schema())
    assert "clause_on_topic" not in json.dumps(agent._submit_decl().parameters_json_schema)

    # ---- V9 on
    config, schemas, criteria, agent = fresh(True)
    assert config.release_name() == "V9"
    lib = criteria.load_library()
    prof = criteria.ContractProfile(contract_type="Supply", subject="s", our_party="a", counterparty="b", library_types=["Supply"])
    rules, _ = criteria.criteria_for(prof, lib, None)
    unc = next(r for r in rules if r["title"].startswith("Exclusion from liability cap"))
    assert "clause_on_topic" in agent._submit_decl().parameters_json_schema["required"]
    assert "Never quote a different clause" in agent.v8_task_note(unc, doc)
    read_all = doc.ranked_ids(f"{unc['title']} " + " ".join(unc["keywords"]), k=3)
    real_quote = doc.read(read_all[0])["text"][:200]

    # ---- 2 topic flag false -> normalised (quote cleared, status = if_absent), then accepted after reads
    from src.schemas import ClauseFinding
    st = {}
    f = ClauseFinding.model_validate(finding(unc["id"], "VIOLATED", real_quote, False))
    ok, fb, *_ = agent.verify(f, unc, doc, set(read_all), st)
    assert ok and f.extracted_text == "" and f.compliance_status == unc["if_absent"] and st["normalised"] == ["VIOLATED"], (ok, fb, f)

    # ---- 3 consistency: MISSING + quote -> sent back once, then the no-clause path decides
    st = {}
    f = ClauseFinding.model_validate(finding(unc["id"], "MISSING", real_quote, True))
    ok, fb, *_ = agent.verify(f, unc, doc, set(read_all), st)
    assert not ok and "MISSING means" in fb, fb
    ok2, *_ = agent.verify(f, unc, doc, set(read_all), st)
    assert ok2, "second time the consistency rule does not send back again"

    # ---- 4 topic check rejects the first found clause; corrected answer (no clause) accepted
    script = [("read_passage", {"passage_id": p}) for p in read_all]
    script += [("submit_finding", finding(unc["id"], "VIOLATED", real_quote, True)),
               ("json", {"is_topic_clause": False, "reason": "this is the cap itself, not an exception to it"}),
               ("submit_finding", finding(unc["id"], "VIOLATED", real_quote, False))]
    fake = FakeModels(script)
    config._client = SimpleNamespace(models=fake)
    doc.reset()
    res = agent.check_rule(unc, doc, Trace("offline_v9"))
    rejected = [r["rejected"] for r in fake.seen if isinstance(r, dict) and "rejected" in r]
    assert len(rejected) == 1 and "independent check" in rejected[0], rejected
    assert res.verified and res.finding.extracted_text == "" and res.finding.compliance_status == unc["if_absent"], res.finding
    assert any(t.get("tool") == "topic_check" and t.get("arg") == "no" for t in res.trajectory)
    print("PASS: V9 off unchanged · topic flag clears quote + no-clause status · consistency sent back once · "
          "topic check sends back once, corrected answer accepted")


if __name__ == "__main__":
    main()

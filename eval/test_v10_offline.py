"""Offline test for V10 (no API): V10 off = V9 rules unchanged; V10 on = liability topics + extra keywords only.
  python -m eval.test_v10_offline"""
import copy

from src import config
from src.criteria import criteria_for, load_library, with_topics

LIAB = {"Limitation of liability cap", "Limitation of Liability",
        "Exclusion from liability cap for willful misconduct or data breach"}


def rules_for(kind: str) -> list[dict]:
    return [dict(r) for r in copy.deepcopy(load_library()[kind])]


def main():
    assert config.V8_LOCATE, "run with V9 on (default)"
    base = rules_for("Service")
    config.V10_LIABILITY = False
    v9 = with_topics(copy.deepcopy(base))
    config.V10_LIABILITY = True
    v10 = with_topics(copy.deepcopy(base))
    assert config.release_name() == "V10"
    config.V10_LIABILITY = False
    assert config.release_name() == "V9"

    changed = 0
    for a, b in zip(v9, v10):
        if a["title"] in LIAB:
            assert a["topic"] != b["topic"], a["title"]
            assert set(a.get("keywords") or []) < set(b["keywords"]), "V10 adds keywords, keeps the rule's own"
            changed += 1
        else:
            assert a == b, f"non-liability rule changed: {a['title']}"
    assert changed == 2, changed
    cap = next(r for r in v10 if r["title"] == "Limitation of liability cap")
    assert "sole or exclusive remedy" in cap["topic"] and "exclusive remedy" in cap["keywords"]
    unc = next(r for r in v10 if "Exclusion from liability cap" in r["title"])
    assert "indemnity" in unc["not_topic"]
    print("PASS: V10 off = V9 rules · V10 on changes only the 2 liability rules (topic + extra keywords) · release name V9/V10")


if __name__ == "__main__":
    main()

"""Output contract for the agent. Every model answer must fit these models."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Status = Literal["COMPLIANT", "DEVIATED", "VIOLATED", "MISSING"]
Risk = Literal["HIGH", "MEDIUM", "LOW"]


class ClauseFinding(BaseModel):
    """What the policy checker submits for one policy rule."""
    policy_id: str = Field(description="Policy rule id, e.g. P-01")
    clause_category: str = Field(description="Topic of the clause, e.g. Limitation of liability")
    clause_reference: str = Field(description="Section number and page, e.g. 'Section 12.1, page 9'. 'Not found' if MISSING.")
    extracted_text: str = Field(description="Exact sentence(s) copied verbatim from the contract. Empty string if MISSING.")
    compliance_status: Status
    risk_level: Risk
    issue_description: str = Field(description="What is wrong or why it complies. Write in the report language.")
    action_required: str = Field(description="What the buyer should do. Write in the report language.")
    suggested_redline: str = Field(description="Proposed replacement wording in English. Empty string if COMPLIANT.")
    # V9 only (left out of the tool schema otherwise, so earlier versions are unchanged)
    clause_on_topic: Optional[bool] = Field(default=None, description=(
        "true only if extracted_text is ITSELF a clause on this rule's topic. false if the contract has no clause on "
        "the topic; then leave extracted_text empty and explain in issue_description (never quote a different clause "
        "as evidence that the topic clause is missing)."))


class ReviewedFinding(BaseModel):
    """A finding plus what the harness observed while producing it."""
    finding: ClauseFinding
    verified: bool                     # passed the verifier
    verified_page: Optional[int] = None  # page where the quote was found
    quote_score: Optional[float] = None  # fuzzy match score 0-100
    steps: int = 0                      # LLM calls used
    rejections: int = 0                 # times the verifier sent it back
    tool_calls: list[str] = []
    trajectory: list[dict] = []         # step-by-step path: {step, tool, arg, event, new}; empty on runs before 2026-11-21
    unchecked: bool = False             # no check was possible (single call says "no clause" without reading passages)


class CrossCheckNote(BaseModel):
    """V6 cross-check reviewer: two or more findings that cannot both be right. Shown to people, never changes a verdict."""
    finding_ids: list[str] = Field(description="policy_id of every finding involved, at least two")
    problem: str = Field(description="What contradicts what, in the report language, one or two sentences")


class CrossCheckNotes(BaseModel):
    notes: list[CrossCheckNote]


class ContractAuditReport(BaseModel):
    contract_title: str
    executive_summary: str             # in the report language
    findings: list[ReviewedFinding]
    cross_checks: list[CrossCheckNote] = []  # V6+, empty for older versions

    @property
    def counts(self) -> dict:
        f = [r.finding for r in self.findings]
        return {
            "total": len(f),
            "high": sum(x.risk_level == "HIGH" for x in f),
            "medium": sum(x.risk_level == "MEDIUM" for x in f),
            "missing": sum(x.compliance_status == "MISSING" for x in f),
            "verified": sum(r.verified for r in self.findings),
        }


def finding_json_schema(with_topic_flag: bool = False) -> dict:
    """Plain JSON schema for function-calling parameters (no $defs / anyOf).
    with_topic_flag (V9): include the required boolean clause_on_topic; otherwise the schema is exactly as before."""
    schema = ClauseFinding.model_json_schema()
    props = {}
    for name, p in schema["properties"].items():
        if name == "clause_on_topic":
            if with_topic_flag:
                props[name] = {"type": "boolean", "description": p.get("description", "")}
            continue
        q = {k: v for k, v in p.items() if k in ("type", "enum", "description")}
        q.setdefault("type", "string")
        props[name] = q
    return {"type": "object", "properties": props, "required": list(props)}

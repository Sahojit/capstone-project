"""Score the rule engines against tests/golden/cases.py (exact match on three fields)."""

import importlib.util
from decimal import Decimal
from pathlib import Path
from typing import Any

from delay_copilot.config import PACKAGE_DIR
from delay_copilot.rights.entitlement_engine import decide
from delay_copilot.rights.facts import Facts

CASES_PATH = PACKAGE_DIR.parents[1] / "tests" / "golden" / "cases.py"


def load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]:
    spec = importlib.util.spec_from_file_location("golden_cases", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cases: list[dict[str, Any]] = module.CASES
    return cases


def score_case(case: dict[str, Any]) -> dict[str, Any]:
    where, ent = decide(Facts.model_validate(case["facts"]))
    exp = case["expect"]
    clauses = {c.clause for c in ent.cited_clauses}
    checks = {
        "jurisdiction": where.jurisdiction == exp["jur"],
        "eligible": ent.eligible == exp["eligible"],
    }
    if "cash" in exp:
        want = None if exp["cash"] is None else Decimal(str(exp["cash"]))
        checks["amount_or_facility"] = (
            ent.kind == "cash"
            and ent.cash_amount == want
            and ent.currency == exp["currency"]
            and set(exp.get("also_facilities", [])) <= set(ent.facilities)
        )
    else:
        checks["amount_or_facility"] = ent.cash_amount is None and set(ent.facilities) == set(
            exp["facilities"]
        )
    checks["cited_clause"] = exp["clause"] is None or exp["clause"] in clauses
    return {
        "id": case["id"],
        "ok": all(checks.values()),
        "checks": checks,
        "got": {
            "jurisdiction": where.jurisdiction,
            "eligible": ent.eligible,
            "kind": ent.kind,
            "cash": None if ent.cash_amount is None else str(ent.cash_amount),
            "currency": ent.currency,
            "facilities": ent.facilities,
            "clauses": sorted(clauses),
            "blocking_reason": ent.blocking_reason,
        },
        "expected": exp,
    }


def score_all() -> dict[str, Any]:
    results = [score_case(c) for c in load_cases()]
    fields = ["jurisdiction", "eligible", "amount_or_facility", "cited_clause"]
    return {
        "cases": len(results),
        "exact_match": sum(r["ok"] for r in results),
        "per_field": {f: sum(r["checks"][f] for r in results) for f in fields},
        "failures": [r for r in results if not r["ok"]],
        "results": results,
    }

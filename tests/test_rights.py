from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from delay_copilot.db.models import DiagnosisRecord
from delay_copilot.db.repo import MemoryRepo
from delay_copilot.graph.nodes.draft_claim import ClaimDraft, clause_core, money_amounts
from delay_copilot.main import create_app
from delay_copilot.rights.chunker import corpus, lookup
from delay_copilot.rights.entitlement_engine import decide
from delay_copilot.rights.facts import Facts
from delay_copilot.rights.retriever import or_query, rrf
from tests.conftest import FakeLlm


def facts(**kw: Any) -> Facts:
    base: dict[str, Any] = {
        "event": "delay",
        "flight_date": date(2026, 6, 15),
        "dep_country": "DE",
        "arr_country": "ES",
        "distance_km": 1200,
    }
    return Facts.model_validate({**base, **kw})


def test_clause_keys_are_unique_and_numbers_come_from_the_text() -> None:
    assert len(corpus()) > 300
    assert "EUR 250" in lookup("eu261", "Article 7(1)").text
    assert "EUR 400" in lookup("eu261", "Article 7(1)").text
    assert "EUR 600" in lookup("eu261", "Article 7(1)").text
    assert "three hours" in lookup("sturgeon", "para 61").text


def test_rule_tables_match_the_clause_text() -> None:
    """Guards against a transcription slip: every cap the DGCA engine uses is in the CAR."""
    cancel = lookup("dgca", "3.3.2").text
    for amount in ("5,000", "7,500", "10,000"):
        assert amount in cancel
    denied = lookup("dgca", "3.2.2").text
    for needle in ("200%", "400%", "10,000", "20,000"):
        assert needle in denied


def test_jurisdiction_priority_eu_over_dgca_over_us() -> None:
    where, _ = decide(facts(dep_country="DE", arr_country="IN"))
    assert where.jurisdiction == "EU261" and where.also_applicable == ["DGCA"]
    where, _ = decide(facts(dep_country="US", arr_country="IN"))
    assert where.jurisdiction == "DGCA" and where.also_applicable == ["US_DOT"]


def test_unknown_carrier_is_not_assumed_to_be_a_community_carrier() -> None:
    where, ent = decide(facts(dep_country="GB", arr_country="FR"))
    assert where.jurisdiction == "NONE" and not ent.eligible
    assert "Community carrier" in where.reason


def test_unresolved_cause_is_not_an_extraordinary_circumstance() -> None:
    for cause in ("LATE_AIRCRAFT", "MIXED", "UNKNOWN", None):
        assert not facts(cause=cause).is_extraordinary
    assert facts(cause="WEATHER").is_extraordinary
    assert not facts(cause="WEATHER", extraordinary=False).is_extraordinary


def test_dgca_delay_never_earns_cash() -> None:
    _, ent = decide(
        facts(
            dep_country="IN",
            arr_country="IN",
            dep_delay_min=500,
            arr_delay_min=500,
            block_time_min=120,
            cause="CARRIER",
        )  # fmt: skip
    )
    assert ent.cash_amount is None and ent.kind != "cash"


def test_missing_fare_gives_no_invented_amount() -> None:
    _, ent = decide(
        facts(event="cancellation", dep_country="IN", arr_country="IN", block_time_min=90)
    )
    assert ent.kind == "cash" and ent.cash_amount is None and "fare" in (ent.blocking_reason or "")


def test_rrf_rewards_agreement_between_rankings() -> None:
    fused = rrf([["a", "b", "c"], ["c", "b", "d"]])
    assert {key for key, _ in fused[:2]} == {"b", "c"}
    assert or_query("Article 7(1) cash!") == "article | 7 | 1 | cash"


def test_money_amounts_and_clause_cores() -> None:
    assert money_amounts("You owe EUR 250 and also €1,000.50") == {Decimal(250), Decimal("1000.50")}
    assert money_amounts("on 12 January, flight 100 arrived 3 hours late") == set()
    assert [clause_core(c) for c in ("Article 7(1)", "para 61", "§ 260.6(a)", "3.3.2")] == [
        "7(1)", "61", "260.6(a)", "3.3.2",
    ]  # fmt: skip


BODY = "Dear airline, under Article 7(1) I request EUR 250 for flight AA100. Regards, [name]"


@pytest.mark.parametrize(
    ("cash", "body", "ok"),
    [
        (Decimal(250), BODY, True),
        (Decimal(250), BODY.replace("250", "400"), False),
        (Decimal(250), BODY + " Also EUR 99 for meals.", False),
        (Decimal(250), BODY.replace("EUR 250", "compensation"), False),
        (
            None,
            "Dear airline, under Article 7(1) please arrange a refund for flight AA100. Thanks",
            True,
        ),
        (None, BODY, False),
    ],
)
def test_claim_draft_may_only_state_the_given_amount(
    cash: Decimal | None, body: str, ok: bool
) -> None:
    ctx = {"cash_amount": cash, "clause_cores": ["7(1)"]}
    if ok:
        ClaimDraft.model_validate({"subject": "Claim", "body_markdown": body}, context=ctx)
    else:
        with pytest.raises(ValidationError):
            ClaimDraft.model_validate({"subject": "Claim", "body_markdown": body}, context=ctx)


def test_claim_draft_may_not_invent_a_clause_number() -> None:
    with pytest.raises(ValidationError):
        ClaimDraft.model_validate(
            {
                "subject": "Claim",
                "body_markdown": "Under Article 7(1) and Article 99(2) I request EUR 250 now.",
            },
            context={"cash_amount": Decimal(250), "clause_cores": ["7(1)"]},
        )


def test_claim_draft_must_cite_the_decisive_clause() -> None:
    with pytest.raises(ValidationError):
        ClaimDraft.model_validate(
            {
                "subject": "Claim",
                "body_markdown": "Please pay me EUR 250 for my delayed flight, thanks a lot.",
            },
            context={"cash_amount": Decimal(250), "clause_cores": ["7(1)"]},
        )


async def test_claims_endpoint_drafts_only_when_something_is_owed() -> None:
    _, owed = decide(facts(arr_delay_min=240, dep_delay_min=200, cause="CARRIER"))
    _, nothing = decide(facts(arr_delay_min=10, dep_delay_min=10))
    subject = {"flight_no": "LH100", "dep_icao": "EDDF", "arr_icao": "LEMD", "arr_delay_min": 240}
    result = {"root_cause": "CARRIER", "propagation_chain": ["LH100 EDDF->LEMD: CARRIER"]}
    app = create_app(use_lifespan=False)
    repo = MemoryRepo()
    for rid, ent in (("owed", owed), ("none", nothing)):
        await repo.create(
            DiagnosisRecord(
                id=rid,
                status="done",
                flight_no="LH100",
                flight_date="2026-06-15",
                passenger={},
                events=[],
                snapshot={"subject": subject},
                result=result,
                entitlement=ent.model_dump(mode="json"),
            )  # fmt: skip
        )
    app.state.repo = repo
    app.state.settings = type("S", (), {"litellm_draft_model": "test/draft"})()
    app.state.llm = FakeLlm(
        {
            "subject": "Claim for LH100",
            "body_markdown": (
                "Dear airline, per Article 7(1) and para 61 I request EUR 250 for LH100. [name]"
            ),
        }
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        ok = await client.post("/v1/claims/draft", json={"diagnosis_id": "owed"})
        none = await client.post("/v1/claims/draft", json={"diagnosis_id": "none"})
        missing = await client.post("/v1/claims/draft", json={"diagnosis_id": "zzz"})
    assert ok.status_code == 200
    assert ok.json()["disclaimer"] == "This is not legal advice."
    assert "EUR 250" in ok.json()["body_markdown"]
    assert none.status_code == 409 and missing.status_code == 404

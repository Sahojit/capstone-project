"""Streamlit dashboard for Delay Copilot.

Run:  uv run streamlit run src/delay_copilot/dashboard.py
The "Diagnose" page needs the API running (uvicorn --factory delay_copilot.main:create_app).
Every other page works without it.
"""

import asyncio
import json
import os
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

import altair as alt
import httpx
import polars as pl
import streamlit as st

from delay_copilot.config import PACKAGE_DIR
from delay_copilot.rights.entitlement_engine import decide
from delay_copilot.rights.facts import Facts

REPORT = PACKAGE_DIR / "backtest" / "report.json"
ABLATION = PACKAGE_DIR / "backtest" / "ablation.json"
RETRIEVAL = PACKAGE_DIR / "rights" / "retrieval_report.json"
PAGES = [
    "How it works",
    "Diagnose a flight",
    "Backtest results",
    "Rights calculator",
    "Rights evaluation",
]
CAUSE_HELP = {
    "LATE_AIRCRAFT": "The same aircraft arrived late on its previous flight.",
    "CARRIER": "Within the airline's control: maintenance, crew, cleaning, fuelling.",
    "WEATHER": "Thunderstorm, snow, ice or very low visibility.",
    "NAS": "Air traffic system: ATC, traffic volume, airport operations.",
    "SECURITY": "Security breach, evacuation or screening problem.",
    "MIXED": "Several causes, none clearly more than half.",
    "UNKNOWN": "The evidence does not point anywhere.",
}
SYSTEMS = {
    "majority": "Majority class",
    "rules": "Hand-written rules",
    "xgboost": "XGBoost",
    "agent": "LLM agent",
}
FAILED = "FAILED"
SearchMode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text()) if path.exists() else None


# ------------------------------------------------------------------ page: how it works


def page_how_it_works() -> None:
    st.title("Delay Copilot")
    st.write(
        "Give it a flight number and a date. It gathers evidence, names the cause of the delay, "
        "traces a *late aircraft* delay back to where it started, works out what the passenger "
        "is owed under the relevant law, and drafts the claim email."
    )
    st.graphviz_chart(
        """
        digraph {
          rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#eef3fb", fontsize=11];
          a [label="1 resolve_flight"]; b [label="2 gather_evidence"];
          c [label="3 freeze_snapshot"]; d [label="4 classify_cause\\n(LLM, snapshot only)"];
          e [label="5 trace_propagation\\n(up to 3 hops)"]; f [label="6 resolve_jurisdiction"];
          g [label="7 check_entitlement\\n(Python rules + retrieved clause)"];
          h [label="8 draft_claim\\n(LLM writes prose only)"];
          a -> b -> c -> d -> e -> f -> g -> h;
        }
        """,
        width="stretch",
    )
    left, right = st.columns(2)
    with left:
        st.subheader("Design rules")
        st.markdown(
            "- Fixed order of steps; the model never chooses tools.\n"
            "- The classifier sees only a **frozen, hashed snapshot** and must cite real paths.\n"
            "- **Rules compute money**, not the model; the model only writes the email.\n"
            "- Clauses are cited from the retrieved regulation text, never invented.\n"
            "- Progress is checkpointed in PostgreSQL, so a crash resumes mid-run."
        )
    with right:
        st.subheader("Two separate evaluations")
        st.markdown(
            "- **Cause classifier** is scored on US BTS data (the only public cause labels).\n"
            "- **Rights rules** (EU261, DGCA, US DOT) are scored on a hand-built golden set; "
            "BTS says nothing about them."
        )
    st.info("Nothing here is legal advice.")


# ------------------------------------------------------------------ page: diagnose


def api_get(base: str, path: str) -> Any:
    return httpx.get(base + path, timeout=30).raise_for_status().json()


def tri_state(label: str, key: str) -> bool | None:
    choice = st.selectbox(label, ["Don't know", "Yes", "No"], key=key)
    return {"Yes": True, "No": False}.get(choice)


def render_entitlement(ent: dict[str, Any]) -> None:
    st.subheader("What the passenger is owed")
    cols = st.columns(4)
    cols[0].metric("Law applied", ent["jurisdiction"])
    cols[1].metric("Eligible", "Yes" if ent["eligible"] else "No")
    if ent.get("cash_amount") is not None:
        cols[2].metric("Cash", f"{ent['currency']} {Decimal(ent['cash_amount']):,.2f}")
    else:
        cols[2].metric("Cash", "none" if ent["kind"] != "cash" else "amount needs input")
    cols[3].metric("Kind", ent["kind"])
    if ent["facilities"]:
        st.write("**Facilities:** " + ", ".join(f.replace("_", " ") for f in ent["facilities"]))
    if ent.get("blocking_reason"):
        st.warning(ent["blocking_reason"])
    for clause in ent["cited_clauses"]:
        with st.expander(f"{clause['document']} — {clause['clause']}"):
            st.caption(f"Revision: {clause['revision'] or 'see source'}")
            st.write(clause["text"])
    st.caption(f"rule version {ent['rule_version']}")


def render_result(base: str, data: dict[str, Any], diagnosis_id: str, name: str) -> None:
    result = data.get("result")
    if data["status"] == FAILED.lower() or not result:
        st.error(data.get("error") or "The diagnosis failed.")
        return
    st.subheader("Diagnosis")
    cols = st.columns(4)
    cols[0].metric("This flight", result["primary_cause"].replace("_", " "))
    cols[1].metric("Root cause", result["root_cause"].replace("_", " "))
    cols[2].metric("Confidence", f"{result['confidence']:.0%}")
    cols[3].metric("Model time", f"{result['latency_ms'] / 1000:.1f} s")
    st.caption(CAUSE_HELP[result["root_cause"]])
    st.write("**Propagation chain** (most recent flight first)")
    for hop in result["propagation_chain"]:
        st.write(f"→ {hop}")
    st.write("**Reasoning:** " + result["reasoning"])
    st.write("**Evidence cited:** " + ", ".join(f"`{c}`" for c in result["evidence_citations"]))
    st.caption(
        f"model `{result['model_id']}` · snapshot `{result['snapshot_hash'][:16]}…` "
        "(the same evidence always gives the same hash)"
    )
    if data.get("entitlement"):
        render_entitlement(data["entitlement"])
    claim = data.get("claim")
    st.subheader("Claim email")
    if claim and claim.get("body_markdown"):
        st.text_input("Subject", claim["subject"], key=f"subj{diagnosis_id}")
        st.markdown(claim["body_markdown"])
        st.caption(claim["disclaimer"])
    elif claim and claim.get("error"):
        st.warning(f"The draft failed validation: {claim['error']}")
    elif data.get("entitlement") and data["entitlement"]["eligible"]:
        if st.button("Draft the claim email"):
            reply = httpx.post(
                base + "/v1/claims/draft",
                json={"diagnosis_id": diagnosis_id, "passenger_name": name or None},
                timeout=120,
            )
            if reply.status_code == 200:
                st.session_state["claim"] = reply.json()
            else:
                st.error(reply.text)
        if "claim" in st.session_state:
            st.markdown(st.session_state["claim"]["body_markdown"])
            st.caption(st.session_state["claim"]["disclaimer"])
    else:
        st.info("Nothing is owed for this flight, so there is no claim to draft.")


def page_diagnose() -> None:
    st.title("Diagnose a flight")
    base = st.sidebar.text_input(
        "API address", os.getenv("DASHBOARD_API_URL", "http://localhost:8000")
    )
    try:
        health = api_get(base, "/v1/healthz")
        st.sidebar.success(f"API reachable ({health['status']})")
    except Exception:
        st.sidebar.error("API not reachable")
        st.error(
            "Start the API first:\n\n"
            "`uv run uvicorn --factory delay_copilot.main:create_app --port 8000`"
        )
        return
    st.caption(
        "Demo data covers US flights in 2023 and 2024 (BTS) when the API runs in replay mode."
    )
    with st.form("diagnose"):
        c1, c2 = st.columns(2)
        flight = c1.text_input("Flight number", "AA1143")
        day = c2.date_input("Date", date(2024, 1, 12))
        with st.expander("What you know about the booking (optional)"):
            name = st.text_input("Your name", "")
            fare = st.number_input("Basic fare paid, INR (India only)", 0, 500000, 0, 500)
            notice = st.number_input("Hours of notice before a cancellation", 0.0, 2000.0, 0.0, 1.0)
            carrier_eu = tri_state("Is the operating airline an EU carrier?", "eu")
            accepted = tri_state("Did you accept the alternative offered?", "acc")
        go = st.form_submit_button("Diagnose", type="primary")
    if go:
        facts: dict[str, Any] = {"passenger_name": name or None, "carrier_is_eu": carrier_eu}
        if fare:
            facts["basic_fare_inr"] = fare
        if notice:
            facts["notice_hours"] = notice
        if accepted is not None:
            facts["accepted_alternative"] = accepted
        reply = httpx.post(
            base + "/v1/diagnose",
            json={"flight_no": flight, "date": day.isoformat(), "facts": facts},
            timeout=30,
        )
        if reply.status_code != 202:
            st.error(reply.text)
            return
        diagnosis_id = reply.json()["diagnosis_id"]
        shown = 0
        with st.status("Running the pipeline…", expanded=True) as box:
            deadline = time.time() + 900
            while time.time() < deadline:
                data = api_get(base, f"/v1/diagnose/{diagnosis_id}")
                for event in data["events"][shown:]:
                    st.write(f"✔ **{event['node']}** — {event['duration_ms'] / 1000:.1f} s")
                shown = len(data["events"])
                if data["status"] in ("done", "failed"):
                    break
                time.sleep(1)
            box.update(label=f"Pipeline {data['status']}", state="complete")
        st.session_state["last"] = (diagnosis_id, data, name)
    if "last" in st.session_state:
        diagnosis_id, data, name = st.session_state["last"]
        render_result(base, data, diagnosis_id, name)


# ------------------------------------------------------------------ page: backtest


def confusion_chart(matrix: dict[str, Any]) -> alt.Chart:
    rows = [
        {"true": t, "predicted": p, "count": matrix["counts"][i][j]}
        for i, t in enumerate(matrix["rows_true"])
        for j, p in enumerate(matrix["cols_pred"])
    ]
    base = alt.Chart(pl.DataFrame(rows)).encode(
        x=alt.X("predicted:N", sort=matrix["cols_pred"]),
        y=alt.Y("true:N", sort=matrix["rows_true"]),
    )
    return base.mark_rect().encode(color=alt.Color("count:Q", scale=alt.Scale(scheme="blues"))) + (
        base.mark_text().encode(text="count:Q")
    )


def page_backtest() -> None:
    st.title("Cause classifier: backtest")
    report = load_json(REPORT)
    if not report:
        st.warning("No backtest report found. Run `python -m delay_copilot.backtest.evaluate`.")
        return
    st.write(
        "Question: using only what was knowable **before scheduled departure**, name the "
        "cause of a flight that went on to arrive 15+ minutes late. Truth = the largest of "
        "the five BTS cause-minute columns (MIXED if none holds more than half)."
    )
    split = st.radio(
        "Test rows", ["Same 300 flights as the LLM", "All 4,200 test flights"], horizontal=True
    )
    key = "same_split" if split.startswith("Same") else "full_test"
    scores = [
        {"system": SYSTEMS[name], "macro_f1": m["macro_f1"], "accuracy": m["accuracy"]}
        for name, m in report[key].items()
    ]
    st.altair_chart(
        alt.Chart(pl.DataFrame(scores))
        .mark_bar()
        .encode(
            x=alt.X("macro_f1:Q", title="macro-F1"),
            y=alt.Y("system:N", sort="-x"),
            tooltip=["accuracy"],
        ),
        width="stretch",
    )
    if key == "same_split":
        st.error(
            "The LLM agent (Llama 3.1 8B) did **not** beat the hand-written rules. It answered "
            "LATE_AIRCRAFT for 281 of 300 flights. Phase 3's rule was to stop and reconsider here."
        )
    f1_rows = [
        {"system": SYSTEMS[n], **{c: v["f1"] for c, v in m["per_class"].items()}}
        for n, m in report[key].items()
    ]
    st.write("**F1 per class**")
    st.dataframe(pl.DataFrame(f1_rows), hide_index=True)
    chosen = st.selectbox(
        "Confusion matrix for", list(report[key]), format_func=lambda name: SYSTEMS[name]
    )
    st.altair_chart(confusion_chart(report[key][chosen]["confusion"]), width="stretch")
    runtime = report["agent_runtime"]
    st.caption(
        f"LLM run: {runtime['invalid_responses']} invalid responses, median "
        f"{runtime['p50_latency_ms'] / 1000:.0f} s, 95th percentile "
        f"{runtime['p95_latency_ms'] / 1000:.0f} s, about {runtime['mean_prompt_tokens']} "
        "prompt tokens."
    )
    ablation = load_json(ABLATION)
    if ablation:
        st.subheader("Model comparison on the same flights")
        st.dataframe(pl.DataFrame(ablation["models"]), hide_index=True)
        st.caption(ablation["note"])
    st.caption(
        "Sampling is balanced across classes (rare classes oversampled), so these scores do not "
        "reflect real-world frequencies. BTS covers US flights only."
    )


# ------------------------------------------------------------------ page: calculator


def page_calculator() -> None:
    st.title("Rights calculator")
    st.write(
        "Pure Python rules, no model. Change the facts and see which law applies, what is "
        "owed and which clause says so."
    )
    c1, c2, c3 = st.columns(3)
    event = c1.selectbox("Event", ["delay", "cancellation", "denied_boarding"])
    dep = c2.text_input("Departure country (ISO code)", "DE").upper()
    arr = c3.text_input("Arrival country (ISO code)", "ES").upper()
    c1, c2, c3 = st.columns(3)
    distance = c1.number_input("Distance, km", 0, 20000, 1200, 50)
    cause = c2.selectbox(
        "Root cause", ["CARRIER", "WEATHER", "NAS", "SECURITY", "LATE_AIRCRAFT", "MIXED", "UNKNOWN"]
    )
    block = c3.number_input("Scheduled block time, minutes", 10, 1200, 120, 5)
    facts: dict[str, Any] = {
        "event": event, "flight_date": date(2026, 6, 15), "dep_country": dep, "arr_country": arr,
        "distance_km": distance, "cause": cause, "block_time_min": block,
    }  # fmt: skip
    if event == "delay":
        c1, c2, c3 = st.columns(3)
        facts["dep_delay_min"] = c1.number_input("Departure delay, minutes", 0, 3000, 200, 10)
        facts["arr_delay_min"] = c2.number_input("Arrival delay, minutes", 0, 3000, 200, 10)
        minute = c3.number_input(
            "Scheduled departure, local minute of day (0 = unknown)", 0, 1439, 0
        )
        facts["sched_dep_local_minute"] = minute or None
    elif event == "cancellation":
        c1, c2, c3 = st.columns(3)
        facts["notice_hours"] = c1.number_input(
            "Hours of notice (0 = never told)", 0.0, 2000.0, 72.0, 1.0
        )
        facts["reroute_dep_offset_min"] = c2.number_input(
            "Alternative departs (minutes vs schedule)", -600, 3000, 0, 10
        )
        facts["reroute_arr_delay_min"] = c3.number_input(
            "Alternative arrives (minutes after schedule)", 0, 3000, 300, 10
        )
    else:
        c1, c2 = st.columns(2)
        facts["alt_dep_after_min"] = c1.number_input(
            "Alternative departs after (minutes)", 0, 5000, 120, 10
        )
        facts["voluntary"] = c2.checkbox("Passenger volunteered")
    fare = st.number_input(
        "India only: basic one-way fare + fuel charge, INR (0 = unknown)", 0, 500000, 0, 500
    )
    if fare:
        facts["basic_fare_inr"] = fare
    if facts.get("notice_hours") == 0:
        facts["notice_hours"] = None
    try:
        where, ent = decide(Facts.model_validate(facts))
    except Exception as exc:
        st.error(str(exc))
        return
    st.info(
        f"**{where.jurisdiction}** — {where.reason}"
        + (
            f" (also applicable: {', '.join(where.also_applicable)})"
            if where.also_applicable
            else ""
        )
    )
    render_entitlement(ent.model_dump(mode="json"))


# ------------------------------------------------------------------ page: rights evaluation


@st.cache_data
def golden_report() -> dict[str, Any]:
    from delay_copilot.rights.golden import score_all

    return score_all()


@st.cache_resource
def retriever_parts() -> Any:
    from delay_copilot.config import get_settings
    from delay_copilot.rights.retriever import Embedder, Reranker

    cfg = get_settings()
    return Embedder(cfg.embed_model), Reranker(cfg.rerank_model)


async def run_search(query: str, mode: SearchMode) -> list[tuple[str, str, float]]:
    from delay_copilot.config import get_settings
    from delay_copilot.db.session import make_engine, make_sessions
    from delay_copilot.rights.retriever import Retriever

    embedder, reranker = retriever_parts()
    engine = make_engine(get_settings().database_url)
    try:
        hits = await Retriever(make_sessions(engine), embedder, reranker).search(
            query, mode=mode, k=5
        )
    finally:
        await engine.dispose()
    return [(h.chunk.key, h.chunk.text[:160], h.score) for h in hits]


def outcome(got: dict[str, Any]) -> str:
    if got["cash"]:
        return f"{got['currency']} {got['cash']}"
    return ", ".join(got["facilities"]) or "nothing owed"


def page_rights_eval() -> None:
    st.title("Rights layer: evaluation")
    gold = golden_report()
    st.subheader("Golden set (rule engines)")
    cols = st.columns(5)
    cols[0].metric("Cases", gold["cases"])
    cols[1].metric("Exact match", f"{gold['exact_match']}/{gold['cases']}")
    for col, (field, n) in zip(cols[2:], list(gold["per_field"].items())[1:], strict=False):
        col.metric(field.replace("_", " "), f"{n}/{gold['cases']}")
    st.caption(
        "Expected values were worked out by hand from the clause text, not by running the engine. "
        "Caveat: the same people wrote the rules and the cases, so a shared misreading would pass. "
        "Cases named ASSUMPTION test a boundary the text leaves open."
    )
    rows = [
        {
            "case": r["id"],
            "ok": "✔" if r["ok"] else "✘",
            "law": r["got"]["jurisdiction"],
            "result": outcome(r["got"]),
            "clauses": ", ".join(r["got"]["clauses"][:3]),
        }
        for r in gold["results"]
    ]
    st.dataframe(pl.DataFrame(rows), hide_index=True, height=300)

    st.subheader("Retrieval ablation")
    report = load_json(RETRIEVAL)
    if not report:
        st.warning("Run `python -m delay_copilot.rights.eval_retrieval` to produce the table.")
    else:
        names = {
            "dense": "Dense only",
            "sparse": "Full-text only",
            "hybrid": "Hybrid (RRF)",
            "hybrid_rerank": "Hybrid + rerank",
        }
        data = [
            {"config": names[m], "k": f"recall@{k}", "recall": v[f"recall@{k}"]}
            for m, v in report["modes"].items()
            for k in (1, 3, 5, 10)
        ]
        st.altair_chart(
            alt.Chart(pl.DataFrame(data))
            .mark_bar()
            .encode(
                x=alt.X("k:N", title=None),
                y="recall:Q",
                color="config:N",
                xOffset="config:N",
                tooltip=["config", "recall"],
            ),
            width="stretch",
        )
        table = [
            {"config": names[m], "MRR": v["mrr"], "ms/query": v["ms_per_query"]}
            for m, v in report["modes"].items()
        ]
        st.dataframe(pl.DataFrame(table), hide_index=True)
        st.caption(
            f"{report['queries']} hand-written queries over {report['chunks']} clauses. "
            "Full-text ranking is Postgres ts_rank_cd, not true BM25."
        )
    st.subheader("Try a search")
    query = st.text_input(
        "Ask about a regulation", "airline cancelled my flight two days before departure"
    )
    mode = st.selectbox("Mode", ["hybrid_rerank", "hybrid", "dense", "sparse"])
    if st.button("Search") and query:
        try:
            hits = asyncio.run(run_search(query, cast(SearchMode, mode)))
        except Exception as exc:
            st.error(f"Search needs the database and models: {type(exc).__name__}")
        else:
            for key, text, score in hits:
                st.write(f"**{key}** — {score:.3f}")
                st.caption(text + "…")


# ------------------------------------------------------------------ main


def main() -> None:
    st.set_page_config(page_title="Delay Copilot", page_icon="✈️", layout="wide")
    page = st.sidebar.radio("Page", PAGES)
    {
        "How it works": page_how_it_works,
        "Diagnose a flight": page_diagnose,
        "Backtest results": page_backtest,
        "Rights calculator": page_calculator,
        "Rights evaluation": page_rights_eval,
    }[page]()


main()

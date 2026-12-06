"""Score the agent's classifier against three baselines on identical rows.

Usage: python -m delay_copilot.backtest.evaluate --agent-per-class 100 [--model ID]

Model responses are cached on disk by (model, prompt), so a re-run replays with no calls.
"""

import argparse
import asyncio
import hashlib
import json
import os
from collections import defaultdict
from typing import Any

from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

from delay_copilot.api.routes_backtest import REPORT_PATH
from delay_copilot.backtest import baselines
from delay_copilot.backtest.build_snapshots import load
from delay_copilot.config import DATA_DIR, get_settings
from delay_copilot.graph.nodes.classify_cause import build_messages, classify_cause
from delay_copilot.llm.client import LiteLlm, Llm
from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.evidence import EvidenceSnapshot, canonical_json

CLASSES = ["CARRIER", "WEATHER", "NAS", "LATE_AIRCRAFT", "SECURITY", "MIXED"]
CACHE_DIR = DATA_DIR / "llm_cache"


def metrics(truth: list[str], predicted: list[str]) -> dict[str, Any]:
    precision, recall, f1, support = precision_recall_fscore_support(
        truth, predicted, labels=CLASSES, zero_division=0
    )
    columns = [*CLASSES, "UNKNOWN"]
    matrix = confusion_matrix(truth, predicted, labels=columns)[: len(CLASSES)]
    return {
        "n": len(truth),
        "macro_f1": round(
            float(f1_score(truth, predicted, labels=CLASSES, average="macro", zero_division=0)), 4
        ),
        "accuracy": round(float(accuracy_score(truth, predicted)), 4),
        "per_class": {
            name: {
                "precision": round(float(precision[i]), 3),
                "recall": round(float(recall[i]), 3),
                "f1": round(float(f1[i]), 3),
                "support": int(support[i]),
            }
            for i, name in enumerate(CLASSES)
        },
        "confusion": {"rows_true": CLASSES, "cols_pred": columns, "counts": matrix.tolist()},
    }


def stratified_head(labels: list[CauseLabel], per_class: int) -> list[int]:
    taken: dict[CauseLabel, int] = defaultdict(int)
    chosen = []
    for i, label in enumerate(labels):
        if taken[label] < per_class:
            taken[label] += 1
            chosen.append(i)
    return chosen


async def _classify_patiently(snapshot: EvidenceSnapshot, llm: Llm, model: str) -> Any:
    """Wait out per-minute quota errors; give up only after about ten minutes of them."""
    for attempt in range(10):
        try:
            return await classify_cause(snapshot, llm, model)
        except Exception as exc:
            if "RateLimitError" not in f"{type(exc).__name__} {exc}" or attempt == 9:
                raise
            await asyncio.sleep(60)


async def predict(snapshot: EvidenceSnapshot, llm: Llm, model: str) -> dict[str, Any]:
    key = hashlib.sha256((model + canonical_json(build_messages(snapshot))).encode()).hexdigest()
    path = CACHE_DIR / f"{key}.json"
    if path.exists():
        cached: dict[str, Any] = json.loads(path.read_text())
        return cached
    try:
        result = await _classify_patiently(snapshot, llm, model)
        record = {
            "cause": result.value.primary_cause.value,
            "latency_ms": result.latency_ms,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "cost_usd": result.cost_usd,
            "failed": False,
        }
    except Exception as exc:
        text = f"{type(exc).__name__} {exc}"
        if any(k in text for k in ("RateLimitError", "APIConnectionError", "AuthenticationError")):
            raise  # quota or setup problem: stop, do not score it as a model error
        record = {"cause": "UNKNOWN", "failed": True, "error": str(exc)[:300]}
    path.write_text(json.dumps(record))
    return record


def agent_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = sorted(r["latency_ms"] for r in records if not r["failed"])
    costs = [r.get("cost_usd") for r in records if not r["failed"]]
    return {
        "invalid_responses": sum(r["failed"] for r in records),
        "p50_latency_ms": latencies[len(latencies) // 2] if latencies else None,
        "p95_latency_ms": latencies[int(0.95 * (len(latencies) - 1))] if latencies else None,
        "mean_prompt_tokens": round(
            sum(r.get("prompt_tokens", 0) for r in records) / max(len(latencies), 1)
        ),
        "total_cost_usd": None
        if any(c is None for c in costs)
        else round(sum(float(c or 0) for c in costs), 4),
    }


async def run(model: str, per_class: int, llm: Llm) -> dict[str, Any]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    train, test = load("train"), load("test")
    truth = [label.value for label, _ in test]
    snapshots = [s for _, s in test]
    majority = baselines.majority([label for label, _ in train]).value
    predictions = {
        "majority": [majority] * len(test),
        "rules": [baselines.rules(s).value for s in snapshots],
        "xgboost": [p.value for p in baselines.xgboost_predictions(train, snapshots)],
    }
    full = {name: metrics(truth, p) for name, p in predictions.items()}

    chosen = stratified_head([label for label, _ in test], per_class)
    records = []
    for n, i in enumerate(chosen, 1):
        records.append(await predict(snapshots[i], llm, model))
        if n % 50 == 0:
            print(f"agent {n}/{len(chosen)}", flush=True)
    subset_truth = [truth[i] for i in chosen]
    subset = {
        name: metrics(subset_truth, [p[i] for i in chosen]) for name, p in predictions.items()
    }
    subset["agent"] = metrics(subset_truth, [r["cause"] for r in records])
    return {
        "model": model,
        "train_rows": len(train),
        "test_rows": len(test),
        "subset_rows": len(chosen),
        "full_test": full,
        "same_split": subset,
        "agent_runtime": agent_summary(records),
    }


def log_mlflow(report: dict[str, Any]) -> None:
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    import mlflow

    mlflow.set_tracking_uri(f"sqlite:///{DATA_DIR / 'mlflow.db'}")
    mlflow.set_experiment("delay-cause-backtest")
    for name, result in report["same_split"].items():
        with mlflow.start_run(run_name=name):
            mlflow.log_params(
                {
                    "system": name,
                    "rows": result["n"],
                    "model": report["model"] if name == "agent" else "-",
                }
            )
            mlflow.log_metrics({"macro_f1": result["macro_f1"], "accuracy": result["accuracy"]})
            mlflow.log_dict(result, "metrics.json")


def print_table(report: dict[str, Any]) -> None:
    for title in ("same_split", "full_test"):
        rows = report[title]
        print(f"\n{title} (n={next(iter(rows.values()))['n']})")
        print(
            f"{'system':10} {'macro_f1':>8} {'accuracy':>8}  "
            + "  ".join(f"{c[:8]:>8}" for c in CLASSES)
        )
        for name, m in rows.items():
            per = "  ".join(f"{m['per_class'][c]['f1']:8.3f}" for c in CLASSES)
            print(f"{name:10} {m['macro_f1']:8.3f} {m['accuracy']:8.3f}  {per}")
    print("\nagent:", report["agent_runtime"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-per-class", type=int, default=100)
    parser.add_argument("--model", default="")
    parser.add_argument("--output", default=str(REPORT_PATH))
    args = parser.parse_args()
    settings = get_settings()
    model = args.model or settings.litellm_classify_model
    report = asyncio.run(run(model, args.agent_per_class, LiteLlm(settings)))
    with open(args.output, "w") as fh:
        json.dump(report, fh, indent=1)
    log_mlflow(report)
    print_table(report)


if __name__ == "__main__":
    main()

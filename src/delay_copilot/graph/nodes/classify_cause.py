"""Pure function of the frozen snapshot (design decision 2): no tools, no I/O but the model."""

import re
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from delay_copilot.config import PACKAGE_DIR
from delay_copilot.llm.client import Llm, LlmResult
from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.evidence import EvidenceSnapshot

SYSTEM_PROMPT = (PACKAGE_DIR / "llm" / "prompts" / "classify.txt").read_text()
_TOKEN = re.compile(r"\.([A-Za-z_]\w*)|\[(\d+)\]")
_HIDDEN = {"snapshot_id", "snapshot_hash", "created_utc", "sources"}


def resolve_path(data: Any, path: str) -> Any:
    """Minimal JSONPath ($.a[0].b). Raises KeyError when the path does not exist."""
    if not path.startswith("$"):
        raise KeyError(path)
    position, node = 1, data
    while position < len(path):
        match = _TOKEN.match(path, position)
        if not match:
            raise KeyError(path)
        name, index = match.groups()
        if name is not None and isinstance(node, dict) and name in node:
            node = node[name]
        elif index is not None and isinstance(node, list) and int(index) < len(node):
            node = node[int(index)]
        else:
            raise KeyError(path)
        position = match.end()
    return node


class Classification(BaseModel):
    primary_cause: CauseLabel
    confidence: float = Field(ge=0, le=1)
    reasoning: str = Field(min_length=1)
    evidence_citations: list[str] = Field(min_length=1)

    @field_validator("evidence_citations")
    @classmethod
    def citations_must_exist(cls, value: list[str], info: ValidationInfo) -> list[str]:
        snapshot = (info.context or {}).get("snapshot")
        cleaned = [p.split("=")[0].strip() for p in value]
        if snapshot is None:
            return cleaned
        bad = []
        for path in cleaned:
            try:
                resolve_path(snapshot, path)
            except KeyError:
                bad.append(path)
        if bad:
            raise ValueError(f"citations point at paths that do not exist: {bad}")
        return cleaned


def flatten(node: Any, path: str = "$") -> list[str]:
    if isinstance(node, dict):
        return [line for k, v in node.items() for line in flatten(v, f"{path}.{k}")]
    if isinstance(node, list):
        return [line for i, v in enumerate(node) for line in flatten(v, f"{path}[{i}]")]
    return [f"{path} = {'null' if node is None else node}"]


def render(snapshot: EvidenceSnapshot) -> str:
    data = snapshot.model_dump(mode="json", exclude=_HIDDEN)
    return "\n".join(flatten(data))


def build_messages(snapshot: EvidenceSnapshot) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": render(snapshot)},
    ]


async def classify_cause(
    snapshot: EvidenceSnapshot, llm: Llm, model: str
) -> LlmResult[Classification]:
    return await llm.structured(
        model,
        build_messages(snapshot),
        Classification,
        context={"snapshot": snapshot.model_dump(mode="json")},
    )

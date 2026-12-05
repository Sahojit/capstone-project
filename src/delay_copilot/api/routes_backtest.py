import json
from typing import Any

from fastapi import APIRouter, HTTPException

from delay_copilot.config import PACKAGE_DIR

router = APIRouter(prefix="/v1/backtest", tags=["backtest"])
REPORT_PATH = PACKAGE_DIR / "backtest" / "report.json"


@router.get("/report")
async def report() -> dict[str, Any]:
    if not REPORT_PATH.exists():
        raise HTTPException(404, "no backtest has been run; see backtest/evaluate.py")
    data: dict[str, Any] = json.loads(REPORT_PATH.read_text())
    return data

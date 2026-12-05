"""Majority class, hand-written rules and XGBoost, all fed from the same snapshot."""

from collections import Counter
from datetime import timedelta

import numpy as np
from xgboost import XGBClassifier

from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.evidence import EvidenceSnapshot, WxObs

LATE_THRESHOLD_MIN = 15
_CATEGORY = {"VFR": 0, "MVFR": 1, "IFR": 2, "LIFR": 3}


def inbound_delay(snapshot: EvidenceSnapshot) -> float | None:
    """Known inbound arrival delay, or how overdue the inbound is at the cutoff."""
    if not snapshot.prev_legs:
        return None
    leg = snapshot.prev_legs[0]
    if leg.arr_delay_min is not None:
        return float(leg.arr_delay_min)
    overdue = snapshot.subject.sched_dep_utc - leg.sched_arr_utc
    return max(0.0, overdue / timedelta(minutes=1))


def _latest(obs: list[WxObs], icao: str) -> WxObs | None:
    return next((o for o in obs if o.icao == icao), None)


def majority(train_labels: list[CauseLabel]) -> CauseLabel:
    return Counter(train_labels).most_common(1)[0][0]


def rules(snapshot: EvidenceSnapshot) -> CauseLabel:
    late = inbound_delay(snapshot)
    if late is not None and late >= LATE_THRESHOLD_MIN:
        return CauseLabel.LATE_AIRCRAFT
    near = [
        o
        for o in (
            _latest(snapshot.dep_wx, snapshot.subject.dep_icao),
            _latest(snapshot.arr_wx, snapshot.subject.arr_icao),
        )
        if o
    ]
    if any(
        o.thunderstorm or o.snow or o.freezing_precip or o.flight_category == "LIFR" for o in near
    ):
        return CauseLabel.WEATHER
    if any(o.flight_category == "IFR" for o in near):
        return CauseLabel.NAS
    return CauseLabel.CARRIER


def features(snapshot: EvidenceSnapshot, vocab: dict[str, int]) -> list[float]:
    s = snapshot.subject
    nan = float("nan")
    late = inbound_delay(snapshot)
    prev = snapshot.prev_legs[0] if snapshot.prev_legs else None
    turn = (s.sched_dep_utc - prev.sched_arr_utc) / timedelta(minutes=1) if prev else nan
    row = [
        float(s.sched_dep_utc.hour),
        float(s.sched_dep_utc.month),
        float(s.sched_dep_utc.weekday()),
        (s.sched_arr_utc - s.sched_dep_utc) / timedelta(minutes=1),
        float(vocab.get("c:" + s.flight_no[:2], -1)),
        float(vocab.get("a:" + s.dep_icao, -1)),
        float(vocab.get("a:" + s.arr_icao, -1)),
        float(len(snapshot.prev_legs)),
        nan if late is None else late,
        float(prev.status == "landed") if prev else nan,
        turn,
        nan if late is None else turn - late,
    ]
    for obs in (_latest(snapshot.dep_wx, s.dep_icao), _latest(snapshot.arr_wx, s.arr_icao)):
        if obs is None:
            row += [nan] * 8
            continue
        row += [
            nan if v is None else float(v)
            for v in (obs.visibility_sm, obs.wind_kt, obs.gust_kt, obs.ceiling_ft)
        ]
        row += [
            nan if obs.flight_category is None else float(_CATEGORY[obs.flight_category]),
            float(obs.thunderstorm),
            float(obs.snow),
            float(obs.freezing_precip),
        ]
    return row


def xgboost_predictions(
    train: list[tuple[CauseLabel, EvidenceSnapshot]], test: list[EvidenceSnapshot]
) -> list[CauseLabel]:
    keys = sorted(
        {"c:" + s.subject.flight_no[:2] for _, s in train}
        | {"a:" + code for _, s in train for code in (s.subject.dep_icao, s.subject.arr_icao)}
    )
    vocab = {key: i for i, key in enumerate(keys)}
    classes = sorted({label for label, _ in train}, key=lambda c: c.value)
    model = XGBClassifier(
        n_estimators=300, max_depth=6, learning_rate=0.05, subsample=0.8, random_state=42
    )
    model.fit(
        np.array([features(s, vocab) for _, s in train]),
        np.array([classes.index(label) for label, _ in train]),
    )
    predicted = model.predict(np.array([features(s, vocab) for s in test]))
    return [classes[int(i)] for i in predicted]

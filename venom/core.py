"""Core model and storage for the VENOM prediction tracker.

A prediction is a yes/no claim about one topic, with a deadline and a
confidence: the probability, from 0.5 to 1.0, that the claim comes true. Once the deadline passes it is resolved as
true or false, and the report scores how well-calibrated you were.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterable

# The precise topics the tracker is built around. Keeping the list short
# makes per-topic accuracy meaningful; extra topics can be passed in.
DEFAULT_TOPICS = ("cs2-matches", "cs2-tournaments", "personal-performance")


class TrackerError(ValueError):
    """Raised for invalid input or an invalid state change."""


@dataclass
class Prediction:
    id: int
    topic: str
    claim: str
    confidence: float
    deadline: str  # ISO date, YYYY-MM-DD
    created: str  # ISO date
    outcome: bool | None = None
    resolved_on: str | None = None
    note: str = ""

    @property
    def resolved(self) -> bool:
        return self.outcome is not None

    def is_overdue(self, today: date) -> bool:
        return not self.resolved and date.fromisoformat(self.deadline) < today


@dataclass
class TopicStats:
    topic: str
    total: int = 0
    resolved: int = 0
    correct: int = 0
    brier_sum: float = 0.0

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.resolved if self.resolved else None

    @property
    def brier(self) -> float | None:
        return self.brier_sum / self.resolved if self.resolved else None


@dataclass
class Report:
    overall: TopicStats
    by_topic: dict[str, TopicStats] = field(default_factory=dict)
    calibration: list[tuple[str, int, float]] = field(default_factory=list)
    overdue: list[Prediction] = field(default_factory=list)


def _parse_date(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise TrackerError(f"{name} must be a date like 2026-12-31, got {value!r}")


class Tracker:
    """Predictions kept in a JSON file."""

    def __init__(self, path: str | os.PathLike, topics: Iterable[str] = DEFAULT_TOPICS):
        self.path = Path(path)
        self.topics = tuple(topics)
        self.predictions: list[Prediction] = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8") or "[]")
            self.predictions = [Prediction(**item) for item in data]

    # -- persistence -------------------------------------------------------
    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps([asdict(p) for p in self.predictions], indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".venom-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        os.replace(tmp, self.path)

    # -- operations --------------------------------------------------------
    def add(
        self,
        topic: str,
        claim: str,
        confidence: float,
        deadline: str,
        today: date | None = None,
    ) -> Prediction:
        today = today or date.today()
        if topic not in self.topics:
            raise TrackerError(f"unknown topic {topic!r}; choose one of: {', '.join(self.topics)}")
        claim = claim.strip()
        if not claim:
            raise TrackerError("claim must not be empty")
        if not 0.5 <= confidence <= 1.0:
            raise TrackerError(
                "confidence must be between 0.5 and 1.0; "
                "if you think it is under 50% likely, predict the opposite claim"
            )
        due = _parse_date(deadline, "deadline")
        if due < today:
            raise TrackerError("deadline is in the past")
        next_id = max((p.id for p in self.predictions), default=0) + 1
        prediction = Prediction(
            id=next_id,
            topic=topic,
            claim=claim,
            confidence=round(float(confidence), 4),
            deadline=due.isoformat(),
            created=today.isoformat(),
        )
        self.predictions.append(prediction)
        return prediction

    def get(self, prediction_id: int) -> Prediction:
        for p in self.predictions:
            if p.id == prediction_id:
                return p
        raise TrackerError(f"no prediction with id {prediction_id}")

    def resolve(
        self, prediction_id: int, outcome: bool, note: str = "", today: date | None = None
    ) -> Prediction:
        p = self.get(prediction_id)
        if p.resolved:
            raise TrackerError(f"prediction {prediction_id} is already resolved")
        p.outcome = bool(outcome)
        p.resolved_on = (today or date.today()).isoformat()
        p.note = note
        return p

    def list(self, topic: str | None = None, open_only: bool = False) -> list[Prediction]:
        return [
            p
            for p in self.predictions
            if (topic is None or p.topic == topic) and not (open_only and p.resolved)
        ]

    def report(self, today: date | None = None) -> Report:
        return build_report(self.predictions, self.topics, today or date.today())


# Confidence buckets for the calibration table: (label, low, high).
BUCKETS = (("50-59%", 0.5, 0.6), ("60-69%", 0.6, 0.7), ("70-79%", 0.7, 0.8),
           ("80-89%", 0.8, 0.9), ("90-100%", 0.9, 1.01))


def build_report(predictions: list[Prediction], topics: Iterable[str], today: date) -> Report:
    overall = TopicStats("all")
    by_topic = {t: TopicStats(t) for t in topics}
    buckets: dict[str, list[bool]] = {label: [] for label, _, _ in BUCKETS}

    for p in predictions:
        stats = by_topic.setdefault(p.topic, TopicStats(p.topic))
        for s in (overall, stats):
            s.total += 1
        if not p.resolved:
            continue
        brier = (p.confidence - (1.0 if p.outcome else 0.0)) ** 2
        for s in (overall, stats):
            s.resolved += 1
            s.correct += int(p.outcome)
            s.brier_sum += brier
        for label, low, high in BUCKETS:
            if low <= p.confidence < high:
                buckets[label].append(bool(p.outcome))
                break

    calibration = [
        (label, len(hits), sum(hits) / len(hits)) for label, hits in buckets.items() if hits
    ]
    overdue = [p for p in predictions if p.is_overdue(today)]
    return Report(overall=overall, by_topic=by_topic, calibration=calibration, overdue=overdue)

"""Switch records and the attempts summary.

Every model switch writes one record with ``from_model``, ``to_model`` and
``reason``. ``reason`` is restricted to the three values of
:class:`FallbackReason`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol

from .errors import FallbackReason


@dataclass(frozen=True)
class SwitchRecord:
    """One model switch of the degradation chain."""

    from_model: str
    to_model: str
    reason: FallbackReason
    request_id: str = ""

    @property
    def reason_value(self) -> str:
        return self.reason.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "from_model": self.from_model,
            "to_model": self.to_model,
            "reason": self.reason.value,
        }


@dataclass
class Attempt:
    """One entry of the attempts summary (one entry per candidate model)."""

    model_id: str
    vendor: str
    status: str
    reason_code: str
    switch_reason: str | None = None
    detail: str = ""
    upstream_calls: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model_id": self.model_id,
            "vendor": self.vendor,
            "status": self.status,
            "reason_code": self.reason_code,
            "upstream_calls": self.upstream_calls,
        }
        if self.switch_reason is not None:
            payload["switch_reason"] = self.switch_reason
        if self.detail:
            payload["detail"] = self.detail
        return payload


class SwitchRecorder(Protocol):
    """Sink for the switch records (in-memory or database backed)."""

    def write(self, record: SwitchRecord) -> None: ...


@dataclass
class SwitchLog:
    """In-memory switch record sink (replaceable by a database writer)."""

    records: list[SwitchRecord] = field(default_factory=list)

    def write(self, record: SwitchRecord) -> None:
        if not isinstance(record.reason, FallbackReason):
            raise ValueError(f"illegal switch reason: {record.reason!r}")
        self.records.append(record)

    def to_list(self) -> list[dict[str, Any]]:
        return [record.to_dict() for record in self.records]


def summarize_attempts(attempts: Iterable[Attempt]) -> list[dict[str, Any]]:
    """Render the attempts summary that is returned to the caller."""
    return [attempt.to_dict() for attempt in attempts]

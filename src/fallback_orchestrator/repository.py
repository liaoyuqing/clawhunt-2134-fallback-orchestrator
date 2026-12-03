"""Repositories: the switch record sink backed by the database and the
route / capability loader.

The orchestrator itself stays free of SQL; the record sink is injected, so
the unit tests can use the in-memory :class:`SwitchLog`.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Base, ModelCapability, ModelRoute, ModelSwitchLog
from .errors import FallbackReason
from .logging import SwitchRecord
from .models import ModelSpec, RouteSpec


@dataclass(frozen=True)
class SwitchWriteContext:
    """Extra columns written next to a switch record."""

    org_id: str
    site_id: str
    route_key: str = ""
    created_by: str = "system"


class DatabaseSwitchRecorder:
    """Writes the switch records into ``ai_model_switch_log``."""

    def __init__(self, session: Session, context: SwitchWriteContext) -> None:
        self.session = session
        self.context = context

    def write(self, record: SwitchRecord) -> None:
        if not isinstance(record.reason, FallbackReason):
            raise ValueError(f"illegal switch reason: {record.reason!r}")
        row = ModelSwitchLog(
            org_id=uuid.UUID(self.context.org_id),
            site_id=uuid.UUID(self.context.site_id),
            request_id=record.request_id,
            route_key=self.context.route_key,
            from_model=record.from_model,
            to_model=record.to_model,
            reason=record.reason.value,
            created_by=self.context.created_by,
        )
        self.session.add(row)
        self.session.commit()


def _split_fallbacks(raw: str) -> tuple[str, ...]:
    if not raw:
        return ()
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return tuple(parts)


def load_route(session: Session, route_key: str) -> RouteSpec | None:
    """Load one route including its ordered fallback chain."""
    statement = select(ModelRoute).where(
        ModelRoute.route_key == route_key,
        ModelRoute.deleted_at.is_(None),
    )
    row = session.execute(statement).scalar_one_or_none()
    if row is None:
        return None
    return RouteSpec(
        preferred_model_id=row.preferred_model_id,
        fallback_model_ids=_split_fallbacks(row.fallback_model_ids),
    )


def load_capabilities(session: Session, model_ids: Sequence[str]) -> dict[str, ModelSpec]:
    """Load the capability rows of the given models."""
    if not model_ids:
        return {}
    statement = select(ModelCapability).where(
        ModelCapability.model_id.in_(list(model_ids)),
        ModelCapability.deleted_at.is_(None),
    )
    rows = session.execute(statement).scalars().all()
    specs: dict[str, ModelSpec] = {}
    for row in rows:
        specs[row.model_id] = ModelSpec(
            model_id=row.model_id,
            vendor=row.vendor,
            context_window=row.context_window,
            supports_streaming=row.supports_streaming,
            supports_json_schema=row.supports_json_schema,
            supports_json_object=row.supports_json_object,
            model_enabled=row.model_enabled,
            vendor_enabled=row.vendor_enabled,
            max_output_tokens=row.max_output_tokens,
        )
    return specs


def create_all(engine) -> None:
    """Create the tables of this module (used by the tests and the demo)."""
    Base.metadata.create_all(engine)

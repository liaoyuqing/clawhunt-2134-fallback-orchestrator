"""Persistence: the switch record sink and the route / capability loader."""
from __future__ import annotations

import uuid

import pytest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from fallback_orchestrator.db import Base, ModelCapability, ModelRoute, ModelSwitchLog
from fallback_orchestrator.errors import FallbackReason
from fallback_orchestrator.logging import SwitchRecord
from fallback_orchestrator.repository import (
    DatabaseSwitchRecorder,
    SwitchWriteContext,
    load_capabilities,
    load_route,
)

from conftest import MODEL_A, MODEL_B, MODEL_C, VENDOR_A, VENDOR_B


@pytest.fixture
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _context() -> SwitchWriteContext:
    return SwitchWriteContext(
        org_id=str(uuid.uuid4()),
        site_id=str(uuid.uuid4()),
        route_key="fictional-route",
        created_by="unit-test",
    )


def test_switch_record_is_written_into_the_database(session):
    recorder = DatabaseSwitchRecorder(session, _context())
    recorder.write(
        SwitchRecord(MODEL_A, MODEL_B, FallbackReason.CIRCUIT_OPEN, request_id="req-1"),
    )
    row = session.execute(select(ModelSwitchLog)).scalar_one()
    assert row.from_model == MODEL_A
    assert row.to_model == MODEL_B
    assert row.reason == "circuit_open"
    assert row.request_id == "req-1"
    assert row.deleted_at is None


def test_database_recorder_rejects_an_illegal_reason(session):
    recorder = DatabaseSwitchRecorder(session, _context())
    with pytest.raises(ValueError):
        recorder.write(SwitchRecord(MODEL_A, MODEL_B, "wrong_reason"))  # type: ignore[arg-type]


def test_route_is_loaded_with_its_ordered_fallback_chain(session):
    org_id = uuid.uuid4()
    session.add(
        ModelRoute(
            org_id=org_id,
            site_id=uuid.uuid4(),
            route_key="fictional-route",
            preferred_model_id=MODEL_A,
            fallback_model_ids=f"{MODEL_B},{MODEL_C}",
        )
    )
    session.commit()

    route = load_route(session, "fictional-route")
    assert route is not None
    assert route.preferred_model_id == MODEL_A
    assert route.fallback_model_ids == (MODEL_B, MODEL_C)


def test_capabilities_are_loaded_from_the_database(session):
    org_id = uuid.uuid4()
    session.add(
        ModelCapability(
            org_id=org_id,
            site_id=uuid.uuid4(),
            model_id=MODEL_B,
            vendor=VENDOR_B,
            context_window=512,
            supports_streaming=False,
        )
    )
    session.commit()

    specs = load_capabilities(session, [MODEL_A, MODEL_B])
    assert set(specs) == {MODEL_B}
    assert specs[MODEL_B].context_window == 512
    assert specs[MODEL_B].supports_streaming is False


def test_soft_deleted_rows_are_ignored(session):
    from datetime import datetime, timezone

    org_id = uuid.uuid4()
    session.add(
        ModelRoute(
            org_id=org_id,
            site_id=uuid.uuid4(),
            route_key="fictional-route",
            preferred_model_id=MODEL_A,
            fallback_model_ids=MODEL_B,
            deleted_at=datetime.now(timezone.utc),
        )
    )
    session.commit()
    assert load_route(session, "fictional-route") is None

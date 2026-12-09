from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import inspect, update

from smartops import replay
from smartops.replay import ReplayManager, ReplayError
from smartops.storage import Alert, ReplayRun
from smartops.telemetry import Telemetry
from tests.fixtures.session import build_session

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("stage", ["fit", "observe"])
def test_readers_remain_available_during_a_slow_detector(database, tmp_path, monkeypatch, stage):
    engine, _ = database
    scenario = build_session(tmp_path)
    now = [0.]
    manager = ReplayManager(engine, tmp_path, monotonic=lambda: now[0])
    run, _ = manager.create(uuid4(), scenario["id"], 10)
    entered, release = Event(), Event()
    if stage == "observe":
        manager.command(run["id"], uuid4(), "start")
        now[0] = 1
    original = Telemetry.fit_detector if stage == "fit" else replay.observe

    def slow(*args, **kwargs):
        entered.set()
        if not release.wait(5):
            raise RuntimeError("test detector was not released")
        return original(*args, **kwargs)

    monkeypatch.setattr(Telemetry if stage == "fit" else replay, "fit_detector" if stage == "fit" else "observe", slow)

    def read_everything():
        result = manager.read(run["id"])
        alerts = manager.alerts(run["id"])
        incidents = manager.incidents(run["id"])
        page = manager.page(run["id"], "cpu_r", None, None, 10, None)
        assert manager.list_runs() and manager.events(run["id"])
        assert alerts["cursor_index"] == incidents["cursor_index"] == result["cursor_index"]
        assert all(point["sample_index"] <= (result["cursor_index"] or 0) for point in page["items"])
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(manager.command, run["id"], uuid4(), "start") if stage == "fit" else pool.submit(manager.tick)
        try:
            assert entered.wait(2)
            result = pool.submit(read_everything).result(timeout=2)
            assert result["cursor_index"] == (None if stage == "fit" else 0)
        finally:
            release.set()
        worker.result(timeout=3)


def test_alert_evidence_and_cursor_use_the_same_committed_snapshot(database, tmp_path, monkeypatch):
    engine, _ = database
    scenario = build_session(tmp_path)
    now = [0.]
    manager = ReplayManager(engine, tmp_path, monotonic=lambda: now[0])
    run, _ = manager.create(uuid4(), scenario["id"], 10)
    manager.command(run["id"], uuid4(), "start")
    now[0] = 1
    manager.tick()
    before = manager.alerts(run["id"])
    assert before["items"]
    original = manager._get

    def update_after_cursor_read(session, identifier):
        current = original(session, identifier)
        with engine.begin() as writer:
            writer.execute(update(ReplayRun).where(ReplayRun.id == current.id).values(cursor_index=20))
            writer.execute(update(Alert).where(Alert.run_id == current.id).values(peak_score=999., last_anomalous_index=20))
        return current

    monkeypatch.setattr(manager, "_get", update_after_cursor_read)
    assert manager.alerts(run["id"]) == before


def test_pagination_survives_restart_with_a_configured_signing_key(database, tmp_path):
    engine, _ = database
    scenario = build_session(tmp_path)
    now = [0.]
    secret = b"test-only-pagination-key-32-bytes!"
    manager = ReplayManager(engine, tmp_path, monotonic=lambda: now[0], cursor_secret=secret)
    run, _ = manager.create(uuid4(), scenario["id"], 10)
    manager.command(run["id"], uuid4(), "start")
    now[0] = 1
    manager.tick()
    first = manager.page(run["id"], "cpu_r", 0, 10, 2, None)
    restarted = ReplayManager(engine, tmp_path, cursor_secret=secret)
    second = restarted.page(run["id"], "cpu_r", 0, 10, 2, first["next_cursor"])
    assert second["items"][0]["sample_index"] == 2
    different = ReplayManager(engine, tmp_path, cursor_secret=b"x" * 32)
    with pytest.raises(ReplayError) as error:
        different.page(run["id"], "cpu_r", 0, 10, 2, first["next_cursor"])
    assert error.value.code == "INVALID_CURSOR"


def test_alert_composite_indexes_are_created_and_reversible(database):
    from alembic import command
    engine, config = database
    names = {index["name"] for index in inspect(engine).get_indexes("alerts")}
    assert {"ix_alerts_run_detected", "ix_alerts_run_status"} <= names
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0005")
    assert "ix_alerts_run_status" not in {index["name"] for index in inspect(engine).get_indexes("alerts")}
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

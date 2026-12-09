from copy import deepcopy
import json

import numpy as np
import pandas as pd
import pytest

from smartops import tspulse

FEATURES = [{"id": "cpu_r", "label": "CPU", "group": "cpu", "unit": "normalized"},
            {"id": "mem_u", "label": "Memory", "group": "memory", "unit": "normalized"}]


def profile():
    return {"version": tspulse.VERSION, "config": deepcopy(tspulse.CONFIG), "model_revision": tspulse.REVISION,
            "feature_order": [f["id"] for f in FEATURES], "threshold": 3.,
            "features": {f["id"]: {**f, "center": .2, "error_scale": .01} for f in FEATURES}}


def series(n=600):
    return pd.DataFrame({"sample_index": range(n), "cpu_r": np.full(n, .2), "mem_u": np.full(n, .2)})


def fake_forecast(windows):
    return np.repeat(windows[:, -1:, :], 16, axis=1)


def test_warmup_causal_prefix_json_resume_and_batch_independence(monkeypatch):
    monkeypatch.setattr(tspulse, "forecast_windows", fake_forecast)
    frame = series()
    frame.loc[520:, "cpu_r"] = .9
    fitted = profile()
    before = json.loads(json.dumps(fitted))
    state, events = tspulse.observe_tspulse(fitted, {}, frame)
    assert fitted == before
    assert [(e["kind"], e.get("detected_index", e.get("closed_index"))) for e in events if e["kind"] != "update"] == [("open", 522), ("recover", 532)]
    warm, changes = tspulse.observe_tspulse(fitted, {}, frame.iloc[:512])
    assert changes == [] and warm["next_index"] == 512 and warm["forecast"] == []
    partial, opening = tspulse.observe_tspulse(fitted, warm, frame.iloc[512:524])
    saved = json.loads(json.dumps(partial, sort_keys=True))
    resumed, tail = tspulse.observe_tspulse(json.loads(json.dumps(fitted, sort_keys=True)), saved, frame.iloc[524:])
    assert resumed == state and saved == partial
    assert opening[-1]["last_anomalous_index"] == 523
    assert tail[-1]["closed_index"] == 532
    changed = frame.copy()
    changed.loc[524:, "cpu_r"] = 0
    prefix_state, prefix_events = tspulse.observe_tspulse(fitted, {}, changed.iloc[:524])
    assert prefix_events[0]["evidence"] == opening[0]["evidence"]
    assert prefix_state["history"] == partial["history"]
    one = {}
    for i in range(len(frame)):
        one, _ = tspulse.observe_tspulse(fitted, one, frame.iloc[i:i+1])
    assert one == state
    with pytest.raises(ValueError, match="contiguous"):
        tspulse.observe_tspulse(fitted, {}, frame.iloc[1:2])


def test_profile_uses_reference_only_and_cache_is_bound_to_inputs(monkeypatch, tmp_path):
    monkeypatch.setenv("SMARTOPS_TSPULSE_DIR", str(tmp_path))
    monkeypatch.setattr(tspulse, "forecast_windows", fake_forecast)
    monkeypatch.setattr(tspulse, "load_model", lambda: None)
    reference = series(2000)
    fitted = tspulse.fit_tspulse(reference, FEATURES, "reference-hash")
    assert fitted["fit_count"] == 1600 and fitted["validation_count"] == 400
    assert fitted["fit_scored_points"] >= 100 and fitted["calibration_scored_points"] >= 20
    assert fitted["threshold"] == 3
    assert fitted == tspulse.fit_tspulse(reference, FEATURES, "reference-hash")
    alternate = tspulse.fit_tspulse(reference, FEATURES, "another-reference")
    assert alternate["fingerprint"] != fitted["fingerprint"]
    file = next((tmp_path / "profiles").glob(f"{fitted['cache_key']}.json"))
    damaged = json.loads(file.read_text())
    damaged["threshold"] = 0
    file.write_text(json.dumps(damaged))
    with pytest.raises(ValueError, match="checksum"):
        tspulse.fit_tspulse(reference, FEATURES, "reference-hash")


def test_deployed_cache_is_writable_separately_and_reuses_prepared_profiles(monkeypatch, tmp_path):
    weights, runtime = tmp_path / "weights", tmp_path / "runtime"
    monkeypatch.setenv("SMARTOPS_TSPULSE_DIR", str(weights))
    monkeypatch.delenv("SMARTOPS_TSPULSE_PROFILES_DIR", raising=False)
    monkeypatch.setattr(tspulse, "forecast_windows", fake_forecast)
    monkeypatch.setattr(tspulse, "load_model", lambda: None)
    reference = series(2000)
    prepared = tspulse.fit_tspulse(reference, FEATURES, "prepared")
    monkeypatch.setenv("SMARTOPS_TSPULSE_PROFILES_DIR", str(runtime))
    assert tspulse.fit_tspulse(reference, FEATURES, "prepared") == prepared
    assert not runtime.exists()  # Reuse must not rewrite read-only weights or recalibrate.
    generated = tspulse.fit_tspulse(reference, FEATURES, "new-reference")
    assert (runtime / f"{generated['cache_key']}.json").is_file()
    assert not (weights / "profiles" / f"{generated['cache_key']}.json").exists()


@pytest.mark.model
def test_official_checkpoint_forecasts_are_finite_and_causal():
    if not (tspulse.model_dir() / "model.safetensors").exists():
        pytest.skip("Run scripts/download_tspulse.py to test official weights")
    values = series(544)[["cpu_r", "mem_u"]].to_numpy()
    prediction = tspulse.forecast_series(values)
    altered = values.copy()
    altered[528:] = .9
    other = tspulse.forecast_series(altered)
    assert prediction.shape == values.shape and np.isfinite(prediction[512:]).all()
    np.testing.assert_allclose(prediction[512:528], other[512:528], rtol=1e-6, atol=1e-6)
    assert tspulse.load_model().config.num_input_channels == 1
    synthetic = series(544)
    synthetic.loc[520:524, "cpu_r"] = .9
    _, events = tspulse.observe_tspulse(profile(), {}, synthetic)
    openings = [event for event in events if event["kind"] == "open"]
    assert openings and openings[0]["detected_index"] == 522
    assert openings[0]["evidence"]["score"] > openings[0]["evidence"]["threshold"]


@pytest.mark.integration
def test_tspulse_api_warmup_persistence_and_database_state(database, tmp_path, monkeypatch):
    from uuid import uuid4
    from fastapi.testclient import TestClient
    from smartops.api import create_app
    from tests.fixtures.session import build_session
    engine, _ = database
    scenario = build_session(tmp_path)
    scenario.update(sample_count=600, end_index=599, reference_samples=1000)
    registry_path = tmp_path / "registry.json"
    registry = json.loads(registry_path.read_text())
    registry["scenarios"] = [scenario]
    registry_path.write_text(json.dumps(registry))
    folder = tmp_path / scenario["id"]
    frame = pd.DataFrame({"sample_index": range(600), **{f["id"]: np.full(600, .2) for f in scenario["features"]}})
    frame.loc[520:, "cpu_r"] = .9
    frame.to_parquet(folder / "metrics.parquet", index=False)
    pd.DataFrame({"sample_index": range(1000), **{f["id"]: np.full(1000, .2) for f in scenario["features"]}}).to_parquet(folder / "reference.parquet", index=False)
    fitted = profile()
    fitted["feature_order"] = [f["id"] for f in scenario["features"]]
    fitted["features"] = {f["id"]: {**f, "center": .2, "error_scale": .01} for f in scenario["features"]}
    monkeypatch.setattr(tspulse, "fit_tspulse", lambda *_: fitted)
    monkeypatch.setattr(tspulse, "forecast_windows", fake_forecast)
    now = [0.]
    with TestClient(create_app(engine=engine, monitoring_dir=tmp_path, worker_enabled=False, monotonic=lambda: now[0])) as client:
        created = client.post("/api/v1/runs", json={"request_id": str(uuid4()), "scenario_id": scenario["id"], "speed": 1, "detector_name": tspulse.VERSION})
        assert created.status_code == 201
        url = f"/api/v1/runs/{created.json()['id']}"
        def command(action):
            return client.post(url + "/commands", json={"command_id": str(uuid4()), "action": action})
        assert command("start").status_code == 200
        now[0] = 511
        client.app.state.replay.tick()
        assert client.get(url).json()["detector_ready"] is False
        assert client.get(url + "/alerts").json()["total"] == 0
        now[0] = 524
        client.app.state.replay.tick()
        run = client.get(url).json()
        assert run["detector_ready"] and run["analyzed_index"] == 524
        alerts = client.get(url + "/alerts").json()
        assert alerts["total"] == 1 and alerts["items"][0]["detected_index"] == 522
        assert alerts["items"][0]["evidence"]["method"] == tspulse.VERSION
        incident = client.get(url + "/incidents").json()["items"][0]
        context = client.app.state.replay.diagnosis_context(created.json()["id"], incident["id"])
        assert context[-1]["cpu_r"]["global_threshold"] == fitted["threshold"]
        assert "global_threshold" not in fitted["features"]["cpu_r"]
        assert command("pause").status_code == 200
        now[0] = 600
        assert client.get(url).json()["cursor_index"] == 524
        assert command("stop").status_code == 200
        assert client.get(url + "/alerts").json()["items"][0]["status"] == "stopped"
        second = client.post("/api/v1/runs", json={"request_id": str(uuid4()), "scenario_id": scenario["id"], "speed": 1, "detector_name": tspulse.VERSION}).json()
        second_url = f"/api/v1/runs/{second['id']}"
        assert client.post(second_url + "/commands", json={"command_id": str(uuid4()), "action": "start"}).status_code == 200
        def exhausted_memory(_):
            raise MemoryError("controlled test failure")
        monkeypatch.setattr(tspulse, "forecast_windows", exhausted_memory)
        now[0] += 600
        failed = client.post(second_url + "/commands", json={"command_id": str(uuid4()), "action": "pause"})
        assert failed.status_code == 503 and failed.json()["error"]["code"] == "ANALYSIS_UNAVAILABLE"
        persisted = client.get(second_url).json()
        assert persisted["status"] == "interrupted"
        assert persisted["cursor_index"] == persisted["analyzed_index"] == 0
        assert client.get(second_url + "/alerts").json()["total"] == 0

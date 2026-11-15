from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.diagnose_detectors import audit_machine, episodes, incident_details, interval_mask, segments
from smartops.detection import fit_reference


def test_alert_intervals_recovery_exclusion_open_tail_and_batch_boundary():
    features = [{"id": "cpu_r", "label": "CPU", "group": "cpu", "unit": "normalized"}]
    profile = fit_reference(pd.DataFrame({"sample_index": range(200), "cpu_r": [.2] * 200}), features, "test")
    values = np.full(280, .2)
    values[253:259] = .9
    values[275:] = .9
    found = episodes(pd.DataFrame({"sample_index": range(280), "cpu_r": values}), profile)
    assert [(e["start"], e["end"], e["open_at_end"]) for e in found] == [(255, 263, False), (277, 280, True)]
    assert found[0]["last_deviation"] == 258
    mask = interval_mask(found, 280)
    assert mask[255:263].all() and not mask[263] and mask[277:].all()


def test_incident_overlap_distinguishes_missed_and_already_active():
    truth = np.array([0, 1, 1, 0, 1, 1, 0, 1], dtype=bool)
    prediction = np.array([1, 1, 0, 0, 0, 1, 0, 0], dtype=bool)
    result = incident_details(truth, prediction)
    assert segments(truth) == [(1, 3), (4, 6), (7, 8)]
    assert [r["first_overlap_delay_observations"] for r in result] == [0, 1, None]
    assert [r["already_active_at_start"] for r in result] == [True, False, False]
    assert result[-1]["missed_entirely"] and result[0]["coverage"] == .5
    opened_at_start = incident_details(np.array([0, 1], dtype=bool), np.array([0, 1], dtype=bool))
    assert not opened_at_start[0]["already_active_at_start"]


def test_component_overlap_does_not_double_count_global_false_positives():
    features = [{"id": key, "label": key, "group": group} for key, group in [("cpu_r", "cpu"), ("disk_r", "disk")]]
    data = SimpleNamespace(scenario=SimpleNamespace(machine_id="synthetic", features=features),
                           metrics=pd.DataFrame({"cpu_r": [.2]*8, "disk_r": [.2]*8}))
    profile = {"fingerprint": "test", "features": {f["id"]: {"center": .2, "scale": .01, "threshold": 6} for f in features}}
    events = [{"feature": f["id"], "resource": f["group"], "start": 1, "end": 6,
               "first_deviation": 0, "last_deviation": 2, "open_at_end": False} for f in features]
    truth = np.array([0, 0, 0, 1, 1, 0, 0, 0], dtype=bool)
    machine, components, _, alerts, _ = audit_machine(data, {"robust-mad-v1": (profile, events)}, truth)
    assert machine[0]["fp"] == 3
    assert sum(c["fp"] for c in components) == 6
    assert machine[0]["normal_points_multiple_components"] == 3
    assert alerts[0]["normal_recovery_tail"] == 1  # two of the three tail points are anomalous

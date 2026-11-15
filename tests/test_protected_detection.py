import json

import numpy as np
import pandas as pd

from scripts.diagnose_detectors import episodes
from scripts.study_protected import qualifies
from smartops.detection import fit_reference
from smartops.protected_detection import fit_protected, observe_protected, predict_protected

FEATURES = [{"id": "cpu_r", "label": "CPU", "group": "cpu", "unit": "normalized"}]


def frame(values, start=0):
    return pd.DataFrame({"sample_index": np.arange(start, start + len(values)), "cpu_r": values})


def profile():
    return fit_protected(frame(np.full(800, .2)), FEATURES, "reference")


def clean(state):
    return {key: {k: v for k, v in value.items() if k != "alert_id"} for key, value in state.items()}


def test_suspicion_freezes_before_confirmation_and_persistent_shift_is_not_absorbed():
    fitted = profile()
    suspect, changes = observe_protected(fitted, {}, frame([.205]))
    assert changes == [] and suspect["cpu_r"]["updates"] == 0
    assert suspect["cpu_r"]["center"] == .2
    series = frame(np.r_[np.full(256, .2), np.full(500, .21)])
    state, events = predict_protected(fitted, series)
    assert events == [{"feature": "cpu_r", "resource": "cpu", "start": 258,
                       "last_deviation": 755, "end": 756, "open_at_end": True}]
    assert state["cpu_r"]["center"] == .2
    assert state["cpu_r"]["frozen_points"] == 500
    assert state["cpu_r"]["anchor_exceedances"] == 0  # adaptive protection alone retains this shift


def test_slow_bounded_drift_adapts_but_fixed_anchor_limits_runaway():
    reference = frame(np.full(800, .2))
    fitted = profile()
    small_drift = frame(np.linspace(.2, .208, 1000))
    state, events = predict_protected(fitted, small_drift)
    assert events == [] and state["cpu_r"]["updates"] == 1000
    assert state["cpu_r"]["center"] > .207
    assert episodes(small_drift, fit_reference(reference, FEATURES, "reference"))
    large_drift = frame(np.linspace(.2, .24, 5000))
    anchored, changes = predict_protected(fitted, large_drift)
    assert changes[-1]["open_at_end"] and anchored["cpu_r"]["anchor_exceedances"] > 0
    assert anchored["cpu_r"]["center"] < .212


def test_missing_values_do_not_recover_and_processing_is_causal_and_resumable():
    fitted = profile()
    series = frame([.21]*3 + [np.nan]*7 + [.2]*5)
    final, events = predict_protected(fitted, series)
    assert events[0]["start"] == 2 and events[0]["end"] == 14
    assert events == predict_protected(fitted, series, batch_size=1)[1]
    partial, transitions = observe_protected(fitted, {}, series.iloc[:8])
    saved = json.loads(json.dumps(partial, sort_keys=True))
    resumed, remaining = observe_protected(fitted, saved, series.iloc[8:])
    assert clean(resumed) == clean(final)
    assert remaining[-1]["closed_index"] == 14
    assert clean(partial) == clean(saved)  # observer did not mutate input state
    alternate = series.copy()
    alternate.loc[8:, "cpu_r"] = .8
    earlier, earlier_changes = observe_protected(fitted, {}, alternate.iloc[:8])
    assert clean(earlier) == clean(partial)
    assert transitions[0]["evidence"] == earlier_changes[0]["evidence"]
    assert transitions[0]["evidence"]["adaptive_reference"] == .2


def test_integration_gate_rejects_high_precision_with_insufficient_recall():
    baseline = {"precision": .1, "recall": .6}
    assert not qualifies({"precision": .8, "recall": .49}, baseline)
    assert not qualifies({"precision": .1, "recall": .7}, baseline)
    assert qualifies({"precision": .2, "recall": .5}, baseline)

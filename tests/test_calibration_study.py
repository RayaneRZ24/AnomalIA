import json

import numpy as np
import pandas as pd
import pytest

from scripts.diagnose_detectors import episodes
from scripts.study_calibration import CANDIDATES, choose, frozen_write, machine_roles
from smartops.detection import fit_reference
from smartops.experiments import GLOBAL_VERSION, LOCAL_VERSION, fit_candidate, innovations, input_for_candidate

FEATURES = [{"id": "cpu_r", "label": "CPU", "group": "cpu", "unit": "normalized"}]


def frame(values):
    return pd.DataFrame({"sample_index": np.arange(len(values)), "cpu_r": values})


def test_global_calibration_accounts_for_union_of_feature_exceedances():
    features = [{**FEATURES[0], "id": f"x{i}"} for i in range(3)]
    reference = pd.DataFrame({"sample_index": range(5000), **{f"x{i}": np.full(5000, .5) for i in range(3)}})
    for i in range(3):
        reference.loc[4000 + i*3:4002 + i*3, f"x{i}"] = .6
    baseline = fit_reference(reference, features, "hash")
    candidate = fit_candidate(reference, features, "hash", GLOBAL_VERSION)
    assert candidate["calibration"]["multiplier"] > 1
    assert candidate["calibration"]["empirical_raw_global_exceedance_rate"] == 0
    for name in baseline["features"]:
        assert candidate["features"][name]["threshold"] > baseline["features"][name]["threshold"]
    assert candidate["fingerprint"] == fit_candidate(reference, features, "hash", GLOBAL_VERSION)["fingerprint"]


def test_residuals_exclude_current_and_future_values_and_count_warmup():
    original = frame(np.r_[np.full(256, .2), np.full(344, .9)])
    transformed = innovations(original, FEATURES)
    assert transformed.cpu_r.iloc[:128].isna().all()
    assert transformed.cpu_r.iloc[256] == pytest.approx(.7)
    assert transformed.cpu_r.iloc[400] == pytest.approx(0.)
    for end in (128, 257, 320, 450):
        pd.testing.assert_frame_equal(innovations(original.iloc[:end], FEATURES), transformed.iloc[:end])
    assert original.cpu_r.iloc[256] == .9
    reference = frame(np.full(800, .2))
    local = fit_candidate(reference, FEATURES, "hash", LOCAL_VERSION)
    global_profile = fit_candidate(reference, FEATURES, "hash", GLOBAL_VERSION)
    local_events = episodes(input_for_candidate(original, FEATURES, LOCAL_VERSION), local)
    global_events = episodes(original, global_profile)
    assert local_events[0]["start"] == 258 and local_events[0]["end"] < len(original)
    assert global_events[0]["open_at_end"]
    # Adaptation can absorb a sustained anomaly: an explicit limitation of the candidate.
    assert local_events[0]["end"] == 325
    assert episodes(transformed, json.loads(json.dumps(local, sort_keys=True))) == local_events


def test_machine_roles_and_selection_never_use_confirmation_results(tmp_path):
    names = [f"machine-{i}" for i in range(28)]
    roles = machine_roles(names)
    assert roles == machine_roles(list(reversed(names)))
    assert [list(roles.values()).count(role) for role in ("development", "validation", "confirmation")] == [14, 7, 7]
    data = {"robust-mad-v1": {"precision": .1, "recall": .6},
            CANDIDATES[0]: {"precision": .9, "recall": .49},
            CANDIDATES[1]: {"precision": .2, "recall": .5}}
    assert choose(data) == CANDIDATES[1]
    data[CANDIDATES[1]]["recall"] = .1
    assert choose(data) is None
    path = tmp_path / "protocol.json"
    frozen_write(path, {"selection": None})
    frozen_write(path, {"selection": None})
    with pytest.raises(ValueError, match="Frozen file changed"):
        frozen_write(path, {"selection": CANDIDATES[0]})

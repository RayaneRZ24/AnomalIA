"""Offline candidates only. These methods are not registered in the live API."""
from copy import deepcopy
from hashlib import sha256
import json

import numpy as np

from smartops.detection import CONFIG as MAD_CONFIG, fit_reference

GLOBAL_VERSION = "mad-global-v2"
LOCAL_VERSION = "mad-local-global-v1"
CONFIG = {"global_quantile": .995, "minimum_multiplier": 1., "history_window": 128,
          "local_start": "independent warmup per published split; no train/test continuity assumed",
          "local_reference": "median of previous 128 observations, excluding current observation",
          "mad_config": MAD_CONFIG.copy()}


def innovations(frame, features, window=128):
    """Causal residuals; preserve all indices, including NaN warmup observations."""
    if window < 1:
        raise ValueError("History window must be positive")
    names = [f["id"] for f in features]
    result = frame.copy()
    history = frame[names].shift(1).rolling(window, min_periods=window).median()
    result[names] = frame[names] - history
    return result


def fit_candidate(reference, features, source_hash, version):
    if version not in (GLOBAL_VERSION, LOCAL_VERSION):
        raise ValueError("Unknown offline candidate")
    local = version == LOCAL_VERSION
    frame = innovations(reference, features, CONFIG["history_window"]).iloc[CONFIG["history_window"]:] if local else reference
    profile = deepcopy(fit_reference(frame, features, source_hash))
    names = [f["id"] for f in features]
    calibration = frame.iloc[profile["fit_count"]:][names].to_numpy(dtype=float)
    centers = np.array([profile["features"][name]["center"] for name in names])
    scales = np.array([profile["features"][name]["scale"] for name in names])
    thresholds = np.array([profile["features"][name]["threshold"] for name in names])
    scores = np.max(np.abs(calibration - centers) / scales / thresholds, axis=1)
    multiplier = max(CONFIG["minimum_multiplier"], float(np.quantile(scores, CONFIG["global_quantile"])))
    for feature in profile["features"].values():
        feature["threshold"] *= multiplier
    profile.pop("fingerprint")
    profile["version"] = version
    profile["experiment"] = deepcopy(CONFIG)
    profile["calibration"] = {"multiplier": multiplier, "samples": len(calibration),
                              "empirical_raw_global_exceedance_rate": float((scores > multiplier).mean()),
                              "score_domain": "causal_residual" if local else "normalized_level"}
    profile["fingerprint"] = sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    return profile


def input_for_candidate(frame, features, version):
    if version == GLOBAL_VERSION:
        return frame
    if version == LOCAL_VERSION:
        return innovations(frame, features, CONFIG["history_window"])
    raise ValueError("Unknown offline candidate")

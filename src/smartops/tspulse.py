"""Pinned TSPulse weights, causal 512-past/16-horizon forecasts, train-only calibration."""
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

import numpy as np

VERSION = "tspulse-v1"
REPOSITORY = "ibm-granite/granite-timeseries-tspulse-r1"
REVISION = "2e64fcdc2a06d3565dfadaf0065c0ab5055f80f2"
WEIGHTS_SHA256 = "57fa03b67d1473a7253ac37801b24c391d1fa931395db986743e2f59e556b9ac"
MODEL_CONFIG_SHA256 = "e33230f47c91dfe4e848ee743924a62a26f710fe7f194566d92835f27c1c6d8b"
CONFIG = {"context": 512, "horizon": 16, "fit_fraction": .8, "quantile": .995,
          "channel_batch": 16, "reference_stride": 128,
          "scale_floor": .001, "minimum_threshold": 3., "persistence": 3, "recovery": 5,
          "score": "max absolute forecast error / fixed train error scale; independent channels",
          "inference": "non-overlapping 16-horizon blocks; past only; no rescoring history"}


def model_dir():
    return Path(os.environ.get("SMARTOPS_TSPULSE_DIR", "data/models/tspulse")).resolve()


@lru_cache(maxsize=1)
def load_model():
    import torch
    from tsfm_public.models.tspulse import TSPulseForReconstruction
    folder = model_dir()
    for name, expected in (("model.safetensors", WEIGHTS_SHA256), ("config.json", MODEL_CONFIG_SHA256)):
        if sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError("TSPulse checkpoint checksum mismatch")
    torch.set_num_threads(max(1, int(os.environ.get("SMARTOPS_TORCH_THREADS", "1"))))
    model, info = TSPulseForReconstruction.from_pretrained(
        str(folder), mask_type="user", local_files_only=True, use_safetensors=True, output_loading_info=True)
    if info.get("missing_keys") or info.get("unexpected_keys") or info.get("mismatched_keys"):
        raise ValueError("TSPulse weights were not loaded exactly")
    model.eval()
    if model.config.context_length != CONFIG["context"] or model.config.prediction_length != CONFIG["horizon"]:
        raise ValueError("Unexpected checkpoint context/horizon")
    return model


def forecast_windows(windows):
    """[windows,512,features] -> [windows,16,features]; exact channel-independent weights."""
    import torch
    model = load_model()
    batch, context, features = windows.shape
    if context != CONFIG["context"] or not np.isfinite(windows).all():
        raise ValueError("Invalid TSPulse context")
    inputs = np.ascontiguousarray(windows.transpose(0, 2, 1).reshape(batch * features, context, 1), dtype=np.float32)
    outputs = []
    with torch.inference_mode():
        for begin in range(0, len(inputs), CONFIG["channel_batch"]):
            output = model(past_values=torch.from_numpy(inputs[begin:begin + CONFIG["channel_batch"]]), return_loss=False, return_dict=True)
            outputs.append(output.forecast_output.cpu().numpy()[:, :, 0])
    result = np.concatenate(outputs).reshape(batch, features, CONFIG["horizon"]).transpose(0, 2, 1)
    if not np.isfinite(result).all():
        raise ValueError("Nonfinite TSPulse forecast")
    return result.astype(float)


def forecast_series(values, stride=None):
    """Batch offline inference, with each forecast originating before its scored observations."""
    n, features = values.shape
    result = np.full((n, features), np.nan)
    origins = list(range(CONFIG["context"], n, stride or CONFIG["horizon"]))
    for begin in range(0, len(origins), 8):
        selected = origins[begin:begin + 8]
        windows = np.stack([values[origin - CONFIG["context"]:origin] for origin in selected])
        predicted = forecast_windows(windows)
        for origin, block in zip(selected, predicted):
            count = min(CONFIG["horizon"], n - origin)
            result[origin:origin + count] = block[:count]
    return result


def fit_tspulse(frame, features, reference_hash):
    key = sha256(json.dumps([reference_hash, features, CONFIG, REVISION, WEIGHTS_SHA256], sort_keys=True).encode()).hexdigest()
    folder = Path(os.environ.get("SMARTOPS_TSPULSE_PROFILES_DIR", str(model_dir() / "profiles")))
    path = folder / f"{key}.json"
    # Prepared profiles beside the read-only weights remain reusable after deployment.
    prepared = model_dir() / "profiles" / path.name
    existing = path if path.exists() else prepared
    if existing.exists():
        cached = json.loads(existing.read_text(encoding="utf-8"))
        fingerprint = cached.pop("fingerprint")
        if sha256(json.dumps(cached, sort_keys=True).encode()).hexdigest() != fingerprint:
            raise ValueError("TSPulse profile checksum mismatch")
        if cached.get("cache_key") != key:
            raise ValueError("TSPulse profile input mismatch")
        cached["fingerprint"] = fingerprint
        load_model()  # fail before starting a run if the checkpoint is unavailable
        return cached
    names = [f["id"] for f in features]
    if list(frame.columns) != ["sample_index", *names]:
        raise ValueError("Invalid TSPulse reference schema")
    values = frame[names].to_numpy(dtype=float)
    boundary = int(len(values) * CONFIG["fit_fraction"])
    if boundary < CONFIG["context"] + 100 or len(values) - boundary < 20 or not np.isfinite(values).all():
        raise ValueError("Insufficient TSPulse training reference")
    # Fixed uniform sampling of reference forecast blocks, never chosen using labels.
    forecasts = forecast_series(values, stride=CONFIG["reference_stride"])
    errors = np.abs(values - forecasts)
    fit_errors = errors[CONFIG["context"]:boundary]
    fit_errors = fit_errors[np.isfinite(fit_errors).all(axis=1)]
    calibration_errors = errors[boundary:]
    calibration_errors = calibration_errors[np.isfinite(calibration_errors).all(axis=1)]
    if len(fit_errors) < 100 or len(calibration_errors) < 20:
        raise ValueError("Insufficient sampled reference forecasts")
    median = np.median(fit_errors, axis=0)
    scale = np.maximum.reduce([median, 1.4826 * np.median(np.abs(fit_errors - median), axis=0),
                               np.full(len(names), CONFIG["scale_floor"])])
    calibration_scores = np.max(calibration_errors / scale, axis=1)
    threshold = max(CONFIG["minimum_threshold"], float(np.quantile(calibration_scores, CONFIG["quantile"])))
    profile = {"version": VERSION, "config": deepcopy(CONFIG), "cache_key": key,
               "reference_hash": reference_hash, "model_revision": REVISION, "weights_sha256": WEIGHTS_SHA256,
               "fit_count": boundary, "validation_count": len(values) - boundary, "feature_order": names,
               "fit_scored_points": len(fit_errors), "calibration_scored_points": len(calibration_errors),
               "threshold": threshold, "features": {f["id"]: {**f, "center": float(np.median(values[:boundary, j])),
                                                            "error_scale": float(scale[j])} for j, f in enumerate(features)}}
    profile["fingerprint"] = sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(profile, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
    return profile


def observe_tspulse(profile, previous_state, frame):
    if profile["version"] != VERSION or profile["config"] != CONFIG or profile["model_revision"] != REVISION:
        raise ValueError("Unsupported TSPulse profile")
    if frame.empty:
        return deepcopy(previous_state or {}), []
    state = deepcopy(previous_state or {"next_index": 0, "history": [], "forecast": [],
                                       "streak": 0, "clear": 0, "alert_id": None})
    indices = frame.sample_index.to_numpy()
    if not np.array_equal(indices, np.arange(state["next_index"], state["next_index"] + len(frame))):
        raise ValueError("TSPulse requires contiguous observations")
    names = profile["feature_order"]
    values = frame[names].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("TSPulse requires complete observations")
    history = np.asarray(state["history"], dtype=float).reshape(-1, len(names))
    combined = np.concatenate([history, values])
    combined_begin = int(indices[0]) - len(history)
    origins = [int(i) for i in indices if i >= CONFIG["context"] and (i - CONFIG["context"]) % CONFIG["horizon"] == 0]
    blocks = {}
    for begin in range(0, len(origins), 8):
        selected = origins[begin:begin + 8]
        windows = np.stack([combined[i - CONFIG["context"] - combined_begin:i - combined_begin] for i in selected])
        blocks.update(zip(selected, forecast_windows(windows)))
    scales = np.array([profile["features"][name]["error_scale"] for name in names])
    threshold = profile["threshold"]
    transitions = []
    for index, row in zip(indices, values):
        index = int(index)
        if index < CONFIG["context"]:
            continue
        if index in blocks:
            state["forecast"] = blocks[index].tolist()
        if not state["forecast"]:
            raise ValueError("Missing causal forecast")
        predicted = np.asarray(state["forecast"].pop(0))
        scores = np.abs(row - predicted) / scales
        order = np.argsort(-scores, kind="stable")
        dominant = int(order[0])
        score = float(scores[dominant])
        if score > threshold:
            if not state["streak"]:
                state["start"] = index
            state["streak"] += 1
            state["clear"] = 0
            state["last_anomalous_index"] = index
            if not state["alert_id"] and state["streak"] >= CONFIG["persistence"]:
                name = names[dominant]
                feature = profile["features"][name]
                state["alert_id"] = str(uuid4())
                state["peak_score"] = score
                transitions.append({"kind": "open", "id": state["alert_id"], "feature_id": name,
                                    "feature_label": feature["label"], "resource": feature["group"],
                                    "start_index": state["start"], "detected_index": index,
                                    "last_anomalous_index": index, "peak_score": score,
                                    "evidence": {"method": VERSION, "sample_index": index, "value": float(row[dominant]),
                                                 "reference_median": feature["center"], "forecast": float(predicted[dominant]),
                                                 "expected_lower": float(np.clip(predicted[dominant] - threshold * scales[dominant], 0, 1)),
                                                 "expected_upper": float(np.clip(predicted[dominant] + threshold * scales[dominant], 0, 1)),
                                                 "score": score, "threshold": threshold,
                                                 "contributors": [{"feature_id": names[j], "label": profile["features"][names[j]]["label"],
                                                                   "resource": profile["features"][names[j]]["group"], "value": float(row[j]),
                                                                   "contribution": float(scores[j])} for j in order[:3]]}})
            elif state["alert_id"]:
                state["peak_score"] = max(state["peak_score"], score)
                transitions.append({"kind": "update", "id": state["alert_id"],
                                    "last_anomalous_index": index, "peak_score": state["peak_score"]})
        else:
            state["streak"] = 0
            state["clear"] += 1
            if state["alert_id"] and state["clear"] >= CONFIG["recovery"]:
                transitions.append({"kind": "recover", "id": state["alert_id"], "closed_index": index})
                state["alert_id"] = None
    state["history"] = combined[-CONFIG["context"]:].tolist()
    state["next_index"] = int(indices[-1]) + 1
    return state, transitions

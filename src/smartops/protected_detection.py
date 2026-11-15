"""Offline protected adaptation: fixed MAD scale/anchor and gated causal EWMA."""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import uuid4

import numpy as np

from smartops.detection import fit_reference

VERSION = "mad-protected-ewma-v1"
CONFIG = {"alpha": 2 / 129, "guard_fraction": .75, "anchor_multiplier": 2.,
          "update_scope": "per feature; score before update; no update while suspect or alert active",
          "initial_center": "fixed training median; no train/test continuity assumed",
          "scale_and_threshold": "fixed published-train MAD profile; no global multiplier"}


def fit_protected(reference, features, source_hash):
    profile = deepcopy(fit_reference(reference, features, source_hash))
    profile.pop("fingerprint")
    profile["version"] = VERSION
    profile["adaptation"] = deepcopy(CONFIG)
    profile["fingerprint"] = sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    return profile


def observe_protected(profile, previous_state, frame):
    if profile["version"] != VERSION:
        raise ValueError("Unsupported protected detector")
    state, transitions = deepcopy(previous_state or {}), []
    config, adaptation = profile["config"], profile["adaptation"]
    for row in frame.to_dict(orient="records"):
        index = int(row["sample_index"])
        for name, reference in profile["features"].items():
            current = state.setdefault(name, {"center": reference["center"], "streak": 0, "clear": 0,
                                              "alert_id": None, "updates": 0, "frozen_points": 0,
                                              "anchor_exceedances": 0, "adaptive_exceedances": 0})
            value = row[name]
            finite = value is not None and np.isfinite(value)
            center = current["center"]
            threshold = reference["threshold"]
            local_score = abs(float(value) - center) / reference["scale"] if finite else None
            fixed_score = abs(float(value) - reference["center"]) / reference["scale"] if finite else None
            anchor = threshold * adaptation["anchor_multiplier"]
            abnormal = finite and (local_score > threshold or fixed_score > anchor)
            suspect = not finite or local_score > threshold * adaptation["guard_fraction"] or fixed_score > anchor
            if finite:
                current["anchor_exceedances"] += int(fixed_score > anchor)
                current["adaptive_exceedances"] += int(local_score > threshold)
            if abnormal:
                if not current["streak"]:
                    current["start"] = index
                current["streak"] += 1
                current["clear"] = 0
                current["last_anomalous_index"] = index
                score = max(local_score / threshold, fixed_score / anchor)
                if not current["alert_id"] and current["streak"] >= config["persistence"]:
                    current["alert_id"] = str(uuid4())
                    current["peak_score"] = score
                    transitions.append({"kind": "open", "id": current["alert_id"], "feature_id": name,
                                        "feature_label": reference["label"], "resource": reference["group"],
                                        "start_index": current["start"], "detected_index": index,
                                        "last_anomalous_index": index, "peak_score": score,
                                        "evidence": {"sample_index": index, "value": float(value),
                                                     "adaptive_reference": center, "historical_reference": reference["center"],
                                                     "scale": reference["scale"], "adaptive_score": local_score,
                                                     "historical_score": fixed_score, "adaptive_threshold": threshold,
                                                     "historical_threshold": anchor, "score": score, "threshold": 1.}})
                elif current["alert_id"]:
                    current["peak_score"] = max(current["peak_score"], score)
                    transitions.append({"kind": "update", "id": current["alert_id"],
                                        "last_anomalous_index": index, "peak_score": current["peak_score"]})
            else:
                current["streak"] = 0
                current["clear"] = current["clear"] + 1 if finite else 0
                if current["alert_id"] and current["clear"] >= config["recovery"]:
                    transitions.append({"kind": "recover", "id": current["alert_id"], "closed_index": index})
                    current["alert_id"] = None
            # Includes the first suspicious point, before persistence confirms an alert.
            if suspect or current["alert_id"]:
                current["frozen_points"] += 1
            else:
                current["center"] = center + adaptation["alpha"] * (float(value) - center)
                current["updates"] += 1
    return state, transitions


def predict_protected(profile, frame, batch_size=256):
    state, active, events = {}, {}, []
    for begin in range(0, len(frame), batch_size):
        state, transitions = observe_protected(profile, state, frame.iloc[begin:begin + batch_size])
        for event in transitions:
            if event["kind"] == "open":
                active[event["id"]] = {"feature": event["feature_id"], "resource": event["resource"],
                                       "start": event["detected_index"], "last_deviation": event["last_anomalous_index"]}
            elif event["kind"] == "update":
                active[event["id"]]["last_deviation"] = event["last_anomalous_index"]
            else:
                events.append({**active.pop(event["id"]), "end": event["closed_index"], "open_at_end": False})
    events.extend({**event, "end": len(frame), "open_at_end": True} for event in active.values())
    return state, sorted(events, key=lambda event: (event["start"], event["feature"]))

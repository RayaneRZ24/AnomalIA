"""Frozen exploratory study; select on validation before reading confirmation labels."""
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from smartops.detection import CONFIG as MAD_CONFIG
from smartops.experiments import CONFIG, GLOBAL_VERSION, LOCAL_VERSION, fit_candidate, input_for_candidate
from smartops.telemetry import Registry
if __package__:
    from .diagnose_detectors import episodes, incident_details, interval_mask
    from .evaluate_detector import metrics
else:
    from diagnose_detectors import episodes, incident_details, interval_mask
    from evaluate_detector import metrics

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = (GLOBAL_VERSION, LOCAL_VERSION)
SEED = "smartops-calibration-study-2026-11-12"
MINIMUM_RECALL = .5


def machine_roles(names):
    ordered = sorted(names, key=lambda name: sha256(f"{SEED}:{name}".encode()).hexdigest())
    if len(ordered) != 28 or len(set(ordered)) != 28:
        raise ValueError("Exactly 28 distinct SMD machines required")
    return {name: "development" if i < 14 else "validation" if i < 21 else "confirmation"
            for i, name in enumerate(ordered)}


def summary(rows):
    totals = {key: sum(row[key] for row in rows) for key in ("tp", "fp", "fn", "tn", "alerts", "samples", "incidents", "missed_incidents")}
    tp, fp, fn, tn = [totals[key] for key in ("tp", "fp", "fn", "tn")]
    precision = tp / (tp + fp) if tp + fp else 0.
    recall = tp / (tp + fn) if tp + fn else 0.
    return {**totals, "machines": len(rows), "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.,
            "normal_point_false_positive_rate": fp / (fp + tn) if fp + tn else 0.,
            "macro_f1": sum(row["f1"] for row in rows) / len(rows)}


def choose(validation):
    baseline = validation["robust-mad-v1"]
    eligible = [name for name in CANDIDATES if validation[name]["recall"] >= MINIMUM_RECALL
                and validation[name]["precision"] > baseline["precision"]]
    return sorted(eligible, key=lambda name: (-validation[name]["precision"], -validation[name]["recall"], name))[0] if eligible else None


def frozen_write(path, value):
    payload = json.dumps(value, sort_keys=True, indent=2, allow_nan=False)
    if path.exists() and json.loads(path.read_text(encoding="utf-8")) != value:
        raise ValueError(f"Frozen file changed; start a new study: {path.name}")
    path.write_text(payload, encoding="utf-8")
    return sha256(payload.encode()).hexdigest()


def run():
    registry = Registry(ROOT / "data/monitoring-smd")
    roles = machine_roles([s.machine_id for s in registry.scenarios.values()])
    baseline_path = ROOT / "reports/error_audit_machines.csv"
    baseline = pd.read_csv(baseline_path).to_dict(orient="records")
    protocol = {"date": "2026-11-12", "status": "exploratory; all SMD test machines previously examined",
                "seed": SEED, "roles": roles, "candidates": list(CANDIDATES), "config": CONFIG,
                "baseline_config": MAD_CONFIG, "minimum_validation_and_confirmation_recall": MINIMUM_RECALL,
                "selection": "highest validation precision among candidates with recall >= 0.5 and precision > baseline; else none; freeze before confirmation",
                "confirmation": "report both fixed candidates; never reselect; selected candidate must again satisfy recall >= 0.5 and precision > baseline",
                "warmup": "local candidate: first 128 points per split unavailable; test warmup counted as negative, never excluded from metrics",
                "reference": "published train only; 80/20 chronological after local warmup, if any; no fitting on test",
                "annotation_access": "both candidate predictions completed per machine before labels; no parameter changes after results",
                "metrics": "pointwise union of feature alerts; no point adjustment; previously exposed confirmation is not an independent test",
                "source_sha256": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in
                                  ("src/smartops/experiments.py", "src/smartops/detection.py", "scripts/study_calibration.py", "scripts/diagnose_detectors.py")},
                "baseline_report_sha256": sha256(baseline_path.read_bytes()).hexdigest()}
    digest = frozen_write(ROOT / "config/calibration_study_protocol.json", protocol)
    print(f"Frozen before new predictions and labels: {digest}", flush=True)
    rows = [{**row, "role": roles[row["machine"]]} for row in baseline]
    selection = None
    for role in ("development", "validation", "confirmation"):
        for scenario in registry.scenarios.values():
            if roles[scenario.machine_id] != role:
                continue
            data = registry.load(scenario.id)
            path = registry.root / scenario.id / "reference.parquet"
            reference = pd.read_parquet(path)
            if len(reference) != scenario.reference_samples:
                raise ValueError("Training size mismatch")
            source_hash = sha256(path.read_bytes()).hexdigest()
            predictions = {}
            for method in CANDIDATES:
                profile = fit_candidate(reference, scenario.features, source_hash, method)
                frame = input_for_candidate(data.metrics, scenario.features, method)
                predictions[method] = profile, episodes(frame, profile)
            labels = pd.read_parquet(ROOT / "data/evaluation-smd" / scenario.id / "labels.parquet")
            if not np.array_equal(labels.sample_index, data.metrics.sample_index):
                raise ValueError("Label alignment mismatch")
            truth = labels.is_anomaly.to_numpy(dtype=bool)
            for method, (profile, events) in predictions.items():
                prediction = interval_mask(events, len(truth))
                incidents = incident_details(truth, prediction)
                rows.append({"machine": scenario.machine_id, "method": method, "role": role,
                             "samples": len(truth), "alerts": len(events), "incidents": len(incidents),
                             "missed_incidents": sum(d["missed_entirely"] for d in incidents),
                             "profile_fingerprint": profile["fingerprint"], **metrics(truth, prediction),
                             "calibration_multiplier": profile["calibration"]["multiplier"],
                             "calibration_raw_exceedance_rate": profile["calibration"]["empirical_raw_global_exceedance_rate"],
                             "warmup_points": CONFIG["history_window"] if method == LOCAL_VERSION else 0})
            print(f"{role}: {scenario.machine_id} completed", flush=True)
        if role == "validation":
            validation = {method: summary([r for r in rows if r["role"] == role and r["method"] == method])
                          for method in ("robust-mad-v1", "pca-joint-v1", *CANDIDATES)}
            selection = {"protocol_sha256": digest, "selected_candidate": choose(validation),
                         "validation": validation, "frozen_before_confirmation_predictions": True,
                         "production_default": "robust-mad-v1; unchanged"}
            frozen_write(ROOT / "reports/calibration_study_selection.json", selection)
            print(f"Selection frozen before confirmation: {selection['selected_candidate']}", flush=True)
    methods = ("robust-mad-v1", "pca-joint-v1", *CANDIDATES)
    summaries = {role: {method: summary([r for r in rows if (role == "all" or r["role"] == role) and r["method"] == method])
                        for method in methods} for role in ("development", "validation", "confirmation", "all")}
    selected = selection["selected_candidate"]
    confirmation = summaries["confirmation"]
    confirmed = bool(selected and confirmation[selected]["recall"] >= MINIMUM_RECALL and
                     confirmation[selected]["precision"] > confirmation["robust-mad-v1"]["precision"])
    report = {"protocol_sha256": digest, "selection": selection,
              "selected_candidate_passes_internal_confirmation": confirmed, "summaries": summaries,
              "decision": "offline evidence only; no API/UI/default change; internal confirmation previously exposed"}
    (ROOT / "reports/calibration_study.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    pd.DataFrame(rows).to_csv(ROOT / "reports/calibration_study_machines.csv", index=False)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    run()

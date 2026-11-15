"""Offline error audit of the two frozen detectors; never tune or select a model."""
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from smartops.detection import observe
from smartops.telemetry import Registry
if __package__:
    from .evaluate_detector import metrics
else:
    from evaluate_detector import metrics

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("robust-mad-v1", "pca-joint-v1")


def episodes(frame, profile):
    """Reconstruct live alert intervals [detection, recovery), including open tails."""
    state, active, result = {}, {}, []
    for begin in range(0, len(frame), 256):
        state, changes = observe(profile, state, frame.iloc[begin:begin + 256])
        for event in changes:
            if event["kind"] == "open":
                active[event["id"]] = {
                    "feature": event["feature_id"], "resource": event["resource"],
                    "start": event["detected_index"], "first_deviation": event["start_index"],
                    "last_deviation": event["last_anomalous_index"],
                }
            elif event["kind"] == "update":
                active[event["id"]]["last_deviation"] = event["last_anomalous_index"]
            elif event["kind"] == "recover":
                result.append({**active.pop(event["id"]), "end": event["closed_index"], "open_at_end": False})
    result.extend({**event, "end": len(frame), "open_at_end": True} for event in active.values())
    return sorted(result, key=lambda event: (event["start"], event["feature"]))


def interval_mask(events, length):
    mask = np.zeros(length, dtype=bool)
    for event in events:
        if not 0 <= event["start"] < event["end"] <= length:
            raise ValueError("Invalid alert interval")
        mask[event["start"]:event["end"]] = True
    return mask


def segments(mask):
    edges = np.diff(np.r_[False, mask, False].astype(int))
    return list(zip(np.flatnonzero(edges == 1).tolist(), np.flatnonzero(edges == -1).tolist()))


def incident_details(truth, prediction):
    result = []
    for start, end in segments(truth):
        hits = np.flatnonzero(prediction[start:end])
        result.append({"start": start, "end_exclusive": end, "length": end - start,
                       "detected_points": int(len(hits)), "coverage": len(hits) / (end - start),
                       "missed_entirely": not bool(len(hits)),
                       "first_overlap_delay_observations": int(hits[0]) if len(hits) else None,
                       "already_active_at_start": bool(start > 0 and prediction[start - 1] and prediction[start])})
    return result


def audit_machine(data, predictions, truth):
    """Truth is global; component/feature statistics are associations, not localization accuracy."""
    machine_rows, component_rows, feature_rows, alert_rows, incident_rows = [], [], [], [], []
    length = len(truth)
    for method, (profile, events) in predictions.items():
        prediction = interval_mask(events, length)
        details = incident_details(truth, prediction)
        scope = {"machine": data.scenario.machine_id, "method": method}
        by_feature, by_resource = defaultdict(list), defaultdict(list)
        for event in events:
            by_feature[event["feature"]].append(event)
            by_resource[event["resource"]].append(event)
            overlap = int(truth[event["start"]:event["end"]].sum())
            alert_rows.append({**scope, **event, "duration": event["end"] - event["start"],
                               "anomalous_points": overlap,
                               "normal_points": event["end"] - event["start"] - overlap,
                               "no_incident_overlap": overlap == 0,
                               "normal_recovery_tail": int((~truth[event["last_deviation"] + 1:event["end"]]).sum())})
        masks = []
        for resource in ("cpu", "memory", "disk", "network"):
            mask = interval_mask(by_resource[resource], length)
            masks.append(mask)
            component_rows.append({**scope, "resource": resource, "alerts": len(by_resource[resource]),
                                   **metrics(truth, mask)})
        simultaneous = np.stack(masks).sum(axis=0)
        for feature in data.scenario.features:
            name = feature["id"]
            mask = interval_mask(by_feature[name], length)
            reference = profile["features"][name]
            width = reference["scale"] * reference["threshold"]
            feature_rows.append({**scope, "feature": name, "resource": feature["group"],
                                 "alerts": len(by_feature[name]), **metrics(truth, mask),
                                 "reference_center": reference["center"], "reference_scale": reference["scale"],
                                 "individual_threshold": reference["threshold"],
                                 "normal_test_median": float(data.metrics.loc[~truth, name].median()) if (~truth).any() else None,
                                 "individual_band_covers_unit_range": reference["center"] - width <= 0 and reference["center"] + width >= 1})
        incident_rows.extend({**scope, **detail} for detail in details)
        method_alerts = [row for row in alert_rows if row["method"] == method]
        machine_rows.append({**scope, "samples": length, "alerts": len(events),
                             "profile_fingerprint": profile["fingerprint"], **metrics(truth, prediction),
                             "incidents": len(details), "missed_incidents": sum(d["missed_entirely"] for d in details),
                             "alerts_without_incident_overlap": sum(e["no_incident_overlap"] for e in method_alerts),
                             "normal_points_multiple_components": int(((simultaneous > 1) & ~truth).sum()),
                             "longest_normal_alert_segment": max((b-a for a, b in segments(prediction & ~truth)), default=0)})
    return machine_rows, component_rows, feature_rows, alert_rows, incident_rows


def run():
    registry = Registry(ROOT / "data/monitoring-smd")
    reference = json.loads((ROOT / "reports/detector_comparison.json").read_text(encoding="utf-8"))
    expected = {(row["machine"], row["method"]): row for row in reference["machines"]}
    tables = [[], [], [], [], []]
    if len(registry.scenarios) != 28:
        raise ValueError("The audit requires all 28 machines")
    for scenario in registry.scenarios.values():
        data = registry.load(scenario.id)
        predictions = {}
        for method in METHODS:
            profile = data.fit_detector(registry.root, method)
            predictions[method] = (profile, episodes(data.metrics, profile))
        # Keep annotations out of fitting, scoring and persistence for BOTH methods.
        labels = pd.read_parquet(ROOT / "data/evaluation-smd" / scenario.id / "labels.parquet")
        if not np.array_equal(labels.sample_index, data.metrics.sample_index):
            raise ValueError("Label alignment mismatch")
        truth = labels.is_anomaly.to_numpy(dtype=bool)
        rows = audit_machine(data, predictions, truth)
        for row in rows[0]:
            previous = expected[(row["machine"], row["method"])]
            for key in ("tp", "fp", "fn", "tn", "alerts", "samples", "profile_fingerprint"):
                if row[key] != previous[key]:
                    raise ValueError(f"Frozen benchmark mismatch: {row['machine']} {row['method']} {key}")
        for target, source in zip(tables, rows):
            target.extend(source)
        print(f"{scenario.machine_id}: audit complete; frozen counts reproduced", flush=True)
    summaries = {}
    for method in METHODS:
        machines = [r for r in tables[0] if r["method"] == method]
        alerts = [r for r in tables[3] if r["method"] == method]
        incidents = [r for r in tables[4] if r["method"] == method]
        sums = {key: sum(r[key] for r in machines) for key in ("tp", "fp", "fn", "tn", "alerts", "incidents", "missed_incidents", "alerts_without_incident_overlap", "normal_points_multiple_components")}
        fp_by_machine = sorted(machines, key=lambda r: r["fp"], reverse=True)
        aggregate_features = pd.DataFrame([r for r in tables[2] if r["method"] == method]).groupby(["feature", "resource"])[["fp", "tp", "alerts"]].sum().reset_index().sort_values("fp", ascending=False)
        delays = [r["first_overlap_delay_observations"] for r in incidents if not r["missed_entirely"]]
        summaries[method] = {**sums, "top_5_machines": [{k:r[k] for k in ("machine", "fp", "fn", "precision", "recall")} for r in fp_by_machine[:5]],
                             "top_10_features_by_normal_active_points": aggregate_features.head(10).to_dict(orient="records"),
                             "normal_points_in_summed_alert_durations": sum(r["normal_points"] for r in alerts),
                             "normal_points_in_recovery_tails": sum(r["normal_recovery_tail"] for r in alerts),
                             "median_first_overlap_delay_detected_incidents": float(np.median(delays)) if delays else None,
                             "incidents_already_active_at_start": sum(r["already_active_at_start"] for r in incidents)}
    for name, rows in zip(("machines", "components", "features", "alerts", "incidents"), tables):
        pd.DataFrame(rows).to_csv(ROOT / f"reports/error_audit_{name}.csv", index=False)
    report = {"date": "2026-11-12", "status": "exploratory_diagnosis_of_previously_examined_test",
              "protocol_sha256": reference["protocol_sha256"], "frozen_benchmark_reproduced": True,
              "component_statistics": "global machine labels only; no component ground truth; PCA assigned to opening dominant feature",
              "intervals": "[detection, recovery); open tails end at sample count; no point adjustment",
              "overlap_warning": "component and feature FP durations overlap; do not sum to obtain global FP",
              "incident_warning": "any overlap can come from an already active false alert; not independent incident diagnosis",
              "summaries": summaries}
    (ROOT / "reports/error_audit.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(summaries, indent=2), flush=True)


if __name__ == "__main__":
    run()

"""Evaluate incident grouping and indicator ranking against SMD annotations.

The protocol is frozen before predictions. Labels and interpretation annotations are
read only after all incidents of a machine are computed, and never modify a parameter.
The selection between the two declared variants uses validation machines only.
"""
import argparse
import json
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from smartops.detection import observe
from smartops.incidents import CONFIG, VERSION, group_alerts
from smartops.telemetry import Registry

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("robust-mad-v1", "pca-joint-v1")
VARIANTS = ("all", "corroborated")
ROLES = json.loads((ROOT / "config/calibration_study_protocol.json").read_text(encoding="utf-8"))["roles"]
PROTOCOL = {
    "date": "2026-11-30", "incident_version": VERSION, "incident_config": CONFIG, "methods": list(METHODS),
    "variants": {"all": "every incident", "corroborated": "incidents with at least two distinct alerting indicators"},
    "roles": "reused from config/calibration_study_protocol.json (development / validation / confirmation)",
    "selection": "per method, the variant with the highest validation incident F1 whose validation segment recall "
                 "is at least 0.5; otherwise 'all'. Frozen before confirmation is read.",
    "incident_match": "an incident [start_index, end_index] is correct if it overlaps a labelled anomaly segment",
    "segment_recall": "a labelled segment is found if at least one incident overlaps it",
    "explanation": "HitRate@100% and @150% of interpretation dimensions within the ranked indicators of the "
                   "overlapping incidents; random baseline = k / 38",
    "status": "exploratory; all SMD test machines were examined by earlier studies",
}


def replay_alerts(data, profile):
    """Rebuild the alert records exactly as the API persists them, in 256-row batches."""
    state, alerts = {}, {}
    for begin in range(0, len(data.metrics), 256):
        state, transitions = observe(profile, state, data.metrics.iloc[begin:begin + 256])
        for event in transitions:
            if event["kind"] == "open":
                alerts[event["id"]] = {k: v for k, v in event.items() if k != "kind"} | {"status": "active", "closed_index": None}
            elif event["kind"] == "update":
                alerts[event["id"]].update(last_anomalous_index=event["last_anomalous_index"], peak_score=event["peak_score"])
            else:
                alerts[event["id"]].update(status="recovered", closed_index=event["closed_index"])
    return list(alerts.values())


def segments(mask):
    edges = np.diff(np.r_[False, mask, False].astype(int))
    return list(zip(np.flatnonzero(edges == 1).tolist(), (np.flatnonzero(edges == -1) - 1).tolist()))


def read_interpretation(path, feature_order):
    """Map 1-based SMD dimensions to feature ids using the frozen feature order."""
    result = []
    for line in path.read_text(encoding="utf-8").split():
        span, dims = line.split(":")
        start, end = (int(v) for v in span.split("-"))
        result.append((start, end, {feature_order[int(d) - 1] for d in dims.split(",")}))
    return result


def evaluate(incidents, truth, interpretation):
    labelled = segments(truth)
    correct, found, delays, covered = 0, set(), [], 0
    hits100, hits150, top1, explained = [], [], [], 0
    for incident in incidents:
        start, end = incident["start_index"], incident["end_index"]
        overlapping = [n for n, (a, b) in enumerate(labelled) if a <= end and start <= b]
        covered += int(truth[start:end + 1].sum())
        if overlapping:
            correct += 1
            found.update(overlapping)
        ranking = [i["feature_id"] for i in incident["indicators"]]
        for a, b, dims in interpretation:
            if a <= end and start <= b:
                explained += 1
                hits100.append(len(set(ranking[:len(dims)]) & dims) / len(dims))
                hits150.append(len(set(ranking[:ceil(1.5 * len(dims))]) & dims) / len(dims))
                top1.append(ranking[0] in dims)
    for n, (a, b) in enumerate(labelled):
        starts = [i["detected_index"] for i in incidents if i["start_index"] <= b and a <= i["end_index"]]
        if starts:
            delays.append(max(0, min(starts) - a))
    duration = sum(i["end_index"] - i["start_index"] + 1 for i in incidents)
    return {"incidents": len(incidents), "correct_incidents": correct, "segments": len(labelled), "found_segments": len(found),
            "incident_points": duration, "anomalous_points_in_incidents": covered,
            "detection_delays": delays, "hits100": hits100, "hits150": hits150, "top1": top1,
            "explained_pairs": explained, "dimension_sizes": [len(d) for _, _, d in interpretation]}


def summarise(rows):
    total = {key: sum(r[key] for r in rows) for key in ("incidents", "correct_incidents", "segments", "found_segments",
                                                          "incident_points", "anomalous_points_in_incidents", "alerts")}
    precision = total["correct_incidents"] / total["incidents"] if total["incidents"] else 0.
    recall = total["found_segments"] / total["segments"] if total["segments"] else 0.
    delays = [d for r in rows for d in r["detection_delays"]]
    hits100 = [h for r in rows for h in r["hits100"]]
    hits150 = [h for r in rows for h in r["hits150"]]
    top1 = [h for r in rows for h in r["top1"]]
    sizes = [s for r in rows for s in r["dimension_sizes"]]
    return {**total, "incident_precision": precision, "segment_recall": recall,
            "incident_f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.,
            "point_precision_inside_incidents": total["anomalous_points_in_incidents"] / total["incident_points"] if total["incident_points"] else 0.,
            "alerts_per_incident": total["alerts"] / total["incidents"] if total["incidents"] else 0.,
            "median_detection_delay": median(delays) if delays else None,
            "hitrate_100": float(np.mean(hits100)) if hits100 else None,
            "hitrate_150": float(np.mean(hits150)) if hits150 else None,
            "top1_accuracy": float(np.mean(top1)) if top1 else None,
            "random_hitrate_100": float(np.mean([s / 38 for s in sizes])) if sizes else None,
            "random_hitrate_150": float(np.mean([min(ceil(1.5 * s), 38) / 38 for s in sizes])) if sizes else None,
            "explained_pairs": len(hits100)}


def run(machines=None):
    payload = json.dumps(PROTOCOL, sort_keys=True, indent=2)
    protocol_path = ROOT / "config/incident_protocol.json"
    if protocol_path.exists() and json.loads(protocol_path.read_text(encoding="utf-8")) != PROTOCOL:
        raise ValueError("The frozen incident protocol changed; create a new study instead")
    protocol_path.write_text(payload + "\n", encoding="utf-8")
    print(f"Protocol frozen: {sha256(payload.encode()).hexdigest()}", flush=True)
    registry = Registry(ROOT / "data/monitoring-smd")
    rows = []
    for scenario in sorted(registry.scenarios.values(), key=lambda s: s.machine_id):
        if machines and scenario.machine_id not in machines:
            continue
        data = registry.load(scenario.id)
        feature_order = [f["id"] for f in scenario.features]
        predicted = {}
        for method in METHODS:
            alerts = replay_alerts(data, data.fit_detector(registry.root, method))
            incidents = group_alerts(alerts)
            predicted[method] = (alerts, {"all": incidents, "corroborated": [i for i in incidents if i["corroborated"]]})
        # Annotations are read only now, after every prediction of this machine exists.
        folder = ROOT / "data/evaluation-smd" / scenario.id
        labels = pd.read_parquet(folder / "labels.parquet")
        if not np.array_equal(labels.sample_index.to_numpy(), data.metrics.sample_index.to_numpy()):
            raise ValueError("Evaluation alignment mismatch")
        truth = labels.is_anomaly.to_numpy(dtype=bool)
        interpretation = read_interpretation(folder / "interpretation.txt", feature_order)
        for method, (alerts, variants) in predicted.items():
            for variant, incidents in variants.items():
                rows.append({"machine": scenario.machine_id, "role": ROLES[scenario.machine_id], "method": method,
                             "variant": variant, "alerts": len(alerts) if variant == "all" else sum(i["alert_count"] for i in incidents),
                             **evaluate(incidents, truth, interpretation)})
        print(scenario.machine_id + " " + ", ".join(f"{r['method']}/{r['variant']}: {r['correct_incidents']}/{r['incidents']} inc., "
                                                     f"{r['found_segments']}/{r['segments']} seg." for r in rows[-4:]), flush=True)
    return rows


def report(rows):
    groups = {}
    for method in METHODS:
        for variant in VARIANTS:
            selected = [r for r in rows if r["method"] == method and r["variant"] == variant]
            groups[f"{method}/{variant}"] = {"all_machines": summarise(selected),
                                             **{role: summarise([r for r in selected if r["role"] == role])
                                                for role in ("development", "validation", "confirmation")}}
    selection = {}
    for method in METHODS:
        candidates = [(groups[f"{method}/{v}"]["validation"]["incident_f1"], v) for v in VARIANTS
                      if groups[f"{method}/{v}"]["validation"]["segment_recall"] >= .5]
        selection[method] = max(candidates)[1] if candidates else "all"
    return {"protocol": PROTOCOL, "protocol_sha256": sha256(json.dumps(PROTOCOL, sort_keys=True, indent=2).encode()).hexdigest(),
            "selection_on_validation": selection, "groups": groups}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--machine", action="append", help="Restrict to a machine (debug only; no report written)")
    args = parser.parse_args()
    rows = run(set(args.machine) if args.machine else None)
    result = report(rows)
    if args.machine:
        print(json.dumps(result["groups"], indent=1, default=str)[:4000])
    else:
        if len({r["machine"] for r in rows}) != 28:
            raise ValueError("Expected all 28 machines")
        (ROOT / "reports/incident_evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        flat = [{k: v for k, v in r.items() if not isinstance(v, list)} for r in rows]
        pd.DataFrame(flat).to_csv(ROOT / "reports/incident_evaluation_machines.csv", index=False)
        print(json.dumps({k: {"all": v["all_machines"], "confirmation": v["confirmation"]} for k, v in result["groups"].items()}, indent=1))
        print("Selection:", result["selection_on_validation"])

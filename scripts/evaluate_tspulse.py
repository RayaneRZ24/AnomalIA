"""Pinned zero-shot TSPulse pilot (or full benchmark); labels only after predictions."""
import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from smartops.telemetry import Registry
from smartops.tspulse import CONFIG, REVISION, VERSION, WEIGHTS_SHA256, load_model, observe_tspulse
if __package__:
    from .diagnose_detectors import incident_details, interval_mask
    from .evaluate_detector import metrics
    from .study_calibration import frozen_write, summary
else:
    from diagnose_detectors import incident_details, interval_mask
    from evaluate_detector import metrics
    from study_calibration import frozen_write, summary

ROOT = Path(__file__).resolve().parents[1]


def run(full=False):
    registry = Registry(ROOT / "data/monitoring-smd")
    selected = list(registry.scenarios.values())
    if not full:
        pilots = json.loads((ROOT / "config/dataset.json").read_text())["pilot_machines"]
        selected = [s for s in selected if s.machine_id in pilots]
        if len(selected) != 3:
            raise ValueError("Expected the three predeclared SMD pilot machines")
    name = "tspulse_full" if full else "tspulse_pilot_v3"
    protocol = {"date": "2026-11-14", "version": VERSION, "config": CONFIG, "model_revision": REVISION,
                "weights_sha256": WEIGHTS_SHA256, "machines": [s.machine_id for s in selected],
                "status": "exploratory; previously examined SMD; pilot is not the 28-machine benchmark" if not full else "exploratory full SMD",
                "parameters": "no model training; 80/20 train; uniform 16-horizon reference blocks every 128 points; full test scoring; no test-label threshold fitting",
                "runtime": "CPU one thread, channel batch 16; v1 slow and v2 memory failure before metrics; original protocols retained",
                "decision": "global max channel score, persistence 3, recovery 5; no point adjustment; first 512 test points count as negative",
                "packages": {package: version(package) for package in ("granite-tsfm", "torch", "transformers")},
                "source_sha256": {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in ("src/smartops/tspulse.py", "scripts/evaluate_tspulse.py")}}
    digest = frozen_write(ROOT / f"config/{name}_protocol.json", protocol)
    print(f"Frozen {name}: {digest}", flush=True)
    started = perf_counter()
    load_model()
    load_seconds = perf_counter() - started
    rows = []
    controls = pd.read_csv(ROOT / "reports/error_audit_machines.csv").to_dict(orient="records")
    for scenario in selected:
        data = registry.load(scenario.id)
        started = perf_counter()
        print(f"Calibrating {scenario.machine_id} on train only", flush=True)
        profile = data.fit_detector(registry.root, VERSION)
        fit_seconds = perf_counter() - started
        started = perf_counter()
        print(f"Scoring {scenario.machine_id} with official pretrained weights", flush=True)
        state, changes = observe_tspulse(profile, {}, data.metrics)
        active, events = {}, []
        for event in changes:
            if event["kind"] == "open":
                active[event["id"]] = event["detected_index"]
            elif event["kind"] == "recover":
                events.append({"start": active.pop(event["id"]), "end": event["closed_index"]})
        events.extend({"start": start, "end": len(data.metrics)} for start in active.values())
        prediction = interval_mask(events, len(data.metrics))
        score_seconds = perf_counter() - started
        labels = pd.read_parquet(ROOT / "data/evaluation-smd" / scenario.id / "labels.parquet")
        if not np.array_equal(labels.sample_index, data.metrics.sample_index):
            raise ValueError("Label alignment mismatch")
        truth = labels.is_anomaly.to_numpy(dtype=bool)
        incidents = incident_details(truth, prediction)
        rows.append({"machine": scenario.machine_id, "method": VERSION, "samples": len(truth),
                     "alerts": len(events), "incidents": len(incidents),
                     "missed_incidents": sum(i["missed_entirely"] for i in incidents),
                     "profile_fingerprint": profile["fingerprint"], "threshold": profile["threshold"],
                     "warmup_anomalous_points": int(truth[:CONFIG["context"]].sum()),
                     "profile_preparation_seconds": fit_seconds, "scoring_seconds": score_seconds,
                     "offline_observations_per_second": len(truth) / score_seconds, **metrics(truth, prediction)})
        for row in controls:
            if row["machine"] == scenario.machine_id:
                if row["tp"] + row["fn"] != int(truth.sum()):
                    raise ValueError("Control truth mismatch")
                rows.append(row)
        print(json.dumps(rows[-3], default=float), flush=True)
    methods = ("robust-mad-v1", "pca-joint-v1", VERSION)
    summaries = {method: summary([row for row in rows if row["method"] == method]) for method in methods}
    report = {"protocol_sha256": digest, "model_load_seconds": load_seconds, "summaries": summaries,
              "scope": "28 machines" if full else "3 predeclared pilot machines; do not extrapolate to 28",
              "interpretation": "scores are forecast discrepancies, not probabilities or causal diagnoses",
              "deployment": "explicit selectable method; MAD default unchanged"}
    (ROOT / f"reports/{name}.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    pd.DataFrame(rows).to_csv(ROOT / f"reports/{name}_machines.csv", index=False)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="Evaluate all 28 machines instead of the three predefined pilots")
    run(parser.parse_args().all)

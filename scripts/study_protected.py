"""One predeclared protected candidate; new study, no changes to previous frozen studies."""
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from smartops.protected_detection import CONFIG, VERSION, fit_protected, predict_protected
from smartops.telemetry import Registry
if __package__:
    from .diagnose_detectors import incident_details, interval_mask
    from .evaluate_detector import metrics
    from .study_calibration import frozen_write, machine_roles, summary
else:
    from diagnose_detectors import incident_details, interval_mask
    from evaluate_detector import metrics
    from study_calibration import frozen_write, machine_roles, summary

ROOT = Path(__file__).resolve().parents[1]
MINIMUM_RECALL = .5


def qualifies(candidate, baseline):
    return candidate["recall"] >= MINIMUM_RECALL and candidate["precision"] > baseline["precision"]


def run():
    registry = Registry(ROOT / "data/monitoring-smd")
    roles = machine_roles([s.machine_id for s in registry.scenarios.values()])
    control_path = ROOT / "reports/calibration_study_machines.csv"
    controls = pd.read_csv(control_path).to_dict(orient="records")
    if len(controls) != 112 or any(row["role"] != roles[row["machine"]] for row in controls):
        raise ValueError("Control report or machine roles mismatch")
    protocol = {"date": "2026-11-14", "candidate": VERSION, "config": CONFIG, "roles": roles,
                "status": "exploratory; validation and confirmation previously examined in earlier studies",
                "selection": "one candidate; validation precision > baseline and recall >= 0.5; freeze eligibility before new confirmation predictions",
                "integration_gate": "validation, confirmation and all-machine aggregates must each have precision > baseline and recall >= 0.5",
                "annotation_access": "candidate prediction complete per machine before reading labels; published train only for fitting",
                "metrics": "union of feature alerts [detection, recovery); no point adjustment, no warmup exclusion",
                "control_report_sha256": sha256(control_path.read_bytes()).hexdigest(),
                "source_sha256": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in (
                    "src/smartops/protected_detection.py", "src/smartops/detection.py", "scripts/study_protected.py",
                    "scripts/study_calibration.py", "scripts/diagnose_detectors.py")}}
    digest = frozen_write(ROOT / "config/protected_study_protocol.json", protocol)
    print(f"Frozen protected study: {digest}", flush=True)
    rows, features = list(controls), []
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
            profile = fit_protected(reference, scenario.features, sha256(path.read_bytes()).hexdigest())
            state, events = predict_protected(profile, data.metrics)
            prediction = interval_mask(events, len(data.metrics))
            labels = pd.read_parquet(ROOT / "data/evaluation-smd" / scenario.id / "labels.parquet")
            if not np.array_equal(labels.sample_index, data.metrics.sample_index):
                raise ValueError("Label alignment mismatch")
            truth = labels.is_anomaly.to_numpy(dtype=bool)
            baseline = next(r for r in controls if r["machine"] == scenario.machine_id and r["method"] == "robust-mad-v1")
            if len(truth) != baseline["samples"] or int(truth.sum()) != baseline["tp"] + baseline["fn"]:
                raise ValueError("Control label counts mismatch")
            incidents = incident_details(truth, prediction)
            rows.append({"machine": scenario.machine_id, "method": VERSION, "role": role,
                         "samples": len(truth), "alerts": len(events), "incidents": len(incidents),
                         "missed_incidents": sum(d["missed_entirely"] for d in incidents),
                         "profile_fingerprint": profile["fingerprint"], **metrics(truth, prediction)})
            for name, current in state.items():
                features.append({"machine": scenario.machine_id, "feature": name,
                                 "resource": profile["features"][name]["group"],
                                 "fixed_center": profile["features"][name]["center"],
                                 "final_adaptive_center": current["center"],
                                 **{key: current[key] for key in ("updates", "frozen_points", "anchor_exceedances", "adaptive_exceedances")}})
            print(f"{role}: {scenario.machine_id} complete", flush=True)
        if role == "validation":
            validation = {method: summary([r for r in rows if r["role"] == role and r["method"] == method])
                          for method in ("robust-mad-v1", VERSION)}
            selection = {"protocol_sha256": digest, "candidate": VERSION,
                         "eligible_after_validation": qualifies(validation[VERSION], validation["robust-mad-v1"]),
                         "validation": validation, "frozen_before_new_confirmation_predictions": True}
            frozen_write(ROOT / "reports/protected_study_selection.json", selection)
            print(f"Eligibility frozen: {selection['eligible_after_validation']}", flush=True)
    methods = ("robust-mad-v1", "pca-joint-v1", "mad-global-v2", "mad-local-global-v1", VERSION)
    summaries = {role: {method: summary([r for r in rows if (role == "all" or r["role"] == role) and r["method"] == method])
                        for method in methods} for role in ("development", "validation", "confirmation", "all")}
    confirmation_ok = qualifies(summaries["confirmation"][VERSION], summaries["confirmation"]["robust-mad-v1"])
    all_ok = qualifies(summaries["all"][VERSION], summaries["all"]["robust-mad-v1"])
    report = {"protocol_sha256": digest, "selection": selection, "summaries": summaries,
              "passes_internal_confirmation": confirmation_ok,
              "eligible_for_integration": selection["eligible_after_validation"] and confirmation_ok and all_ok,
              "limits": "previously examined SMD test; freezing can also preserve false alerts after benign abrupt shifts",
              "deployment": "offline study; no live API or UI change"}
    (ROOT / "reports/protected_study.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    pd.DataFrame(rows).to_csv(ROOT / "reports/protected_study_machines.csv", index=False)
    pd.DataFrame(features).to_csv(ROOT / "reports/protected_study_adaptation.csv", index=False)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    run()

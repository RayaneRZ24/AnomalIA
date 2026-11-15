"""Prepare cached train-only TSPulse profiles; never read test labels."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from smartops.telemetry import Registry

ROOT = Path(__file__).resolve().parents[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--machine", action="append", help="Machine to prepare (repeatable); defaults to predefined pilots")
    parser.add_argument("--all", action="store_true", help="Prepare all 28 machines")
    args = parser.parse_args()
    if args.all and args.machine:
        parser.error("Use --all or --machine, not both")
    registry = Registry(ROOT / "data/monitoring-smd")
    requested = args.machine or json.loads((ROOT / "config/dataset.json").read_text())["pilot_machines"]
    known = {s.machine_id for s in registry.scenarios.values()}
    if set(requested) - known:
        parser.error("Unknown SMD machine")
    for scenario in registry.scenarios.values():
        if not args.all and scenario.machine_id not in requested:
            continue
        print(f"Preparing {scenario.machine_id} from train", flush=True)
        started = perf_counter()
        profile = registry.load(scenario.id).fit_detector(registry.root, "tspulse-v1")
        print(f"{scenario.machine_id}: {profile['fingerprint']} ({perf_counter()-started:.1f}s)", flush=True)

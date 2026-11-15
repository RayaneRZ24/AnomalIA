"""Download the official safetensors checkpoint at an immutable HF revision."""
from hashlib import sha256
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "ibm-granite/granite-timeseries-tspulse-r1"
REVISION = "2e64fcdc2a06d3565dfadaf0065c0ab5055f80f2"
EXPECTED = {"config.json": "e33230f47c91dfe4e848ee743924a62a26f710fe7f194566d92835f27c1c6d8b",
            "model.safetensors": "57fa03b67d1473a7253ac37801b24c391d1fa931395db986743e2f59e556b9ac"}


def run():
    folder = ROOT / "data/models/tspulse"
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for name in ("config.json", "model.safetensors", "README.md"):
        path = folder / name
        url = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}"
        temporary = path.with_suffix(path.suffix + ".part")
        print(f"Downloading {name}", flush=True)
        with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as target:
            while block := response.read(1024 * 1024):
                target.write(block)
        if name in EXPECTED and sha256(temporary.read_bytes()).hexdigest() != EXPECTED[name]:
            raise ValueError(f"Official checkpoint checksum mismatch: {name}")
        temporary.replace(path)
        files[name] = sha256(path.read_bytes()).hexdigest()
    manifest = {"repository": REPOSITORY, "revision": REVISION, "license": "Apache-2.0", "files": files}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2), flush=True)


if __name__ == "__main__":
    run()

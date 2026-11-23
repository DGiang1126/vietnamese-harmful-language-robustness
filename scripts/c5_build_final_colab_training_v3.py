"""Build/verify the V3 notebook and one byte-pinned Drive kit without training."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_shared_colab_v2 as v2
from src.models import c5_colab_training_io as io, c5_colab_training_v3 as runner

OUTPUT = ROOT / "results/c5/20261121_c5_final_colab_training_v3"
NOTEBOOK = ROOT / "notebooks" / runner.NOTEBOOK
BUNDLE = "C5_FINAL_COLAB_TRAINING_V3_DRIVE_KIT.zip"
V2_NOTEBOOK_SHA = "c24b47de5b1d46d105118957a53e6fbeb97aba81b546ed45ca4087f57b33d126"
V2_CODE_SHA = "c15357a1aeba48fc0b07ec7f931764915dd895c4fb79db862ef133cae785b2ed"
V2_KIT_SHA = "08c107221cb72da3b7cc9c08c9a487e2baeb129c3fbaec9e8a75c318f5d76819"
NEW_MODULES = ("src/models/c5_colab_training_v3.py", "src/models/c5_colab_v3_recovery.py")
KIT_README = """# C5 Final Colab Training V3

1. Upload this `KLTN_C5` tree to your own `MyDrive`. Preserve the notebook under `notebooks/source` byte for byte.
2. Open a working copy in Google Colab. Use the form controls and select your assigned owner and strategy.
3. Run all with `RUN_MODE=preflight`. Select NVIDIA L4 for GPU work. The runner verifies the unchanged historical runtime lock before any GPU work.
4. Giang performs bounded V3 smoke on C5_A and C5_B. Tín's assigned full strategy is C5_B. Full mode is locked in this kit pending separate Owner GO.
5. After an interruption, reopen with the same run ID and settings. Runs live under `runs_v3/` and sequence summaries under `reports/v3_sequences/`.

Upload only after verifying the ZIP SHA-256 from the handoff. No model weights, historical receipts, checkpoints, or TEST datasets are included.
"""


def notebook(payload_pin):
    def cell(kind, name, text):
        obj = {"cell_type": kind, "id": name, "metadata": {}, "source": text.splitlines(keepends=True)}
        if kind == "code":
            compile(text, name, "exec")
            obj.update(execution_count=None, outputs=[])
        return obj

    controls = '''#@title C5 run controls
OWNER = "Giang"  #@param ["Giang", "Tín"]
STRATEGY = "C5_A"  #@param ["C5_A", "C5_B"]
RUN_MODE = "preflight"  #@param ["preflight", "smoke", "full"]
RUN_ID = "v3-preflight-01"  #@param {type:"string"}
MODELS = ["phobert", "visobert", "xlm_roberta"]
'''
    stage = f'''#@title Mount Drive and verify the V3 kit
from hashlib import sha256
import json, os, sys, tempfile
from pathlib import Path
from google.colab import drive

drive.mount("/content/drive", force_remount=False)
ROOT = Path("/content/drive/MyDrive/KLTN_C5")
manifest_path = ROOT / "configs/{runner.DIST}"
raw_manifest = manifest_path.read_bytes()
manifest = json.loads(raw_manifest)
source_name = "notebooks/source/{runner.NOTEBOOK}"
shared = {{k: v for k, v in manifest.items() if k not in ("notebook_sha256", "payload_sha256", "files")}}
shared["files"] = {{k: v for k, v in manifest["files"].items() if k != source_name}}
encoded = json.dumps(shared, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
if sha256(encoded).hexdigest() != {payload_pin!r} or manifest["payload_sha256"] != {payload_pin!r}:
    raise ValueError("Wrong V3 distribution manifest. Install the verified V3 Drive kit.")
if set(manifest["files"]) != set(shared["files"]) | {{source_name}}:
    raise ValueError("V3 distribution inventory mismatch")
def pinned_bytes(relative):
    p = Path(relative)
    if p.is_absolute() or ".." in p.parts or not (ROOT / p).resolve().is_relative_to(ROOT.resolve()):
        raise ValueError(f"Unsafe kit path: {{relative}}")
    data = (ROOT / p).read_bytes()
    expected = manifest["files"][relative]
    if len(data) != expected["bytes"] or sha256(data).hexdigest() != expected["sha256"]:
        raise ValueError(f"Missing or changed kit file: {{relative}}")
    return data
if sha256(pinned_bytes(source_name)).hexdigest() != manifest["notebook_sha256"]:
    raise ValueError("Immutable source notebook fingerprint changed")
CODE = Path(tempfile.mkdtemp(prefix="c5-v3-code-", dir="/content"))
for relative, expected in manifest["code_files"].items():
    data = pinned_bytes(f"{runner.CODE}/{{relative}}")
    target = CODE / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    if sha256(target.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Staged code fingerprint changed: {{relative}}")
MANIFEST_SHA = sha256(raw_manifest).hexdigest()
print("Verified V3 code and source notebook", manifest["code_sha256"], manifest["notebook_sha256"])
'''
    dispatch = '''#@title Run PhoBERT → ViSoBERT → XLM-R
import subprocess

request = {"owner": OWNER, "strategy": STRATEGY, "mode": RUN_MODE, "run_id": RUN_ID,
           "models": MODELS, "manifest_sha256": MANIFEST_SHA}
request_path = CODE / "request.json"
request_path.write_text(json.dumps(request), encoding="utf-8")
environment = {**os.environ, "PYTHONPATH": str(CODE), "USE_TF": "0", "USE_TORCH": "1"}
subprocess.run([sys.executable, "-B", "-m", "src.models.c5_colab_training_v3", str(ROOT), str(CODE), str(request_path)],
               cwd=CODE, env=environment, check=True)
'''
    return {"nbformat": 4, "nbformat_minor": 5, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
             "colab": {"provenance": []}}, "cells": [
        cell("markdown", "start", "# C5 Final Colab Training V3\n\nOne notebook for both owners. Giang selects C5_A for full and Tín selects C5_B after a separate authorization. Run all defaults to preflight.\n"),
        cell("code", "controls", controls),
        cell("markdown", "readme", "## First use\n\nUpload the verified KLTN_C5 tree, keep the source notebook in notebooks/source, and use the form fields in a working copy. Select NVIDIA L4 for GPU modes. The runner checks the unchanged runtime lock. After interruption reopen with the same run ID. Run and checkpoint evidence is never replaced.\n"),
        cell("code", "stage", stage),
        cell("code", "dispatch", dispatch)]}


def contents():
    old = v2.verify()
    io.require(old["notebook_sha256"] == V2_NOTEBOOK_SHA and old["code_sha256"] == V2_CODE_SHA, "V2 fingerprint differs")
    with ZipFile(io.check(v2.OUTPUT / v2.BUNDLE, V2_KIT_SHA)) as archive:
        prior = {rel: archive.read(f"KLTN_C5/{rel}") for rel in old["files"]}
    payload = {rel: content for rel, content in prior.items() if rel.startswith(("configs/", "datasets/"))}
    payload["READ_ME_V3.md"] = KIT_README.encode("utf-8")
    for strategy, (expected, size, _) in io.TRAIN_PINS.items():
        actual = io.check(v2.v1.DATA / strategy / "combined_train.csv", expected, size)
        io.require(actual.read_bytes() == payload[f"datasets/{io.RUN}/{strategy}/combined_train.csv"], "V3 TRAIN differs from prepared release")
    io.require(io.check(ROOT / "data/raw/dev.csv", io.DEV_SHA).read_bytes() == payload["datasets/original_dev/dev.csv"], "V3 Original DEV differs")
    io.require(io.check(v2.v1.CONTRACT_DIR / io.CONTRACT, io.CONTRACT_SHA).read_bytes() == payload[f"configs/{io.CONTRACT}"], "V3 accepted contract differs")
    modules = {**{rel: prior[f"{v2.CODE_DIR}/{rel}"] for rel in old["code_files"]}, **{rel: (ROOT / rel).read_bytes() for rel in NEW_MODULES}}
    for rel, data in modules.items():
        compile(data, rel, "exec")
        payload[f"{runner.CODE}/{rel}"] = data
    code = {rel: sha256(data).hexdigest() for rel, data in modules.items()}
    manifest = {"schema": "c5-final-colab-training-v3-distribution", "contract_sha256": io.CONTRACT_SHA, "code_files": code,
                "code_sha256": io.digest(code), "environment_lock_sha256": old["environment_lock_sha256"],
                "parent_v2_kit_sha256": V2_KIT_SHA, "v2_pair_qa": "PENDING", "full_training_authority": "PENDING_SEPARATE_OWNER_GO",
                "files": {rel: v2.describe(data) for rel, data in sorted(payload.items())}}
    pin = io.digest(manifest)
    source = (json.dumps(notebook(pin), ensure_ascii=False, indent=1) + "\n").encode()
    name = f"notebooks/source/{NOTEBOOK.name}"
    payload[name] = source
    manifest.update(payload_sha256=pin, notebook_sha256=sha256(source).hexdigest())
    manifest["files"][name] = v2.describe(source)
    return source, manifest, payload


def verify(notebook_path=NOTEBOOK, output=OUTPUT):
    source, manifest, payload = contents()
    path = output / runner.DIST
    io.require(notebook_path.read_bytes() == source and io.read_json(path) == manifest, "V3 source notebook or manifest differs")
    payload[f"configs/{runner.DIST}"] = path.read_bytes()
    with ZipFile(output / BUNDLE) as archive:
        io.require(sorted(archive.namelist()) == sorted("KLTN_C5/" + k for k in payload), "Unexpected kit member or historical evidence in ZIP")
        for name, data in payload.items():
            io.require(archive.read("KLTN_C5/" + name) == data, f"V3 kit member differs: {name}")
    notebook_ref = f"../../../notebooks/{NOTEBOOK.name}"
    expected = "".join(f"{digest}  {name}\n" for digest, name in ((io.sha(output / BUNDLE), BUNDLE), (io.sha(path), runner.DIST),
                       (io.sha(notebook_path), notebook_ref)))
    io.require((output / io.SUMS).read_text(encoding="utf-8") == expected, "V3 SHA256SUMS differs")
    return manifest


def build():
    io.require(not NOTEBOOK.exists() and not OUTPUT.exists(), "V3 version exists. Use --verify.")
    source, manifest, payload = contents()
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".c5-final-v3-") as temp:
        temp = Path(temp)
        dist = temp / "publication"
        dist.mkdir()
        staged = temp / NOTEBOOK.name
        staged.write_bytes(source)
        io.write_json(dist / runner.DIST, manifest)
        payload[f"configs/{runner.DIST}"] = (dist / runner.DIST).read_bytes()
        with ZipFile(dist / BUNDLE, "x", compression=ZIP_DEFLATED) as archive:
            for rel, data in sorted(payload.items()):
                archive.writestr(ZipInfo("KLTN_C5/" + rel, date_time=(2026, 11, 21, 0, 0, 0)), data, compress_type=ZIP_DEFLATED)
        (dist / io.SUMS).write_bytes((f"{io.sha(dist / BUNDLE)}  {BUNDLE}\n{io.sha(dist / runner.DIST)}  {runner.DIST}\n"
                                    f"{io.sha(staged)}  ../../../notebooks/{NOTEBOOK.name}\n").encode())
        verify(staged, dist)
        with NOTEBOOK.open("xb") as stream:
            stream.write(source)
        dist.rename(OUTPUT)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    m = verify() if args.verify else build()
    print(json.dumps({"notebook_sha256": m["notebook_sha256"], "code_sha256": m["code_sha256"],
                      "kit_sha256": io.sha(OUTPUT / BUNDLE), "manifest_sha256": io.sha(OUTPUT / runner.DIST)}, indent=2))


if __name__ == "__main__":
    main()

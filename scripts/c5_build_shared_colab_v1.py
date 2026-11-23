"""Build the single shared source notebook and offline mirrored Drive kit."""
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.models import c5_colab_training_io as io

OUTPUT = ROOT / "results/c5/20261121_c5_shared_colab_l4_v1"
CONTRACT_DIR = ROOT / "configs/models/20261121_c5_joint_training_contract_v1_accepted"
DATA = ROOT / "data/processed/c5_training" / io.RUN
MODULES = ("src/models/c5_colab_training_io.py", "src/models/c5_colab_training.py")
NOTEBOOK = ROOT / "notebooks" / io.NOTEBOOK
BUNDLE = "C5_SHARED_COLAB_L4_V1_DRIVE_KIT.zip"
DISTRIBUTION = "c5_shared_colab_v1_distribution.json"


def notebook(source_pins, lock_sha, requirements_sha):
    cells = []

    def cell(kind, id_, text):
        obj = {"cell_type": kind, "id": id_, "metadata": {}, "source": text.splitlines(keepends=True)}
        if kind == "code":
            obj.update(execution_count=None, outputs=[])
        cells.append(obj)

    cell("markdown", "start", "# C5 shared Colab L4 V1\n\nUpload the kit to `MyDrive/KLTN_C5/`, keep its source notebook unchanged, and open it as a working copy. Begin with CPU preflight. Smoke requires an authenticated L4 runtime with the exact lock. Full runs require a later Owner approval release.\n")
    cell("code", "controls", '''STRATEGY = "C5_A"        # C5_A for Giang, C5_B for Tín
MODEL = "phobert"        # phobert, visobert, xlm_roberta
RUN_MODE = "preflight"   # preflight, smoke, full
OWNER = "Giang"         # Giang or Tín
RUN_ID = "preflight-01"  # Use a new smoke-* ID for every smoke trial
''')
    cell("markdown", "setup", "## Authenticate and stage pinned code\n\nAuthorize Drive access on your own Colab account. A CPU preflight prints exact environment differences. The kit includes a historical dependency proposal and requirements file. Install it only after confirming the Colab Python and Torch pins. Restart and verify runtime again.\n")
    cell("code", "stage", f'''import hashlib, json, os, sys, tempfile
from pathlib import Path

if RUN_MODE == "full":
    raise RuntimeError("FULL_TRAINING_OWNER_GO_PENDING in shared notebook V1")

os.environ["USE_TF"] = "0"
os.environ["USE_TORCH"] = "1"
from google.colab import drive
drive.mount("/content/drive")
DRIVE_ROOT = Path("/content/drive/MyDrive/KLTN_C5")
PINNED_CODE = {source_pins!r}
LOCK_SHA = {lock_sha!r}
REQUIREMENTS_SHA = {requirements_sha!r}

def checked_bytes(path, expected):
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {{path}}")
    return content

manifest = json.loads((DRIVE_ROOT / "configs/{DISTRIBUTION}").read_bytes())
if manifest["code_files"] != PINNED_CODE or manifest["environment_lock_sha256"] != LOCK_SHA:
    raise ValueError("Wrong distributed code or environment lock")
checked_bytes(DRIVE_ROOT / "configs/requirements.c5-colab-l4-v1.txt", REQUIREMENTS_SHA)
checked_bytes(DRIVE_ROOT / "notebooks/source/{io.NOTEBOOK}", manifest["notebook_sha256"])
lock = json.loads(checked_bytes(DRIVE_ROOT / "configs/{io.LOCK}", LOCK_SHA))
CODE_DIR = Path(tempfile.mkdtemp(prefix="c5-code-", dir="/content"))
for rel, expected in PINNED_CODE.items():
    target = CODE_DIR / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(checked_bytes(DRIVE_ROOT / "notebooks/code" / rel, expected))
    checked_bytes(target, expected)
sys.path.insert(0, str(CODE_DIR))
from src.models import c5_colab_training
from src.models import c5_colab_training_io
for module in (c5_colab_training, c5_colab_training_io):
    if not Path(module.__file__).resolve().is_relative_to(CODE_DIR):
        raise RuntimeError("Restart kernel to clear a pre-existing C5 module")
source_pins = {{"notebook_sha256": manifest["notebook_sha256"], "code_sha256": c5_colab_training_io.digest(PINNED_CODE),
                "environment_lock_sha256": LOCK_SHA}}
''')
    cell("markdown", "run-help", "## Run the selected mode\n\nPreflight verifies and stages input bytes and writes a CPU receipt. Smoke runs two bounded arms and writes a receipt only after resume and readback succeed. Keep the run folder and its QA files for the paired audit.\n")
    cell("code", "dispatch", '''receipt = c5_colab_training.dispatch(DRIVE_ROOT, STRATEGY, MODEL, RUN_MODE, OWNER, RUN_ID, source_pins, lock)
print(receipt["status"], receipt["identity"])
if RUN_MODE == "preflight":
    print("Runtime differences:", receipt["runtime"]["differences"])
''')
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                        "colab": {"provenance": []}}, "nbformat": 4, "nbformat_minor": 5}


def write_bytes(path, payload):
    with path.open("xb") as f:
        f.write(payload)


def build():
    io.require(not NOTEBOOK.exists() and not (OUTPUT / BUNDLE).exists(), "Notebook V1 or kit already exists")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    lock = ROOT / "configs/models" / io.LOCK
    lock_contents = io.read_json(lock)
    requirements = ("# Install in the approved Colab Python / Torch runtime only.\n" +
                    "".join(f"{p}=={v}\n" for p, v in lock_contents["package_versions"].items() if p != "torch")).encode()
    from hashlib import sha256

    code = {rel: io.sha(ROOT / rel) for rel in MODULES}
    req_sha = sha256(requirements).hexdigest()
    lock_sha = io.sha(lock)
    doc = notebook(code, lock_sha, req_sha)
    write_bytes(NOTEBOOK, (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode())
    files = {f"notebooks/source/{io.NOTEBOOK}": NOTEBOOK, f"configs/{io.LOCK}": lock,
             f"configs/{io.CONTRACT}": io.check(CONTRACT_DIR / io.CONTRACT, io.CONTRACT_SHA),
             "configs/acceptance_manifest.json": io.check(CONTRACT_DIR / "acceptance_manifest.json", io.ACCEPTANCE_SHA),
             f"datasets/{io.RUN}/preparation_manifest.json": io.check(DATA / "preparation_manifest.json", io.PREPARATION_SHA),
             "datasets/original_dev/dev.csv": io.check(ROOT / "data/raw/dev.csv", io.DEV_SHA, 176836),
             **{f"notebooks/code/{rel}": ROOT / rel for rel in MODULES}}
    for strategy, (csv_sha, size, manifest_sha) in io.TRAIN_PINS.items():
        member = io.check(DATA / strategy / "combined_train_manifest.json", manifest_sha)
        schema = io.read_json(member)["files"]["combined_train_schema.json"]
        for name, path in {member.name: member, "combined_train.csv": io.check(DATA / strategy / "combined_train.csv", csv_sha, size),
                           "combined_train_schema.json": io.check(DATA / strategy / "combined_train_schema.json", schema["sha256"], schema["bytes"])}.items():
            files[f"datasets/{io.RUN}/{strategy}/{name}"] = path
    manifest = {"schema": "c5-shared-colab-v1-distribution", "notebook_sha256": io.sha(NOTEBOOK), "code_sha256": io.digest(code),
                "source_checkout_git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "code_files": code, "environment_lock_sha256": lock_sha, "contract_sha256": io.CONTRACT_SHA,
                "files": {name: {"sha256": io.sha(path), "bytes": path.stat().st_size} for name, path in sorted(files.items())}}
    manifest["files"]["configs/requirements.c5-colab-l4-v1.txt"] = {"sha256": req_sha, "bytes": len(requirements)}
    io.write_json(OUTPUT / DISTRIBUTION, manifest)
    write_bytes(OUTPUT / "requirements.c5-colab-l4-v1.txt", requirements)
    with ZipFile(OUTPUT / BUNDLE, "x", compression=ZIP_DEFLATED) as archive:
        payloads = {**{name: path.read_bytes() for name, path in files.items()},
                    "configs/requirements.c5-colab-l4-v1.txt": requirements, f"configs/{DISTRIBUTION}": (OUTPUT / DISTRIBUTION).read_bytes()}
        for name, payload in sorted(payloads.items()):
            item = ZipInfo(f"KLTN_C5/{name}", date_time=(2026, 11, 21, 0, 0, 0))
            archive.writestr(item, payload, compress_type=ZIP_DEFLATED)
    print(io.sha(NOTEBOOK), io.sha(OUTPUT / BUNDLE), flush=True)


if __name__ == "__main__":
    build()

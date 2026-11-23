"""Publish and verify the locked C5 full training RC from the pinned V3 kit."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_final_colab_training_v3 as v3
from src.models import c5_colab_training_io as io

OUTPUT = ROOT / "results/c5/20261122_c5_full_training_rc1"
NOTEBOOK = ROOT / "notebooks/C5_FULL_TRAINING_GO_GATED_RC1.ipynb"
BUNDLE = "C5_FULL_TRAINING_GO_GATED_RC1_DRIVE_KIT.zip"
DIST = "c5_full_training_rc1_distribution.json"
CODE = "notebooks/code_full_rc1"
V3_ZIP_SHA = "8b54fa0e7c9d3ce8fb583b07da728c62592406db8dfbccc08b6ecd84a3084899"
V3_NOTEBOOK_SHA = "69bc4488a98359b2b940dc4836b2edeb77548d8ff499a23ff92a8a2f43c8ee53"
V3_DIST_SHA = "260359f56cb7625e30d7e58afda516331001a9f3656827d3f1a29f43c7ed0f02"
RUNNER = "src/models/c5_colab_training_v3.py"
GO = "src/models/c5_full_training_go_rc1.py"
DIAG = "src/models/c5_full_worker_diagnostics_rc1.py"

# Exactly this V3 launcher block is replaced. Model training, best-checkpoint
# selection and V3 recovery algorithms are carried forward unchanged.
V3_START = '''            proc = subprocess.run([sys.executable, "-B", "-m", "src.models.c5_colab_training_v3", str(root), str(code), str(req),
                                   "--worker", model, "--response", str(response)], cwd=code, env={**os.environ, "PYTHONPATH": str(code)})
            io.require(proc.returncode == 0 and response.is_file(), f"Worker {model} failed with exit code {proc.returncode}. See its output and the sequence summary.")
            return io.read_json(response)'''
RC_START = '''            log_folder = folder / "diagnostics" / model
            diagnostics.run([sys.executable, "-B", "-m", "src.models.c5_colab_training_v3", str(root), str(code), str(req),
                             "--worker", model, "--response", str(response)], code, {**os.environ, "PYTHONPATH": str(code)}, log_folder, model)
            io.require(response.is_file(), f"Worker {model} exited without a response. Diagnostics: {log_folder}")
            return {**io.read_json(response), "diagnostics": f"diagnostics/{model}/worker_diagnostics.json"}'''


def patch_runner(source):
    once = v3.v2.replace_once
    start = source.index("def authorize(")
    end = source.index("def verify_distribution(", start)
    source = source[:start] + "authorize = authorization.authorize\n\n\n" + source[end:]
    source = once(source, "import base64\n", "")
    source = once(source, "FULL_GO_PUBLIC_KEY = None", "")
    source = once(source, "from src.models import c5_colab_training as trainer_v2, c5_colab_training_io as io\n",
                  "from src.models import c5_colab_training as trainer_v2, c5_colab_training_io as io\n"
                  "from src.models import c5_full_training_go_rc1 as authorization, c5_full_worker_diagnostics_rc1 as diagnostics\n")
    io.require(source.count("FULL_GO_PUBLIC_KEY is None") == 2, "V3 guard sites changed")
    source = source.replace("FULL_GO_PUBLIC_KEY is None", "authorization.TRUSTED_OWNER_PUBLIC_KEY_SHA256 is None")
    source = once(source, V3_START, RC_START)
    source = once(source, 'runtime_report(lock, require_gpu=mode in ("smoke", "full"))',
                  'runtime_report(lock, require_gpu=mode in ("smoke", "full") or request.get("check_l4") is True)')
    source = once(source, '"model_profile_sha256": profile_sha, "runtime": runtime, **sources}',
                  '"model_profile_sha256": profile_sha, "runtime": runtime, "runtime_sha256": runtime_sha, **sources}')
    source = once(source, '    authorize(root, request, manifest, runtime_sha)\n', '    approval = authorize(root, request, manifest, runtime_sha)\n')
    source = once(source, '    return {"status": "SMOKE_ONLY_PASS" if smoke else "TRAINING_COMPLETE", "identity": identity, **result}',
                  '    return {"status": "SMOKE_ONLY_PASS" if smoke else "TRAINING_COMPLETE", "identity": identity, "owner_go_audit": approval, **result}')
    source = once(source, 'return {"status": "ALREADY_VERIFIED", "identity": identity, **prior}',
                  'return {"status": "ALREADY_VERIFIED", "identity": identity, "owner_go_audit": approval, **prior}')
    source = once(source, '    except (ValueError, KeyError, OSError, RuntimeError) as exc:\n        raise SystemExit',
                  '    except (ValueError, KeyError, OSError, RuntimeError) as exc:\n'
                  '        if args.worker:\n            import traceback\n            traceback.print_exc()\n        raise SystemExit')
    for old, new in ((v3.runner.DIST, DIST), (v3.NOTEBOOK.name, NOTEBOOK.name), (v3.runner.CODE, CODE),
                     ("c5-final-colab-training-v3-distribution", "c5-full-training-go-gated-rc1-distribution"),
                     ("runs_v3/", "runs_full_rc1/"), ("reports/v3_sequences/", "reports/full_rc1_sequences/"),
                     ("/content/c5_training_v3", "/content/c5_full_rc1"), ("C5_V3_STOPPED", "C5_FULL_RC1_STOPPED")):
        source = once(source, old, new)
    return source.encode()


def contents():
    dist = io.read_json(io.check(v3.OUTPUT / v3.runner.DIST, V3_DIST_SHA))
    io.check(v3.NOTEBOOK, V3_NOTEBOOK_SHA)
    with ZipFile(io.check(v3.OUTPUT / v3.BUNDLE, V3_ZIP_SHA)) as archive:
        old = {rel: archive.read(f"KLTN_C5/{rel}") for rel in dist["files"]}
    io.require(all(v3.v2.describe(b) == dist["files"][n] for n, b in old.items()), "V3 member SHA mismatch")
    payload = {n: b for n, b in old.items() if n.startswith(("configs/", "datasets/"))}
    for s, (sha, size, _) in io.TRAIN_PINS.items():
        actual = io.check(v3.v2.v1.DATA / s / "combined_train.csv", sha, size)
        io.require(actual.read_bytes() == payload[f"datasets/{io.RUN}/{s}/combined_train.csv"], "Prepared TRAIN differs")
    io.require(io.check(ROOT / "data/raw/dev.csv", io.DEV_SHA).read_bytes() == payload["datasets/original_dev/dev.csv"], "Original DEV differs")
    io.require(io.check(v3.v2.v1.CONTRACT_DIR / io.CONTRACT, io.CONTRACT_SHA).read_bytes() == payload[f"configs/{io.CONTRACT}"], "Accepted contract differs")
    lock_name = f"configs/{io.LOCK}"
    io.require(io.check(ROOT / "configs/models" / io.LOCK, dist["environment_lock_sha256"]).read_bytes() == payload[lock_name], "Runtime lock differs")
    modules = {rel: old[f"{v3.runner.CODE}/{rel}"] for rel in dist["code_files"]}
    modules[RUNNER] = patch_runner(modules[RUNNER].decode())
    modules.update({rel: (ROOT / rel).read_bytes() for rel in (GO, DIAG)})
    for rel, body in modules.items():
        compile(body, rel, "exec")
        payload[f"{CODE}/{rel}"] = body
    payload["READ_ME_FULL_RC1.md"] = ("# C5 Full Training RC1\n\nUse a working copy of the notebook. Giang selects C5_A and Tín C5_B.\n"
          "Run all defaults to preflight. CHECK_L4 verifies hardware/runtime fingerprints only.\n"
          "Full is locked until a separately reviewed trust-pinned release and then a signed Owner GO.\n"
          "Keep the same run ID when resuming and preserve V1/V2/V3 artifacts.\n").encode("utf-8")
    code = {rel: sha256(body).hexdigest() for rel, body in modules.items()}
    manifest = {"schema": "c5-full-training-go-gated-rc1-distribution", "contract_sha256": io.CONTRACT_SHA,
                "code_files": code, "code_sha256": io.digest(code), "environment_lock_sha256": dist["environment_lock_sha256"],
                "parent_v3_kit_sha256": V3_ZIP_SHA, "approval_trust": "UNCONFIGURED", "full_training_authority": "PENDING_SEPARATE_OWNER_GO",
                "independent_v2_pair_qa": "PENDING", "files": {n: v3.v2.describe(b) for n, b in sorted(payload.items())}}
    fingerprint = io.digest(manifest)
    doc = v3.notebook(fingerprint)
    for cell in doc["cells"]:
        text = "".join(cell["source"])
        text = (text.replace(v3.runner.DIST, DIST).replace(v3.NOTEBOOK.name, NOTEBOOK.name).replace(v3.runner.CODE, CODE)
                .replace("C5 Final Colab Training V3", "C5 Full Training GO-gated RC1").replace("Verified V3 code", "Verified RC1 code"))
        if cell["id"] == "controls":
            text = text.replace('MODELS =', 'CHECK_L4 = False  #@param {type:"boolean"}\nMODELS =')
        if cell["id"] == "dispatch":
            text = text.replace('"models": MODELS,', '"models": MODELS, "check_l4": CHECK_L4,')
        if cell["cell_type"] == "code":
            compile(text, cell["id"], "exec")
        cell["source"] = text.splitlines(keepends=True)
    notebook = (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode()
    name = f"notebooks/source/{NOTEBOOK.name}"
    payload[name] = notebook
    manifest.update(payload_sha256=fingerprint, notebook_sha256=sha256(notebook).hexdigest())
    manifest["files"][name] = v3.v2.describe(notebook)
    return notebook, manifest, payload


def checksums(notebook, output):
    return (f"{io.sha(output / BUNDLE)}  {BUNDLE}\n{io.sha(output / DIST)}  {DIST}\n"
            f"{io.sha(notebook)}  ../../../notebooks/{NOTEBOOK.name}\n").encode()


def verify(notebook_path=NOTEBOOK, output=OUTPUT):
    notebook, manifest, payload = contents()
    dest = output / DIST
    io.require(notebook_path.read_bytes() == notebook and io.read_json(dest) == manifest, "RC notebook or manifest differs")
    payload[f"configs/{DIST}"] = dest.read_bytes()
    with ZipFile(output / BUNDLE) as archive:
        io.require(sorted(archive.namelist()) == sorted(f"KLTN_C5/{rel}" for rel in payload), "RC archive inventory differs")
        for rel, bytes_ in payload.items():
            io.require(archive.read(f"KLTN_C5/{rel}") == bytes_, f"RC archive bytes differ: {rel}")
    io.require((output / io.SUMS).read_bytes() == checksums(notebook_path, output), "RC checksum inventory differs")
    return manifest


def build():
    io.require(not NOTEBOOK.exists() and not OUTPUT.exists(), "RC1 exists. Use --verify")
    notebook, manifest, payload = contents()
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".c5-full-rc1-") as tmp:
        stage = Path(tmp) / "release"
        stage.mkdir()
        staged_nb = stage.parent / NOTEBOOK.name
        staged_nb.write_bytes(notebook)
        io.write_json(stage / DIST, manifest)
        payload[f"configs/{DIST}"] = (stage / DIST).read_bytes()
        with ZipFile(stage / BUNDLE, "x", compression=ZIP_DEFLATED) as archive:
            for rel, data in sorted(payload.items()):
                archive.writestr(ZipInfo(f"KLTN_C5/{rel}", date_time=(2026, 11, 22, 0, 0, 0)), data, compress_type=ZIP_DEFLATED)
        (stage / io.SUMS).write_bytes(checksums(staged_nb, stage))
        verify(staged_nb, stage)
        with NOTEBOOK.open("xb") as out:
            out.write(notebook)
        stage.rename(OUTPUT)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    m = verify() if parser.parse_args().verify else build()
    print(json.dumps({"notebook_sha256": m["notebook_sha256"], "code_sha256": m["code_sha256"],
                      "kit_sha256": io.sha(OUTPUT / BUNDLE), "manifest_sha256": io.sha(OUTPUT / DIST)}, indent=2))

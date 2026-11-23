"""Build the versioned RC2 publication hotfix from the exact failed-run release."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_full_training_rc2 as rc2
from src.models import c5_colab_training_io as io, c5_phobert_rescue_rc2 as rescue

OUTPUT = ROOT / "results/c5/20261122_c5_rc2_publication_hotfix_v1"
DRIVE_ROOT = "KLTN_C5_RC2_HOTFIX_V1"
BUNDLE = "C5_RC2_PUBLICATION_HOTFIX_V1_DRIVE_KIT.zip"
NOTEBOOK = "C5_RC2_PUBLICATION_HOTFIX_V1.ipynb"
DIST = "c5_rc2_publication_hotfix_v1_distribution.json"
CODE = "notebooks/code_rc2_publication_hotfix_v1"
SCHEMA = "c5-rc2-publication-hotfix-v1-distribution"
PARENT_ZIP_SHA = "44df679178eacf03c8db3eb251152f24e0ba5e91770bd90d27118a36f05fd245"
RUNNER = rc2.rc.RUNNER
RESULT = "src/models/c5_full_result_hotfix.py"
RESCUE = "src/models/c5_phobert_rescue_rc2.py"


def runner_code(source):
    once = rc2.rc.v3.v2.replace_once
    for old, new in (
        (rc2.manual.DIST, DIST), (rc2.NOTEBOOK, NOTEBOOK), (rc2.CODE, CODE), (rc2.SCHEMA, SCHEMA),
        ("/content/c5_full_rc2", "/content/c5_full_rc2_hotfix_v1"), ("C5_FULL_RC2_STOPPED", "C5_RC2_HOTFIX_STOPPED"),
        ("from src.models import c5_full_training_manual_go_rc2 as authorization, c5_full_worker_diagnostics_rc1 as diagnostics\n",
         "from src.models import c5_full_training_manual_go_rc2 as authorization, c5_full_worker_diagnostics_rc1 as diagnostics\n"
         "from src.models import c5_full_result_hotfix as result_io, c5_phobert_rescue_rc2 as rescue\n"),
        ('    run = io.safe_relative(root, f"runs_full_rc2/',
         '    if rescue.applies(request, model):\n        return rescue.continue_phobert(root, request, manifest, approval)\n'
         '    run = io.safe_relative(root, f"runs_full_rc2/'),
        ('    state = trainer.state\n',
         '    return finalize_full(args, profile, dev, run, work, identity, runtime, fence, trainer, init, tok, checkpoint_dir, resumed_step, rejected)\n\n\n'
         'def finalize_full(args, profile, dev, run, work, identity, runtime, fence, trainer, init, tok, checkpoint_dir, resumed_step, rejected, *, rescue_evidence=None):\n'
         '    import numpy as np\n\n    state = trainer.state\n'),
        ('    import numpy as np\n    from transformers import TrainerCallback, TrainerState\n',
         '    from transformers import TrainerCallback, TrainerState\n'),
        ('    epochs = [entry for entry in state.log_history if "eval_macro_f1" in entry]\n'
         '    io.require(state.global_step == identity["planned_steps"] and len(epochs) == args["num_train_epochs"]\n'
         '               and [e["step"] for e in epochs] == list(range(identity["steps_per_epoch"], identity["planned_steps"] + 1, identity["steps_per_epoch"])),\n'
         '               "Full epoch or optimizer step budget differs from the accepted contract")\n'
         '    best = max(epochs, key=lambda item: item["eval_macro_f1"])\n',
         '    epochs, best = result_io.epoch_selection(state.log_history, state.global_step, state.best_model_checkpoint,\n'
         '                                            state.best_metric, identity, args["num_train_epochs"])\n'),
        ('    labels = np.argmax(pred.predictions, axis=-1)\n',
         '    io.require(bool(np.isfinite(pred.predictions).all()), "Non-finite Original DEV logits")\n'
         '    labels = np.argmax(pred.predictions, axis=-1)\n'),
        ('    trainer.save_model(final / "best_model")\n    tok.save_pretrained(final / "best_model")\n'
         '    io.write_json(final / "training_logs/history.json", state.log_history)\n',
         '    if rescue_evidence is None:\n        trainer.save_model(final / "best_model")\n        tok.save_pretrained(final / "best_model")\n'
         '    else:\n        io.require(all(math.isclose(v, best[f"eval_{k}"], rel_tol=0, abs_tol=1e-12) for k, v in metrics.items()),\n'
         '                   "Rescue Original DEV metrics differ from recorded best-epoch metrics")\n'
         '        recovery.copy_inventory(rescue_evidence["best_model_source"], final / "best_model", rescue_evidence["best_model_files"], fence)\n'
         '    result_io.write_history(final / "training_logs", state.log_history)\n'),
        ('    trainer_v2.release_gpu(trainer)\n    return recovery.commit_result(run, final, identity, fence)\n',
         '    if rescue_evidence is not None:\n'
         '        evidence = {**rescue_evidence["evidence"], "original_dev_recheck": "PASS", "initialization_provenance": "RECOMPUTED_FROM_PINNED_BASE_AND_SEED"}\n'
         '        raw = rescue_evidence["raw_state"]\n'
         '        io.stage_file(raw, final / rescue.RAW_STATE, evidence["raw_trainer_state_sha256"])\n'
         '        io.write_json(final / rescue.RESCUE_QA, evidence)\n'
         '        io.require(all((final / name).is_file() for name in rescue.REQUIRED_RESULT | {rescue.RAW_STATE, rescue.RESCUE_QA}),\n'
         '                   "Missing required rescue publication artifact")\n'
         '    trainer_v2.release_gpu(trainer)\n    return recovery.commit_result(run, final, identity, fence)\n'),
    ):
        source = once(source, old, new)
    return source.encode()


def contents():
    parent = rc2.verify()
    io.check(rc2.OUTPUT / rc2.manual.DIST, rescue.PARENT_DIST)
    with ZipFile(io.check(rc2.OUTPUT / rc2.BUNDLE, PARENT_ZIP_SHA)) as archive:
        previous = {name: archive.read(f"{rc2.manual.DRIVE_ROOT}/{name}") for name in parent["files"]}
    payload = {name: data for name, data in previous.items() if name.startswith(("configs/", "datasets/"))}
    modules = {name: previous[f"{rc2.CODE}/{name}"] for name in parent["code_files"]}
    modules[RUNNER] = runner_code(modules[RUNNER].decode())
    modules.update({name: (ROOT / name).read_bytes() for name in (RESULT, RESCUE)})
    for name, data in modules.items():
        compile(data, name, "exec")
        payload[f"{CODE}/{name}"] = data
    code_files = {name: sha256(data).hexdigest() for name, data in modules.items()}
    manifest = {"schema": SCHEMA, "parent_rc2_zip_sha256": PARENT_ZIP_SHA, "parent_rc2_distribution_sha256": rescue.PARENT_DIST,
                "contract_sha256": parent["contract_sha256"], "environment_lock_sha256": parent["environment_lock_sha256"],
                "full_training_authority": parent["full_training_authority"], "code_files": code_files, "code_sha256": io.digest(code_files),
                "files": {name: rc2.rc.v3.v2.describe(data) for name, data in sorted(payload.items())}}
    fingerprint = io.digest(manifest)
    notebook = json.loads(previous[f"notebooks/source/{rc2.NOTEBOOK}"])
    for cell in notebook["cells"]:
        source = "".join(cell["source"])
        if cell["id"] == "controls":
            source = source.replace('RUN_MODE = "preflight"  #@param ["preflight", "full"]',
                                    'RUN_MODE = "rescue_audit"  #@param ["rescue_audit", "rescue_finalize", "preflight", "full"]')
        elif cell["id"] == "stage":
            for old, new in ((rc2.manual.DRIVE_ROOT, DRIVE_ROOT), (rc2.manual.DIST, DIST), (rc2.NOTEBOOK, NOTEBOOK), (rc2.CODE, CODE),
                             (parent["payload_sha256"], fingerprint), ("RC2 kit", "RC2 Hotfix V1 kit"), ("Verified RC2 code", "Verified RC2 Hotfix V1 code")):
                source = source.replace(old, new)
        elif cell["id"] == "dispatch":
            source = '''#@title Rescue PhoBERT or continue C5
import subprocess

environment = {**os.environ, "PYTHONPATH": str(CODE), "USE_TF": "0", "USE_TORCH": "1"}
if RUN_MODE in ("rescue_audit", "rescue_finalize"):
    if (OWNER, STRATEGY, RUN_ID) != ("Giang", "C5_A", "v3-giang-c5a-full-01"):
        raise ValueError("Rescue is scoped to Giang / C5_A / v3-giang-c5a-full-01")
    command = [sys.executable, "-B", "-m", "src.models.c5_phobert_rescue_rc2", str(ROOT), str(CODE), MANIFEST_SHA]
    if RUN_MODE == "rescue_finalize":
        command.append("--finalize")
else:
    request = {"owner": OWNER, "strategy": STRATEGY, "mode": RUN_MODE, "run_id": RUN_ID,
               "models": MODELS, "check_l4": CHECK_L4, "manual_go": MANUAL_GO, "manifest_sha256": MANIFEST_SHA}
    request_path = CODE / "request.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    command = [sys.executable, "-B", "-m", "src.models.c5_colab_training_v3", str(ROOT), str(CODE), str(request_path)]
subprocess.run(command, cwd=CODE, env=environment, check=True)
'''
        elif cell["id"] == "start":
            source = "# C5 RC2 Publication Hotfix V1\n\nAudit the original RC2 checkpoints before running inference-only PhoBERT finalization.\n"
        elif cell["id"] == "readme":
            source = ("Keep both Drive folders side by side. Use `rescue_audit`, then `rescue_finalize` on the original L4 runtime. "
                      "Once publication is verified, use `full` with the original RUN_ID and Manual GO to continue ViSoBERT and XLM-R.\n")
        if cell["cell_type"] == "code":
            compile(source, cell["id"], "exec")
        cell["source"] = source.splitlines(keepends=True)
    path = f"notebooks/source/{NOTEBOOK}"
    payload[path] = (json.dumps(notebook, ensure_ascii=False, indent=1) + "\n").encode()
    manifest.update(payload_sha256=fingerprint, notebook_sha256=sha256(payload[path]).hexdigest())
    manifest["files"][path] = rc2.rc.v3.v2.describe(payload[path])
    return manifest, payload


def checksum_text(folder):
    return "".join(f"{io.sha(folder / name)}  {name}\n" for name in (BUNDLE, NOTEBOOK, DIST)).encode()


def verify(folder=OUTPUT):
    manifest, payload = contents()
    io.require(io.read_json(folder / DIST) == manifest, "Hotfix manifest differs")
    io.require((folder / NOTEBOOK).read_bytes() == payload[f"notebooks/source/{NOTEBOOK}"], "Hotfix notebook differs")
    payload[f"configs/{DIST}"] = (folder / DIST).read_bytes()
    with ZipFile(folder / BUNDLE) as archive:
        io.require(sorted(archive.namelist()) == sorted(f"{DRIVE_ROOT}/{name}" for name in payload), "Hotfix ZIP inventory differs")
        for name, data in payload.items():
            io.require(archive.read(f"{DRIVE_ROOT}/{name}") == data, f"Hotfix ZIP bytes differ: {name}")
    io.require((folder / io.SUMS).read_bytes() == checksum_text(folder), "Hotfix checksum inventory differs")
    return manifest


def build():
    io.require(not OUTPUT.exists(), "Hotfix release directory already exists. Use --verify")
    manifest, payload = contents()
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".c5-rc2-pub-hotfix-") as tmp:
        stage = Path(tmp) / "release"
        stage.mkdir()
        io.write_json(stage / DIST, manifest)
        payload[f"configs/{DIST}"] = (stage / DIST).read_bytes()
        (stage / NOTEBOOK).write_bytes(payload[f"notebooks/source/{NOTEBOOK}"])
        with ZipFile(stage / BUNDLE, "x", compression=ZIP_DEFLATED) as archive:
            for name, data in sorted(payload.items()):
                archive.writestr(ZipInfo(f"{DRIVE_ROOT}/{name}", date_time=(2026, 11, 22, 0, 0, 0)), data, compress_type=ZIP_DEFLATED)
        (stage / io.SUMS).write_bytes(checksum_text(stage))
        verify(stage)
        stage.rename(OUTPUT)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    manifest = verify() if parser.parse_args().verify else build()
    print(json.dumps({"output": str(OUTPUT), "kit_sha256": io.sha(OUTPUT / BUNDLE), "manifest_sha256": io.sha(OUTPUT / DIST),
                      **{key: manifest[key] for key in ("notebook_sha256", "code_sha256")}}, indent=2))

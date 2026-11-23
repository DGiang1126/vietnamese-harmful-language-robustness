"""Publish the RC1-derived Manual GO notebook and Drive kit."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_full_training_rc1 as rc
from src.models import c5_colab_training_io as io, c5_full_training_manual_go_rc2 as manual

OUTPUT = ROOT / "results/c5/20261122_c5_full_training_rc2"
BUNDLE = "C5_FULL_TRAINING_RC2_DRIVE_KIT.zip"
NOTEBOOK = "C5_FULL_TRAINING_RC2.ipynb"
CODE = "notebooks/code_full_rc2"
MANUAL = "src/models/c5_full_training_manual_go_rc2.py"
SCHEMA = "c5-full-training-manual-go-rc2-distribution"
RC_KIT_SHA = "63a4eeb512f281f3380f66e7b127f6109babf1565bbc2f92811bd42c71254890"
RC_DIST_SHA = "607ee94a42fa2719396ea4c17ac3bad7d25357d4a06bc63d2ac669f9d58ac9ee"


def runner_code(source):
    once = rc.v3.v2.replace_once
    old_guard = '    if request["mode"] == "full" and authorization.TRUSTED_OWNER_PUBLIC_KEY_SHA256 is None:\n        authorize(root, request, {})\n'
    io.require(source.count(old_guard) == 2, "Unexpected RC1 guard sites")
    source = source.replace(old_guard, "")
    for old, new in (
        (rc.DIST, manual.DIST), (rc.NOTEBOOK.name, NOTEBOOK), (rc.CODE, CODE),
        ("c5-full-training-go-gated-rc1-distribution", SCHEMA), ("c5_full_training_go_rc1 as authorization", "c5_full_training_manual_go_rc2 as authorization"),
        ("reports/full_rc1_sequences", manual.SEQUENCES), ("runs_full_rc1/", "runs_full_rc2/"),
        ("/content/c5_full_rc1", "/content/c5_full_rc2"), ("C5_FULL_RC1_STOPPED", "C5_FULL_RC2_STOPPED"),
        ('    io.require(request["models"] == MODELS,',
         '    io.require(mode in ("preflight", "full") and request.get("check_l4") is True, "RC2 requires L4 preflight or full")\n'
         '    io.require(request["models"] == MODELS,'),
        ('    runtime = trainer_v2.runtime_report(lock, require_gpu=mode in ("smoke", "full") or request.get("check_l4") is True)',
         '    runtime = trainer_v2.runtime_report(lock, require_gpu=True)'),
        ('def execute(root, code, request):\n    validate(request)\n    manifest = verify_distribution(root, code, request)\n',
         'def execute(root, code, request):\n    validate(request)\n    if request["mode"] == "full":\n        authorization.confirm(request)\n'
         '    manifest = verify_distribution(root, code, request)\n    if request["mode"] == "full":\n'
         '        probe = {key: request[key] for key in ("owner", "strategy", "run_id", "models", "manifest_sha256", "check_l4")}\n'
         '        report = execute(root, code, {**probe, "mode": "preflight"})\n'
         '        request = authorization.record(root, request, manifest, report["preflight_receipt"])\n'
         '        print("Automatic L4 preflight PASS. Starting full training.", flush=True)\n'),
        ('        return run_sequence(request, start, publish)',
         '        summary = run_sequence(request, start, publish)\n        if request["mode"] == "preflight":\n'
         '            return {**summary, "preflight_receipt": (folder / "summary_03.json").relative_to(root).as_posix()}\n'
         '        return summary'),
    ):
        source = once(source, old, new)
    io.require(source.count("PREFLIGHT_CPU_ONLY_PASS") == 2, "Unexpected preflight status sites")
    return source.replace("PREFLIGHT_CPU_ONLY_PASS", "PREFLIGHT_L4_PASS").encode()


def contents():
    parent = rc.verify()
    io.check(rc.OUTPUT / rc.DIST, RC_DIST_SHA)
    with ZipFile(io.check(rc.OUTPUT / rc.BUNDLE, RC_KIT_SHA)) as archive:
        old = {name: archive.read(f"KLTN_C5/{name}") for name in parent["files"]}
    payload = {name: data for name, data in old.items() if name.startswith(("configs/", "datasets/"))}
    modules = {name: old[f"{rc.CODE}/{name}"] for name in parent["code_files"] if name != rc.GO}
    modules[rc.RUNNER] = runner_code(modules[rc.RUNNER].decode())
    modules[MANUAL] = (ROOT / MANUAL).read_bytes()
    for name, body in modules.items():
        compile(body, name, "exec")
        payload[f"{CODE}/{name}"] = body
    code_files = {name: sha256(body).hexdigest() for name, body in modules.items()}
    manifest = {"schema": SCHEMA, "parent_rc1_kit_sha256": RC_KIT_SHA, "parent_rc1_manifest_sha256": RC_DIST_SHA,
                "contract_sha256": io.CONTRACT_SHA, "environment_lock_sha256": parent["environment_lock_sha256"],
                "full_training_authority": "EXPLICIT_PER_RUN_MANUAL_GO_AND_AUTOMATIC_L4_PREFLIGHT",
                "code_files": code_files, "code_sha256": io.digest(code_files),
                "files": {name: rc.v3.v2.describe(data) for name, data in sorted(payload.items())}}
    fingerprint = io.digest(manifest)
    notebook = json.loads(old[f"notebooks/source/{rc.NOTEBOOK.name}"])
    for cell in notebook["cells"]:
        source = "".join(cell["source"])
        if cell["id"] == "controls":
            source = source.replace('"v3-preflight-01"', '"v3-giang-c5a-full-01"').replace('"smoke", ', "")
            source = source.replace('CHECK_L4 = False  #@param {type:"boolean"}', 'MANUAL_GO = ""  #@param {type:"string"}\nCHECK_L4 = True')
        elif cell["id"] == "stage":
            for previous, current in (("KLTN_C5", manual.DRIVE_ROOT), (rc.DIST, manual.DIST), (rc.NOTEBOOK.name, NOTEBOOK),
                                      (rc.CODE, CODE), (parent["payload_sha256"], fingerprint), ("V3", "RC2"), ("RC1", "RC2")):
                source = source.replace(previous, current)
        elif cell["id"] == "dispatch":
            source = rc.v3.v2.replace_once(source, '"check_l4": CHECK_L4,', '"check_l4": CHECK_L4, "manual_go": MANUAL_GO,')
        elif cell["id"] == "start":
            source = "# C5 Full Training RC2\n\nChoose NVIDIA L4. With full mode and Manual GO, Run all verifies the kit, runs preflight and starts training.\n"
        elif cell["id"] == "readme":
            source = ("## Google Drive\n\nUpload the verified `KLTN_C5_RC2` tree. Use a working copy and keep the notebook in `notebooks/source/` unchanged.\n\n"
                      "Giang uses `C5_A`, Tín uses `C5_B`. Enter `GO <OWNER> <STRATEGY> <RUN_ID>` exactly to confirm the selected run. "
                      "After interruption, use the same RUN_ID and confirmation.\n")
        if cell["cell_type"] == "code":
            compile(source, cell["id"], "exec")
        cell["source"] = source.splitlines(keepends=True)
    source = f"notebooks/source/{NOTEBOOK}"
    payload[source] = (json.dumps(notebook, ensure_ascii=False, indent=1) + "\n").encode()
    manifest.update(payload_sha256=fingerprint, notebook_sha256=sha256(payload[source]).hexdigest())
    manifest["files"][source] = rc.v3.v2.describe(payload[source])
    return manifest, payload


def checksums(output):
    return "".join(f"{io.sha(output / name)}  {name}\n" for name in (BUNDLE, NOTEBOOK, manual.DIST)).encode()


def verify(output=OUTPUT):
    manifest, payload = contents()
    path = output / manual.DIST
    io.require(io.read_json(path) == manifest, "RC2 manifest differs")
    io.require((output / NOTEBOOK).read_bytes() == payload[f"notebooks/source/{NOTEBOOK}"], "RC2 notebook differs")
    payload[f"configs/{manual.DIST}"] = path.read_bytes()
    with ZipFile(output / BUNDLE) as archive:
        root = manual.DRIVE_ROOT
        io.require(sorted(archive.namelist()) == sorted(f"{root}/{name}" for name in payload), "RC2 ZIP inventory differs")
        for name, data in payload.items():
            io.require(archive.read(f"{root}/{name}") == data, f"RC2 ZIP bytes differ: {name}")
    io.require((output / io.SUMS).read_bytes() == checksums(output), "RC2 checksum inventory differs")
    return manifest


def build(output=OUTPUT):
    io.require(not output.exists(), "RC2 release already exists. Use --verify")
    manifest, payload = contents()
    with TemporaryDirectory(dir=output.parent, prefix=".c5-rc2-") as temporary:
        stage = Path(temporary) / "release"
        stage.mkdir()
        io.write_json(stage / manual.DIST, manifest)
        payload[f"configs/{manual.DIST}"] = (stage / manual.DIST).read_bytes()
        (stage / NOTEBOOK).write_bytes(payload[f"notebooks/source/{NOTEBOOK}"])
        with ZipFile(stage / BUNDLE, "x", compression=ZIP_DEFLATED) as archive:
            for name, data in sorted(payload.items()):
                archive.writestr(ZipInfo(f"{manual.DRIVE_ROOT}/{name}", date_time=(2026, 11, 22, 0, 0, 0)), data,
                                 compress_type=ZIP_DEFLATED)
        (stage / io.SUMS).write_bytes(checksums(stage))
        verify(stage)
        stage.rename(output)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    manifest = verify() if parser.parse_args().verify else build()
    print(json.dumps({"output": str(OUTPUT), "kit_sha256": io.sha(OUTPUT / BUNDLE),
                      "manifest_sha256": io.sha(OUTPUT / manual.DIST),
                      **{key: manifest[key] for key in ("notebook_sha256", "code_sha256")}}, indent=2))

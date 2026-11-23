"""Publish and verify the V2 owner-policy hotfix from the sealed V1 Drive kit."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import c5_build_shared_colab_v1 as v1
from src.models import c5_colab_smoke_owner_policy_v2 as policy, c5_colab_training_io as io

OUTPUT = ROOT / "results/c5/20261121_c5_shared_colab_l4_v2"
NOTEBOOK = ROOT / "notebooks/C5_SHARED_FINETUNING_L4_V2.ipynb"
BUNDLE = "C5_SHARED_COLAB_L4_V2_DRIVE_KIT.zip"
DISTRIBUTION = "c5_shared_colab_v2_distribution.json"
CODE_DIR = "notebooks/code_v2"
V1_KIT_SHA = "5952db9d897bb1cd194be027bb5223cca87252b4f90d43f83ca2759606e3da0d"
V1_MANIFEST_SHA = "ec3a541e10e97ca1524c2c435f7191723c53ed88ea5dbbe29f52c535246618a3"
IO_MODULE = "src/models/c5_colab_training_io.py"
TRAINING_MODULE = "src/models/c5_colab_training.py"
POLICY_MODULE = "src/models/c5_colab_smoke_owner_policy_v2.py"
OLD_CHECK = 'require(strategy in STRATEGY_OWNER and STRATEGY_OWNER[strategy] == owner, "Owner and strategy do not match")'
NEW_CHECK = 'require(smoke_owner_policy.owner_allowed(STRATEGY_OWNER, strategy, mode, owner), "Owner and strategy do not match")'
IMPORT = "from src.models import c5_colab_smoke_owner_policy_v2 as smoke_owner_policy\n"


def replace_once(value, old, new):
    io.require(value.count(old) == 1, f"Expected one verified patch location: {old}")
    return value.replace(old, new, 1)


def verify_controls(strategy, model, mode, owner, run_id):
    """Receipt validation shares the shipped V2 policy and V1 structural checks."""
    io.require(policy.owner_allowed(io.STRATEGY_OWNER, strategy, mode, owner), "Owner and strategy do not match")
    # Only use the bound Owner for V1's structural check. The actual receipt is unchanged.
    io.validate_controls(strategy, model, mode, io.STRATEGY_OWNER[strategy], run_id)


def describe(payload):
    return {"bytes": len(payload), "sha256": sha256(payload).hexdigest()}


def v1_inputs():
    manifest_path = io.check(v1.OUTPUT / v1.DISTRIBUTION, V1_MANIFEST_SHA)
    manifest = io.read_json(manifest_path)
    io.check(v1.NOTEBOOK, manifest["notebook_sha256"])
    kit = io.check(v1.OUTPUT / v1.BUNDLE, V1_KIT_SHA)
    with ZipFile(kit) as archive:
        keys = {f"KLTN_C5/{rel}" for rel in manifest["files"]}
        io.require(set(archive.namelist()) == keys | {f"KLTN_C5/configs/{v1.DISTRIBUTION}"}, "V1 kit inventory changed")
        io.require(archive.read(f"KLTN_C5/configs/{v1.DISTRIBUTION}") == manifest_path.read_bytes(), "V1 manifest differs in kit")
        payloads = {rel: archive.read(f"KLTN_C5/{rel}") for rel in manifest["files"]}
    for rel, expected in manifest["files"].items():
        io.require(describe(payloads[rel]) == expected, f"V1 member changed: {rel}")
    return manifest, payloads


def v2_contents():
    old, payloads = v1_inputs()
    source = payloads.pop(f"notebooks/code/{IO_MODULE}").decode("utf-8")
    patched = replace_once(source, OLD_CHECK, NEW_CHECK)
    patched = replace_once(patched, "from uuid import uuid4\n", "from uuid import uuid4\n\n" + IMPORT)
    modules = {IO_MODULE: patched.encode(), TRAINING_MODULE: payloads.pop(f"notebooks/code/{TRAINING_MODULE}"),
               POLICY_MODULE: (ROOT / POLICY_MODULE).read_bytes()}
    for rel, payload in modules.items():
        compile(payload, rel, "exec")
        payloads[f"{CODE_DIR}/{rel}"] = payload
    code = {rel: describe(payload)["sha256"] for rel, payload in modules.items()}
    requirements_sha = old["files"]["configs/requirements.c5-colab-l4-v1.txt"]["sha256"]
    doc = v1.notebook(code, old["environment_lock_sha256"], requirements_sha)
    for cell in doc["cells"]:
        text = "".join(cell["source"])
        if cell["id"] == "start":
            text = text.replace("C5 shared Colab L4 V1", "C5 shared Colab L4 V2")
        elif cell["id"] == "controls":
            text = text.replace("C5_A for Giang, C5_B for Tín", "Giang may preflight or smoke C5_A and C5_B")
        elif cell["id"] == "stage":
            text = replace_once(text, v1.DISTRIBUTION, DISTRIBUTION)
            text = replace_once(text, v1.NOTEBOOK.name, NOTEBOOK.name)
            text = replace_once(text, '"notebooks/code"', f'"{CODE_DIR}"')
            text = replace_once(text, "for module in (c5_colab_training, c5_colab_training_io):",
                                "from src.models import c5_colab_smoke_owner_policy_v2\n"
                                "for module in (c5_colab_training, c5_colab_training_io, c5_colab_smoke_owner_policy_v2):")
        elif cell["id"] == "run-help":
            text += "\nGiang may run both strategies for preflight and smoke. OWNER records the actual executor.\n"
        cell["source"] = text.splitlines(keepends=True)
        if cell["cell_type"] == "code":
            compile(text, cell["id"], "exec")
    notebook = (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode()
    del payloads[f"notebooks/source/{v1.NOTEBOOK.name}"]
    payloads[f"notebooks/source/{NOTEBOOK.name}"] = notebook
    manifest = {"schema": "c5-shared-colab-v2-distribution", "notebook_sha256": describe(notebook)["sha256"], "code_sha256": io.digest(code),
                "code_files": code, "environment_lock_sha256": old["environment_lock_sha256"], "contract_sha256": old["contract_sha256"],
                "source_checkout_git_head": old["source_checkout_git_head"], "parent_v1_kit_sha256": V1_KIT_SHA,
                "parent_v1_distribution_sha256": V1_MANIFEST_SHA, "scope": "Giang may preflight and smoke C5_A or C5_B; full authorization unchanged",
                "files": {key: describe(value) for key, value in sorted(payloads.items())}}
    return notebook, manifest, payloads


def verify(notebook_path=NOTEBOOK, output=OUTPUT):
    notebook, manifest, payloads = v2_contents()
    io.require(notebook_path.read_bytes() == notebook and io.read_json(output / DISTRIBUTION) == manifest, "V2 notebook or manifest changed")
    payloads[f"configs/{DISTRIBUTION}"] = (output / DISTRIBUTION).read_bytes()
    with ZipFile(output / BUNDLE) as archive:
        io.require(sorted(archive.namelist()) == sorted(f"KLTN_C5/{name}" for name in payloads), "V2 kit member inventory changed")
        for name, expected in payloads.items():
            io.require(archive.read(f"KLTN_C5/{name}") == expected, f"V2 kit SHA-256 mismatch: {name}")
    return manifest


def build():
    io.require(not NOTEBOOK.exists() and not OUTPUT.exists(), "V2 already exists. Use --verify.")
    notebook, manifest, payloads = v2_contents()
    with TemporaryDirectory(dir=OUTPUT.parent, prefix=".c5-colab-v2-") as tmp:
        tmp = Path(tmp)
        stage = tmp / "release"
        stage.mkdir()
        staged_notebook = tmp / NOTEBOOK.name
        staged_notebook.write_bytes(notebook)
        io.write_json(stage / DISTRIBUTION, manifest)
        payloads[f"configs/{DISTRIBUTION}"] = (stage / DISTRIBUTION).read_bytes()
        with ZipFile(stage / BUNDLE, "x", compression=ZIP_DEFLATED) as archive:
            for name, content in sorted(payloads.items()):
                item = ZipInfo(f"KLTN_C5/{name}", date_time=(2026, 11, 21, 0, 0, 0))
                archive.writestr(item, content, compress_type=ZIP_DEFLATED)
        verify(staged_notebook, stage)
        with NOTEBOOK.open("xb") as stream:
            stream.write(notebook)
        stage.rename(OUTPUT)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    manifest = verify() if args.verify else build()
    print(json.dumps({**{key: manifest[key] for key in ("notebook_sha256", "code_sha256", "environment_lock_sha256")},
                      "kit_sha256": io.sha(OUTPUT / BUNDLE), "manifest_sha256": io.sha(OUTPUT / DISTRIBUTION)}, indent=2))


if __name__ == "__main__":
    main()

"""Package the frozen C5-B Colab inputs and verify the separate C1 archive."""
import argparse
import hashlib
from pathlib import Path, PureWindowsPath
import platform
import shutil
import sys
import tempfile
import zipfile
import zlib


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.c5b_colab_inputs import BASELINE, DATA, LAYOUT, checked_json, digest, json_bytes, pin, portable, require
from src.models.c3_frozen_inference import sha256_file
from src.models.c5b_colab_predictions import checksum_bytes


RESULTS = ROOT / "results/c5"
RUN = RESULTS / "20261120_c5b_colab_bundle_preparation_v1"
DEV = ROOT / "data/processed/c5b_dev/20261120_c5b_official_dev_v1"
FREEZE = RESULTS / "20261120_c5b_evaluation_protocol_freeze_v1"
GENERATION = RESULTS / "20261120_c5b_official_dev_generation_v1"
BINDING = RESULTS / "20261120_c5b_c1_v2_authority_binding_v1"
ARCHIVES = "C3_COLAB_EXACT_TRANSFER_BUNDLES_20261117_V1"
MODELS_ZIP = "C1_V2_COLAB_EXACT_74_FILES.zip"
MODELS_ZIP_SHA = "7f7dc87ca814028c98cd7b96355d3b18119018fabdcefb824f611c289b869f3e"
C3_CODE = "C3_REVIEWED_SOURCE_SNAPSHOT_CPU_REFERENCE_22_FILES.zip"
C3_CODE_SHA = "3043a40295212a7704d7904fbae0ee632b8b9bae2ed0724a50d89f3f281faeb7"
REUSED = (
    "src/models/c3_frozen_inference.py", "src/models/c3_c1_v2_adapter.py", "src/models/c3_part2_shards.py",
    "src/models/c3_part2_authority.py", "src/models/c3_part1_v2_authority.py", "src/data/c3_part1_v2_frozen.py",
    "src/data/c3_part2_frozen.py", "src/data/c3_part1_builder.py", "src/evaluation/c3_part2_metrics.py",
    "src/evaluation/c3_source_balanced_metrics.py",
)
C5_CODE = (
    "scripts/c5b_colab_inference.py", "src/data/c5b_colab_inputs.py", "src/models/c5b_colab_authority.py",
    "src/models/c5b_colab_predictions.py", "tests/test_c5b_colab_inference.py",
)


def archive_members(archive, names):
    entries = archive.infolist()
    require(len(entries) == len(names) and set(archive.namelist()) == set(names), "Unexpected ZIP member inventory")
    require(all(not i.is_dir() and ((i.external_attr >> 16) & 0o170000) in (0, 0o100000) for i in entries),
            "ZIP contains non-regular members")
    return entries


def verify_c1_archive(path, binding):
    pin(path, MODELS_ZIP_SHA, 2050814876)
    pins = {"C1_V2_ACTUAL_BUNDLE/" + n: spec for n, spec in binding["bundle_integrity"]["verified_files"].items()}
    with zipfile.ZipFile(path) as archive:
        for info in archive_members(archive, pins):
            spec = pins[info.filename]
            require(info.file_size == spec["bytes"], "Unexpected C1 ZIP member size")
            with archive.open(info) as stream:
                require(hashlib.file_digest(stream, "sha256").hexdigest() == spec["sha256"], "C1 ZIP member hash differs")


def package_inputs(downloads):
    authorities = {
        "authority/protocol_freeze_manifest.json": FREEZE / "protocol_freeze_manifest.json",
        "authority/official_generation_manifest.json": GENERATION / "official_generation_manifest.json",
        "authority/c5b_c1_v2_authority_binding_manifest.json": BINDING / "c5b_c1_v2_authority_binding_manifest.json",
        "authority/c1_structural_snapshot.json": downloads / "C1_V2_OFFICIAL_BASELINE_FOR_TIN/provenance/runtime_resolution/verified_structural_snapshot.json",
    }
    for name, path in authorities.items():
        pin(path, LAYOUT[name])
    bind = checked_json(authorities["authority/c5b_c1_v2_authority_binding_manifest.json"], LAYOUT["authority/c5b_c1_v2_authority_binding_manifest.json"])
    generation = checked_json(authorities["authority/official_generation_manifest.json"], LAYOUT["authority/official_generation_manifest.json"])
    inputs = {**authorities, **{f"{DATA}/{n}": pin(DEV / n, spec["sha256"], spec["bytes"]) for n, spec in generation["dataset_outputs"].items()}}
    for directory, names in ((FREEZE, ("C5B_DEV_EVALUATION_PROTOCOL_FROZEN.md", "protocol_freeze_gate.md")),
                             (GENERATION, ("official_generation_qa.md", "official_generation_gate.md")),
                             (BINDING, ("c5b_c1_v2_authority_binding_report.md",))):
        inputs.update({f"authority/{n}": directory / n for n in names})
    for key in ("c1_owner_scientific_baseline_record", "c1_owner_scientific_baseline_text",
                "official_baseline_transfer_manifest", "owner_referenced_integrity_manifest"):
        spec = bind["authoritative_references"][key]
        original = PureWindowsPath(spec["path"])
        location = downloads.joinpath(*original.relative_to(PureWindowsPath("C:/Users/pc/Downloads")).parts)
        inputs["authority/" + original.name] = pin(location, spec["sha256"], spec["bytes"])
    historical = {
        "historical/c1_colab_ftr_runtime_observed.json": (
            "C3_COLAB_GPU_MIGRATION_REVIEW_20261117_V1/FTR_REFERENCE/runtime_observed.json",
            "e44c40687bf9d698ca0fd731c4fc2c19dace8dbaf40a3f92bcb8fd43d2e0823d"),
        "historical/c1_cpu_fixture_parity_receipt.json": (
            "C1_V2_OFFICIAL_BASELINE_FOR_TIN/evidence/actual_fixture_parity/actual_parity_receipt.json",
            "b4a812d284aa6e09f22b08c5f8ad83349dddf295762fa4fb8b8842cf7295859c"),
    }
    inputs.update({n: pin(downloads / location, expected) for n, (location, expected) in historical.items()})
    inputs.update({name: ROOT / name for name in C5_CODE})
    inputs["README.md"] = RUN / "colab_runtime_preflight_plan.md"
    inputs["protected_runner_contract.md"] = RUN / "protected_runner_contract.md"
    inputs["runtime_reference.json"] = json_bytes({
        "execution_target": "GOOGLE_COLAB_GPU", "status": "PENDING_VERIFICATION", "baseline_id": BASELINE,
        "required_c1_packages": bind["runtime"]["approved_checkpoint_reference_packages"],
        "historical_training_python": bind["runtime"]["training_python"], "historical_ftr_runtime": next(iter(historical)),
        "use_fast": False, "max_length": 128, "dtype": "float32", "autocast": False, "tf32": False, "seed": 42,
        "proposed_batch_size": 8, "proposed_chunk_records": 512, "proposed_deterministic_algorithms": True,
        "proposed_cudnn_deterministic": True, "proposed_cudnn_benchmark": False,
    })
    with zipfile.ZipFile(pin(downloads / ARCHIVES / C3_CODE, C3_CODE_SHA)) as source:
        for name in REUSED:
            raw = source.read("repo/" + name)
            require(raw.decode("utf-8").splitlines() == (ROOT / name).read_text(encoding="utf-8").splitlines(),
                    f"Reviewed C3 source differs from current code: {name}")
            inputs[name] = raw
    return inputs, bind


def spec(source):
    return {"bytes": len(source), "sha256": digest(source)} if isinstance(source, bytes) else {
        "bytes": source.stat().st_size, "sha256": sha256_file(source)}


def write_archive(path, inputs):
    with zipfile.ZipFile(path, "x") as archive:
        for name, source in sorted(inputs.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            info._compresslevel = 6  # ZipInfo per-member level on Python 3.12.
            with archive.open(info, "w") as target:
                if isinstance(source, bytes):
                    target.write(source)
                else:
                    with source.open("rb") as stream:
                        shutil.copyfileobj(stream, target, 1024 * 1024)


def audit_archive(path, entries, extract_to=None):
    with zipfile.ZipFile(path) as archive:
        for info in archive_members(archive, entries):
            expected = entries[info.filename]
            require(info.file_size == expected["bytes"], "Portable ZIP entry size mismatch")
            with archive.open(info) as stream:
                if extract_to is None:
                    require(hashlib.file_digest(stream, "sha256").hexdigest() == expected["sha256"], "Portable ZIP member hash differs")
                else:
                    target = portable(extract_to, info.filename)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as output:
                        shutil.copyfileobj(stream, output, 1024 * 1024)
                    pin(target, expected["sha256"], expected["bytes"])


def build(downloads, output):
    inputs, binding = package_inputs(downloads)
    models_archive = downloads / ARCHIVES / MODELS_ZIP
    verify_c1_archive(models_archive, binding)
    model_reference = {"filename": MODELS_ZIP, "sha256": MODELS_ZIP_SHA, "bytes": models_archive.stat().st_size,
                       "entries": 74, "best_model_components": 23, "relative_root": "C1_V2_ACTUAL_BUNDLE",
                       "weights_in_this_bundle": False}
    manifest = {"schema": "c5b-colab-preparation-bundle-v1", "baseline_id": BASELINE, "status": "PREPARATION_ONLY",
                "authority": LAYOUT, "c3_reviewed_source_archive_sha256": C3_CODE_SHA, "model_archive": model_reference,
                "files": {name: spec(source) for name, source in inputs.items()}}
    inputs["bundle_manifest.json"] = json_bytes(manifest)
    manifest_sha = digest(inputs["bundle_manifest.json"])
    inputs["SHA256SUMS.txt"] = checksum_bytes({**{n: s["sha256"] for n, s in manifest["files"].items()},
                                               "bundle_manifest.json": manifest_sha})
    entries = {**manifest["files"], **{n: spec(inputs[n]) for n in ("bundle_manifest.json", "SHA256SUMS.txt")}}
    require(not output.exists() and output.parent.is_dir(), "Output must be a new archive in an existing directory")
    with tempfile.TemporaryDirectory(prefix="c5b-package-", dir=output.parent) as scratch:
        archive = Path(scratch) / output.name
        write_archive(archive, inputs)
        audit_archive(archive, entries)
        require(not output.exists(), "Archive already published")
        archive.rename(output)
    return {"archive": {"name": output.name, **spec(output)}, "inner_manifest_sha256": manifest_sha,
            "bundle_checksum_inventory_sha256": entries["SHA256SUMS.txt"]["sha256"], "entries": entries,
            "model_archive": model_reference, "packager": {"python": platform.python_version(), "zlib": zlib.ZLIB_RUNTIME_VERSION,
                                                           "source_sha256": sha256_file(__file__)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sys.stdout.buffer.write(json_bytes(build(args.downloads, args.output)))

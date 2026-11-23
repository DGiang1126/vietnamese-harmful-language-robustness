"""CPU and packaged subprocess integration tests. No actual GPU work is run."""
import ast
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import ZipFile

import pytest

from scripts import c5_build_final_colab_training_v3 as build
from src.models import c5_colab_training_io as io, c5_colab_training_v3 as v3, c5_colab_v3_recovery as recovery


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    base = tmp_path_factory.mktemp("v3-kit")
    build.verify()
    with ZipFile(build.OUTPUT / build.BUNDLE) as archive:
        for name in archive.namelist():
            io.safe_relative(base, name)
        archive.extractall(base)
    return base / "KLTN_C5"


def request_for(mode="preflight", strategy="C5_A", owner="Giang"):
    return {"models": list(v3.MODELS), "mode": mode, "strategy": strategy, "owner": owner,
            "run_id": "smoke-v3-cpu-fixture" if mode == "smoke" else "v3-cpu-fixture"}


def test_pinned_kit_contains_no_history_weights_or_checkpoints(kit):
    doc = io.read_json(build.NOTEBOOK)
    code_cells = [c for c in doc["cells"] if c["cell_type"] == "code"]
    assert [c["id"] for c in code_cells] == ["controls", "stage", "dispatch"]
    for cell in code_cells:
        compile("".join(cell["source"]), cell["id"], "exec")
        assert not cell["outputs"] and cell["execution_count"] is None
    controls = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse("".join(code_cells[0]["source"])).body}
    assert controls["MODELS"] == ["phobert", "visobert", "xlm_roberta"] and controls["RUN_MODE"] == "preflight"
    stage = "".join(code_cells[1]["source"])
    assert "sys.path.insert" not in stage and "import src" not in stage and "tempfile.mkdtemp" in stage
    assert all("checkpoints" not in p.parts and p.suffix not in (".bin", ".safetensors", ".pt") for p in kit.rglob("*"))
    old = build.v2.verify()
    m = io.read_json(kit / "configs" / v3.DIST)
    for name, spec in old["files"].items():
        if name.startswith(("datasets/", "configs/")):
            io.check(kit / name, spec["sha256"], spec["bytes"])
    assert all(m["code_files"][k] == v for k, v in old["code_files"].items())
    assert m["v2_pair_qa"] == "PENDING" and m["full_training_authority"] == "PENDING_SEPARATE_OWNER_GO"


@pytest.mark.parametrize("strategy,owner", [("C5_A", "Giang"), ("C5_B", "Tín")])
def test_packaged_sequence_preflights_real_data_and_can_rerun_setup(kit, tmp_path, strategy, owner):
    code = kit / v3.CODE
    request = request_for(strategy=strategy, owner=owner)
    request.update(manifest_sha256=io.sha(kit / "configs" / v3.DIST))
    input_json = tmp_path / "request.json"
    io.write_json(input_json, request)
    # Run the same sealed package in fresh parent+worker interpreters twice.
    for _ in range(2):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "src.models.c5_colab_training_v3",
                               str(kit), str(code), str(input_json)], cwd=code, env={**os.environ, "PYTHONPATH": str(code)},
                              capture_output=True, encoding="utf-8")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        starts = [ln.rsplit(" ", 1)[-1] for ln in proc.stdout.splitlines() if ln.startswith("Starting isolated worker")]
        assert starts == v3.MODELS
    path = kit / "reports/v3_sequences" / strategy / "preflight" / request["run_id"]
    ends = list(path.glob("*/summary_03.json"))
    assert len(ends) == 2
    for saved in ends:
        state = io.read_json(saved)
        assert state["status"] == "SEQUENCE_PREFLIGHT_PASS"
        assert all(r["status"] == "PREFLIGHT_CPU_ONLY_PASS" and r["owner"] == owner and r["train_rows"] == 30060 and r["dev_rows"] == 2672
                   for r in state["models"].values())


def test_full_fail_closed_and_smoke_owner_scope(tmp_path):
    v3.validate(request_for("smoke", "C5_B", "Giang"))
    for strategy, owner in (("C5_A", "Giang"), ("C5_B", "Tín")):
        req = request_for("full", strategy, owner)
        with pytest.raises(ValueError, match="FULL_TRAINING_OWNER_GO_PENDING"):
            v3.execute(tmp_path, tmp_path, req)
        with pytest.raises(ValueError, match="FULL_TRAINING_OWNER_GO_PENDING"):
            v3.model_worker(tmp_path, tmp_path, req, "phobert")
    with pytest.raises(ValueError, match="Owner and strategy"):
        v3.execute(tmp_path, tmp_path, request_for("full", "C5_B", "Giang"))
    with pytest.raises(ValueError, match="accepted sequence"):
        v3.validate({**request_for(), "models": ["xlm_roberta", "phobert", "visobert"]})
    assert not list(tmp_path.iterdir())


def test_distribution_manifest_pin_rejects_tamper(kit):
    request = {**request_for(), "manifest_sha256": "0" * 64}
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        v3.verify_distribution(kit, kit / v3.CODE, request)


def synthetic_checkpoint(folder, step, best, identity):
    checkpoint = folder / f"checkpoint-{step}"
    checkpoint.mkdir(parents=True)
    for name in ("model.safetensors", "config.json", "optimizer.pt", "scheduler.pt", "rng_state.pth", "scaler.pt", "training_args.bin"):
        (checkpoint / name).write_bytes(f"cpu test {step} {name}".encode())
    io.write_json(checkpoint / "trainer_state.json", {"global_step": step, "max_steps": identity["planned_steps"],
                  "epoch": step // identity["steps_per_epoch"], "best_model_checkpoint": str(folder / f"checkpoint-{best}")})
    return checkpoint


def test_interrupted_sequence_resumes_and_skips_completed_model(tmp_path):
    req = request_for("full")  # orchestration only. The worker is a synthetic CPU fixture.
    progress, visits = [], []

    def visit(model):
        identity = {"model": model, "planned_steps": 4, "steps_per_epoch": 2}
        run = tmp_path / model
        local = tmp_path / f"local_{model}"
        drive = run / "checkpoints"
        with recovery.writer(run) as fence:
            done = recovery.verified_result(run, identity, fence=fence)
            if done:
                visits.append((model, "skip"))
                return {"status": "ALREADY_VERIFIED"}
            if model == "visobert" and not drive.exists():
                p = synthetic_checkpoint(local, 2, 2, identity)
                recovery.backup_epoch(p, drive, identity, 2, fence)
                p = synthetic_checkpoint(local, 4, 2, identity)
                recovery.backup_epoch(p, drive, identity, 4, fence)
                newest, = drive.glob("checkpoint-4__*")
                (newest / "optimizer.pt").write_bytes(b"corrupt fixture")
                (drive / "checkpoint-4__partial").mkdir()
                local.rename(tmp_path / "interrupted_local")
                visits.append((model, "interrupted"))
                raise RuntimeError("simulated disconnect")
            if model == "visobert":
                p, step, rejected = recovery.restore_epoch(drive, local, identity)
                assert step == 2 and p == local / "checkpoint-2" and len(rejected) == 2
                assert (p / "optimizer.pt").read_bytes() == b"cpu test 2 optimizer.pt"
                visits.append((model, "resumed_from_2"))
            else:
                visits.append((model, "fresh"))
            evidence = tmp_path / f"result_{model}"
            evidence.mkdir()
            (evidence / "best.json").write_bytes(b"fixture result")
            recovery.commit_result(run, evidence, identity, fence)
        return {"status": "TRAINING_COMPLETE"}

    def save(data):
        progress.append(deepcopy(data))

    with pytest.raises(RuntimeError, match="simulated disconnect"):
        v3.run_sequence(req, visit, save)
    assert progress[-1]["models"]["xlm_roberta"]["status"] == "NOT_RUN"
    first = (tmp_path / "phobert" / recovery.COMPLETE).read_bytes()
    assert v3.run_sequence(req, visit, save)["status"] == "SEQUENCE_TRAINING_COMPLETE"
    assert visits == [("phobert", "fresh"), ("visobert", "interrupted"), ("phobert", "skip"), ("visobert", "resumed_from_2"), ("xlm_roberta", "fresh")]
    assert (tmp_path / "phobert" / recovery.COMPLETE).read_bytes() == first


def test_completed_last_epoch_can_be_recovered_with_previous_best(tmp_path):
    drive, local = tmp_path / "drive", tmp_path / "local"
    identity = {"planned_steps": 4, "steps_per_epoch": 2}
    for step in (2, 4):
        p = synthetic_checkpoint(local, step, 2, identity)
        recovery.backup_epoch(p, drive, identity, step, lambda: None)
    local.rename(tmp_path / "interrupted")
    p, step, rejected = recovery.restore_epoch(drive, local, identity)
    assert step == identity["planned_steps"] and p == local / "checkpoint-4" and not rejected
    assert (local / "checkpoint-2/model.safetensors").is_file()


def test_interrupted_publication_adopts_verified_copy_and_rejects_tamper(tmp_path):
    run, source = tmp_path / "run", tmp_path / "source"
    source.mkdir()
    (source / "best.json").write_bytes(b"fixed")
    identity = {"run_id": "v3-fixture"}
    with recovery.writer(run) as fence:
        result = recovery.commit_result(run, source, identity, fence)
        (run / recovery.COMPLETE).write_bytes(b"{partial")
        assert recovery.verified_result(run, identity, fence=fence) == result
        assert len(list(run.glob("damaged-marker-*.json"))) == 1
        (run / result["publication"] / "best.json").write_bytes(b"modified")
        with pytest.raises(ValueError, match="artifact or checksum changed"):
            recovery.verified_result(run, identity, fence=fence)


def test_live_writer_blocks_and_expired_partial_claim_is_preserved(tmp_path):
    with recovery.writer(tmp_path):
        with pytest.raises(ValueError, match="writer is active"):
            with recovery.writer(tmp_path):
                raise AssertionError("second writer admitted")
    lock = tmp_path / "WRITER_ACTIVE_V3"
    lock.mkdir()
    (lock / "claim.json").write_bytes(b"{interrupted")
    past = time.time() - 2 * recovery.LEASE_SECONDS
    os.utime(lock, (past, past))
    os.utime(lock / "claim.json", (past, past))
    with recovery.writer(tmp_path) as fence:
        fence()
        expired, = (tmp_path / "writer_history").glob("expired-*")
        assert (expired / "claim.json").read_bytes() == b"{interrupted"

"""Runner/shard recovery QA uses synthetic fixtures and mock classifiers only."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import c3_part2_severity_inference as runner
from src.models import c3_part2_shards as shards
from src.models.c3_frozen_inference import InferenceError, verify_checkpoint, sha256_file
from tests.test_c3_part2_authority import approved_inputs


@pytest.fixture
def setup_runner(approved_inputs, tmp_path, monkeypatch):
    fixture = approved_inputs
    state = {"git_head": "f" * 40, "git_branch": "TEST_ONLY_BRANCH", "code_sha256": fixture.code}
    monkeypatch.setattr(runner, "code_state", lambda: state)
    monkeypatch.setattr(runner, "load_official", lambda *args, **kwargs: fixture.benchmark)
    monkeypatch.setattr(runner, "reverify_inputs", lambda bench: bench.verified_files)
    monkeypatch.setattr(runner, "SOURCES_PER_LABEL", 1)
    monkeypatch.setattr(runner, "version", lambda name: "TEST_ONLY")
    monkeypatch.setattr(runner, "configure_runtime", lambda device: {"device": device, "hardware": "TEST_ONLY"})
    fixture.approval["runner_version"] = runner.RUNNER_VERSION
    durable = tmp_path / "TEST_ONLY_DURABLE_OUTPUTS"
    durable.mkdir()
    calls = []

    class TestTokenizer:
        is_fast = False

    class TestClassifier:
        def __init__(self, manifest, model, **kwargs):
            self.model_id = model
            _, proven = verify_checkpoint(manifest, model, kwargs["frozen_root"])
            self.provenance = {**proven, "tokenizer_class": "TestTokenizer", "device": kwargs["device"]}
            self.tokenizer = TestTokenizer()

        def predict(self, texts):
            calls.append((self.model_id, list(texts)))
            return [{"pred_label_id": 0, "logit_0": 1.0, "logit_1": 0.0, "logit_2": 0.0} for text in texts]

    monkeypatch.setattr(runner, "FrozenClassifier", TestClassifier)

    def args(mode="synthetic", name="run", resume=False):
        options = ["--mode", mode, "--benchmark-root", str(tmp_path / "TEST_ONLY_FROZEN_ROOT"),
                   "--output-dir", str(durable / name), "--batch-size", "2", "--durable-root", str(durable)]
        if mode in ("real-smoke", "full"):
            fixture.approval["mode"] = mode
            fixture.save()
            options += ["--c1-authority", str(fixture.path), "--c1-authority-sha256", sha256_file(fixture.path),
                        "--owner-approval", str(fixture.approval_path), "--owner-approval-sha256", sha256_file(fixture.approval_path),
                        "--checkpoint-root", str(fixture.checkpoint_root)]
        if resume:
            options += ["--resume"]
        return runner.parser().parse_args(options)

    return SimpleNamespace(fixture=fixture, args=args, calls=calls, classifier=TestClassifier, state=state)


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_validate_only_does_not_load_models(setup_runner, monkeypatch):
    setup = setup_runner
    monkeypatch.setattr(runner, "FrozenClassifier", lambda *args, **kw: pytest.fail("checkpoint load in validate-only"))
    monkeypatch.setattr(runner, "load_authority", lambda *args, **kw: pytest.fail("authority load in validate-only"))
    args = setup.args("validate-only")
    result = runner.run(args)
    assert result["status"] == "C3_PART2_DATASET_VALIDATED"
    assert result["prediction_count"] == 0 and result["official_metrics"] is False
    assert not (args.output_dir / "shards").exists()


def test_synthetic_complete_contract_and_resume(setup_runner, monkeypatch):
    setup = setup_runner
    monkeypatch.setattr(runner, "FrozenClassifier", lambda *a, **kw: pytest.fail("model load in synthetic"))
    args = setup.args()
    result = runner.run(args)
    assert result["prediction_count"] == 360
    assert result["shard_count"] == 30
    assert (result["result_group_count"], result["macro_f1_observation_count"], result["robustness_drop_count"]) == (30, 120, 90)
    assert result["official_metrics"] is False
    rows = load_rows(args.output_dir / "complete/predictions.jsonl")
    assert set(rows[0]) == {"model_id", "package_id", "record_id", "input_sha256", "pred_label_id", "logit_0", "logit_1", "logit_2"}
    assert all(row["model_id"].startswith("SYNTHETIC_") for row in rows)
    assert (args.output_dir / "complete/synthetic_metrics.json").is_file()
    assert not (args.output_dir / "complete/metrics.json").exists()
    args.resume = True
    assert runner.run(args) == result


def test_smoke_selection_and_mock_real_path(setup_runner):
    setup = setup_runner
    args = setup.args("real-smoke")
    result = runner.run(args)
    assert result["prediction_count"] == 360 and result["official_metrics"] is False
    selection = shards.read_json(args.output_dir / "smoke/selection_manifest.json")
    assert len(selection["records"]) == 120
    assert len({(r["package_id"], r["source_profile_id"]) for r in selection["records"]}) == 30
    assert len(setup.calls) == 30
    assert not any("metrics" in path.name for path in (args.output_dir / "complete").iterdir())
    populations, chosen = runner.smoke_populations(setup.fixture.benchmark)
    shuffled = replace(setup.fixture.benchmark, samples=tuple(reversed(setup.fixture.benchmark.samples)))
    assert runner.smoke_populations(shuffled) == (populations, chosen)


def test_mock_full_calls_scorer_after_all_shards(setup_runner, monkeypatch):
    args = setup_runner.args("full")
    original = runner.score
    calls = []
    def checked(bench, rows, **kwargs):
        assert len(list((args.output_dir / "shards").iterdir())) == 30
        assert len(rows) == 360
        calls.append(True)
        return original(bench, rows, **kwargs)
    monkeypatch.setattr(runner, "score", checked)
    result = runner.run(args)
    assert calls == [True]
    assert result["official_metrics"] is True  # Test-only mocked real path.
    assert (args.output_dir / "complete/metrics.json").is_file()


def test_interruption_restart_skips_verified_completed_shards(setup_runner, monkeypatch):
    setup = setup_runner
    args = setup.args("full")
    calls = []
    interrupt = [True]
    class InterruptedClassifier(setup.classifier):
        def predict(self, texts):
            calls.append(self.model_id)
            if interrupt[0] and len(calls) == 2:
                raise RuntimeError("TEST_ONLY_INTERRUPTION")
            return super().predict(texts)
    monkeypatch.setattr(runner, "FrozenClassifier", InterruptedClassifier)
    with pytest.raises(RuntimeError, match="INTERRUPTION"):
        runner.run(args)
    folders = list((args.output_dir / "shards").iterdir())
    assert len(folders) == 1
    first_bytes = (folders[0] / "predictions.jsonl").read_bytes()
    assert not (args.output_dir / "complete").exists()
    interrupt[0] = False
    args.resume = True
    calls.clear()
    assert runner.run(args)["prediction_count"] == 360
    assert len(calls) == 29
    assert (folders[0] / "predictions.jsonl").read_bytes() == first_bytes
    monkeypatch.setattr(runner, "FrozenClassifier", lambda *a, **kw: pytest.fail("complete resume loaded a model"))
    assert runner.run(args)["prediction_count"] == 360


@pytest.mark.parametrize("mode", ["real-smoke", "full"])
def test_missing_authority_never_reaches_classifier(setup_runner, monkeypatch, mode):
    args = setup_runner.args(mode)
    args.c1_authority = None
    monkeypatch.setattr(runner, "FrozenClassifier", lambda *a, **kw: pytest.fail("unapproved real load"))
    with pytest.raises(InferenceError, match="required"):
        runner.run(args)
    assert not args.output_dir.exists()


def test_smoke_approval_cannot_run_full(setup_runner):
    args = setup_runner.args("real-smoke")
    args.mode = "full"
    with pytest.raises(InferenceError, match="approval for full"):
        runner.run(args)


@pytest.mark.parametrize("problem", ["logits", "label", "missing", "argmax", "tokenizer"])
def test_mock_classifier_failure_publishes_no_completed_shards(setup_runner, monkeypatch, problem):
    setup = setup_runner
    class BrokenClassifier(setup.classifier):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if problem == "tokenizer":
                self.tokenizer.is_fast = True
        def predict(self, texts):
            values = super().predict(texts)
            if problem == "logits":
                values[0]["logit_0"] = float("nan")
            elif problem == "label":
                values[0]["pred_label_id"] = True
            elif problem == "missing":
                values.pop()
            else:
                values[0]["pred_label_id"] = 2
            return values
    monkeypatch.setattr(runner, "FrozenClassifier", BrokenClassifier)
    args = setup.args("full")
    with pytest.raises(ValueError):
        runner.run(args)
    assert not (args.output_dir / "complete").exists()
    assert not (args.output_dir / "shards").exists()


@pytest.mark.parametrize("problem", ["corrupt", "incomplete", "missing_record", "duplicate_record", "model", "benchmark", "provenance"])
def test_corrupted_completed_shard_refused_during_resume(setup_runner, problem):
    args = setup_runner.args()
    runner.run(args)
    folder = next((args.output_dir / "shards").iterdir())
    path = folder / "predictions.jsonl"
    receipt_path = folder / "completion_receipt.json"
    receipt = shards.read_json(receipt_path)
    if problem == "incomplete":
        receipt_path.unlink()
    elif problem == "corrupt":
        path.write_bytes(path.read_bytes() + b"tampered")
    elif problem == "model":
        receipt["model_id"] = "OTHER_MODEL"
    elif problem == "benchmark":
        receipt["benchmark_sha256"] = "0" * 64
    elif problem == "provenance":
        receipt["model_provenance"]["verified_contract"] = {}
    else:
        rows = load_rows(path)
        if problem == "missing_record":
            rows.pop()
        else:
            rows[-1] = rows[0]
        payload = b"".join((json.dumps(row) + "\n").encode() for row in rows)
        path.write_bytes(payload)
        receipt["predictions_sha256"] = hashlib.sha256(payload).hexdigest()
    if problem != "incomplete":
        receipt_path.write_bytes(shards.json_bytes(receipt))
    args.resume = True
    with pytest.raises(ValueError):
        runner.run(args)


def test_resume_changed_valid_owner_approval_refused(setup_runner):
    setup = setup_runner
    args = setup.args("full")
    runner.run(args)
    setup.fixture.approval["test_only_note"] = "new separately pinned approval"
    setup.fixture.save()
    args.owner_approval_sha256 = sha256_file(setup.fixture.approval_path)
    args.resume = True
    with pytest.raises(InferenceError, match="changed authority"):
        runner.run(args)


def test_synthetic_cannot_be_marked_official(setup_runner):
    args = setup_runner.args()
    runner.run(args)
    path = args.output_dir / "complete/run_manifest.json"
    manifest = shards.read_json(path)
    manifest["official_metrics"] = True
    path.write_bytes(shards.json_bytes(manifest))
    args.resume = True
    with pytest.raises(InferenceError, match="completion receipt"):
        runner.run(args)


def test_changed_merged_output_refused(setup_runner):
    args = setup_runner.args()
    runner.run(args)
    (args.output_dir / "complete/synthetic_metrics.json").write_text("{}", encoding="utf-8")
    args.resume = True
    with pytest.raises(InferenceError, match="merged output"):
        runner.run(args)


def test_staging_interruption_is_uncommitted_and_retryable(setup_runner, monkeypatch, tmp_path):
    setup = setup_runner
    args = setup.args()
    runner.run(args)
    context = shards.read_json(args.output_dir / "context/run_context.json")
    model = context["model_ids"][0]
    condition, samples = next(iter(setup.fixture.benchmark.by_condition.items()))
    rows = runner.synthetic_rows(samples, model)
    destination = tmp_path / "TEST_ONLY_INTERRUPTED_PUBLICATION"
    destination.mkdir()
    original = shards.write_bytes
    def interrupted(path, payload):
        if path.name == "completion_receipt.json":
            raise RuntimeError("TEST_ONLY_WRITE_INTERRUPTION")
        original(path, payload)
    monkeypatch.setattr(shards, "write_bytes", interrupted)
    provenance = {"verified_contract": context["model_contracts"][model], "observed": context["model_contracts"][model]}
    with pytest.raises(RuntimeError, match="WRITE_INTERRUPTION"):
        shards.write_shard(destination, context, model, condition, samples, rows, provenance)
    assert shards.read_shard(destination, context, model, condition, samples) is None
    assert list((destination / ".staging").iterdir())
    monkeypatch.setattr(shards, "write_bytes", original)
    shards.write_shard(destination, context, model, condition, samples, rows, provenance)
    assert shards.read_shard(destination, context, model, condition, samples)[0] == rows


def test_os_writer_lock_released_after_exception(tmp_path):
    with pytest.raises(RuntimeError, match="interruption"):
        with shards.writer_lock(tmp_path):
            with pytest.raises(RuntimeError, match="active writer"):
                with shards.writer_lock(tmp_path):
                    pass
            raise RuntimeError("interruption")
    with shards.writer_lock(tmp_path):
        pass


def test_unavailable_gpu_and_cuda_configuration(monkeypatch):
    torch = SimpleNamespace(use_deterministic_algorithms=lambda value: None,
                            backends=SimpleNamespace(cudnn=SimpleNamespace(benchmark=True)),
                            cuda=SimpleNamespace(is_available=lambda: False, device_count=lambda: 0))
    monkeypatch.setitem(sys.modules, "torch", torch)
    with pytest.raises(InferenceError, match="Unavailable GPU"):
        runner.configure_runtime("cuda:0")


def test_ephemeral_content_is_not_declared_durable(monkeypatch):
    class ColabPath(PurePosixPath):
        def resolve(self):
            return self
        def is_dir(self):
            return True
    monkeypatch.setattr(runner, "Path", ColabPath)
    content = ColabPath("/content")
    with pytest.raises(InferenceError, match="Ephemeral /content"):
        runner.storage_contract(SimpleNamespace(mode="full", durable_root=content), content / "run")


def test_no_resume_append_or_unexpected_shards(setup_runner):
    args = setup_runner.args()
    runner.run(args)
    with pytest.raises(InferenceError, match="requires --resume"):
        runner.run(args)
    (args.output_dir / "shards/unknown-model-condition").mkdir()
    args.resume = True
    with pytest.raises(InferenceError, match="Unexpected model/condition"):
        runner.run(args)


def test_hard_process_exit_and_cold_restart(tmp_path):
    program = '''
import os,sys
from pathlib import Path
from scripts import c3_part2_severity_inference as runner
from tests.test_c3_part2_authority import CONDITIONS
from tests.test_c3_part2_metrics import make_benchmark
benchmark=make_benchmark(conditions=CONDITIONS)
runner.load_official=lambda *args,**kwargs:benchmark
runner.reverify_inputs=lambda bench:bench.verified_files
runner.SOURCES_PER_LABEL=1
output=Path(sys.argv[1])
options=['--mode','synthetic','--benchmark-root',str(output.parent/'FROZEN'), '--output-dir',str(output)]
if sys.argv[2]=='crash':
 original=runner.write_shard
 def crash(*args,**kwargs):
  original(*args,**kwargs)
  os._exit(73)
 runner.write_shard=crash
else:
 options.append('--resume')
raise SystemExit(runner.main(options))
'''
    output = tmp_path / "TEST_ONLY_COLD_RESTART"
    crashed = subprocess.run([sys.executable, "-B", "-c", program, str(output), "crash"],
                             capture_output=True, text=True, timeout=60)
    assert crashed.returncode == 73, crashed.stderr
    first = next((output / "shards").iterdir()) / "predictions.jsonl"
    before = first.read_bytes()
    restarted = subprocess.run([sys.executable, "-B", "-c", program, str(output), "resume"],
                               capture_output=True, text=True, timeout=60)
    assert restarted.returncode == 0, restarted.stderr
    assert len(list((output / "shards").iterdir())) == 30
    assert first.read_bytes() == before
    assert shards.read_json(output / "complete/run_manifest.json")["prediction_count"] == 360


def test_publication_cannot_escape_run_storage(tmp_path):
    output = tmp_path / "run"
    output.mkdir()
    with pytest.raises(InferenceError, match="escapes"):
        shards.publish_directory(output, tmp_path / "outside", {"test.json": b"{}"})
    assert not (tmp_path / "outside").exists()

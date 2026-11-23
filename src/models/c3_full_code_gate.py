"""Full-specific, non-inference authority checks.

ENGINEERING BLOCKED: no production child is launched. Existing-file Win32 locks
do not prove namespace exclusion. This module cannot waive that missing backend.
Synthetic lifecycle probes are separate from production execution.
"""
import ast
from contextlib import contextmanager
import ctypes
from datetime import datetime, timezone
import hashlib
import importlib.abc
from importlib.metadata import version
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import time

SCHEMA = "c3-complete-code-full-launch-v1"
BOOTSTRAP_SCHEMA = "c3-full-bootstrap-v1"
PERMIT_SCHEMA = "c3-full-execution-permit-v1"
AUDIT_SCHEMA = "c3-part1-full-independent-acceptance-v1"
BASELINE = "C1_V2_20261115_234902_a582dece"
RUN = "C1_OPTUNA_V2_20261115_234902_a582dece"
ENTRIES = {"part1": "scripts/c3_part1_v2_inference.py", "part2": "scripts/c3_part2_severity_inference.py"}
GATE_FILES = ("scripts/c3_verified_full_launch.py", "src/models/c3_full_code_gate.py")
POPULATIONS = {"part1": {"inputs_per_model": 12304, "models": 3, "predictions": 36912, "tracks": 8},
               "part2": {"inputs_per_model": 18000, "models": 3, "predictions": 54000, "conditions": 10, "shards": 30}}
PROFILE = {"device": "cpu", "batch_size": 8, "seed": 42, "deterministic_algorithms": True,
           "dtype": "float32", "autocast": False, "use_fast": False, "max_length": 128,
           "external_segmentation": "NONE", "external_normalization": "NONE", "sequential_models": True}
CORE_EXECUTION = {k: PROFILE[k] for k in ("device", "batch_size", "seed", "deterministic_algorithms")}
RUNTIME = {"torch": "2.14.1+cu130", "transformers": "4.53.3", "tokenizers": "0.21.2",
           "sentencepiece": "0.2.1", "protobuf": "5.29.5", "safetensors": "0.6.2", "numpy": "2.2.6"}
EXECUTION_BLOCKERS = (
    "NO_VERIFIED_LIFETIME_NAMESPACE_EXCLUSION_BACKEND",
    "NO_REVIEWED_PRODUCTION_CHILD_MONITOR_AND_DURABLE_ATTEMPT_CONSUMPTION",
)


class FullGateError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise FullGateError(message)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def checked_pin(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "Missing independent SHA-256")
    return value


def safe_path(value):
    require(isinstance(value, (str, Path)), "Invalid path")
    path = Path(value)
    require(path.is_absolute() and ".." not in path.parts, "Absolute non-traversing path required")
    for p in [path, *path.parents]:
        require(not p.is_symlink() and not (hasattr(p, "is_junction") and p.is_junction()), "Reparse path forbidden")
        if os.name == "nt" and p.exists():
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(p))
            require(attrs != -1 and not attrs & 0x400, "Reparse/unknown file attributes forbidden")
    return path.resolve()


def relative_path(root, name):
    require(isinstance(name, str), "Invalid relative code path")
    rel = PurePosixPath(name)
    require(not rel.is_absolute() and "\\" not in name and ":" not in name
            and all(p not in ("", ".", "..") for p in name.split("/")), "Unsafe relative code path")
    path = safe_path(Path(root) / name)
    require(path.is_relative_to(root), "Escaping repository path")
    return path


def strict_json(path):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, "Duplicate JSON key")
            result[k] = v
        return result
    def bad(value):
        raise FullGateError("Nonfinite JSON constant: " + value)
    value = json.loads(Path(path).read_bytes(), object_pairs_hook=pairs, parse_constant=bad)
    require(isinstance(value, dict), "JSON object required")
    return value


def pinned_json(path, pin):
    path = safe_path(path)
    require(path.is_file() and sha256(path) == checked_pin(pin), "Pinned document mismatch: " + str(path))
    return strict_json(path)


def approved(document, schema):
    require(document.get("schema_version") == schema and document.get("owner") == "Giang"
            and document.get("decision") == "APPROVED", "Separate APPROVED Full document required; DRAFT/Smoke rejected")


def executable_inventory(root, part):
    """Conservative AST closure, including every function-local/full/resume import.

    Common gate validation imports both parts, so closures may overlap beyond the
    runner-specific set. No smoke count or HEAD-only inventory is substituted.
    """
    root = safe_path(root)
    require(part in ENTRIES, "Unknown Full part")
    pending = [ENTRIES[part], *GATE_FILES]
    seen, absent, external = set(), set(), set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        path = relative_path(root, name)
        require(path.is_file(), "Missing executable dependency: " + name)
        seen.add(name)
        for parent in Path(name).parents:
            if parent == Path("."):
                continue
            init = (parent / "__init__.py").as_posix()
            if (root / init).is_file():
                pending.append(init)
            else:
                require(not (root / init).exists(), "Invalid namespace initializer")
                absent.add(init)
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                direct = node.func.id if isinstance(node.func, ast.Name) else ""
                attribute = node.func.attr if isinstance(node.func, ast.Attribute) else ""
                require(direct not in ("__import__", "import_module", "exec", "eval", "spec_from_file_location")
                        and attribute not in ("import_module", "spec_from_file_location"),
                        "Unsupported dynamic repository execution/import: " + name)
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                require(node.level == 0, "Relative import needs separate review")
                if node.module:
                    names = [node.module]
                    if node.module.startswith(("src", "scripts")):
                        names += [node.module + "." + a.name for a in node.names
                                  if (root / (node.module + "." + a.name).replace(".", "/")).with_suffix(".py").is_file()]
            for module in names:
                if module == "src" or module == "scripts" or module.startswith(("src.", "scripts.")):
                    target = module.replace(".", "/")
                    # A module and a package at the same import identity is ambiguous.
                    require(not ((root / (target + ".py")).exists() and (root / target).exists()), "Ambiguous module/package")
                    if (root / (target + ".py")).is_file():
                        pending.append(target + ".py")
                    elif (root / target / "__init__.py").is_file():
                        pending.append(target + "/__init__.py")
                    else:
                        require((root / target).is_dir(), "Missing local import: " + module)
                    for parent in [Path(target), *Path(target).parents]:
                        if parent == Path("."):
                            continue
                        for candidate in (parent.as_posix() + ".py", parent.as_posix() + ".pyc"):
                            if candidate not in seen and not (root / candidate).is_file():
                                require(not (root / candidate).exists(), "Invalid import namespace path")
                                absent.add(candidate)
                else:
                    external.add(module.split(".")[0])
    absent -= seen
    for module in external - {"__future__"}:
        for parent in (Path("."), Path("scripts")):
            for suffix in (module, module + ".py", module + ".pyc"):
                name = (parent / suffix).as_posix()
                require(not (root / name).exists(), "External import-shadow injection: " + name)
                absent.add(name)
    return {"code_sha256": {n: sha256(relative_path(root, n)) for n in sorted(seen)}, "absent_paths": sorted(absent)}


def verify_runtime(document):
    require(os.name == "nt" and platform.system() == "Windows", "Windows CPU only")
    require(platform.python_version() == document["python_version"] == "3.13.16", "Wrong Python version")
    require(safe_path(sys.executable) == safe_path(document["python_executable"]), "Wrong interpreter")
    require(document["runtime_packages"] == RUNTIME and {n: version(n) for n in RUNTIME} == RUNTIME, "Wrong runtime packages")
    files = document.get("runtime_files")
    require(isinstance(files, dict) and str(safe_path(sys.executable)) in files and len(files) >= 4, "Explicit interpreter/runtime fingerprints required")
    for p, h in files.items():
        require(sha256(safe_path(p)) == checked_pin(h), "Runtime file changed")


def resource_snapshot(durable_root):
    require(os.name == "nt", "Windows resource probe required")
    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    *[(n, ctypes.c_ulonglong) for n in ("total", "available", "commit_total", "commit_available", "virtual", "virtual_available", "extended")]]
    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    require(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)), "Resource probe failed")
    return {"physical_available_bytes": memory.available, "available_commit_bytes": memory.commit_available,
            "disk_free_bytes": shutil.disk_usage(durable_root).free, "observed_utc": datetime.now(timezone.utc).isoformat()}


def validate_resource_policy(policy, observed):
    require(isinstance(policy, dict) and set(policy) == {"minimum_physical_bytes", "minimum_commit_bytes", "minimum_disk_bytes", "sampling_seconds"}, "Explicit reviewed resource policy required")
    require(all(type(v) is int and v > 0 for v in policy.values()), "Invalid resource policy")
    require(policy["sampling_seconds"] <= 60, "Resource sampling interval exceeds reviewed gate limit")
    for p, k in [("minimum_physical_bytes", "physical_available_bytes"), ("minimum_commit_bytes", "available_commit_bytes"), ("minimum_disk_bytes", "disk_free_bytes")]:
        require(observed[k] >= policy[p], "Resource-policy violation: " + p)


def referenced(base, ref, independent_pin=None):
    require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "Invalid reference")
    pin = checked_pin(ref["sha256"])
    require(independent_pin is None or pin == checked_pin(independent_pin), "Independent reference pin mismatch")
    path = Path(ref["path"])
    path = safe_path(path if path.is_absolute() else base / path)
    return path, pinned_json(path, pin)


def original_code(root, runner):
    tree = ast.parse((root / runner).read_text(encoding="utf-8-sig"))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in ("CODE", "RUNNER_VERSION"):
                    values[target.id] = ast.literal_eval(node.value)
    require(set(values) == {"CODE", "RUNNER_VERSION"}, "Original runner constants absent")
    return values["RUNNER_VERSION"], {n: sha256(relative_path(root, n)) for n in values["CODE"]}


@contextmanager
def no_model_execution():
    """Check-only cannot import ML libraries, instantiate models or score data."""
    require(not any(n in sys.modules for n in ("torch", "transformers")), "Model library already imported in check-only process")
    class NoML(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            require(fullname.split(".")[0] not in ("torch", "transformers"), "ML import forbidden in check-only")
            return None
    def monitor(frame, event, arg):
        if event != "call":
            return
        name = frame.f_code.co_name
        module = frame.f_globals.get("__name__", "")
        if module.startswith(("src.", "scripts.", "torch", "transformers")):
            require(name not in ("score", "predict", "forward", "from_pretrained", "classifier_predictions", "configure_runtime", "_produce_shards", "run", "main"),
                    "Model/metrics execution forbidden in check-only")
        if name == "__init__":
            require(type(frame.f_locals.get("self")).__name__ not in ("FrozenClassifier", "SentencePieceProcessor", "PhobertTokenizer", "XLMRobertaTokenizer"),
                    "Model/tokenizer construction forbidden in check-only")
    blocker = NoML()
    previous = sys.getprofile()
    sys.meta_path.insert(0, blocker)
    sys.setprofile(monitor)
    try:
        yield
    finally:
        sys.setprofile(previous)
        sys.meta_path.remove(blocker)


def validate_production(root, document, authority_path, c1_pin, mode_path, owner_pin):
    """Original read-only production contracts, with no classifier construction."""
    from src.data import c3_part1_v2_frozen as f1
    from src.data import c3_part2_frozen as f2
    from src.models import c3_part1_v2_authority as a1
    from src.models import c3_part2_authority as a2
    from src.models import c3_part2_shards as shards
    part = document["part"]
    checkpoint = Path(document["checkpoint_root"])
    if part == "part1":
        benchmark = f1.load_official(Path(document["benchmark_root"]))
        require(len(benchmark.samples) == 12304 and len({s.row["track_id"] for s in benchmark.samples}) == 8, "Wrong Part1 frozen population")
        authority = a1.load_authority(authority_path, c1_pin, "full", checkpoint)
        files = {str(p): h for p, h in authority[1].items()}
        files.update({str(benchmark.root / n): h for n, h in benchmark.hashes.items()})
        return {"protected_files": files, "expected_context": None, "benchmark": benchmark}
    benchmark = f2.load_official(Path(document["benchmark_root"]), evidence_root=Path(document["evidence_root"]))
    require(len(benchmark.samples) == 18000 and len(benchmark.by_condition) == 10
            and all(len(s) == 1800 for s in benchmark.by_condition.values()), "Wrong Part2 frozen population")
    runner_version, code = original_code(root, ENTRIES[part])
    authority = a2.load_authority(authority_path, c1_pin, mode_path, owner_pin, mode="full", benchmark=benchmark,
        execution=CORE_EXECUTION, git_head=document["git_head"], code_sha256=code,
        runner_version=runner_version, checkpoint_root=checkpoint)
    # This is the original deterministic context formula, without calling the
    # runner's configure_runtime (which imports Torch). Hardware is a required
    # reviewed context expectation, not an observed Torch/peak-memory probe.
    contracts = {}
    for model, proven in authority.models.items():
        spec = authority.document["models"][model]
        contracts[model] = {"checkpoint_manifest_sha256": authority.files[authority.checkpoint_manifest],
            "component_hashes": proven["component_hashes"], "tokenizer_class": spec["tokenizer_class"],
            "use_fast": spec["use_fast"], "input_contract": spec["input_contract"], "max_length": spec["max_length"]}
        for name in ("snapshot_schema", "tokenizer_contract", "tokenizer_dependencies", "evidence_sha256", "inference_contract"):
            contracts[model][name] = proven[name]
    context = {"runner_version": runner_version, "mode": "full", "git_head": document["git_head"], "code_sha256": code,
        "benchmark_packages": a2.benchmark_pins(benchmark),
        "input_files_sha256": {v.path.parent.name + "/" + v.path.name: v.sha256 for v in benchmark.verified_files},
        "model_ids": ["PhoBERT", "ViSoBERT", "XLM-R"], "model_contracts": contracts, "prediction_origin": "FROZEN_C1_V2",
        "authority_sha256": c1_pin, "owner_approval_sha256": owner_pin,
        "checkpoint_manifest_sha256": authority.files[authority.checkpoint_manifest], "baseline_id": BASELINE,
        "runtime_packages": a2.runtime_versions(), "python": platform.python_version(), "hardware": document["expected_hardware"],
        "execution": CORE_EXECUTION, "storage": {"durable_root_declared": True, "recovery_scope": "DECLARED_PERSISTENT_STORAGE",
            "storage_verification": "Caller declares durability; filesystem must support locks, fsync and atomic rename"},
        "smoke_selection_sha256": shards.fingerprint([])}
    files = {str(p): h for p, h in authority.files.items()}
    files.update({str(v.path): v.sha256 for v in benchmark.verified_files})
    return {"protected_files": files, "expected_context": context, "benchmark": benchmark}


def validate_resume(output, expected_context, benchmark):
    from src.models import c3_part2_shards as shards
    require(output.is_dir() and expected_context is not None, "Missing resume context")
    for item in output.rglob("*"):
        safe_path(item)
    allowed = {".writer.lock", ".staging", "context", "shards", "complete"}
    require(set(p.name for p in output.iterdir()) <= allowed, "Unexpected Full resume artifact")
    require({p.name for p in (output / "context").iterdir()} == {"run_context.json"}, "Incomplete resume context")
    actual = strict_json(output / "context/run_context.json")
    require(canonical(actual) == canonical(expected_context), "Changed Full resume context")
    expected = {shards.shard_name(m, c) for m in actual["model_ids"] for c in benchmark.by_condition}
    directory = output / "shards"
    present = {p.name for p in directory.iterdir()} if directory.exists() else set()
    require(present <= expected, "Unknown completed shard")
    for model in actual["model_ids"]:
        for condition, samples in benchmark.by_condition.items():
            if shards.shard_name(model, condition) in present:
                require(shards.read_shard(output, actual, model, condition, samples) is not None, "Incomplete completed shard")
    complete = output / "complete"
    if complete.exists():
        require(present == expected, "Completion with missing shards")
        manifest = strict_json(complete / "run_manifest.json")
        require(manifest.get("status") == "C3_PART2_OFFICIAL_FULL_INFERENCE_PASS" and manifest.get("official_metrics") is True
                and manifest.get("prediction_count") == 54000 and manifest.get("context_sha256") == shards.fingerprint(actual), "Invalid Full completion")
        require(set(p.name for p in complete.iterdir()) == {"predictions.jsonl", "metrics.json", "run_manifest.json"}, "Incomplete final artifacts")
        require(set(manifest.get("output_sha256", {})) == {"predictions.jsonl", "metrics.json"}, "Missing completion hashes")
        for n, pin in manifest["output_sha256"].items():
            require(sha256(complete / n) == checked_pin(pin), "Corrupt completed output")
        merged, _ = shards.merge_shards(output, actual, benchmark.by_condition)
        rows = [json.loads(line) for line in (complete / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
        require(rows == merged and len(rows) == 54000, "Corrupt final merged coverage")
    return {"completed_shards_checked": len(present), "context_sha256": shards.fingerprint(actual)}


def verify_launch(root, path, pin, c1_pin, bootstrap_path, bootstrap_pin, owner_pin=None, *, resume=False):
    root, path = safe_path(root), safe_path(path)
    checked_pin(c1_pin)
    document = pinned_json(path, pin)
    approved(document, SCHEMA)
    part = document.get("part")
    require(part in ENTRIES and document.get("mode") == "full", "Full mode/part required")
    require(document.get("baseline_id") == BASELINE and document.get("run_id") == RUN, "Wrong frozen baseline")
    require(canonical(document.get("execution")) == canonical(PROFILE), "Wrong Full execution profile")
    require(canonical(document.get("population")) == canonical(POPULATIONS[part]), "Wrong Full population")
    require(safe_path(document["repository"]) == root, "Wrong approved repository")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    require(head == document["git_head"], "Git HEAD mismatch")
    inventory = executable_inventory(root, part)
    require(inventory == {k: document.get(k) for k in inventory}, "Complete Full closure/absent paths mismatch")
    bootstrap = pinned_json(bootstrap_path, bootstrap_pin)
    approved(bootstrap, BOOTSTRAP_SCHEMA)
    require(bootstrap.get("part") == part and safe_path(bootstrap["repository"]) == root
            and all(bootstrap.get(k) == inventory[k] for k in inventory), "Bootstrap trust/code mismatch")
    require(document["bootstrap"]["sha256"] == bootstrap_pin and safe_path(document["bootstrap"]["path"]) == safe_path(bootstrap_path), "Independent bootstrap pin mismatch")
    verify_runtime(document)
    c1_path, c1 = referenced(path.parent, document["c1_authority"], c1_pin)
    approved(c1, "c3-part1-v2-c1-authority-v1" if part == "part1" else "c3-part2-c1-authority-v1")
    require(c1.get("baseline_id") == BASELINE and c1.get("run_id") == RUN, "Wrong Full C1 baseline")
    mode_path = None
    if part == "part1":
        require(c1.get("approved_modes") == ["full"] and owner_pin is None and not resume, "Part1 Full-only fresh attempt required; no resume")
    else:
        checked_pin(owner_pin)
        mode_path, mode = referenced(path.parent, document["owner_approval"], owner_pin)
        approved(mode, "c3-part2-owner-approval-v1")
        require(mode.get("mode") == "full" and mode.get("c1_authority_sha256") == c1_pin, "Separate Full mode approval required")
        _, shared = referenced(c1_path.parent, c1["part1_c1_authority"])
        approved(shared, "c3-part1-v2-c1-authority-v1")
        require(shared.get("approved_modes") == ["full"], "New Full F1 shared authority required")
    durable, output = safe_path(document["durable_root"]), safe_path(document["output_dir"])
    require(durable.is_dir() and output != durable and output.is_relative_to(durable), "Output outside approved durable root")
    for protected in (root, safe_path(document["checkpoint_root"]), safe_path(document["benchmark_root"])):
        require(not output.is_relative_to(protected) and not protected.is_relative_to(output), "Output overlaps protected root")
    require((resume and part == "part2" and output.is_dir()) or (not resume and not output.exists()), "Wrong fresh/resume output state")
    argv = [str(root / ENTRIES[part]), "--mode", "full", "--benchmark-dir" if part == "part1" else "--benchmark-root",
        document["benchmark_root"], "--output-dir", document["output_dir"], "--c1-authority", str(c1_path), "--c1-authority-sha256", c1_pin,
        "--checkpoint-root", document["checkpoint_root"], "--device", "cpu", "--batch-size", "8"]
    if part == "part2":
        evidence = safe_path(document["evidence_root"])
        require(not output.is_relative_to(evidence) and not evidence.is_relative_to(output), "Output overlaps evidence root")
        argv += ["--evidence-root", document["evidence_root"], "--durable-root", document["durable_root"],
                 "--owner-approval", str(mode_path), "--owner-approval-sha256", owner_pin]
        require(document.get("resume_runner_argv") == argv + ["--resume"], "Unapproved resume arguments")
    require(document["runner_argv"] == argv, "Arbitrary/changed runner arguments")
    observed = resource_snapshot(durable)
    validate_resource_policy(document["resource_policy"], observed)
    with no_model_execution():
        production = validate_production(root, document, c1_path, c1_pin, mode_path, owner_pin)
        recovery = validate_resume(output, production["expected_context"], production["benchmark"]) if resume else None
    return {"document": document, "launch_path": str(path), "launch_sha256": pin, "c1_sha256": c1_pin,
        "mode_sha256": owner_pin, "bootstrap_sha256": bootstrap_pin, "inventory": inventory,
        "runner_argv": argv + (["--resume"] if resume else []), "resume": resume,
        "resource_observation": observed, "production": production, "recovery": recovery}


def verify_permit(checked, path, pin, audit_path=None, audit_pin=None):
    require(path and pin, "Separate Full execution permit required")
    permit = pinned_json(path, pin)
    approved(permit, PERMIT_SCHEMA)
    doc = checked["document"]
    require(permit.get("scope") == "C3_FULL_EXECUTION" and permit.get("part") == doc["part"]
            and permit.get("launch_sha256") == checked["launch_sha256"]
            and permit.get("bootstrap_sha256") == checked["bootstrap_sha256"]
            and permit.get("c1_authority_sha256") == checked["c1_sha256"]
            and permit.get("owner_approval_sha256") == checked["mode_sha256"]
            and permit.get("code_sha256") == checked["inventory"]["code_sha256"]
            and permit.get("output_dir") == doc["output_dir"]
            and canonical(permit.get("execution")) == canonical(PROFILE), "Permit identity/content mismatch")
    require(type(permit.get("attempt_number")) is int and permit["attempt_number"] > 0
            and isinstance(permit.get("attempt_id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", permit["attempt_id"]), "Invalid attempt identity")
    require(permit.get("invocation") == ("resume" if checked["resume"] else "initial"), "Separate resume authorization required")
    now = datetime.now(timezone.utc)
    start, end = (datetime.fromisoformat(permit[k]) for k in ("not_before_utc", "expires_utc"))
    require(start.tzinfo is not None and end.tzinfo is not None and start <= now < end, "Expired/not-active execution permit")
    if doc["part"] == "part1":
        require(not checked["resume"] and permit.get("fresh_attempt") is True, "Part1 retry requires new fresh attempt")
        if permit["attempt_number"] > 1:
            require(permit.get("separate_retry_authorization") is True and bool(permit.get("supersedes_attempt_id")), "Part1 retry not authorized")
    else:
        require(audit_path and audit_pin, "Independent Part1 Full acceptance/stage clearance required")
        audit = pinned_json(audit_path, audit_pin)
        require(audit.get("schema_version") == AUDIT_SCHEMA and audit.get("decision") == "ACCEPTED"
                and audit.get("independent_review") is True and audit.get("baseline_id") == BASELINE
                and audit.get("prediction_count") == 36912 and permit.get("part1_audit_sha256") == audit_pin
                and permit.get("part2_stage_clearance") is True, "Part1 audit or Part2 stage clearance invalid")
        artifacts = audit.get("artifacts", {})
        require(set(artifacts) == {"predictions.jsonl", "metrics.json", "run_manifest.json", "execution_receipt"}, "Part1 audit artifact pins required")
        for ref in artifacts.values():
            p = safe_path(ref["path"])
            require(sha256(p) == checked_pin(ref["sha256"]), "Part1 accepted evidence changed")
    return permit


@contextmanager
def windows_read_locks(paths):
    """Existing-file protection ONLY; does not prevent new namespace children."""
    require(os.name == "nt", "Windows lock backend required")
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handles = []
    try:
        for path in sorted(set(map(str, paths))):
            handle = create(str(safe_path(path)), 0x80000000, 1, None, 3, 0x80, None)
            require(handle != ctypes.c_void_p(-1).value, "Cannot acquire deny-write/delete source lock")
            handles.append(handle)
        yield
    finally:
        for handle in reversed(handles):
            kernel.CloseHandle(handle)


@contextmanager
def single_executor(lock_path):
    """Actual Win32 exclusive file handle; only an external audit lock may be created."""
    require(os.name == "nt", "Windows executor lock required")
    from ctypes import wintypes
    p = safe_path(lock_path)
    require(p.parent.is_dir(), "Executor lock parent missing")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = create(str(p), 0xC0000000, 0, None, 4, 0x80, None)
    require(handle != ctypes.c_void_p(-1).value, "Duplicate executor or lock failure")
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


def synthetic_child_observation(directory, *, exit_code=0):
    """Restricted TEST_ONLY lifecycle probe; cannot accept a runner/command/model."""
    require(exit_code in (0, 7) and type(exit_code) is int, "TEST_ONLY exit code must be0 or7")
    directory = safe_path(directory)
    require(not directory.exists(), "Fresh TEST_ONLY observation directory required")
    directory.mkdir()
    start = datetime.now(timezone.utc).isoformat()
    before = resource_snapshot(directory)
    command = [sys.executable, "-I", "-B", "-c", "import sys; print('TEST_ONLY_FULL_GATE_CHILD'); sys.exit(" + str(exit_code) + ")"]
    with (directory / "stdout.log").open("xb") as stdout, (directory / "stderr.log").open("xb") as stderr:
        child = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, check=False)
    result = {"scope": "TEST_ONLY_NO_MODEL_NO_RUNNER", "argv": command, "exit_code": child.returncode,
        "started_utc": start, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "resources": [before, resource_snapshot(directory)], "production_execution": False}
    (directory / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def launch(root, path, pin, c1_pin, bootstrap_path, bootstrap_pin, owner_pin=None, *, resume=False,
           request_execution=False, permit_path=None, permit_pin=None, audit_path=None, audit_pin=None):
    checked = verify_launch(root, path, pin, c1_pin, bootstrap_path, bootstrap_pin, owner_pin, resume=resume)
    if request_execution:
        verify_permit(checked, permit_path, permit_pin, audit_path, audit_pin)
        # Unconditional hard stop, not a document-controlled toggle or test flag.
        # NO production subprocess API is reachable from this function.
        raise FullGateError("C3_FULL_GATE_ENGINEERING_BLOCKED: " + "; ".join(EXECUTION_BLOCKERS))
    return {"status": "FULL_CONTRACT_CHECK_ONLY_PASS_EXECUTION_BLOCKED", "part": checked["document"]["part"],
        "executed": False, "resume_checked": resume, "resource_observation": checked["resource_observation"],
        "code_sha256": checked["inventory"]["code_sha256"], "execution_backend_blockers": list(EXECUTION_BLOCKERS),
        "scope": "Read-only contracts only; no model/metrics/child; not production end-to-end or execution approval"}

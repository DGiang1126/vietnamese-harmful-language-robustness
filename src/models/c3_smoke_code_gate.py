"""Supplemental, Owner-pinned prelaunch gate; existing C3 authorities stay intact.

Only a separately approved complete-code smoke record can use this entrypoint.
Dependency inspection and check-only mode never import the classifier/runner.
"""
import ast
from contextlib import contextmanager
import ctypes
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

SCHEMA = "c3-complete-code-smoke-launch-v1"
ENTRYPOINTS = {
    "part1": "scripts/c3_part1_v2_inference.py",
    "part2": "scripts/c3_part2_severity_inference.py",
}
GATE_FILES = ("scripts/c3_verified_smoke_launch.py", "src/models/c3_smoke_code_gate.py")
PROFILE = {"device": "cpu", "batch_size": 8, "seed": 42, "deterministic_algorithms": True,
           "dtype": "float32", "autocast": False, "use_fast": False, "max_length": 128,
           "external_segmentation": "NONE", "external_normalization": "NONE", "sequential_models": True}
RUNTIME = {"torch": "2.14.1+cu130", "transformers": "4.53.3", "tokenizers": "0.21.2",
           "sentencepiece": "0.2.1", "protobuf": "5.29.5", "safetensors": "0.6.2", "numpy": "2.2.6"}


class CodePinError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise CodePinError(message)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pinned_json(path, expected):
    require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected), "Missing independent SHA-256")
    path = Path(path).resolve()
    require(path.is_file() and sha256(path) == expected, f"Pinned document mismatch: {path}")
    return json.loads(path.read_bytes())


def executable_inventory(root, part):
    """Walk all repository imports, including function-local imports and package init.

    Dynamic imports and relative repository imports are unsupported and fail closed.
    Package initializer and external-module shadow paths must remain absent if absent
    when reviewed. Third-party library source is covered by the approved runtime lock.
    """
    root = Path(root).resolve()
    require(part in ENTRYPOINTS, "Unsupported smoke part")
    pending = [ENTRYPOINTS[part], *GATE_FILES]
    seen, absent, external = set(), set(), set()
    while pending:
        rel = pending.pop()
        if rel in seen:
            continue
        path = root / rel
        require(path.is_file() and not path.is_symlink(), f"Missing executable dependency: {rel}")
        require(path.resolve().is_relative_to(root), f"Escaping executable dependency: {rel}")
        seen.add(rel)
        for parent in Path(rel).parents:
            if parent == Path("."):
                continue
            init = (parent / "__init__.py").as_posix()
            if (root / init).is_file():
                pending.append(init)
            else:
                absent.add(init)
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                called = getattr(node.func, "id", getattr(node.func, "attr", None))
                require(called not in ("__import__", "import_module"), f"Unreviewed dynamic import: {rel}")
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                require(node.level == 0, f"Unreviewed relative import: {rel}")
                if node.module:
                    names = [node.module]
                    if (root / node.module.replace(".", "/")).is_dir():
                        names += [node.module + "." + alias.name for alias in node.names
                                  if (root / (node.module + "." + alias.name).replace(".", "/")).with_suffix(".py").is_file()]
            for name in names:
                if name.startswith(("src.", "scripts.")):
                    target = name.replace(".", "/")
                    if (root / (target + ".py")).is_file():
                        pending.append(target + ".py")
                    elif (root / target / "__init__.py").is_file():
                        pending.append(target + "/__init__.py")
                    else:
                        require((root / target).is_dir(), f"Missing executable dependency: {target}")
                else:
                    external.add(name.split(".")[0])
    # Fail on source-tree modules that could shadow runtime/stdlib imports.
    for name in external - {"__future__"}:
        for parent in (Path("."), Path("scripts")):
            for candidate in (parent / (name + ".py"), parent / name / "__init__.py"):
                rel = candidate.as_posix()
                require(not (root / candidate).exists(), f"Unreviewed external-import shadow: {rel}")
                absent.add(rel)
    return {"code_sha256": {rel: sha256(root / rel) for rel in sorted(seen)},
            "absent_paths": sorted(absent)}


def verify_code(root, part, document):
    actual = executable_inventory(root, part)
    require(actual == {key: document.get(key) for key in actual}, "Complete executable code/dependency pin mismatch")
    return actual


def verify_launch(root, path, pin, c1_pin, owner_pin=None, *, check_runtime=True):
    root, path = Path(root).resolve(), Path(path).resolve()
    doc = pinned_json(path, pin)
    require(doc.get("schema_version") == SCHEMA and doc.get("owner") == "Giang"
            and doc.get("decision") == "APPROVED" and doc.get("mode") == "real-smoke",
            "Separate APPROVED complete-code smoke launch record required; DRAFT is not authorized")
    part = doc.get("part")
    require(part in ENTRYPOINTS and json.dumps(doc.get("execution"), sort_keys=True) == json.dumps(PROFILE, sort_keys=True), "Unsupported smoke profile")
    require(doc.get("run_id") == "C1_OPTUNA_V2_20261115_234902_a582dece", "Wrong frozen C1 run")
    require(doc.get("runtime_packages") == RUNTIME and doc.get("python_version") == "3.13.16", "Unsupported pinned smoke runtime")
    require(doc.get("repository") == str(root), "Launch repository differs from approved checkout")
    actual = verify_code(root, part, doc)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    require(head == doc.get("git_head"), "Owner-bound Git HEAD mismatch")
    ref = doc["c1_authority"]
    require(c1_pin == ref.get("sha256"), "Independent C1 authority pin differs from launch record")
    c1_path = (path.parent / ref["path"]).resolve()
    c1 = pinned_json(c1_path, c1_pin)
    require(c1.get("owner") == "Giang" and c1.get("decision") == "APPROVED", "Original C1 authority remains required")
    require(c1.get("schema_version") == ("c3-part1-v2-c1-authority-v1" if part == "part1" else "c3-part2-c1-authority-v1"), "Wrong original authority schema")
    if part == "part1":
        require("real-smoke" in c1.get("approved_modes", []), "Original Part1 smoke mode approval required")
        require(owner_pin is None, "Unexpected Part1 mode-approval override")
    refs = [c1_path, path]
    if part == "part2":
        ref = doc["owner_approval"]
        require(owner_pin == ref.get("sha256"), "Independent Part2 Owner approval pin differs")
        approval_path = (path.parent / ref["path"]).resolve()
        approval = pinned_json(approval_path, owner_pin)
        require(approval.get("schema_version") == "c3-part2-owner-approval-v1"
                and approval.get("owner") == "Giang" and approval.get("decision") == "APPROVED"
                and approval.get("mode") == "real-smoke" and approval.get("c1_authority_sha256") == c1_pin,
                "Original Part2 mode-specific approval remains required")
        refs.append(approval_path)
    if check_runtime:
        require(platform.python_version() == doc["python_version"], "Wrong approved Python version")
        require(Path(os.sys.executable).resolve() == Path(doc["python_executable"]).resolve(), "Wrong approved interpreter")
        require({name: version(name) for name in doc["runtime_packages"]} == doc["runtime_packages"], "Approved runtime package mismatch")
    durable, output = Path(doc["durable_root"]).resolve(), Path(doc["output_dir"]).resolve()
    require(durable.is_dir() and output.is_relative_to(durable) and not output.exists(), "Fresh output on declared persistent storage required")
    require(not output.is_relative_to(root) and not output.is_relative_to(Path(doc["checkpoint_root"]).resolve())
            and not output.is_relative_to(Path(doc["benchmark_root"]).resolve()), "Output overlaps protected roots")
    command = [str(root / ENTRYPOINTS[part]), "--mode", "real-smoke",
               "--benchmark-dir" if part == "part1" else "--benchmark-root", doc["benchmark_root"],
               "--output-dir", doc["output_dir"], "--c1-authority", str(c1_path), "--c1-authority-sha256", c1_pin,
               "--checkpoint-root", doc["checkpoint_root"], "--device", "cpu", "--batch-size", "8"]
    if part == "part2":
        command += ["--evidence-root", doc["evidence_root"], "--durable-root", doc["durable_root"],
                    "--owner-approval", str(approval_path), "--owner-approval-sha256", owner_pin]
    require(command == doc["runner_argv"], "Launch command differs from Owner-bound exact arguments")
    require(shutil.disk_usage(durable).free > 2 * 1024**3, "Insufficient free storage for reviewed smoke profile")
    return doc, actual, command, refs


@contextmanager
def windows_source_locks(paths):
    """Deny write/delete sharing for reviewed sources during the child lifetime."""
    require(os.name == "nt", "Execution gate is reviewed for Windows only; other hosts require review")
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    handles = []
    try:
        for path in sorted(set(map(str, paths))):
            handle = create(path, 0x80000000, 1, None, 3, 0x80, None)  # READ, SHARE_READ, OPEN_EXISTING
            require(handle != ctypes.c_void_p(-1).value, f"Cannot lock reviewed source/document: {path}")
            handles.append(handle)
        yield
    finally:
        for handle in reversed(handles):
            close(handle)


def launch(root, path, pin, c1_pin, owner_pin=None, *, execute=False):
    doc, actual, command, refs = verify_launch(root, path, pin, c1_pin, owner_pin)
    if not execute:
        return {"status": "COMPLETE_CODE_PRELAUNCH_CHECK_PASS", "executed": False, "part": doc["part"],
                "code_sha256": actual["code_sha256"], "scope": "Supplemental checks only; original runner retains full authority/model/data gates"}
    root = Path(root).resolve()
    with windows_source_locks([root / name for name in actual["code_sha256"]] + refs):
        # Recheck after acquiring deny-write handles, before importing any runner.
        verify_launch(root, path, pin, c1_pin, owner_pin)
        env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1",
                   TOKENIZERS_PARALLELISM="false", PYTHONPATH="", PYTHONNOUSERSITE="1")
        with tempfile.TemporaryDirectory(prefix="c3-smoke-empty-pycache-") as cache:
            result = subprocess.run([doc["python_executable"], "-I", "-B", "-X", "pycache_prefix=" + cache, *command],
                                    cwd=root, env=env, check=False)
        verify_code(root, doc["part"], doc)
        require(result.returncode == 0, "Original smoke runner failed; preserve its evidence and stop")
    return {"status": "VERIFIED_ENTRYPOINT_CHILD_COMPLETED", "part": doc["part"], "executed": True,
            "note": "No full-inference or scientific-release approval follows from a smoke result"}

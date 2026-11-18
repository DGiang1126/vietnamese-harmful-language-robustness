"""Full check-only bootstrap. Production execution is deliberately BLOCKED.

The Owner must first verify this launcher's independent source SHA externally
under a trusted Python/PowerShell installation. Self-hashing is not a trust root.
No repository import occurs before complete bootstrap manifest verification.
"""
from argparse import ArgumentParser
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024**2), b""):
            h.update(block)
    return h.hexdigest()


def no_reparse(path):
    require(path.is_absolute() and ".." not in path.parts, "Unsafe bootstrap path")
    for p in [path, *path.parents]:
        require(not p.is_symlink() and not (hasattr(p, "is_junction") and p.is_junction()), "Bootstrap reparse path")


def verify_bootstrap(root, path, pin):
    """Stdlib-only independent manifest checks BEFORE sys.path/repository imports."""
    no_reparse(root)
    no_reparse(path)
    require(re.fullmatch(r"[0-9a-f]{64}", pin or "") and digest(path) == pin, "Independent bootstrap pin mismatch")
    def pairs(items):
        d = {}
        for k, v in items:
            require(k not in d, "Duplicate bootstrap JSON key")
            d[k] = v
        return d
    d = json.loads(path.read_bytes(), object_pairs_hook=pairs)
    require(d.get("schema_version") == "c3-full-bootstrap-v1" and d.get("owner") == "Giang"
            and d.get("decision") == "APPROVED" and d.get("repository") == str(root)
            and d.get("part") in ("part1", "part2"), "Approved Full bootstrap required")
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.pycache_prefix,
            "Trusted isolated Python, disabled bytecode and fresh external cache prefix required")
    cache = Path(sys.pycache_prefix)
    no_reparse(cache)
    require(not cache.resolve().is_relative_to(root) and (not cache.exists() or (cache.is_dir() and not any(cache.iterdir()))), "Fresh external cache required")
    require(str(Path(sys.executable).resolve()) == d.get("python_executable"), "Bootstrap interpreter mismatch")
    code = d.get("code_sha256")
    absent = d.get("absent_paths")
    require(isinstance(code, dict) and isinstance(absent, list) and len(absent) == len(set(absent))
            and all(n in code for n in ("scripts/c3_verified_full_launch.py", "src/models/c3_full_code_gate.py")), "Complete bootstrap code/absence map required")
    external = set()
    for name, expected in code.items():
        rel = PurePosixPath(name)
        require(not rel.is_absolute() and "\\" not in name and ":" not in name and all(p not in ("", ".", "..") for p in name.split("/")), "Escaping bootstrap code")
        p = root / name
        no_reparse(p)
        require(re.fullmatch(r"[0-9a-f]{64}", expected or "") and p.is_file() and digest(p) == expected, "Bootstrap source hash mismatch")
        for parent in Path(name).parents:
            if parent == Path("."):
                continue
            init = (parent / "__init__.py").as_posix()
            require(init in code if (root / init).exists() else init in absent, "Unpinned bootstrap package initializer")
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8-sig"))):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for module in modules:
                if not module.startswith(("src", "scripts")):
                    external.add(module.split(".")[0])
    for name in absent:
        require(isinstance(name, str) and not PurePosixPath(name).is_absolute() and "\\" not in name and ":" not in name
                and all(p not in ("", ".", "..") for p in name.split("/")), "Unsafe bootstrap absent path")
        require(not (root / name).exists(), "Bootstrap namespace injection")
    for module in external - {"__future__"}:
        for parent in (root, root / "scripts"):
            require(all(not (parent / n).exists() for n in (module, module + ".py", module + ".pyc")), "Bootstrap import shadow")
    for name in ("src.py", "src.pyc", "scripts.py", "scripts.pyc"):
        require(not (root / name).exists(), "Bootstrap local namespace injection")
    return d


def main(argv=None):
    p = ArgumentParser(description=__doc__)
    p.add_argument("--bootstrap-manifest", type=Path, required=True)
    p.add_argument("--bootstrap-sha256", required=True, help="Independently received final bootstrap manifest pin")
    p.add_argument("--full-launch", type=Path, required=True)
    p.add_argument("--full-launch-sha256", required=True)
    p.add_argument("--c1-authority-sha256", required=True)
    p.add_argument("--owner-approval-sha256")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--request-execution", action="store_true", help="Always BLOCKED in this engineering version")
    p.add_argument("--execution-permit", type=Path)
    p.add_argument("--execution-permit-sha256")
    p.add_argument("--part1-independent-audit", type=Path)
    p.add_argument("--part1-independent-audit-sha256")
    args = p.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    try:
        verify_bootstrap(root, args.bootstrap_manifest, args.bootstrap_sha256)
        sys.path.insert(0, str(root))
        from src.models.c3_full_code_gate import launch
        result = launch(root, args.full_launch, args.full_launch_sha256, args.c1_authority_sha256,
            args.bootstrap_manifest, args.bootstrap_sha256, args.owner_approval_sha256, resume=args.resume,
            request_execution=args.request_execution, permit_path=args.execution_permit,
            permit_pin=args.execution_permit_sha256, audit_path=args.part1_independent_audit,
            audit_pin=args.part1_independent_audit_sha256)
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print("C3_FULL_GATE_ENGINEERING_BLOCKED: " + str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

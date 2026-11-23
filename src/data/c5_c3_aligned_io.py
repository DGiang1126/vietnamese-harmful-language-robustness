"""Versioned C5 coverage evidence and generation readback.

The aligned CLI modes are used after engineering QA. Their library entrypoints
accept small batches so the same path can be exercised with synthetic fixtures.
"""

from collections import Counter
import csv
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from src.data import c5_balanced_capacity as capacity, c5_c3_aligned as method
from src.data import c5_c3_aligned_positions as positions

TRAIN_DIR = "data/interim/c5_coverage/20261120_c5a_corrected_canonical_pool_phase2"
DEV_DIR = "data/interim/c5b_dev/20261119_c5b_clean_dev_ranking_v1"
DATA_PINS = {
    f"{TRAIN_DIR}/canonical_train_reconciled.csv": "a1bed99afc2abe50500884eef5757d8d8e13627d7a9a9b9af634868e3a670302",
    f"{TRAIN_DIR}/source_hold_ledger.csv": "3e4a4fb0920b3aa2e96b603f9ef48297f2f3ed1e6c0c429ff1837c3d1b2c2a61",
    f"{DEV_DIR}/c5b_clean_dev_ranking.csv": "17ecff89134db8033eb6fa403dfbd5d8ab5320aac14bcae7e98b2beecf9c8546",
}
DEV_ORDER = "e9326b36603f04c492ec37421b61ebff786ff5bc30c0e3f261bcc9639951d7ef"
TRAIN_ORDER = "d3a4554334cf01ecfb61b1baf78d6cdb4b5cd6dbacf0631c23fec38e66789382"
HISTORICAL_OBF = (
    "data/interim/c5_coverage/20261120_c5a_corrected_train_coverage_phase2/manifest.json",
    "dbefde5cbc6441d577e5008d59314ebaa8dbbdced15766b3c77813f7f9e01212",
)
PROFILE_ROWS = "source_profiles.jsonl"
MANIFEST = "manifest.json"
ALLOCATIONS = "capacity_witnesses.jsonl"
RECIPE_EDGES = "capacity_edges.jsonl"
SCHEMA = "c5-c3-aligned-coverage-v1"


def _sha(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def source_digest(sources):
    return method.digest(method.compact(
        [[source.source_id, source.label_id, source.canonical_sha256] for source in sources]))


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, strict=True))


def load_population(root, split):
    """Load only the pinned canonical split. Enforce disposition and source order."""
    if split not in ("TRAIN", "DEV"):
        raise ValueError(f"Unsupported C5 split: {split}")
    names = tuple(DATA_PINS)[:2] if split == "TRAIN" else tuple(DATA_PINS)[2:]
    pins = dict(positions.verify_pin(root / name, DATA_PINS[name]) for name in names)
    rows = _rows(root / names[0])
    if split == "TRAIN":
        held = {r["source_id"] for r in _rows(root / names[1])}
        not_usable = {r["source_id"] for r in rows if r["capacity_disposition"] != "MECHANICALLY_USABLE_WITH_GUARDS"}
        if len(rows) != 3008 or len(held) != 6 or not_usable != held:
            raise ValueError("Reconciled TRAIN/HOLD lineage mismatch")
        rows = [r for r in rows if r["source_id"] not in held]
        expectation = 3002, TRAIN_ORDER, {0: 2481, 1: 201, 2: 320}
    else:
        expectation = 2222, DEV_ORDER, {0: 1791, 1: 187, 2: 244}
    result = tuple(method.Source(r["source_id"], int(r["label_id"]), r["label_normalized_text"]) for r in rows)
    ids = [s.source_id for s in result]
    if (len(ids) != len(set(ids)) or any(not sid.startswith(split.lower() + "_") for sid in ids)
            or (len(ids), method.digest(method.compact(ids)), Counter(s.label_id for s in result)) != expectation):
        raise ValueError(f"Pinned {split} population, label, or order drift")
    return result, pins


def make_detector(root, *, snapshot=None):
    """Verify paired YAMLs, D4, and the isolated sealed OBF runtime before dispatch."""
    snapshot = Path(snapshot or (positions.ARCHIVE / ".work/obf_sealed_snapshot")).resolve()
    resources = positions.load_resources(root)
    historical, receipt_sha = HISTORICAL_OBF
    historic_pin = dict([positions.verify_pin(root / historical, receipt_sha)])
    receipt = json.loads((root / historical).read_bytes())
    old_snapshot = Path(receipt["obf_authority"][0]["path"]).parents[3]
    runtime = {name: sha for name, sha in receipt["inputs"].items() if Path(name).is_relative_to(old_snapshot)}
    if not runtime:
        raise ValueError("Historical manifest has no sealed OBF runtime pins")
    verified = dict(positions.verify_pin(snapshot / Path(name).relative_to(old_snapshot), checksum)
                    for name, checksum in runtime.items())

    def detect_batch(sources):
        request = [dict(source_id=s.source_id, label_id=s.label_id, label_normalized_text=s.canonical) for s in sources]
        receipt = load_sealed_obf(root, snapshot, request)
        return positions.detect(sources, resources, receipt)

    return detect_batch, {**resources.pins, **verified, **historic_pin}


def load_sealed_obf(root, snapshot, rows):
    """Send approved C5 rows to the verified isolated detector."""
    with tempfile.TemporaryDirectory(prefix="c5_obf_aligned_") as work:
        request, response = (Path(work) / name for name in ("request.json", "response.json"))
        payload = [[r["source_id"], r["label_normalized_text"], r["label_id"]] for r in rows]
        request.write_text(method.compact(payload), encoding="utf8")
        script = root / "scripts/c5_c3_aligned.py"
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), "--sealed-obf-worker",
                        str(snapshot), str(request), str(response)],
                       cwd=snapshot, check=True, timeout=600)
        return json.loads(response.read_bytes())


def method_pins():
    """Bind exact engineering code used to produce and replay the audit."""
    from src.data import c5b_coverage, c5_phase2
    from scripts import c5_c3_aligned as cli
    from src.eligibility import candidate_utils, elongation_detector, keyboard_detector
    from src.eligibility import mapping_detector, missing_diacritics_detector, spacing_structural_v2
    from src.perturbations import elongation, keyboard

    packages = (method, positions, capacity, c5_phase2, c5b_coverage, cli, candidate_utils,
                elongation_detector, keyboard_detector, mapping_detector, missing_diacritics_detector,
                spacing_structural_v2, elongation, keyboard)
    paths = sorted({Path(__file__), *(Path(module.__file__) for module in packages)})
    return {path.as_posix(): _sha(path) for path in paths}


def run_coverage(root, split, output, *, snapshot=None, solver_edge_limit=64):
    """Production audit entrypoint. Engineering QA exercises write_split with fixtures."""
    if output.exists():
        raise FileExistsError(output)
    sources, source_pins = load_population(root, split)
    detector, resource_pins = make_detector(root, snapshot=snapshot)
    return write_split(output, sources, detector(sources), split, source_pins, resource_pins,
                       solver_edge_limit=solver_edge_limit)


def dev_audit_rows(sources, pools):
    for source in sources:
        if not source.source_id.startswith("dev_"):
            raise ValueError("Aligned DEV audit received a non-DEV source")
        pool = pools[source.source_id]
        for profile in method.PART1:
            yield positions.audit_record(source, profile, positions.part1_positions(pool, profile),
                                         pool.unavailable.get(profile.id, ""))
        for profile in method.PART2:
            yield positions.audit_record(source, profile, positions.part2_positions(pool, profile),
                                         pool.unavailable.get(profile.id, ""))


def train_recipe_stream(sources, pools):
    for source in sources:
        pool = pools[source.source_id]
        for profile in method.PART1:
            yield from method.iter_train_recipes(source, profile, positions.part1_positions(pool, profile), 1)
        for profile in method.PART2:
            for k in (2, 3):
                yield from method.iter_train_recipes(source, profile, positions.part2_positions(pool, profile), k)


def _train_positions(sources, pools):
    for source in sources:
        pool = pools[source.source_id]
        for profile in (*method.PART1, *method.PART2):
            candidates = (pool.part1 if profile in method.PART1 else pool.part2)[profile.id]
            yield dict(source_id=source.source_id, label_id=source.label_id,
                       canonical_sha256=source.canonical_sha256, profile=profile.id,
                       E=len({(p.start, p.end) for p in candidates if p.literals}),
                       unavailable=pool.unavailable.get(profile.id, ""),
                       positions=[positions.position_record(p) for p in candidates])


def _write_lines(path, rows):
    count = 0
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(method.compact(row) + "\n")
            count += 1
    return dict(sha256=_sha(path), rows=count)


def write_split(output, sources, pools, split, source_pins, resource_pins, *, solver_edge_limit=64):
    """Write an audit only. TRAIN stores recoverable position pools and allocation witnesses."""
    if split not in ("TRAIN", "DEV") or any(not s.source_id.startswith(split.lower() + "_") for s in sources):
        raise ValueError("Coverage source split mismatch")
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".c5-aligned-") as temp:
        stage = Path(temp) / "audit"
        stage.mkdir()
        rows = dev_audit_rows(sources, pools) if split == "DEV" else _train_positions(sources, pools)
        outputs = {PROFILE_ROWS: _write_lines(stage / PROFILE_ROWS, rows)}
        if outputs[PROFILE_ROWS]["rows"] != len(sources) * len(method.PROFILES):
            raise ValueError("Aligned coverage grid cardinality mismatch")
        plan = {}
        indexing = {}
        if split == "TRAIN":
            edges, omitted = capacity.index_recipe_edges(
                train_recipe_stream(sources, pools), edge_limit=solver_edge_limit)
            indexing = dict(edge_limit_per_source_cell=solver_edge_limit, kept_rendered_edges=len(edges),
                            capped_source_cells=len(omitted), omitted_recipe_occurrences=sum(omitted.values()),
                            recipe_pool="EXACT_LAZY_FROM_POSITION_EVIDENCE")
            outputs[RECIPE_EDGES] = _write_lines(stage / RECIPE_EDGES, (
                dict(rendered_sha256=rendered, source_id=sid, quota_cell=cell, recipe_id=recipe.id)
                for (rendered, sid, cell), recipe in sorted(edges.items())
            ))

            def allocations():
                for policy in ("STRICT_63_CELLS", "GLOBAL_MARGINAL_QUOTAS"):
                    chosen = capacity.solve_recipe_edges(edges, policy)
                    plan[policy] = dict(selected=len(chosen), budget=capacity.BUDGET,
                                        result_bound="LOWER_BOUND" if omitted else "EXACT",
                                        shortfall_at_this_allocation=capacity.BUDGET - len(chosen))
                    for recipe in chosen:
                        yield dict(policy=policy, quota_cell=recipe.cell, **recipe.witness())
            outputs[ALLOCATIONS] = _write_lines(stage / ALLOCATIONS, allocations())
        info = dict(schema=SCHEMA, method=method.VERSION, split=split, source_count=len(sources),
                    source_digest=source_digest(sources), source_pins=source_pins, resource_pins=resource_pins,
                    label_preservation=method.ASSUMPTION, profiles=list(method.PROFILES),
                    method_pins=method_pins(), outputs=outputs, capacity=plan, solver_index=indexing)
        (stage / MANIFEST).write_text(method.compact(info) + "\n", encoding="utf8", newline="\n")
        stage.rename(output)
    return info


def verify_dev_manifest(path, checksum, sources, source_pins, resource_pins):
    """Reject incompatible inputs before reading witnesses."""
    positions.verify_pin(path, checksum)
    info = json.loads(path.read_bytes())
    expected = dict(schema=SCHEMA, method=method.VERSION, split="DEV", source_count=len(sources),
                    source_digest=source_digest(sources), source_pins=source_pins, resource_pins=resource_pins,
                    label_preservation=method.ASSUMPTION, profiles=list(method.PROFILES), capacity={}, solver_index={})
    expected["method_pins"] = method_pins()
    if any(info.get(key) != value for key, value in expected.items()) or set(info.get("outputs", {})) != {PROFILE_ROWS}:
        raise ValueError("Legacy or conflicting aligned DEV manifest")
    if any(not source.source_id.startswith("dev_") for source in sources):
        raise ValueError("Non-DEV source in aligned generation binding")
    for name, sha in {**source_pins, **resource_pins}.items():
        positions.verify_pin(Path(name), sha)
    artifact = info["outputs"][PROFILE_ROWS]
    if artifact["rows"] != len(sources) * len(method.PROFILES):
        raise ValueError("Aligned DEV profile grid cardinality mismatch")
    positions.verify_pin(path.parent / PROFILE_ROWS, artifact["sha256"])
    return info


def replay_dev_rows(path, sources, pools):
    """Recompute all selected edits and check byte-exact witness readback."""
    with (path.parent / PROFILE_ROWS).open(encoding="utf-8", newline="") as handle:
        for expected in dev_audit_rows(sources, pools):
            if handle.readline() != method.compact(expected) + "\n":
                raise ValueError(f"Aligned DEV witness replay drift: {expected['source_id']}/{expected['profile']}")
            yield expected
        if handle.readline():
            raise ValueError("Extra aligned DEV coverage evidence")


def verify_generation_readback(root, manifest, checksum, *, snapshot=None):
    """Preflight binding only. Official generation can consume the verified witnesses later."""
    sources, source_pins = load_population(root, "DEV")
    detector, resource_pins = make_detector(root, snapshot=snapshot)
    verify_dev_manifest(manifest, checksum, sources, source_pins, resource_pins)
    return sum(1 for _ in replay_dev_rows(manifest, sources, detector(sources)))

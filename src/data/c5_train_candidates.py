"""Read-only C1 V2 split verification and C5 preliminary candidate discovery."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from src.eligibility import spacing_structural_v2 as structural
from src.eligibility.candidate_utils import is_grapheme_boundary, normalize_nfc
from src.eligibility.elongation_detector import detect_elongation_candidates
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.obfuscation_detector import detect_obfuscation_candidates
from src.eligibility.spacing_detector import detect_spacing_candidates


ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/perturbations"
RUN_ID = "C1_OPTUNA_V2_20261115_234902_a582dece"
DATASET_SHA = "f82fe2efcb3e2f12a91a4e924c3fa2d1309ce61f934eae35ea140e4c3008f8b3"
LABEL_CONTRACT_SHA = "161465b6873442a91ed387becfa8a1949b892a1cc73c2844e9601effae196fac"
SOURCE_PROVENANCE_SHA = "ea1ba4a8bc3698b2d4c82b00fe5b7de73670fb604e0f2bebdc6dcbed306de1e2"
LABELS = {0: "CLEAN", 1: "OFFENSIVE", 2: "HATE"}
PHENOMENA = ("teencode", "abbreviation", "keyboard_error", "elongation",
             "missing_diacritics", "obfuscation", "spacing_manipulation")
RESOURCES = ("teencode.yaml", "abbreviation.yaml", "elongation_targets.yaml",
             "obfuscation_targets_v2.yaml", "obfuscation_substitution.yaml",
             "spacing_split_targets.yaml", "spacing_merge.yaml")
DIAGNOSTIC = "LEXICAL_RESOURCE_DIAGNOSTIC_ONLY"
STRUCTURAL = "STRUCTURAL_TRAIN_SCREEN"
REVIEW = "REVIEW_REQUIRED"
BASE_REASONS = ("CANONICAL_REVIEW", "MEANING_AND_LABEL_UNVERIFIED")
# Retain joiners/bidi controls. They can change grapheme composition and must
# remain visible to Unicode-aware guards and to the reviewer.
TECHNICAL_TRANSLATION = str.maketrans({"\u200b": None, "\ufeff": None, "\t": " ", "\n": " ", "\r": " "})


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def descriptor(path: Path, payload: bytes | None = None) -> dict:
    payload = path.read_bytes() if payload is None else payload
    return {"path": path.resolve().as_posix(), "sha256": sha(payload), "bytes": len(payload)}


def pinned(payload: bytes, expected: str, title: str) -> bytes:
    if sha(payload) != expected:
        raise ValueError(f"SHA-256 mismatch: {title}")
    return payload


def split_csv(payload: bytes, *, with_index: bool, universal_newlines: bool) -> list:
    columns = ["free_text", "label_id"]
    if with_index:
        columns.insert(0, "source_row_index")
    with io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8-sig",
                          newline=None if universal_newlines else "") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != columns:
            raise ValueError(f"Unexpected split schema: {reader.fieldnames}")
        rows = []
        for index, row in enumerate(reader):
            if (None in row or row["free_text"] is None or row["label_id"] not in ("0", "1", "2")
                    or (with_index and row["source_row_index"] != str(index))):
                raise ValueError(f"Invalid split row, label, or order at index {index}")
            rows.append([index, row["free_text"], int(row["label_id"])])
    return rows


def verify_split(path: Path, spec: dict, *, frozen: bool) -> tuple[list, dict]:
    """Reproduce C1 serialization for TRAIN/DEV and verify all three digests."""
    payload = path.read_bytes()
    source = descriptor(path, payload)
    rows = split_csv(payload, with_index=frozen, universal_newlines=not frozen)
    pinned(compact(rows).encode("utf-8"), spec["canonical_row_sha256"], f"{path}: ordered rows")
    frame = pd.DataFrame(rows, columns=["source_row_index", "free_text", "label_id"])
    csv_bytes = payload if frozen else frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
    pinned(csv_bytes, spec["csv_sha256"], f"{path}: frozen CSV")
    raw = frame[["free_text", "label_id"]].copy()
    if spec["null_texts"]:
        raw.loc[raw.free_text.eq(""), "free_text"] = None
    raw_bytes = raw.to_json(orient="records", lines=True, force_ascii=False).encode("utf-8")
    pinned(raw_bytes, spec["raw_file_sha256"], f"{path}: frozen raw JSONL")
    labels = {str(label): count for label, count in Counter(row[2] for row in rows).items()}
    if (len(rows), labels, int(raw.free_text.isna().sum()), int(raw.duplicated().sum()),
            int(frame[["free_text", "label_id"]].duplicated().sum())) != (
                spec["rows"], spec["label_counts"], spec["null_texts"],
                spec["raw_duplicate_rows"], spec["duplicates_retained"]):
        raise ValueError(f"Split counts do not match frozen C1 V2: {path}")
    return rows, {**spec, "local_input": source, "csv_verified_bytes": len(csv_bytes),
                  "raw_jsonl_verified_bytes": len(raw_bytes),
                  "serialization": "original indexed C1 CSV" if frozen else
                  "universal newlines; C1 0-based index, LF CSV, digest-verified raw null reconstruction"}


def verify_inputs(bundle: Path, train: Path, dev: Path) -> tuple[list, list, list, dict]:
    path = bundle / "models/datasets/DATASET_MANIFEST.json"
    payload = pinned(path.read_bytes(), DATASET_SHA, "C1 V2 dataset manifest")
    manifest = json.loads(payload)
    labels_path = bundle / "models/protocol/LABEL_PREPROCESSING_CONTRACT.json"
    labels_payload = pinned(labels_path.read_bytes(), LABEL_CONTRACT_SHA, "C1 V2 label contract")
    labels = json.loads(labels_payload)["labels"]
    if labels != {str(i): name for i, name in LABELS.items()}:
        raise ValueError("C1 V2 label order mismatch")
    provenance_path = bundle / "models/environment/SOURCE_PROVENANCE.json"
    provenance_bytes = pinned(provenance_path.read_bytes(), SOURCE_PROVENANCE_SHA, "C1 V2 source provenance")
    provenance = json.loads(provenance_bytes)
    code_path = bundle / "models/environment/executed_script.py"
    script = pinned(code_path.read_bytes(), provenance["executed_script_sha256"], "C1 V2 executed training source")
    model_links = {}
    for model in ("PhoBERT", "ViSoBERT", "XLM_R"):
        model_path = bundle / "models" / model / "MODEL_MANIFEST.json"
        model_bytes = model_path.read_bytes()
        meta = json.loads(model_bytes)
        if (meta["run_id"], meta["dataset_manifest_sha256"], meta["code_sha256"], meta["base_git_commit"]) != (
            RUN_ID, DATASET_SHA, sha(script), provenance["base_commit"]
        ):
            raise ValueError(f"C1 V2 lineage mismatch: {model}")
        model_links[model] = descriptor(model_path, model_bytes)
    rows_by_split, split_manifest = {}, {}
    for key, split_path in (("train", train), ("validation", dev), ("test", bundle / "datasets/test.csv")):
        spec = manifest["splits"][key]
        for name, field in ((f"{key}.csv", "csv_sha256"), (f"{key}_raw.jsonl", "raw_file_sha256")):
            if manifest["frozen_files"][name] != spec[field]:
                raise ValueError(f"C1 V2 manifest split disagreement: {name}")
        rows_by_split[key], split_manifest[key] = verify_split(split_path, spec, frozen=(key == "test"))
        split_manifest[key]["role"] = "candidate_input" if key == "train" else "overlap_audit_only"
    return rows_by_split["train"], rows_by_split["validation"], rows_by_split["test"], {
        "run_id": RUN_ID, "dataset_manifest": descriptor(path, payload),
        "label_contract": descriptor(labels_path, labels_payload), "labels": labels,
        "source_provenance": descriptor(provenance_path, provenance_bytes),
        "upstream_training_source": provenance,
        "executed_training_script": descriptor(code_path, script),
        "model_manifests": model_links, "splits": split_manifest,
    }


def technical_text(text: str) -> str:
    return normalize_nfc(text.replace("\r\n", " ").translate(TECHNICAL_TRANSLATION).strip())


def text_index(rows: list, key) -> dict:
    index = defaultdict(list)
    for row_number, text, label in rows:
        value = key(text)
        if value:
            index[value].append((row_number, label))
    return index


def prepare_train(train: list, dev: list, test: list, provenance: dict) -> dict:
    """Only TRAIN rows are returned. Held-out indexes are local to this audit."""
    train_exact = text_index(train, str)
    train_technical = text_index(train, technical_text)
    held_out = {name: (text_index(rows, str), text_index(rows, technical_text))
                for name, rows in (("DEV", dev), ("TEST", test))}
    c1 = provenance["splits"]["train"]
    sources = {}
    for row_number, text, label in train:
        source_id = f"train_{row_number:06d}"
        scan = technical_text(text)
        flags = []
        if not scan:
            flags.append("EMPTY_AFTER_TECHNICAL_PREPROCESSING")
        if any(unicodedata.category(ch) == "Cf" for ch in scan):
            flags.append("FORMAT_CONTROL_RETAINED")
        if re.search(r"\s{2,}|[^\S ]", scan):
            flags.append("NONSTANDARD_INTERNAL_WHITESPACE")
        exact_peers = train_exact.get(text, ())
        technical_peers = train_technical.get(scan, ())
        if len(exact_peers) > 1:
            flags.append("TRAIN_EXACT_DUPLICATE_TEXT")
        if len(technical_peers) > len(exact_peers) and len(technical_peers) > 1:
            flags.append("TRAIN_TECHNICAL_DUPLICATE_TEXT")
        if any(peer_label != label for _, peer_label in technical_peers):
            flags.append("TRAIN_TEXT_LABEL_CONFLICT")
        split_matches = {}
        for name, (exact, technical) in held_out.items():
            matches = technical.get(scan, ())
            exact_count = len(exact.get(text, ()))
            if exact_count or matches:
                flags.append(f"{name}_TEXT_OVERLAP")
                split_matches[name] = {
                    "exact": exact_count, "technical": len(matches),
                    "different_label": sum(peer_label != label for _, peer_label in matches),
                }
        sources[source_id] = dict(
            source_id=source_id, source_row_index=row_number, original_text=text,
            scan_text=scan, label_id=label, split="TRAIN",
            source_hash=sha(compact([row_number, text, label]).encode("utf-8")),
            provenance=f"{c1['repo']}@{c1['revision']}:train#{row_number};{RUN_ID};{c1['csv_sha256']}",
            split_overlap=split_matches, flags=flags,
            train_exact_peer_count=max(0, len(exact_peers) - 1),
            train_technical_peer_count=max(0, len(technical_peers) - 1),
        )
    if len(sources) != len(train):
        raise ValueError("Duplicate C1 TRAIN source indices")
    return sources


def detect_positions(sources: dict) -> dict:
    """Project Stage A results to validated spans. Discard all alternatives."""
    if any(row["split"] != "TRAIN" for row in sources.values()):
        raise ValueError("Candidate detectors accept TRAIN only")
    results = defaultdict(dict)
    options = {"text_col": "scan_text", "label_col": "label_id"}
    rules = [rule for name in RESOURCES[:2] for rule in load_mapping_rules(CONFIG / name)]
    if {(rule.phenomenon, rule.config_version, rule.config_status) for rule in rules} != {
        ("teencode", "v4", "candidate"), ("abbreviation", "v4", "candidate")
    }:
        raise ValueError("Unexpected Stage A lexical profiles")

    def record(source_id, phenomenon, start, end, rule_id, subtype, scope, reason, has_alternative):
        scan = sources[source_id]["scan_text"]
        if (phenomenon not in PHENOMENA or not 0 <= start < end <= len(scan)
                or not all(is_grapheme_boundary(scan, n) for n in (start, end))):
            raise ValueError(f"Invalid detector span for {source_id}: {phenomenon} [{start}, {end})")
        rules_at_span = results[source_id, phenomenon].setdefault((start, end), [])
        rule = (rule_id, subtype, scope, reason, has_alternative)
        if rule not in rules_at_span:
            rules_at_span.append(rule)

    detectors = (
        (lambda frame: detect_mapping_candidates(frame, rules, **options), DIAGNOSTIC),
        (lambda frame: detect_keyboard_candidates(frame, **options), STRUCTURAL),
        (lambda frame: detect_elongation_candidates(frame, **options), DIAGNOSTIC),
        (lambda frame: detect_missing_diacritics_candidates(frame, **options), STRUCTURAL),
        (lambda frame: detect_obfuscation_candidates(frame, mode="v2", mask_policy="m9e_refined",
            target_config_path=CONFIG / "obfuscation_targets_v2.yaml", **options), DIAGNOSTIC),
        (lambda frame: detect_spacing_candidates(frame, **options), DIAGNOSTIC),
    )
    source_frame = pd.DataFrame(sources.values(), columns=["source_id", "scan_text", "label_id"])
    for offset in range(0, len(source_frame), 1024):
        chunk = source_frame.iloc[offset:offset + 1024]
        for detector, scope in detectors:
            for hit in detector(chunk).itertuples(index=False):
                if hit.eligibility_status != "candidate":
                    raise ValueError("Expected an unreviewed Stage A candidate")
                if hit.canonical_text != sources[hit.source_id]["scan_text"] or hit.label != sources[hit.source_id]["label_id"]:
                    raise ValueError("Detector changed text or label")
                # Spacing SPLIT is covered by the resource-free structural screen.
                if hit.phenomenon == "spacing_manipulation" and hit.subtype == "SPLIT":
                    continue
                reason = hit.reason_code
                if isinstance(hit.review_note, str) and hit.review_note.startswith("FINAL_BASE_REPEAT_AMBIGUOUS:"):
                    reason = "FINAL_BASE_REPEAT_AMBIGUOUS"
                record(hit.source_id, hit.phenomenon, hit.start_char, hit.end_char, hit.rule_id,
                       hit.subtype, scope, reason, hit.num_candidate_variants > 0)
        for sid, scan, label in chunk.itertuples(index=False, name=None):
            for split in structural.detect_split_candidates(structural.CandidateSource(sid, scan, label)).positions:
                record(sid, "spacing_manipulation", *split.span, "SPC_SPLIT_TOKEN", "SPLIT",
                       STRUCTURAL, structural.POLICY_VERSION, True)
    return results


SOURCE_FIELDS = ("source_id", "source_row_index", "original_text", "scan_text", "label_id",
                 "split", "source_hash", "provenance", "split_overlap")
POOL_FIELDS = (*SOURCE_FIELDS, "phenomenon", "candidate_positions", "eligibility_status",
               "rule_ids", "screening_scope", "candidate_position_count", "review_reasons")
QUEUE_FIELDS = (*SOURCE_FIELDS, "phenomena", "structural_phenomena", "eligibility_status",
                "review_reasons", "train_exact_peer_count", "train_technical_peer_count")
AUDIT_FIELDS = ("phenomenon", "label_id", "label", "train_sources", "candidate_sources",
                "candidate_positions", "without_candidate", "structural_screen_sources",
                "diagnostic_only_sources", "split_overlap_candidate_sources",
                "structural_without_split_overlap", "held_only_sources")
POSITION_FIELDS = ("start_char", "end_char", "rule_indices")
RULE_FIELDS = ("rule_id", "subtype", "scope", "reason_code", "has_mechanical_alternative")


def review_rows(sources: dict, positions: dict) -> tuple[list, list, list]:
    pool, queue = [], []
    strata = defaultdict(Counter)
    totals = Counter(row["label_id"] for row in sources.values())
    for sid, row in sources.items():
        base = {key: row[key] for key in SOURCE_FIELDS}
        base["split_overlap"] = compact(base["split_overlap"])
        phenomena, structural_hits = [], []
        source_reasons = set(row["flags"])
        for phenomenon in PHENOMENA:
            found = positions.get((sid, phenomenon))
            if not found:
                continue
            phenomena.append(phenomenon)
            rules = sorted({rule for rules_at_span in found.values() for rule in rules_at_span})
            rule_index = {rule: i for i, rule in enumerate(rules)}
            spans = [[start, end, sorted(rule_index[rule] for rule in found[start, end])]
                     for start, end in sorted(found)]
            scope = {rule[2] for rule in rules}
            eligible_scope = STRUCTURAL in scope
            held = not any(rule[4] for rule in rules)
            reasons = set(row["flags"]) | set(BASE_REASONS)
            if eligible_scope:
                structural_hits.append(phenomenon)
            if DIAGNOSTIC in scope:
                reasons.add("C5_LEXICAL_RESOURCE_PROVENANCE_UNVERIFIED")
            if any(not rule[4] or rule[3] in
                   {"FINAL_BASE_REPEAT_AMBIGUOUS", "CANDIDATE_CASE_PENDING"} for rule in rules):
                reasons.add("DETECTOR_AMBIGUITY_OR_HOLD")
            source_reasons.update(reasons)
            pool.append(dict(
                base, phenomenon=phenomenon, candidate_positions=compact({"spans": spans, "rules": rules}),
                eligibility_status=REVIEW, rule_ids=compact(sorted({rule[0] for rule in rules})),
                screening_scope=compact(sorted(scope)), candidate_position_count=len(spans),
                review_reasons=compact(sorted(reasons)),
            ))
            cell = strata[phenomenon, row["label_id"]]
            cell.update(candidate_sources=1, candidate_positions=len(spans),
                        structural_screen_sources=int(eligible_scope), diagnostic_only_sources=int(not eligible_scope),
                        split_overlap_candidate_sources=int(bool(row["split_overlap"])),
                        structural_without_split_overlap=int(eligible_scope and not row["split_overlap"]),
                        held_only_sources=int(held))
        if phenomena or source_reasons:
            queue.append(dict(
                base, phenomena=compact(phenomena), structural_phenomena=compact(structural_hits),
                eligibility_status=REVIEW, review_reasons=compact(sorted(source_reasons)),
                train_exact_peer_count=row["train_exact_peer_count"],
                train_technical_peer_count=row["train_technical_peer_count"],
            ))
    audit = []
    for phenomenon in PHENOMENA:
        for label_id, label in LABELS.items():
            cell = strata[phenomenon, label_id]
            audit.append(dict(
                phenomenon=phenomenon, label_id=label_id, label=label, train_sources=totals[label_id],
                without_candidate=totals[label_id] - cell["candidate_sources"],
                **{field: cell[field] for field in AUDIT_FIELDS[5:] if field != "without_candidate"},
                candidate_sources=cell["candidate_sources"],
            ))
    return pool, audit, queue

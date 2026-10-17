"""Human-governed released-resource contract, independent of QA preview.

Hashes establish reproducible bytes, not identity or authentic approval. A2,
A3 and the operator's separate manual-check record are all necessary. Synthetic
fixtures are accepted only through an explicit unit-test API, never official CLI.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import unicodedata as U

import pandas as pd

from .candidate_utils import make_position_id, normalize_nfc
from .mapping_detector import detect_mapping_candidates, load_mapping_rules

SYNTHETIC = "SYNTHETIC_QA_ONLY"
OFFICIAL = "OFFICIAL_F_G"


class ReleaseContractError(ValueError):
    def __init__(self, code, detail=""):
        self.code = code
        super().__init__(code + ": " + detail)


def require(condition, code, detail=""):
    if not condition:
        raise ReleaseContractError(code, detail)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_KEY", key)
        result[key] = value
    return result


def read_json(path):
    path = Path(path)
    require(path.is_file(), "MISSING_RECORD", str(path))
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ReleaseContractError("INVALID_JSON", str(path)) from error
    require(isinstance(data, dict), "OBJECT_REQUIRED", str(path))
    return data


def required_text(record, key):
    value = record.get(key)
    require(isinstance(value, str) and bool(value.strip()), "MISSING_FIELD", key)
    return value


def dated(record, key):
    value = required_text(record, key)
    try:
        datetime.fromisoformat(value)
    except ValueError as error:
        raise ReleaseContractError("INVALID_DATE", key) from error
    return value


def checked_ref(root, ref):
    require(isinstance(ref, dict), "INVALID_REFERENCE")
    name, digest = ref.get("path"), ref.get("sha256")
    require(isinstance(name, str) and name and not Path(name).is_absolute()
            and ".." not in Path(name).parts, "UNSAFE_REFERENCE_PATH")
    root = Path(root).resolve()
    path = (root / name).resolve()
    require(path.is_relative_to(root) and path.is_file(), "MISSING_OR_OUTSIDE_REFERENCE", name)
    require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
            "INVALID_REFERENCE_HASH", name)
    require(sha256(path) == digest, "REFERENCE_HASH_MISMATCH", name)
    return path


def check_scope(record, qa_only):
    expected = SYNTHETIC if qa_only else OFFICIAL
    require(record.get("execution_scope") == expected, "EXECUTION_SCOPE_MISMATCH")


def _schema(record, name):
    require(record.get("schema") == name, "SCHEMA_MISMATCH", name)


def graphemes(text):
    parts = []
    for char in text:
        if U.category(char).startswith("M") and parts:
            parts[-1] += char
        else:
            parts.append(char)
    return parts


def nfc_boundaries(original):
    parts, bounds, nfc_offset, raw_offset = [], {0: 0}, 0, 0
    for cluster in graphemes(original):
        part = normalize_nfc(cluster)
        parts.append(part)
        nfc_offset += len(part)
        raw_offset += len(cluster)
        bounds[nfc_offset] = raw_offset
    text = "".join(parts)
    require(text == normalize_nfc(original), "UNSUPPORTED_NORMALIZATION")
    return text, bounds


def adapt_reviewed_case(occurrence, variant):
    letters = [g for g in graphemes(normalize_nfc(occurrence)) if g[0].isalpha()]
    if not letters or any(U.normalize("NFD", g)[0].lower() not in
                          "abcdefghijklmnopqrstuvwxyzđ" for g in letters):
        return None
    upper, lower = all(g.isupper() for g in letters), all(g.islower() for g in letters)
    title = letters[0].isupper() and all(g.islower() for g in letters[1:])
    if not (upper or lower or title):
        return None
    result, first = [], True
    for cluster in graphemes(normalize_nfc(variant)):
        if not cluster[0].isalpha():
            result.append(cluster)
            continue
        if U.normalize("NFD", cluster)[0].lower() not in "abcdefghijklmnopqrstuvwxyzđ":
            return None
        value = cluster.upper() if upper or (title and first) else cluster.lower()
        if len(graphemes(normalize_nfc(value))) != 1:
            return None
        result.append(value)
        first = False
    return normalize_nfc("".join(result))


@dataclass(frozen=True)
class ReleasedPackage:
    manifest_path: Path
    a2_path: Path
    manifest_sha256: str
    a2_sha256: str
    _manifest_json: str
    _scope_json: str
    rules: tuple
    qa_only: bool

    @property
    def manifest(self):
        return json.loads(self._manifest_json)

    @property
    def scope(self):
        return json.loads(self._scope_json)


def load_released_package(manifest_path, a2_path, *, qa_only=False):
    require(isinstance(qa_only, bool), "QA_FLAG_BOOLEAN")
    manifest_path, a2_path = Path(manifest_path).resolve(), Path(a2_path).resolve()
    require(manifest_path.is_file(), "MISSING_PACKAGE_MANIFEST")
    a2 = read_json(a2_path)
    _schema(a2, "g2-a2-approval-v1")
    check_scope(a2, qa_only)
    require(a2.get("decision") == "APPROVE_RESOURCE_RELEASE", "A2_APPROVAL_REQUIRED")
    for field in ("release_id", "approver", "preservation_exception_disposition"):
        required_text(a2, field)
    dated(a2, "approval_date")
    # The separate document and human scope record are referenced, not identity-authenticated.
    approval = checked_ref(a2_path.parent, a2.get("approval_document"))
    require(approval not in {a2_path, manifest_path}, "SEPARATE_APPROVAL_DOCUMENT_REQUIRED")
    checked_ref(a2_path.parent, a2.get("human_scope_signoff"))
    scope = read_json(checked_ref(a2_path.parent, a2.get("approved_scope")))
    _schema(scope, "g2-approved-lexical-scope-v1")
    require(manifest_path != a2_path and a2.get("manifest_sha256") == sha256(manifest_path),
            "A2_MANIFEST_MISMATCH")
    manifest = read_json(manifest_path)
    _schema(manifest, "g2-released-resource-v1")
    check_scope(manifest, qa_only)
    require(manifest.get("status") == "frozen" and manifest.get("version") == "v2",
            "FROZEN_V2_REQUIRED")
    require(manifest.get("release_id") == a2["release_id"], "RELEASE_ID_MISMATCH")
    for field in ("identities", "case_decisions", "holds", "exclusions"):
        require(manifest.get(field) == scope.get(field) and isinstance(scope.get(field), list),
                "APPROVED_SCOPE_MISMATCH", field)
    identities, cases, holds, exclusions = (scope[k] for k in
                                            ("identities", "case_decisions", "holds", "exclusions"))
    require(len(identities) == 101, "IDENTITY_COUNT")
    ids = [required_text(p, "mapping_id") for p in identities]
    triples = [(p.get("phenomenon"), p.get("canonical"), p.get("variant")) for p in identities]
    require(len(set(ids)) == 101 and len(set(triples)) == 101, "DUPLICATE_IDENTITY")
    require(sum(p.get("phenomenon") == "teencode" for p in identities) == 25 and
            sum(p.get("phenomenon") == "abbreviation" for p in identities) == 76,
            "PHENOMENON_COUNTS")
    require(sum(p.get("origin") == "FROZEN_V1" for p in identities) == 13 and
            sum(p.get("origin") == "HUMAN_APPROVED_WAVE1" for p in identities) == 88,
            "PROVENANCE_COUNTS")
    for p in identities:
        for field in ("canonical", "variant", "yaml_group"):
            required_text(p, field)
        checked_ref(a2_path.parent, p.get("authority_ref"))
    require(len(exclusions) == 83 and len({e.get("mapping_id") for e in exclusions}) == 83 and
            sum(e.get("decision") == "HOLD" for e in exclusions) == 4 and
            sum(e.get("decision") == "rejected" for e in exclusions) == 58 and
            sum(e.get("decision") == "uncertain" for e in exclusions) == 21 and
            set(ids).isdisjoint(e.get("mapping_id") for e in exclusions), "EXCLUSION_SCOPE")
    require(len(cases) == 21 and len({c.get("mapping_id") for c in cases}) == 21,
            "CASE_DECISION_COUNT")
    by_id = {p["mapping_id"]: p for p in identities}
    for c in cases:
        require(c.get("mapping_id") in by_id and c.get("decision") == "DEFAULT_ADAPT"
                and c.get("confirmation") == "JOINT_CONFIRMED", "CASE_AUTHORITY")
        required_text(c, "reason")
        require(c.get("canonical") == by_id[c["mapping_id"]]["canonical"] and
                c.get("variant") == by_id[c["mapping_id"]]["variant"], "CASE_IDENTITY_MISMATCH")
    require(len(holds) == 5 and len({(h.get("source_id"), h.get("position_id")) for h in holds}) == 5,
            "HOLD_COUNT")
    for h in holds:
        require(h.get("decision") == "HOLD_CASE_ONLY" and
                h.get("confirmation") == "JOINT_CONFIRMED" and
                h.get("phenomenon") == "abbreviation", "HOLD_AUTHORITY")
        for field in ("source_id", "source_version", "reason", "text_sha256", "nfc_text_sha256"):
            required_text(h, field)
        for field in ("text_sha256", "nfc_text_sha256"):
            require(re.fullmatch(r"[0-9a-f]{64}", h[field]), "HOLD_HASH_FORMAT")
        require(all(isinstance(h.get(k), int) and not isinstance(h.get(k), bool)
                    for k in ("start_char", "end_char", "input_start_char", "input_end_char")) and
                0 <= h["start_char"] < h["end_char"] and
                0 <= h["input_start_char"] < h["input_end_char"] and
                h.get("label") in {"CLEAN", "OFFENSIVE", "HATE"} and
                isinstance(h.get("canonical_unit"), str) and bool(h["canonical_unit"])
                and h["position_id"] == make_position_id(h["source_id"], h["phenomenon"], "",
                                                        h["start_char"], h["end_char"]), "HOLD_POSITION")
    if not qa_only:
        require({h["source_id"] for h in holds} == {
            "test_001027", "test_002361", "test_002806", "test_003663", "test_003675"},
            "HOLD_SOURCE_SCOPE")
    configs = manifest.get("lexical_configs")
    require(isinstance(configs, dict) and set(configs) == {"teencode", "abbreviation"},
            "LEXICAL_CONFIG_SCOPE")
    rules, yaml_triples = [], set()
    for ph, ref in configs.items():
        config_path = checked_ref(manifest_path.parent, ref)
        try:
            loaded = load_mapping_rules(config_path)
        except ValueError as error:
            raise ReleaseContractError("FROZEN_V2_YAML_REQUIRED", str(error)) from error
        require(all(r.phenomenon == ph and r.config_version == "v2" and
                    r.config_status == "frozen" for r in loaded), "FROZEN_V2_YAML_REQUIRED")
        rules.extend(loaded)
        yaml_triples.update((ph, r.canonical, v) for r in loaded for v in r.variants)
    require(yaml_triples == {(p["phenomenon"], p["yaml_group"], p["variant"]) for p in identities},
            "YAML_IDENTITY_MISMATCH")
    return ReleasedPackage(manifest_path, a2_path, sha256(manifest_path), sha256(a2_path),
                           json.dumps(manifest), json.dumps(scope), tuple(rules), qa_only)


@dataclass(frozen=True)
class RunContract:
    package: ReleasedPackage
    a3_path: Path
    manual_path: Path
    input_path: Path
    profile: dict
    profile_sha256: str
    a3: dict
    code_commit: str
    code_root: Path
    a3_sha256: str
    manual_sha256: str


def authorize_run(package, a3_path, manual_path, *, operator_confirmed, code_root, code_commit):
    require(operator_confirmed is True, "MANUAL_CONFIRMATION_REQUIRED")
    a3_path, manual_path = Path(a3_path).resolve(), Path(manual_path).resolve()
    require(len({package.manifest_path, package.a2_path, a3_path, manual_path}) == 4,
            "SEPARATE_APPROVAL_RECORDS_REQUIRED")
    a3, manual = read_json(a3_path), read_json(manual_path)
    _schema(a3, "g2-a3-approval-v1")
    _schema(manual, "g2-manual-approval-check-v1")
    check_scope(a3, package.qa_only)
    check_scope(manual, package.qa_only)
    require(a3.get("decision") == "APPROVE_OFFICIAL_F_G_RUN", "A3_APPROVAL_REQUIRED")
    for field in ("run_id", "approver", "source_version", "split_id", "output_dir"):
        required_text(a3, field)
    dated(a3, "approval_date")
    a3_document = checked_ref(a3_path.parent, a3.get("approval_document"))
    require(a3.get("a2_sha256") == package.a2_sha256 and
            a3.get("release_id") == package.manifest["release_id"] and
            a3.get("manifest_sha256") == package.manifest_sha256, "A3_RELEASE_BINDING")
    require(a3.get("canonical_policy") == "NFC_ONLY" and
            a3.get("label_encoding") == "VIHSD_0_1_2_OR_NAMES", "INPUT_POLICY")
    require(a3.get("split_id") == ("SYNTHETIC" if package.qa_only else "TEST"), "SPLIT_IDENTITY")
    for field in ("verifier", "a2_document_checked", "a3_document_checked"):
        required_text(manual, field)
    dated(manual, "verification_date")
    require(manual.get("checked") is True and manual.get("run_id") == a3["run_id"] and
            manual.get("a2_sha256") == package.a2_sha256 and
            manual.get("a3_sha256") == sha256(a3_path), "MANUAL_RECORD_BINDING")
    a2 = read_json(package.a2_path)
    a2_document = checked_ref(package.a2_path.parent, a2["approval_document"])
    require(a3_document not in {package.manifest_path, package.a2_path, a3_path,
                               manual_path, a2_document}, "SEPARATE_A3_DOCUMENT_REQUIRED")
    require(datetime.fromisoformat(a2["approval_date"]).date() <=
            datetime.fromisoformat(a3["approval_date"]).date() <=
            datetime.fromisoformat(manual["verification_date"]).date(), "APPROVAL_DATE_ORDER")
    require(manual["a2_document_checked"] == a2["approval_document"]["path"] and
            manual["a3_document_checked"] == a3["approval_document"]["path"], "MANUAL_DOCUMENT_REFS")
    input_path = checked_ref(a3_path.parent, a3.get("input"))
    profile_path = checked_ref(package.manifest_path.parent, package.manifest.get("profile"))
    profile = read_json(profile_path)
    require(a3.get("profile_sha256") == sha256(profile_path), "PROFILE_APPROVAL_MISMATCH")
    code = package.manifest.get("code", {})
    require(isinstance(code_commit, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", code_commit) and
            code.get("git_commit") == a3.get("code_commit") == code_commit, "CODE_COMMIT_MISMATCH")
    require(isinstance(code.get("files"), list) and bool(code["files"]), "CODE_PINS_REQUIRED")
    for ref in code["files"]:
        checked_ref(code_root, ref)
    return RunContract(package, a3_path, manual_path, input_path, profile, sha256(profile_path),
                       a3, code_commit, Path(code_root).resolve(), sha256(a3_path), sha256(manual_path))


def emit_tc_abb(frame, run):
    """Match all positions; emit separate technical alternatives, never eligible."""
    scope, a3 = run.package.scope, run.a3
    sources = frame.set_index("source_id")
    holds = {(h["source_id"], h["phenomenon"], h["position_id"]): h for h in scope["holds"]}
    for h in holds.values():
        require(h["source_id"] in sources.index, "HOLD_SOURCE_MISSING")
        s = sources.loc[h["source_id"]]
        text, bounds = nfc_boundaries(s["input_text"])
        require(h["source_version"] == a3["source_version"] and
                hashlib.sha256(s["input_text"].encode()).hexdigest() == h["text_sha256"] and
                hashlib.sha256(text.encode()).hexdigest() == h["nfc_text_sha256"] and
                s["label"] == h["label"], "HOLD_SOURCE_VERSION_MISMATCH")
        start, end = h["start_char"], h["end_char"]
        require(0 <= start < end <= len(text) and start in bounds and end in bounds and
                bounds[start] == h.get("input_start_char") and bounds[end] == h.get("input_end_char")
                and text[start:end] == h.get("canonical_unit"), "HOLD_OFFSETS_MISMATCH")
    detected = detect_mapping_candidates(frame, run.package.rules, text_col="input_text")
    case_ids = {c["mapping_id"] for c in scope["case_decisions"]}
    rows, seen_holds = [], set()
    for row in detected.to_dict("records"):
        unit = " ".join(row["canonical_unit"].split()).casefold()
        pairs = [p for p in scope["identities"] if p["phenomenon"] == row["phenomenon"] and
                 p["yaml_group"].casefold() == unit]
        key = row["source_id"], row["phenomenon"], row["position_id"]
        hold = holds.get(key)
        if hold:
            seen_holds.add(key)
        emitted, pending = set(), []
        for pair in pairs:
            if hold:
                value = None
            elif pair["mapping_id"] in case_ids:
                value = adapt_reviewed_case(row["canonical_unit"], pair["variant"])
            elif normalize_nfc(row["canonical_unit"]) == normalize_nfc(pair["canonical"]):
                value = pair["variant"]
            else:
                value = None  # No new case adaptation outside the 21 decisions.
            if value is None:
                pending.append(pair["mapping_id"])
            else:
                emitted.add(value)
        row.update(candidate_variants=json.dumps([p["variant"] for p in pairs], ensure_ascii=False),
                   num_candidate_variants=len(pairs), emitted_variants=json.dumps(sorted(emitted), ensure_ascii=False),
                   emitted_variant_count=len(emitted), lexical_mapping_ids=json.dumps([p["mapping_id"] for p in pairs]),
                   pending_mapping_ids=json.dumps(pending),
                   emission_status="HOLD_CASE_ONLY" if hold else "CASE_PENDING" if pending else "EMITTED")
        rows.append(row)
    require(seen_holds == set(holds), "HOLD_REDETECTION_REQUIRED")
    return rows

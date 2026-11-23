from collections import Counter
import json

import pytest

from scripts import c5_phase2_corrected as run
from src.data import c5_phase2 as audit


def test_paired_v8_alias_lookup_does_not_clear_context_restriction():
    rows = [{"source_id": "dev_900001", "label_id": "0", "label_normalized_text": "Nói về sức khỏe."}]
    views, frame = audit.frames(rows)
    cfg = run.ROOT / "configs/perturbations"
    v8, evidence = audit.lexical_hits(frame, audit.load_tc_abb(cfg, "v8"), views, "v8")
    alias = [entry for entries in evidence.values() for entry in entries if entry["alias_id"] == "G03-SK"]
    assert len(alias) == 1
    assert alias[0]["detector_emitted"] and alias[0]["reason"] == "CONTEXT_RESTRICTION_OR_WARNING_UNRESOLVED"
    start, end = alias[0]["position"]
    assert not any(not hit[-1] and hit[:2] == (start, end) for hit in v8["dev_900001", "ABB_V8"])
    with pytest.raises(ValueError, match="Unsupported explicit"):
        audit.load_tc_abb(cfg, "latest")


def test_obf_hold_and_multi_subtype_do_not_become_strength_slots():
    sid = "train_900000"
    row = dict(source_id=sid, label_id="0", label_normalized_text="bạn tốt")
    views, _ = audit.frames([row])
    atom = dict(source_id=sid, version="v7", nfc_span=[0, 3], original_span_text="bạn", target="bạn", mapping_id="m1",
                reasons=["PENDING"], replacements=[])
    result, _ = audit.obfuscation_hits([row], views, dict(blocked={}, rows=[
        dict(atom, status="HOLD_TECHNICAL", emitted=False, subtypes=["OBF_MASK"]),
        dict(atom, status="ACTIVE_TECHNICAL_CANDIDATE", emitted=True, subtypes=["OBF_MASK", "OBF_SEP"], replacements=["b*n"]),
    ]))
    assert [hit[-1] for hit in result[sid, "OBF_MASK_V7"]] == ["HOLD_TECHNICAL", "AMBIGUOUS_SUBTYPE_ROUTE"]
    assert not audit.slot_counts(row["label_normalized_text"], views[sid], result[sid, "OBF_MASK_V7"],
                                 audit.TRACK_BY_PROFILE["OBF_MASK_V7"], 1)


def test_aligned_context_warnings_and_whole_case_pending_are_distinct():
    from types import SimpleNamespace
    from src.data import c5_c3_aligned as aligned, c5_c3_aligned_positions as positions

    source = aligned.Source("dev_900001", 0, "không")
    item = dict(surface="ko", mapping_id="m", origin="fixture", context_review_required=True,
                contextual_restriction_exact="ambiguous sense", warning_group_ids=["risk"])
    note = dict(emission_status="CASE_PENDING", lexical_identities=[item])
    row = SimpleNamespace(config_version="v8", canonical_text="không", canonical_unit="không",
                          start_char=0, end_char=5, position_id="native", rule_id="abbr",
                          review_note=json.dumps(note), candidate_variants='["ko"]')
    native = ("không", {0: 0, 5: 5})
    active = positions.lexical_position(source, row, native)
    assert active.literals[0].bindings[0].warnings == ("CONTEXTUAL_VALIDATION_REQUIRED", "ambiguous sense", "risk")
    case_held = positions.lexical_position(source, row, native, whole_case_pending=True)
    assert not case_held.literals and case_held.holds == ("CASE_PENDING",)
    for reason in ("BLOCKED_NUMERIC_CONTEXT", "DISABLED", "HOLD_TECHNICAL"):
        item["technical_guard_status"] = reason
        row.review_note = json.dumps(note)
        held = positions.lexical_position(source, row, native)
        assert not held.literals and held.holds == (reason,)


def test_pool_hold_keeps_ids_and_notes_and_detects_canonical_heldout():
    rows = [dict(source_id="train_000001", pool="EXISTING", original_text="A", label_id="0", label_normalized_text="X", review_note=""),
            dict(source_id="train_000002", pool="TIN", original_text="B", label_id="0", label_normalized_text="X", review_note="note"),
            dict(source_id="train_000003", pool="TIN", original_text="C", label_id="1", label_normalized_text=" Y ", review_note=""),
            dict(source_id="train_020306", pool="TIN", original_text="D", label_id="0", label_normalized_text="Z", review_note="ambiguous")]
    output, stats = run.pool_qa(rows, {"ORIGINAL_TEST": {"Y": {"test_000001"}}, "ORIGINAL_DEV": {}})
    assert len(output) == 4 and stats["available"] == 0 and stats["distinct_source_ids"] == 4
    assert stats["notes_held"] == 2
    assert Counter(reason for r in output for reason in json.loads(r["hold_reasons"])) == {
        "CANONICAL_COLLISION_SAME_LABEL": 2, "CANONICAL_OVERLAP_ORIGINAL_TEST": 1,
        "OWNER_DISPOSITION_REQUIRED_XL_EXPANSION": 1}

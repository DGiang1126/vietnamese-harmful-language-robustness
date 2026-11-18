"""Synthetic Spacing v2 checks. No ViHSD or model installation required."""
from dataclasses import asdict, replace
import hashlib
from pathlib import Path
from types import SimpleNamespace
import unicodedata

import pytest

from src.data.c3_part1_builder import selection_for
from src.data.spacing_structural_v2 import (
    SEVERITY_PROTOCOL, build_reviewed_split_severity, build_severity_preview, select_single_position,
)
from src.eligibility.spacing_structural_v2 import (
    CandidateSource, SegmentationAlignmentError, SegmentationUnavailable,
    detect_merge_candidates, detect_split_candidates, local_vncorenlp,
)
from src.perturbations.spacing_structural_v2 import GRAPHEME, SpaceEdit, apply_space_edits


def source(text):
    return CandidateSource("synthetic-001", text, "CLEAN")


def merge(text, *segmented_sentences, stress=False, protected_spans=()):
    def segmenter(original_text):
        assert original_text == text
        return segmented_sentences

    return detect_merge_candidates(source(text), segmenter=segmenter, cross_word_stress=stress,
                                   protected_spans=protected_spans)


def split_units(pool):
    return [pool.source.original_text[slice(*position.span)] for position in pool.positions]


def test_split_length_two_variant_cap_and_structural_spelling():
    pool = detect_split_candidates(source("bé đi tôi thương không xyz hello hoanggg nhá́ chac"))
    assert split_units(pool) == ["tôi", "thương", "không"]
    for position in pool.positions:
        assert len({variant.replacement for variant in position.variants}) == 2
        for variant in position.variants:
            assert variant.replacement.replace(" ", "") == pool.source.original_text[slice(*position.span)]
            assert variant.replacement.count(" ") == 1


def test_split_prefers_the_two_rightmost_grapheme_boundaries():
    position, = detect_split_candidates(source("không")).positions
    assert [variant.replacement for variant in position.variants] == ["khôn g", "khô ng"]
    assert [variant.edit.start_char for variant in position.variants] == [4, 3]


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_split_exact_graphemes_and_unicode_representation(form):
    text = unicodedata.normalize(form, "👩‍💻 🙂 (Tưởng) viết được!")
    pool = detect_split_candidates(source(text))
    assert pool.source.original_text == text
    assert split_units(pool) == [unicodedata.normalize(form, token) for token in ("Tưởng", "viết", "được")]
    edges = {match.end() for match in GRAPHEME.finditer(text)}
    for position in pool.positions:
        for variant in position.variants:
            offset = variant.edit.start_char
            assert offset in edges
            generated = apply_space_edits(text, [variant.edit])
            assert generated[:offset] + generated[offset + 1:] == text
            start, end = position.span
            assert generated == text[:start] + variant.replacement + text[end:]


def test_protected_and_ambiguous_runs():
    text = ("Nguyễn Văn tên người @người #thương < user > https://host/thương "
            "thương@example.vn abc.người.com người.net thương2 2thương thương_x "
            "THƯƠNG tHương thương-người thương\u200bngười \u0301thương thương\ufe0f không")
    start = text.index("tên người")
    pool = detect_split_candidates(source(text), protected_spans=[(start + 4, start + 9)])
    assert split_units(pool) == ["tên", "không"]
    assert not detect_split_candidates(source("")).positions
    with pytest.raises(ValueError, match="protected"):
        detect_split_candidates(source("không"), protected_spans=[(0, 6)])
    assert not detect_split_candidates(source(unicodedata.normalize("NFD", "hoà.net"))).positions


def test_merge_group_and_boundary_counts_with_exact_nfd_offsets():
    text = unicodedata.normalize("NFD", "🙂 sinh viên học công nghệ thông tin!")
    segmented = unicodedata.normalize("NFD", "🙂 sinh_viên học công_nghệ_thông_tin !")
    pool = merge(text, segmented)
    assert len(pool.groups) == 2
    assert len(pool.boundaries) == 4
    assert all(boundary.boundary_type == "INTRA_WORD" for boundary in pool.boundaries)
    group = pool.groups[1]
    preview = select_single_position(pool, approved_variant_ids=[group.variant_id])
    assert preview.position_count == 1
    assert preview.position_id == group.group_id
    assert preview.integration_status == "HOLD_FOR_OWNER"
    variant, = preview.variants
    assert len(variant.edits) == 3
    assert variant.perturbed_text == unicodedata.normalize("NFD", "🙂 sinh viên học côngnghệthôngtin!")
    assert group.replacement == unicodedata.normalize("NFD", "côngnghệthôngtin")
    assert preview.span == group.span
    for boundary in group.boundaries:
        assert boundary.group_id == group.group_id
        assert boundary.group_span == group.span
        assert boundary.position_id != group.group_id
        assert text[boundary.edit.start_char:boundary.edit.end_char] == " "
    assert build_severity_preview(pool).position_count == 4


@pytest.mark.parametrize(("original", "segmented"), [
    ("sinh viên", "Sinh_viên"), ("sinh viên!", "sinh_viên"),
    ("sinh viên", "viên"), ("sinh viên", "sinh vi ên"),
    ("sinhviên", "sinh_viên"), ("sinh viên", "sinh__viên"),
    ("a b b", "a b"), ("a b", "a a b"),
    (unicodedata.normalize("NFD", "sinh viên"), "sinh_viên"),
])
def test_inexact_alignment_fails_closed(original, segmented):
    with pytest.raises(SegmentationAlignmentError):
        merge(original, segmented)


@pytest.mark.parametrize("gap", ["  ", "\t", "\xa0", "\n"])
def test_merge_requires_single_original_space(gap):
    text = f"sinh{gap}viên học"
    assert not merge(text, "sinh_viên học").boundaries
    pool = merge(text, "sinh viên học", stress=True)
    assert [b.edit.start_char for b in pool.boundaries] == [text.index(" học")]


def test_merge_rejects_protected_spans_punctuation_and_literal_underscores():
    assert not merge("sinh_viên học", "sinh_viên học", stress=True).boundaries
    assert not merge("sinh, viên", "sinh , viên", stress=True).boundaries
    assert not merge("sinh 123 viên", "sinh 123 viên", stress=True).boundaries
    assert not merge("sinh viên học", "sinh_viên học", protected_spans=[(5, 6)]).boundaries
    pool = merge("sinh viên học", "sinh_viên học", stress=True, protected_spans=[(9, 10)])
    assert [b.boundary_type for b in pool.boundaries] == ["INTRA_WORD"]
    assert not merge("sinh viên", "sinh", "viên", stress=True).boundaries
    assert not merge("sinh viên", "sinh_viên").boundaries


@pytest.mark.parametrize("segmented, expected_intra", [
    ("Hôm nay đẹp trai quá", 0), ("Hôm_nay đẹp_trai quá", 2),
])
def test_cross_word_stress_opt_in_adjacent_boundaries_and_exact_124(segmented, expected_intra):
    text = "Hôm nay đẹp trai quá"
    primary = merge(text, segmented)
    assert len(primary.boundaries) == expected_intra
    stress = merge(text, segmented, stress=True)
    assert stress.profile == "MERGE_CROSS_WORD"
    assert [boundary.edit.start_char for boundary in stress.boundaries] == [3, 7, 11, 16]
    assert sum(b.boundary_type == "INTRA_WORD" for b in stress.boundaries) == expected_intra
    assert sum(b.boundary_type == "CROSS_WORD" for b in stress.boundaries) == 4 - expected_intra
    result = build_severity_preview(stress)
    assert result.protocol == SEVERITY_PROTOCOL
    assert result.position_count == 4
    assert result.levels[-1].perturbed_text == "Hômnayđẹptraiquá"
    assert [len(level.edits) for level in result.levels] == [1, 2, 4]
    assert [level.actual_severity for level in result.levels] == [0.25, 0.5, 1]
    for level in result.levels:
        assert level.perturbed_text.replace(" ", "") == text.replace(" ", "")
        assert level.perturbed_text.count(" ") == text.count(" ") - level.k
    with pytest.raises(ValueError, match="MERGE_INTRA_WORD"):
        select_single_position(stress, approved_variant_ids=[])


def test_split_severity_nested_fixed_variants_independent_and_reproducible():
    text = "không thương tưởng chuyện viết được"
    pool = detect_split_candidates(source(text))
    assert len(pool.positions) == 6
    result = build_severity_preview(pool)
    assert result.status == "candidate" and result.variant_basis == "technical_candidates"
    assert result == build_severity_preview(replace(pool, positions=pool.positions[::-1]))
    assert result == build_severity_preview(detect_split_candidates(source(text)))
    low, medium, high = result.levels
    assert low.position_ids == medium.position_ids[:1] == high.position_ids[:1]
    assert medium.position_ids == high.position_ids[:2]
    assert low.edits == high.edits[:1]
    assert medium.edits == high.edits[:2]
    assert high.actual_severity == 4 / 6
    fixed = {position.position_id: position.variants[0].edit for position in pool.positions}
    variant_ids = {position.position_id: position.variants[0].variant_id for position in pool.positions}
    for level in result.levels:
        assert level.edits == tuple(fixed[position] for position in level.position_ids)
        assert level.variant_ids == tuple(variant_ids[position] for position in level.position_ids)
        assert level.perturbed_text.count(" ") == text.count(" ") + level.k
        assert level.perturbed_text.replace(" ", "") == text.replace(" ", "")


def test_reviewed_split_severity_uses_only_validated_variants_and_positions():
    pool = detect_split_candidates(source("không thương tưởng chuyện viết được"))
    both_approved, *second_only, unreviewed = pool.positions
    approved = {variant.variant_id for variant in both_approved.variants}
    approved.update(position.variants[1].variant_id for position in second_only)
    expected = {position.position_id: position.variants[1] for position in second_only}
    expected[both_approved.position_id] = both_approved.variants[0]

    result = build_reviewed_split_severity(pool, approved_variant_ids=approved)
    assert result == build_reviewed_split_severity(replace(pool, positions=pool.positions[::-1]),
                                                  approved_variant_ids=sorted(approved))
    assert result.variant_basis == "human_validated_variants"
    assert result.status == "pending_sentence_validation"
    assert result.position_count == 5
    low, medium, high = result.levels
    assert [level.k for level in result.levels] == [1, 2, 4]
    assert [level.actual_severity for level in result.levels] == [1 / 5, 2 / 5, 4 / 5]
    assert unreviewed.position_id not in high.position_ids
    assert low.variant_ids == high.variant_ids[:1]
    assert medium.variant_ids == high.variant_ids[:2]
    for level in result.levels:
        assert level.variant_ids == tuple(expected[pid].variant_id for pid in level.position_ids)
        assert level.edits == tuple(expected[pid].edit for pid in level.position_ids)


def test_reviewed_split_severity_fails_closed_without_enough_reviewed_positions():
    pool = detect_split_candidates(source("không thương tưởng chuyện viết được"))
    approved = [variant.variant_id for p in pool.positions[:3] for variant in p.variants]
    for ids, count in ((approved, 3), ([], 0)):
        result = build_reviewed_split_severity(pool, approved_variant_ids=ids)
        assert result.status == "insufficient_positions" and result.variant_basis == "human_validated_variants"
        assert result.position_count == result.selected_position_count == count
        assert result.levels == ()
    with pytest.raises(ValueError, match="Review IDs"):
        build_reviewed_split_severity(detect_split_candidates(replace(pool.source, label="HATE")),
                                      approved_variant_ids=approved)
    with pytest.raises(ValueError, match="SPLIT candidate pool"):
        build_reviewed_split_severity(merge("sinh viên học", "sinh_viên học"), approved_variant_ids=[])


def test_insufficient_cohort_does_not_emit_partial_results():
    pools = (
        detect_split_candidates(source("không thương tưởng")),
        merge("sinh viên học", "sinh_viên học"),
        merge("hôm nay đẹp trai", "hôm nay đẹp trai", stress=True),
    )
    for pool in pools:
        result = build_severity_preview(pool)
        assert result.status == "insufficient_positions"
        assert result.selected_position_count == result.position_count < 4
        assert result.levels == ()
    repeated = detect_split_candidates(source("không thương tưởng"))
    result = build_severity_preview(replace(repeated, positions=repeated.positions * 2))
    assert result.status == "insufficient_positions"
    assert result.selected_position_count == result.position_count == 3
    with pytest.raises(ValueError, match="single"):
        build_severity_preview(pools)


def test_single_position_uses_frozen_hash_and_only_explicitly_reviewed_variants():
    pool = detect_split_candidates(source("không thương tưởng"))
    assert select_single_position(pool, approved_variant_ids=[]) is None
    reviewed = {p.variants[1].variant_id for p in pool.positions}
    key, digest, index = selection_for(pool.source.source_id, "spacing_manipulation", 3)
    assert key == "synthetic-001|spacing_manipulation|part1-v1"
    assert digest == hashlib.sha256(key.encode()).hexdigest()
    selected = pool.positions[index]
    preview = select_single_position(pool, approved_variant_ids=reviewed)
    assert (preview.selection_key, preview.selection_hash_sha256, preview.selected_index) == (key, digest, index)
    assert preview.position_id == selected.position_id
    assert [v.variant_id for v in preview.variants] == [selected.variants[1].variant_id]
    reviewed.add(selected.variants[0].variant_id)
    preview = select_single_position(replace(pool, positions=pool.positions[::-1]), approved_variant_ids=reviewed)
    assert [v.variant_id for v in preview.variants] == [v.variant_id for v in selected.variants]
    changed = detect_split_candidates(source("không thương tưởng!"))
    with pytest.raises(ValueError, match="Review IDs"):
        select_single_position(changed, approved_variant_ids=reviewed)
    relabeled = detect_split_candidates(replace(pool.source, label="HATE"))
    with pytest.raises(ValueError, match="Review IDs"):
        select_single_position(relabeled, approved_variant_ids=reviewed)


def test_schemas_keep_split_positions_merge_groups_and_boundaries_separate():
    split = asdict(detect_split_candidates(source("thương")))
    intra = asdict(merge("sinh viên học", "sinh_viên học"))
    assert split["policy_version"] == intra["policy_version"] == "spacing-structural-v2"
    assert split["status"] == intra["status"] == "candidate"
    assert "positions" in split and not {"groups", "boundaries"}.intersection(split)
    assert {"groups", "boundaries"}.issubset(intra) and "positions" not in intra


@pytest.mark.parametrize("edits", [
    [SpaceEdit(2, 2, " ")], [SpaceEdit(4, 4, " ")],
    [SpaceEdit(3, 4, "")], [SpaceEdit(0, 2, "")],
    [SpaceEdit(0, 0, "")], [SpaceEdit(3, 3, " "), SpaceEdit(3, 3, " ")],
])
def test_operator_rejects_invalid_no_op_or_conflicting_edits(edits):
    with pytest.raises(ValueError):
        apply_space_edits("đa\u0301p nay", edits)


def test_missing_segmenter_dependencies_fail_closed(tmp_path, monkeypatch):
    with pytest.raises(SegmentationUnavailable, match="explicit local"):
        detect_merge_candidates(source("sinh viên học"))
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(SegmentationUnavailable, match="wordsegmenter.rdr.*vi-vocab.*Java"):
        local_vncorenlp(tmp_path)


@pytest.mark.parametrize("unused_columns", ["_\t_\t_\t_", "_\t_\t_\t\t_"])
def test_local_cli_contract_is_offline_and_rejects_model_errors(tmp_path, monkeypatch, unused_columns):
    resource = tmp_path / "models/wordsegmenter"
    resource.mkdir(parents=True)
    for file in (resource / "vi-vocab", resource / "wordsegmenter.rdr", tmp_path / "VnCoreNLP-1.2.jar"):
        file.touch()
    monkeypatch.setattr("shutil.which", lambda _: "java-local")
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["cwd"] == tmp_path
        assert command[-2:] == ["-annotators", "wseg"]
        assert Path(command[command.index("-fin") + 1]).read_bytes() == "sinh viên học!".encode()
        output = Path(command[command.index("-fout") + 1])
        output.write_text(
            "\n".join(f"{i}\t{token}\t{unused_columns}"
                      for i, token in enumerate(("sinh_viên", "học", "!"), start=1)) + "\n\n",
            encoding="utf-8",
        )
        return SimpleNamespace(stderr=b"" if len(calls) == 1 else b"java.io.IOException: corrupt vi-vocab")

    monkeypatch.setattr("subprocess.run", run)
    segmenter = local_vncorenlp(tmp_path)
    assert len(detect_merge_candidates(source("sinh viên học!"), segmenter=segmenter).groups) == 1
    with pytest.raises(SegmentationUnavailable, match="runtime or model error"):
        detect_merge_candidates(source("sinh viên học!"), segmenter=segmenter)

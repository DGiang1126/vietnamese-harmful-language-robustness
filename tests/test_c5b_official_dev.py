import json

import pytest

from src.data import c5_c3_aligned as method, c5b_official_dev as official


def witness(source, profile, edits, rendered):
    return json.loads(method.compact(method.Recipe(source, profile, tuple(edits), rendered).witness()))


def test_exact_part1_replay_preserves_nfd_whitespace_and_recipe_id():
    source = method.Source("dev_000007", 1, "  a\u0301\tcâu\nchữ  ")
    profile = method.PART1[0]
    a = source.canonical.index("câu")
    literal = method.Literal("cau", (method.Binding("synthetic", warnings=("fixture",)),))
    pos = method.Position("p0", a, a + 3, "câu", (literal,))
    rendered = "  a\u0301\tcau\nchữ  "
    w = witness(source, profile, [method.Edit(pos, literal)], rendered)
    actual, _ = official.replay_witness(source, profile, w, {"p0": pos})
    assert actual.encode("utf-8") == rendered.encode("utf-8")
    assert method.digest(actual) == w["rendered_sha256"]
    assert json.loads(official.json_line({"input_text": actual}))["input_text"] == rendered
    tampered = {**w, "rendered_sha256": "0" * 64}
    with pytest.raises(ValueError, match=r"dev_000007/teencode_v8/.*SHA-256"):
        official.replay_witness(source, profile, tampered, {"p0": pos})
    with pytest.raises(ValueError, match=r"dev_000007/teencode_v8/"):
        official.replay_witness(source, profile, w, {})


def test_part2_cumulative_prefix_and_original_position_replay():
    source = method.Source("dev_000073", 2, "aa bb cc")
    profile = method.PROFILES["SPACING_SPLIT_K123_v1"]
    positions = {}
    edits = []
    for i, char in enumerate("abc"):
        literal = method.Literal(f"{char} {char}", (method.Binding("synthetic"),))
        pos = method.Position(f"p{i}", 3*i, 3*i + 2, char*2, (literal,), origin="G")
        positions[pos.id] = pos
        edits.append(method.Edit(pos, literal))
    rendered = ("aa bb cc", "a a bb cc", "a a b b cc", "a a b b c c")
    witnesses = [witness(source, profile, edits[:k], text) for k, text in enumerate(rendered)]
    official.validate_quartet(witnesses, source.source_id)
    assert [official.replay_witness(source, profile, w, positions)[0] for w in witnesses] == list(rendered)
    broken = [*witnesses[:2], {**witnesses[2], "edits": witnesses[2]["edits"][::-1]}, witnesses[3]]
    with pytest.raises(ValueError, match="cumulative"):
        official.validate_quartet(broken, source.source_id)


def test_frozen_clean_identity_distinguishes_source_and_track_with_identical_text():
    scheme = {"clean_prefix": "c5b_p1_clean_", "clean_hash_domain": "c5b-dev-p1-clean-v1"}
    source = method.Source("dev_000007", 0, "Câu chuẩn")
    other = method.Source("dev_000008", 0, source.canonical)
    sid = official.clean_record_id(source, "EL51", scheme)
    assert sid.startswith("c5b_p1_clean_") and sid == official.clean_record_id(source, "EL51", scheme)
    assert len({sid, official.clean_record_id(other, "EL51", scheme),
                official.clean_record_id(source, "OBF_v7", scheme)}) == 3

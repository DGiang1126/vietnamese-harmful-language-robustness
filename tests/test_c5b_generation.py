from collections import Counter
from dataclasses import replace
import json

import pytest

from scripts.c5b_generate_perturbed_dev import P1_NAME, P2_NAME, projection, write_and_verify
from src.data import c5b_generation as gen, c5b_coverage as audit


def make_case():
    text = "a\u0301 abc def ghi"
    view = audit.coordinate_map(text)
    source = dict(source_id="dev_000007", label_id="0", free_text=text, label_normalized_text=text)
    track = audit.TRACK_BY_PROFILE["OBF_SEP_DEV"]
    hits = [(2, 5, ("a.b.c", "a-b-c", "a_b_c"), "OBF_SEP", [], ""),
            (6, 9, ("d.e.f",), "OBF_SEP", [], ""), (10, 13, ("g.h.i",), "OBF_SEP", [], "")]
    measured = audit.audit_track(text, view, hits, track)
    evidence = dict(part1=measured["part1"], nested=measured["severity"],
                    holds=measured["holds"], positions=measured["positions"], E=3, part1_E=3)
    return source, view, track, hits, evidence


def test_part1_keeps_all_admitted_forms_at_one_position_and_part2_replays_exact_prefixes(tmp_path):
    source, view, track, hits, evidence = make_case()
    case = gen.bind_case(source, view, track, evidence, hits, Counter(), Counter())
    denominator = {(source["source_id"], track.phenomenon): 3}
    part1 = list(gen.part1_rows([case], denominator))
    assert len(part1) == 3 and {r["original_position_id"] for r in part1} == {"3:6"}
    assert {r["perturbed_text"] for r in part1} == {"a\u0301 " + x + " def ghi" for x in ("a.b.c", "a-b-c", "a_b_c")}
    severity = list(gen.severity_rows([case]))
    assert [r["k"] for r in severity] == [0, 1, 2, 3]
    assert severity[0]["canonical_text"] == severity[0]["perturbed_text"] == source["label_normalized_text"]
    assert [len(json.loads(r["applied_original_positions"])) for r in severity] == [0, 1, 2, 3]
    assert len({r["perturbed_text"] for r in severity}) == 4
    for name, rows, fields in ((P1_NAME, part1, gen.P1_FIELDS), (P2_NAME, severity, gen.P2_FIELDS)):
        factory = lambda: iter(rows)
        projected = projection(fields, factory)
        manifest = write_and_verify(tmp_path / name, fields, factory, projected, Counter())
        assert projected["sha256"] == manifest["sha256"]


def test_preflight_stops_when_pinned_severity_replacement_cannot_be_replayed():
    source, view, track, hits, evidence = make_case()
    evidence["nested"]["replacement_sha256"][2] = "0" * 64
    with pytest.raises(ValueError, match="does not resolve uniquely"):
        gen.bind_case(source, view, track, evidence, hits, Counter(), Counter())


def test_aligned_generation_rejects_legacy_authority_resource_drift_and_source_drift(tmp_path):
    from dataclasses import replace
    from src.data import c5_c3_aligned as method, c5_c3_aligned_io as io, c5_c3_aligned_positions as pos

    source = method.Source("dev_900001", 0, "x")
    pools = {source.source_id: pos.PositionPools({p.id: () for p in method.PART1},
                                                 {p.id: () for p in method.PART2}, {})}
    out = tmp_path / "coverage"
    pin = tmp_path / "rule"
    pin.write_bytes(b"frozen")
    pins = {pin.as_posix(): io._sha(pin)}
    io.write_split(out, (source,), pools, "DEV", {}, pins)
    manifest = out / io.MANIFEST
    sha = io._sha(manifest)
    io.verify_dev_manifest(manifest, sha, (source,), {}, pins)
    with pytest.raises(ValueError, match="Legacy or conflicting"):
        io.verify_dev_manifest(manifest, sha, (replace(source, label_id=1),), {}, pins)
    payload = json.loads(manifest.read_bytes())
    manifest.write_text(json.dumps({**payload, "schema": "c5b-clean-dev-coverage-v1"}), encoding="utf8")
    with pytest.raises(ValueError, match="Legacy or conflicting"):
        io.verify_dev_manifest(manifest, io._sha(manifest), (source,), {}, pins)
    manifest.write_text(json.dumps(payload), encoding="utf8")
    pin.write_bytes(b"different")
    with pytest.raises(ValueError, match="SHA-256 drift"):
        io.verify_dev_manifest(manifest, io._sha(manifest), (source,), {}, pins)


def test_balanced_is_source_distinct_and_stops_each_insufficient_phenomenon(monkeypatch):
    monkeypatch.setattr(gen, "BALANCED_PER_LABEL", 1)
    source, view, track, hits, evidence = make_case()
    case = gen.bind_case(source, view, track, evidence, hits, Counter(), Counter())
    hate = replace(case, source=dict(source, source_id="dev_000008", label_id="2"))
    off = replace(case, source=dict(source, source_id="dev_000009", label_id="1"))
    ids, avail, blocked = gen.balanced_ids([case, case, hate, off])
    assert avail[track.phenomenon] == {"CLEAN": 1, "OFFENSIVE": 1, "HATE": 1}
    assert {r["source_id"] for r in ids} == {"dev_000007", "dev_000008", "dev_000009"}
    assert len(blocked) == 6 and track.phenomenon not in blocked

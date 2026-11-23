from hashlib import sha256

import pytest

from src.data import c5a_official_train as train
from src.data.c5a_allocation_repair import CollisionGuard, RAW


def fixture_row():
    source = train.method.Source("train_000009", 0, 'Việt "được"\n')
    profile = train.method.PROFILES["abbreviation_v8"]
    binding = train.method.Binding("fixture_rule", "fixture_mapping")
    literal = train.method.Literal("đc", (binding,))
    position = train.method.Position("fixture_position", 6, 10, "được", (literal,))
    edits = (train.method.Edit(position, literal),)
    recipe = train.method.Recipe(source, profile, edits, 'Việt "đc"\n')
    spec = dict(recipe_id=recipe.id, source_id=source.source_id, allocation_ordinal="1", profile=profile.id,
                phenomenon=profile.phenomenon, k="1", label_id="0", operator=profile.operator, route=profile.route,
                witness=train.method.compact(recipe.witness()), footprints="[null]", canonical_sha256=source.canonical_sha256,
                rendered_sha256=train.method.digest(recipe.rendered), source_sha256="b" * 64, split="TRAIN",
                label_preservation=train.method.ASSUMPTION, source_pool="STEP3_BASELINE", retention="RETAINED_V1")
    raw = dict(source_hash="b" * 64, label_id=0, original_text='=Việt "được"\r\n', split="TRAIN", source_row_index=9, provenance="fixture")
    return train.materialize(spec, source, raw, {"pool": "fixture"}, {"authority": "c" * 64}, edits,
                             allocation_sha="a" * 64, revision="fixture", run_id="fixture")


def test_native_row_and_typed_readback_preserve_complete_text(tmp_path):
    row = fixture_row()
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for path in (a, b):
        train.write_datasets(path, [row])
    assert list(train.read_csv_dataset(a / train.CSV)) == list(train.read_jsonl_dataset(a / train.JSONL)) == [row]
    for name in (train.CSV, train.JSONL):
        assert sha256((a / name).read_bytes()).digest() == sha256((b / name).read_bytes()).digest()
    assert row["original_raw_text"] == '=Việt "được"\r\n' and row["perturbed_text"] == 'Việt "đc"\n'


@pytest.mark.parametrize("text", ['Việt "đc"\n', ' Việt "đc"\t'])
def test_file_qa_rejects_exact_and_technical_original_train_collisions(text):
    row = fixture_row()
    quota = ({"abbreviation": 1}, {0: 1}, {1: 1})
    expected = ([row], [row["recipe_id"]])
    assert train.verify_records(*expected, CollisionGuard({}), "a" * 64, expected_sources=1, marginals=quota)["rows"] == 1
    with pytest.raises(ValueError, match=row["recipe_id"]):
        train.verify_records(*expected, CollisionGuard({RAW: [("train_000022", text)]}), "a" * 64, expected_sources=1, marginals=quota)


def test_readback_rejects_wrong_selected_recipe_identity():
    row = fixture_row()
    with pytest.raises(ValueError, match="order or recipe ID"):
        train.verify_records([row], ["another-recipe"], CollisionGuard({}), "a" * 64, expected_sources=1)

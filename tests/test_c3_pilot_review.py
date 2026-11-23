"""Synthetic review evidence; real integration is read-only when supplied."""
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import sys

import pytest
from openpyxl import load_workbook
from openpyxl.utils.datetime import MAC_EPOCH, to_excel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from src.data import c3_pilot_review as review
import c3_prepare_review_preview as preview
import c3_reconcile_pilot_qa as workflow


def write_review(path, clean, identity, decisions, *, serial=False):
    preview.create_workbook(path, clean, identity)
    b = load_workbook(path)
    b["Overview"]["A1"] = review.SCOPE + " (PREVIEW_ONLY)"
    sheet = b["Review Items"]
    for n, decision in enumerate(decisions, 2):
        sheet.cell(n, 15, decision)
        sheet.cell(n, 16, f"SYNTHETIC_ONLY: {identity}; reason {n}")
        sheet.cell(n, 17, identity)
        sheet.cell(n, 18, to_excel(datetime(2026, 10, 8)) if serial else "2026-10-09")
    b.save(path); b.close()


@pytest.fixture
def evidence(tmp_path):
    candidates = []
    for n in range(5):
        candidates.append(dict(source_id=f"synthetic_{n}", canonical_text="Đẹp thật!", label=str(n % 3),
            phenomenon="elongation", subtype="", position_id=f"synthetic_p{n}", start_char="0", end_char="3",
            canonical_unit="Đẹp", candidate_variants='["Đẹpppp"]', num_candidate_variants="1",
            rule_id="SYNTHETIC_ONLY", eligibility_status="candidate", reason_code="SYNTHETIC_ONLY",
            review_note="", config_version="synthetic-v1"))
    clean = preview.explode_candidates(candidates)
    g, t = tmp_path / "giang.xlsx", tmp_path / "tin.xlsx"
    write_review(g, clean, "Giang", ["eligible", "uncertain", "rejected", "eligible", "rejected"])
    write_review(t, clean, "Tín", ["eligible", "uncertain", "rejected", "uncertain", "eligible"], serial=True)
    return dict(clean=clean, giang=g, tin=t, tmp=tmp_path)


def imported(e):
    return (review.import_review(e["giang"], e["clean"], "Giang"),
            review.import_review(e["tin"], e["clean"], "Tín"))


def mutate(path, change):
    b = load_workbook(path)
    change(b)
    b.save(path); b.close()


def test_row_reorder_date_conversion_and_raw_evidence_preserved(evidence):
    e = evidence
    before = workflow.sha256(e["tin"])
    original = review.import_review(e["tin"], e["clean"], "Tín")
    assert workflow.sha256(e["tin"]) == before
    def reorder(book):
        s = book["Review Items"]
        rows = list(s.values)[1:]
        for n, row in enumerate(reversed(rows), 2):
            for c, value in enumerate(row, 1): s.cell(n, c, value)
    mutate(e["tin"], reorder)
    assert review.import_review(e["tin"], e["clean"], "Tín") == original
    assert {r["review_date"] for r in original.values()} == {"2026-10-08"}
    assert {r["review_date_input_type"] for r in original.values()} == {"int"}


@pytest.mark.parametrize("column", range(1, 15))
def test_every_immutable_field_rejected(evidence, column):
    e = evidence
    mutate(e["giang"], lambda b: b["Review Items"].cell(2, column, "MODIFIED"))
    with pytest.raises(review.ReviewValidationError):
        review.import_review(e["giang"], e["clean"], "Giang")


@pytest.mark.parametrize("kind", ["missing", "duplicate", "extra", "formula_reference", "formula_review"])
def test_id_partition_and_formulas_rejected(evidence, kind):
    e = evidence
    def change(book):
        s = book["Review Items"]
        if kind == "missing": s.delete_rows(2)
        elif kind == "duplicate": s.append([c.value for c in s[2]])
        elif kind == "extra":
            row = [c.value for c in s[2]]; row[0] = "EXTRA_ID"; s.append(row)
        elif kind == "formula_reference": s["E2"] = "=1+1"
        else: s["P2"] = '= "reason"'
    mutate(e["giang"], change)
    with pytest.raises(review.ReviewValidationError):
        review.import_review(e["giang"], e["clean"], "Giang")


@pytest.mark.parametrize("column,value", [(15,""),(15,"approved"),(16,""),(16," "),
    (16,12),(17,"Tin"),(17,""),(18,""),(18,"2026-02-30"),(18,True),(18,-1),(18,60),
    (18,"2026-10-09T00:00:00"),(18,"09/10/2026")])
def test_invalid_reviewer_fields_fail_closed(evidence, column, value):
    e = evidence
    mutate(e["giang"], lambda b: b["Review Items"].cell(2,column,value))
    with pytest.raises(review.ReviewValidationError):
        review.import_review(e["giang"], e["clean"], "Giang")


def test_excel_epoch_1904_and_dates():
    assert review.normalize_date(to_excel(datetime(2026,10,8), MAC_EPOCH),MAC_EPOCH) == "2026-10-08"
    assert review.normalize_date(datetime(2026,10,9)) == "2026-10-09"
    assert review.normalize_date("2026-10-09") == "2026-10-09"
    with pytest.raises(review.ReviewValidationError): review.normalize_date(float("nan"))


def test_consensus_all_decisions_and_disagreement_pairing(evidence):
    g,t = imported(evidence)
    rows, summary = review.reconcile(evidence["clean"],g,t)
    assert summary["consensus_count"] == 3 and summary["disagreement_count"] == 2
    assert summary["consensus_decisions"] == {"eligible":1,"uncertain":1,"rejected":1}
    assert summary["raw_agreement"] == .6
    assert all(r["giang_reason"] == g[r["review_id"]]["reviewer_reason"]
               and r["tin_reason"] == t[r["review_id"]]["reviewer_reason"] for r in rows)


def completed_joint(e, rows):
    references = review.adjudication_references(rows)
    path = e["tmp"] / "joint.xlsx"
    workflow.create_adjudication_template(path,references,["Giang","Tín"])
    def fill(book):
        s=book["Joint Adjudication"]
        for n, decision in enumerate(("eligible","uncertain"),2):
            s.cell(n,21,decision); s.cell(n,22,"SYNTHETIC_SIGNOFF_ONLY")
            s.cell(n,23,"Giang; Tín"); s.cell(n,24,"2026-10-09")
    mutate(path,fill)
    return path,references


def test_draft_not_final_signoff_and_full_partition(evidence):
    g,t=imported(evidence); rows,_=review.reconcile(evidence["clean"],g,t)
    references=review.adjudication_references(rows)
    path=evidence["tmp"] / "blank.xlsx"
    workflow.create_adjudication_template(path,references,["Giang","Tín"])
    joint,state=review.import_adjudication(path,references,["Giang","Tín"])
    assert state["incomplete"] == 2 and not state["ready"]
    with pytest.raises(review.AdjudicationIncomplete): review.finalize_rows(rows,joint,state)
    path,references=completed_joint(evidence,rows)
    joint,state=review.import_adjudication(path,references,["Giang","Tín"])
    final,eligible=review.finalize_rows(rows,joint,state)
    assert len(final)==5 and len({r["review_id"] for r in final})==5 and len(eligible)==2
    assert Counter(r["final_decision"] for r in final)=={"eligible":2,"uncertain":2,"rejected":1}
    assert all(r["validation_status"]=="PILOT_QA_ONLY" and not r["official_human_validation"] for r in final)
    for before,after in zip(rows,final):
        assert all(before[k]==after[k] for k in before)


@pytest.mark.parametrize("column,value", [(21,"approved"),(22,"") ,(23,"Giang"),
    (23,"Giang; Giang"),(24,"2026-02-30"),(24,""),(5,"MODIFIED"),(16,"CHANGED_REASON"),(21,"=1+1")])
def test_invalid_joint_fields_and_reference_changes(evidence,column,value):
    g,t=imported(evidence); rows,_=review.reconcile(evidence["clean"],g,t)
    path,refs=completed_joint(evidence,rows)
    mutate(path,lambda b:b["Joint Adjudication"].cell(2,column,value))
    with pytest.raises(review.ReviewValidationError):
        joint,state=review.import_adjudication(path,refs,["Giang","Tín"])
        review.finalize_rows(rows,joint,state)


def test_missing_duplicate_extra_joint_and_final_partition(evidence):
    g,t=imported(evidence); rows,_=review.reconcile(evidence["clean"],g,t)
    path,refs=completed_joint(evidence,rows)
    joint,state=review.import_adjudication(path,refs,["Giang","Tín"])
    with pytest.raises(review.ReviewValidationError): review.finalize_rows(rows,{},state)
    with pytest.raises(review.ReviewValidationError): review.finalize_rows(rows+[rows[0]],joint,state)
    mutate(path,lambda b:b["Joint Adjudication"].append([c.value for c in b["Joint Adjudication"][2]]))
    with pytest.raises(review.ReviewValidationError): review.import_adjudication(path,refs,["Giang","Tín"])


def snapshot_files(e):
    clean_path=e["tmp"] / "clean.csv"; preview.write_csv(clean_path,e["clean"])
    groups=__import__("c3_prepare_pilot_qa").group_items(e["clean"])
    manifest=dict(scope=review.SCOPE,official_human_validation=False,
        selected_review_ids=[r["review_id"] for r in e["clean"]],
        selected_source_ids=sorted({r["source_id"] for r in e["clean"]}),
        selected_phenomenon_positions=[dict(source_id=k[0],phenomenon=k[1],start_char=k[2],end_char=k[3],
            position_id=r[0]["position_id"],review_ids=[i["review_id"] for i in r]) for k,r in groups.items()],
        counts=dict(total_items=5,total_sources=5,total_phenomenon_positions=5),
        input=dict(path=str(clean_path.resolve()),sha256=workflow.sha256(clean_path)),
        provenance=dict(file_sha256={"scripts/c3_prepare_review_preview.py":workflow.sha256(ROOT / "scripts/c3_prepare_review_preview.py")}))
    manifest_path=e["tmp"] / "manifest.json"; workflow.save_json(manifest_path,manifest)
    return clean_path,manifest_path


def test_synthetic_end_to_end_hashes_no_overwrite_and_no_official_leakage(evidence):
    e=evidence; clean,manifest=snapshot_files(e)
    snapshot=workflow.load_snapshot(clean,manifest,e["giang"],e["tin"],"Giang","Tín",expected_items=5)
    before=dict(snapshot["input_sha256"])
    output=e["tmp"] / "reconciliation"
    workflow.publish_reconciliation(snapshot,output)
    with pytest.raises(review.ReviewValidationError,match="already exists"):
        workflow.publish_reconciliation(snapshot,output)
    with pytest.raises(review.AdjudicationIncomplete):
        workflow.publish_finalization(snapshot,output,output / "adjudication/joint_adjudication_PILOT_QA_ONLY.xlsx",e["tmp"] / "blocked")
    assert not (e["tmp"] / "blocked").exists()
    joint,_=completed_joint(e,snapshot["rows"])
    final_output=e["tmp"] / "finalized"
    result=workflow.publish_finalization(snapshot,output,joint,final_output)
    assert result["status"]=="FINALIZED_PILOT_QA_ONLY" and result["total"]==5
    assert result["input_sha256"]["completed_joint_adjudication"]==workflow.sha256(joint)
    assert before=={name:workflow.sha256(path) for name,path in snapshot["inputs"].items()}
    for name,digest in result["output_sha256"].items(): assert workflow.sha256(final_output / name)==digest
    assert all("PILOT_QA_ONLY" in p.name for p in final_output.iterdir())
    with pytest.raises(review.ReviewValidationError,match="already exists"):
        workflow.publish_finalization(snapshot,output,joint,final_output)
    with pytest.raises(ValueError): workflow.safe_output(ROOT / "data/processed/forbidden_qa",[])
    mutate(e["giang"],lambda b:b["Review Items"].cell(2,16,"CHANGED"))
    with pytest.raises(review.ReviewValidationError,match="hash changed"): workflow.verify_inputs(snapshot)


def test_bundle_hash_corruption_and_pilot_expectations(evidence):
    e=evidence; clean,manifest=snapshot_files(e)
    snapshot=workflow.load_snapshot(clean,manifest,e["giang"],e["tin"],"Giang","Tín",expected_items=5)
    with pytest.raises(review.ReviewValidationError,match="expected reconciliation mismatch"):
        workflow.assert_pilot_v1(snapshot)
    output=e["tmp"] / "bundle"; workflow.publish_reconciliation(snapshot,output)
    p=output / "reconciliation" / workflow.STATE_NAME
    p.write_text(p.read_text(encoding="utf-8")+" ",encoding="utf-8")
    with pytest.raises(review.ReviewValidationError,match="output hash mismatch"):
        workflow.load_reconciliation_bundle(output,snapshot)


def test_zero_disagreements_template_and_explicit_cli_paths(evidence):
    path=evidence["tmp"] / "empty.xlsx"
    workflow.create_adjudication_template(path,[],["Giang","Tín"])
    _,state=review.import_adjudication(path,[],["Giang","Tín"])
    assert state["ready"] and state["total"]==0
    with pytest.raises(SystemExit): workflow.main(["reconcile"])


def test_real_completed_reviews_read_only():
    configured = {key: os.environ.get(f"C3_PILOT_QA_{key}") for key in
                  ("GIANG_WORKBOOK", "TIN_WORKBOOK", "GIANG_REVIEWER", "TIN_REVIEWER")}
    if not all(configured.values()):
        pytest.skip("Explicit workbook paths and reviewer identities required via C3_PILOT_QA_* environment")
    g=Path(configured["GIANG_WORKBOOK"])
    t=Path(configured["TIN_WORKBOOK"])
    if not g.exists() or not t.exists(): pytest.skip("Completed Pilot workbooks required; no fixture copies")
    before={str(p):workflow.sha256(p) for p in (g,t)}
    snapshot=workflow.load_snapshot(ROOT / "tmp/c3_pilot_qa_v1/pilot_qa_items.csv",
        ROOT / "tmp/c3_pilot_qa_v1/pilot_qa_manifest.json",g,t,
        configured["GIANG_REVIEWER"],configured["TIN_REVIEWER"])
    workflow.assert_pilot_v1(snapshot)
    assert snapshot["summary"]["consensus_decisions"]=={"eligible":78}
    assert before=={str(p):workflow.sha256(p) for p in (g,t)}

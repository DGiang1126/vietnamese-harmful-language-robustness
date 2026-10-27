"""Execute the reconciled EL51 mechanical matrix, never an official benchmark.

Only known scenario IDs have executable adapters. Expected operator literals are
copied from the pinned readiness matrix, never computed by the operator itself.
Archived source paths are explicit certification inputs, not runtime resources.
"""
from __future__ import annotations

import argparse
import copy
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import traceback
import unicodedata as U
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import pandas as pd
import yaml
from src.eligibility.candidate_utils import CANDIDATE_COLUMNS
from src.eligibility.elongation_detector import (
    CONTEXT_POLICY, DEFAULT_TARGET_CONFIG, RULE_ID, detect_elongation_candidates,
    load_elongation_targets, resource_provenance,
)
from src.eligibility.tc_abb_release import checked_ref, nfc_boundaries, sha256
from src.eligibility.release_audit import validate_profile
from src.perturbations.elongation import elongate_final_grapheme

FIXTURES = ROOT / "tests/fixtures"
MATRIX = FIXTURES / "elongation_operator_certification_v2.csv"
AUTHORITY = FIXTURES / "elongation_authority_v2.json"
HISTORICAL = FIXTURES / "elongation_targets_v1.yaml"
MATRIX_SHA = "b310f7a7b9772e07050865ef02198ac63e3ad98cf256e8391ad173d90c88688b"
AUTHORITY_SHA = "95ba435c103063207cae3f149856d025045ff4bcb708916e470a3154c09e2c52"
ORIGINAL_MATRIX_SHA = "f1b01ecaf690de25dc9c4f5ae1d6e24ad40901b7ab105d01216e5a0646dc8b8f"
EL20_SHA = "7d928e513f009ac2eb33904464a684b79a5630d2735eb158d6e8c3eb40331066"
DEPENDENCIES = (
    "src/perturbations/elongation.py", "src/perturbations/keyboard.py",
    "src/eligibility/candidate_utils.py", "src/eligibility/elongation_detector.py",
    "scripts/05_run_eligibility.py", "scripts/certify_elongation_resource.py",
)
T = unittest.TestCase()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def revision():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
        env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"), text=True).strip()


def authority():
    require(sha256(AUTHORITY) == AUTHORITY_SHA, "Pinned authority fixture changed")
    return json.loads(AUTHORITY.read_text("utf-8"))


def matrix_rows(path=MATRIX):
    require(sha256(path) == MATRIX_SHA, "Derived matrix changed; reconcile and review explicitly")
    rows = read_csv(path)
    require(len(rows) == len({r["test_id"] for r in rows}) == 170, "170 unique scenarios required")
    return rows


def validate_manifest(manifest):
    require(manifest.get("scope") == authority(), "Authority/identity/evidence binding mismatch")
    require(manifest.get("resource_sha256") == sha256(DEFAULT_TARGET_CONFIG), "Resource SHA mismatch")
    require(manifest.get("release_authorized") is False, "No release authority")
    require(manifest.get("contextual_eligibility") == "NOT_ESTABLISHED", "No occurrence approval")
    require(manifest.get("official_benchmark_authorized") is False, "No benchmark authority")
    # All 31 retain their original reason reference, no duplicated narratives.
    for item in manifest["scope"]["approved"]:
        require(item["context_review_required"] is True, "Human context review required")
        require(item["primary_evidence_id"] != "V2_VLN_PAIR_000140", "Excluded evidence in support")
    return manifest


def make_receipt(config_path=DEFAULT_TARGET_CONFIG, *, purpose="certification"):
    return dict(resource_provenance(load_elongation_targets(config_path)),
        schema="g2-el-mechanical-receipt-v1", purpose=purpose, code_revision=revision(),
        code_sha256={p: sha256(ROOT/p) for p in DEPENDENCIES},
        runtime={"python": platform.python_version(), "unicode": U.unidata_version,
                 "pandas": pd.__version__, "pyyaml": yaml.__version__},
        input_sha256=sha256(MATRIX), config_path=str(Path(config_path).resolve()),
        output_sha256={})


def validate_receipt(receipt, *, config_path=DEFAULT_TARGET_CONFIG, output_paths=None):
    expected = resource_provenance(load_elongation_targets(config_path))
    for key, value in expected.items():
        require(receipt.get(key) == value, "Receipt policy/resource mismatch: " + key)
    require(receipt.get("purpose") in {"candidate", "certification"}, "Receipt purpose missing")
    require(bool(receipt.get("code_revision")) and len(receipt["code_revision"]) == 40, "Code revision missing")
    pins = receipt.get("code_sha256", {})
    # Candidate CLI has no dependency on certification code.
    required = DEPENDENCIES if receipt["purpose"] == "certification" else DEPENDENCIES[:-1]
    require(all(pins.get(p) == sha256(ROOT/p) for p in required), "Receipt code/dependency mismatch")
    require(receipt.get("runtime", {}).get("unicode") == U.unidata_version, "Runtime metadata missing")
    input_hash = receipt.get("input_sha256") or receipt.get("input", {}).get("sha256")
    require(isinstance(input_hash, str) and len(input_hash) == 64, "Input SHA missing")
    if output_paths is not None:
        outputs = receipt.get("output_sha256", receipt.get("outputs", {}))
        require(outputs == {str(Path(p).resolve()): sha256(p) for p in output_paths}, "Output SHA mismatch")


def validate_complete(rows, expected_ids):
    require(len(rows) == len(expected_ids) == 170, "Incomplete certification")
    require({r["test_id"] for r in rows} == set(expected_ids), "Scenario IDs differ")
    require(len({r["test_id"] for r in rows}) == len(rows), "Duplicate result IDs")
    require(all(r["status"] == "PASS" for r in rows), "Not all scenarios PASS")


def safe_output(path, protected_directories=()):
    path = Path(path).resolve()
    require(not path.exists(), "Refuse existing output directory")
    require(not path.is_relative_to(ROOT), "Certification outputs must be outside repository")
    require(not any(path == Path(p).resolve() or path.is_relative_to(Path(p).resolve())
                    for p in protected_directories), "Refuse protected input/archive output")
    return path


def context(manifest=None, historical_config=HISTORICAL):
    # Unit-test mode uses pinned test fixtures; actual certification supplies the
    # full external before-state/authority manifest and independently archived EL20.
    if manifest is None:
        manifest = {"scope": authority(), "resource_sha256": sha256(DEFAULT_TARGET_CONFIG),
                    "release_authorized": False, "official_benchmark_authorized": False,
                    "contextual_eligibility": "NOT_ESTABLISHED",
                    "protected_files": {str(HISTORICAL): EL20_SHA, str(AUTHORITY): AUTHORITY_SHA}}
    validate_manifest(manifest)
    require(sha256(historical_config) == EL20_SHA, "Historical EL20 hash mismatch")
    return {"manifest": manifest, "historical": Path(historical_config), "rows": matrix_rows(),
            "config": yaml.safe_load(DEFAULT_TARGET_CONFIG.read_text("utf-8"))}


def frame(text, sid="SYN_EL51", label="CLEAN"):
    return pd.DataFrame([{"source_id": sid, "canonical_draft": text, "label": label}])


def detect(text, **kw):
    return detect_elongation_candidates(frame(text), **kw)


def reject(call, *args, contains=None, **kwargs):
    try:
        call(*args, **kwargs)
    except ValueError as error:
        if contains:
            T.assertIn(contains, str(error))
        return str(error)
    raise AssertionError("Expected ValueError refusal")


def config_fixture(config, callback=load_elongation_targets, *, raw=None):
    with tempfile.TemporaryDirectory(prefix="EL51_CONFIG_QA_") as tmp:
        path = Path(tmp)/"config.yaml"
        path.write_text(raw if raw is not None else yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
        return callback(path)


def synthetic_bundle(tmp):
    # Reuse release-contract fixtures with explicit SYNTHETIC_QA_ONLY authority.
    # These are unit API checks; no official runner/population is executed here.
    if str(ROOT/"tests") not in sys.path:
        sys.path.insert(0, str(ROOT/"tests"))
    from test_tc_abb_release_contract import SyntheticBundle
    from contextlib import redirect_stdout
    with redirect_stdout(io.StringIO()):
        return SyntheticBundle(tmp)


def check_detector(number, row, ctx):
    if number in {1, 2, 3, 4, 7, 8, 9}:
        expected = {1:[(0,2,"em"),(3,6,"xem"),(19,21,"Em")],
                    2:[(0,2,"em"),(40,42,"em")],3:[(0,2,"em"),(15,17,"em")],
                    4:[(0,2,"em")],7:[(5,8,"đẹp")],8:[(0,3,"đẹp")],9:[(5,7,"em")]}
        out = detect(row["input"])
        T.assertEqual(list(zip(out.start_char, out.end_char, out.canonical_unit)), expected[number])
        if number in {8, 9}:
            r=out.iloc[0];v=json.loads(r.candidate_variants)[0]
            T.assertEqual(v, "đẹpppp" if number == 8 else "emmmm")
            T.assertEqual(r.canonical_text[:r.start_char]+v+r.canonical_text[r.end_char:],
                          "đẹpppp🙂" if number == 8 else "Xin, emmmm!")
    elif number in {5, 6}:
        out=detect(row["input"]);T.assertEqual(len(out),1);r=out.iloc[0]
        text, bounds=nfc_boundaries(row["input"])
        T.assertEqual(text, "á đẹp" if number == 5 else "quá!")
        T.assertEqual((r.start_char,r.end_char), (2,5) if number == 5 else (0,3))
        T.assertEqual((bounds[r.start_char],bounds[r.end_char]), (3,6) if number == 5 else (0,4))
        variant=json.loads(r.candidate_variants)[0]
        T.assertEqual(variant, "đẹpppp" if number == 5 else "quáaaa")
        T.assertEqual(row["input"][:bounds[r.start_char]]+variant+row["input"][bounds[r.end_char]:],
                      "a\u0301 đẹpppp" if number == 5 else "quáaaa!")
    elif number == 10:
        targets=ctx["manifest"]["scope"]["targets"];out=detect(" ".join(targets))
        T.assertEqual(out.canonical_unit.tolist(),targets)
        oracle={r["input"]:r["expected_output_or_behavior"] for r in ctx["rows"] if r["test_id"].startswith("EL51-NFC-")}
        T.assertEqual([json.loads(v)[0] for v in out.candidate_variants],[oracle[t] for t in targets])
        T.assertEqual((out.position_id.nunique(),set(out.config_version),set(out.eligibility_status)),(51,{"v2"},{"candidate"}))
    elif number == 11:
        out=detect("đẹp em dịch");T.assertEqual(out.canonical_unit.tolist(),["đẹp","em"])
        T.assertEqual(set(out.config_version),{"v2"})
        T.assertEqual(out.attrs["elongation_provenance"]["config_sha256"],sha256(DEFAULT_TARGET_CONFIG))
    elif number == 12:
        df=pd.concat([frame("em đẹp",sid="SYN_A"),frame("nhé",sid="SYN_B",label="HATE")])
        a=detect_elongation_candidates(df);b=detect_elongation_candidates(df.iloc[::-1])
        pd.testing.assert_frame_equal(a.sort_values("position_id").reset_index(drop=True),b.sort_values("position_id").reset_index(drop=True))
        pd.testing.assert_frame_equal(a,detect_elongation_candidates(df))
    elif number == 13:
        a=detect("đẹp");b=detect("đẹp",config_path=ctx["historical"])
        T.assertEqual(a.position_id.tolist(),b.position_id.tolist());T.assertEqual(a.rule_id.tolist(),[RULE_ID])
        T.assertNotEqual(a.attrs["elongation_provenance"]["config_sha256"],b.attrs["elongation_provenance"]["config_sha256"])
    elif number == 14:
        for f in [frame("").iloc[:0],frame(""),frame(" "),frame(None)]:
            out=detect_elongation_candidates(f);T.assertTrue(out.empty);T.assertEqual(list(out),CANDIDATE_COLUMNS)
    elif number == 15:
        for f in [pd.concat([frame("em")]*2),frame("em",sid=""),frame("em",label=3),frame(42)]:
            reject(detect_elongation_candidates,f)
    elif number == 16:
        for text in ["phim hay", "em hay tao"]:
            out=detect(text);T.assertIn("hay",out.canonical_unit.tolist())
            T.assertEqual(set(out.eligibility_status),{"candidate"});T.assertTrue(all("human" in s for s in out.review_note))
    elif number == 17:
        out=detect("Em EM eM em");T.assertEqual(out.canonical_unit.tolist(),["Em","EM","eM","em"])
        T.assertEqual([json.loads(v)[0] for v in out.candidate_variants],["Emmmm","EMMMM","eMMMM","emmmm"])
    elif number == 18:
        return reject(nfc_boundaries,row["input"],contains="UNSUPPORTED_NORMALIZATION")
    else:
        raise ValueError("Unknown detector adapter")
    return "All literal span/schema/variant/status assertions passed"


def check_contract(n, ctx):
    cfg=ctx["config"];manifest=ctx["manifest"];scope=manifest["scope"]
    if n == 1:
        c=load_elongation_targets();T.assertEqual((c.version,c.status,len(c.targets)),("v2","candidate",51))
        T.assertEqual(list(c.targets),scope["targets"])
    elif n == 2:
        c=load_elongation_targets(ctx["historical"]);T.assertEqual((c.version,c.status,len(c.targets)),("v1","frozen",20))
        for update in [{"version":"v1"},{"status":"frozen"},{"version":"v3"}]:
            reject(config_fixture,cfg|update)
    elif n in {3,4,5,6,7}:
        bad=copy.deepcopy(cfg)
        if n == 3:bad["targets"].pop()
        if n == 4:bad["targets"].append("dịch")
        if n == 5:bad["targets"][-1]="mới"
        if n == 6:
            for replacement in ["NÀY","này","NÀO"]:
                b=copy.deepcopy(cfg);b["targets"][0]=replacement;reject(config_fixture,b)
            return "Duplicate and case-alias substitutions refused"
        if n == 7:bad["targets"][0]=U.normalize("NFD",bad["targets"][0])
        return reject(config_fixture,bad)
    elif n == 8:
        for update in [{"phenomenon":"elongation"},{"mappings":{}},{"variants":[]},{"targets":None}]:
            reject(config_fixture,cfg|update)
        for value in ["", "em2", " em", None, 4]:
            bad=copy.deepcopy(cfg);bad["targets"][0]=value;reject(config_fixture,bad)
        reject(config_fixture,cfg,raw=DEFAULT_TARGET_CONFIG.read_text("utf-8")+'\nstatus: candidate\n')
    elif n == 9:
        r=make_receipt();validate_receipt(r);T.assertEqual(r["purpose"],"certification")
        T.assertFalse(r["release_authorized"]);T.assertEqual(r["contextual_eligibility"],"NOT_ESTABLISHED")
    elif n in {10,19,20,21}:
        with tempfile.TemporaryDirectory(prefix="EL51_RELEASE_REFUSAL_") as tmp:
            b=synthetic_bundle(tmp)
            if n == 10:
                ref=b.profile["operators"]["elongation"]["configs"]["target"];p=b.package/ref["path"]
                p.write_bytes(DEFAULT_TARGET_CONFIG.read_bytes());ref["sha256"]=sha256(p);b.sync()
                return reject(validate_profile,b.run(),contains="CONFIG_LIFECYCLE")
            if n == 19:
                run=b.run();resolved=validate_profile(run)
                T.assertEqual(sha256(resolved["elongation"]["target"]),EL20_SHA)
                ref=next(r for r in b.manifest["code"]["files"] if r["path"]=="src/eligibility/elongation_detector.py")
                # Replace a current pin with the genuine historical code pin.
                historical_pin=ctx.get("historical_detector_sha256")
                if historical_pin is None:
                    historical_pin="".join(["0"]*64)  # negative unit fixture only
                ref["sha256"]=historical_pin;b.sync()
                return reject(b.run,contains="REFERENCE_HASH_MISMATCH")
            if n == 20:
                b.profile["operators"]["elongation"]["mode"]="v2";b.sync()
                return reject(validate_profile,b.run(),contains="OPERATOR_MODE")
            return reject(b.run,commit=manifest.get("historical_commit", "b"*40),contains="CODE_COMMIT_MISMATCH")
    elif n == 11:
        T.assertFalse((ROOT/"configs/perturbations/elongation_scope_v2.json").exists())
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"ref.txt";p.write_text("synthetic hash binding",encoding="utf-8")
            good={"path":"ref.txt","sha256":sha256(p)};T.assertEqual(checked_ref(tmp,good),p.resolve())
            for ref in [good|{"path":"missing.json"},good|{"sha256":"0"*64},good|{"path":"../outside.json"},good|{"path":str(p.resolve())}]:
                reject(checked_ref,tmp,ref)
        bad=copy.deepcopy(manifest);bad["resource_sha256"]="0"*64;reject(validate_manifest,bad)
    elif n == 12:
        for field in ["base_resource_sha256","approved_candidates_sha256","final_decisions_sha256"]:
            bad=copy.deepcopy(manifest);bad["scope"][field]="0"*64;reject(validate_manifest,bad)
        bad=copy.deepcopy(manifest);bad["scope"]["approved"][0]["proposal_id"]="WRONG_ID";reject(validate_manifest,bad)
    elif n == 13:
        bad=copy.deepcopy(manifest)
        next(r for r in bad["scope"]["approved"] if r["canonical_target"]=="thật")["primary_evidence_id"]="V2_VLN_PAIR_000140"
        return reject(validate_manifest,bad)
    elif n == 14:
        validate_manifest(manifest);r=next(r for r in scope["approved"] if r["canonical_target"]=="thật")
        T.assertEqual((r["final_decision"],r["primary_evidence_id"]),("APPROVE","EL_B3_EVID_002375"))
        T.assertEqual(scope["historical_failed_checks_preserved"],3)
        T.assertEqual(scope["historical_evidence_integrity"],"FAIL_WITH_OPEN_EXCEPTION")
        T.assertIn("V2_VLN_PAIR_000140",scope["excluded_evidence"])
    elif n == 15:
        T.assertEqual(len(scope["approved"]),31);T.assertTrue(all(r["context_review_required"] for r in scope["approved"]))
        out=detect(" ".join(scope["targets"]));T.assertEqual(set(out.eligibility_status),{"candidate"})
        bad=copy.deepcopy(manifest);bad["contextual_eligibility"]="eligible";reject(validate_manifest,bad)
    elif n == 16:
        r=make_receipt();r["diagnostics"]={"naturalness":"LOW"};validate_receipt(r)
        T.assertEqual(r["context_policy"],CONTEXT_POLICY);T.assertEqual(CONTEXT_POLICY["naturalness"],"DIAGNOSTIC_ONLY")
        T.assertEqual([CONTEXT_POLICY[k] for k in ["transformation_validity","semantic_preservation","label_preservation"]],["REQUIRED"]*3)
        bad=copy.deepcopy(r);bad["context_policy"]["naturalness"]="REQUIRED";reject(validate_receipt,bad)
        T.assertEqual(set(detect("hay").eligibility_status),{"candidate"})
    elif n == 17:
        r=make_receipt();validate_receipt(r)
        for key in ["config_sha256","code_sha256","purpose","code_revision","context_policy","input_sha256"]:
            bad=copy.deepcopy(r);bad.pop(key);reject(validate_receipt,bad)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"actual.csv";p.write_text("mechanical output",encoding="utf-8")
            r["output_sha256"]={str(p.resolve()):sha256(p)};validate_receipt(r,output_paths=[p])
            r["output_sha256"]={};reject(validate_receipt,r,output_paths=[p])
    elif n == 18:
        for dep in DEPENDENCIES:
            bad=make_receipt();bad["code_sha256"][dep]="0"*64;reject(validate_receipt,bad)
    elif n == 22:
        r=make_receipt();before=sha256(DEFAULT_TARGET_CONFIG);validate_receipt(r)
        T.assertEqual(r["resource_status"],"candidate");T.assertFalse(r["release_authorized"])
        T.assertEqual(sha256(DEFAULT_TARGET_CONFIG),before)
    elif n == 23:
        old=load_elongation_targets(ctx["historical"]);T.assertEqual(list(old.targets),scope["EL20_targets"])
        out=detect("đẹp em dịch",config_path=ctx["historical"]);T.assertEqual(out.canonical_unit.tolist(),["đẹp"])
        T.assertEqual(json.loads(out.iloc[0].candidate_variants),["đẹpppp"])
        T.assertEqual((sha256(ctx["historical"]),load_elongation_targets().version),(EL20_SHA,"v2"))
    elif n == 24:
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);frozen=root/"archive";frozen.mkdir();out=root/"existing";out.mkdir()
            (out/"old.txt").write_text("preserve",encoding="utf-8")
            for path in [out,frozen/"new",ROOT/"results/EL51_CERT_FORBIDDEN"]:
                reject(safe_output,path,[frozen])
            T.assertEqual((out/"old.txt").read_text("utf-8"),"preserve")
    elif n == 25:
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"matrix.csv";path.write_bytes(MATRIX.read_bytes().replace(b'Quaaaa',b'Quaxxx'))
            # Change a real literal oracle even when replacement above found none.
            rows=read_csv(path);rows[0]["expected_output_or_behavior"]="SUT_REWRITTEN_VALUE"
            with path.open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
            return reject(matrix_rows,path,contains="Derived matrix changed")
    elif n == 26:
        ids=[r["test_id"] for r in ctx["rows"]];good=[{"test_id":i,"status":"PASS"} for i in ids]
        validate_complete(good,ids);reject(validate_complete,good[:-1],ids)
        for status in ["FAIL","ERROR","SKIP","BLOCKED"]:
            bad=copy.deepcopy(good);bad[0]["status"]=status;reject(validate_complete,bad,ids)
        bad=copy.deepcopy(good);bad[0]["test_id"]=bad[1]["test_id"];reject(validate_complete,bad,ids)
    elif n == 27:
        old=yaml.safe_load(ctx["historical"].read_text("utf-8"));old["targets"][0]="thế"
        def run(path):return detect("nào thế",config_path=path)
        out=config_fixture(old,run);T.assertEqual(out.canonical_unit.tolist(),["thế"])
        T.assertEqual(len(load_elongation_targets(ctx["historical"]).targets),20)
        T.assertEqual(list(detect("đẹp")),CANDIDATE_COLUMNS)
    elif n == 28:
        protected=manifest.get("protected_files");require(bool(protected),"Protected source hashes required")
        for p,h in protected.items():T.assertEqual(sha256(p),h,p)
        return f"{len(protected)} protected files unchanged"
    elif n == 29:
        for key,value in [("official_benchmark_authorized",True),("contextual_eligibility","eligible"),("release_authorized",True)]:
            bad=make_receipt();bad[key]=value;reject(validate_receipt,bad)
    elif n == 30:
        old=make_receipt(ctx["historical"]);validate_receipt(old,config_path=ctx["historical"])
        T.assertEqual(old["resource_version"],"v1");T.assertEqual(old["context_policy"],CONTEXT_POLICY)
        T.assertEqual(old["context_policy"]["naturalness"],"DIAGNOSTIC_ONLY")
    else:
        raise ValueError("Unknown contract adapter")
    return "All positive and negative contract assertions passed"


def execute(row, ctx):
    tid=row["test_id"]
    if row["test_layer"] == "OPERATOR_DIRECT":
        expected=None if row["expected_result_type"]=="NONE" else row["expected_output_or_behavior"]
        # Readiness uses the literal string None as an explicitly typed sentinel.
        if tid.startswith("EL51-INVALID-"):
            expected=None
        actual=elongate_final_grapheme(row["input"])
        T.assertEqual(actual,expected)
        T.assertEqual(elongate_final_grapheme(row["input"]),expected)
        if actual is not None:T.assertEqual(U.normalize("NFC",actual),actual)
        return {"input":row["input"],"expected":expected,"actual":actual,"deterministic":True}
    if tid.startswith("EL51-DET-"):
        return check_detector(int(tid.rsplit("-",1)[1]),row,ctx)
    if tid.startswith("EL51-CON-"):
        return check_contract(int(tid.rsplit("-",1)[1]),ctx)
    raise ValueError("Unknown scenario ID: " + tid)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix",type=Path,default=MATRIX)
    parser.add_argument("--original-matrix",type=Path,required=True)
    parser.add_argument("--historical-config",type=Path,required=True)
    parser.add_argument("--implementation-manifest",type=Path,required=True)
    parser.add_argument("--output-dir",type=Path,required=True)
    args=parser.parse_args()
    manifest=json.loads(args.implementation_manifest.read_text("utf-8"))
    out=safe_output(args.output_dir,manifest.get("protected_directories",[]))
    rows=matrix_rows(args.matrix)
    require(sha256(args.original_matrix)==ORIGINAL_MATRIX_SHA,"Original matrix hash mismatch")
    original=read_csv(args.original_matrix)
    require([r["test_id"] for r in rows]==[r["test_id"] for r in original],"Original IDs/order changed")
    for a,b in zip(original,rows):
        for key in a:
            if key != "execution_status":require(a[key]==b[key],"Original matrix field changed: "+a["test_id"]+":"+key)
    ctx=context(manifest,args.historical_config)
    ctx["historical_detector_sha256"]=manifest["historical_detector_sha256"]
    receipt=make_receipt();validate_receipt(receipt)
    pins_before=dict(receipt["code_sha256"]);config_before=sha256(DEFAULT_TARGET_CONFIG)
    results=[]
    for row in rows:
        tid=row["test_id"];status="PASS"
        try:
            actual=execute(row,ctx)
        except AssertionError as error:
            status="FAIL";actual=str(error)
        except Exception:
            status="ERROR";actual=traceback.format_exc()
        function="execute:operator_literal" if row["test_layer"]=="OPERATOR_DIRECT" else (
            "check_detector:" if tid.startswith("EL51-DET-") else "check_contract:")+tid.rsplit("-",1)[1]
        results.append({"test_id":tid,"original_category":row["test_category"],
            "executed_category":row["test_layer"],"original_expectation":row["original_expectation"],
            "revised_expectation_if_applicable":row["revised_expectation_if_applicable"],
            "contract_change_reason":row["contract_change_reason"],
            "actual_result":json.dumps(actual,ensure_ascii=False),"status":status,
            "assertion_reference":"scripts/certify_elongation_resource.py:"+function,
            "execution_evidence":json.dumps({"adapter":function,"purpose":"certification",
                "config_sha256":config_before,"matrix_sha256":sha256(args.matrix),
                "code_receipt":"G2_EL51_CERTIFICATION_QA.json"},ensure_ascii=False)})
    receipt["execution_counts"]={k:sum(r["status"]==k for r in results) for k in ["PASS","FAIL","ERROR","SKIP","BLOCKED"]}
    try:
        validate_complete(results,[r["test_id"] for r in rows])
        require(pins_before=={p:sha256(ROOT/p) for p in DEPENDENCIES},"Code changed during execution")
        require(config_before==sha256(DEFAULT_TARGET_CONFIG),"Config changed during execution")
        # Repeat source protection after tests, not only at CON-028.
        for p,h in manifest["protected_files"].items():require(sha256(p)==h,"Protected file changed: "+p)
        status="PASS"
    except ValueError as error:
        status="FAIL";receipt["failure_reason"]=str(error)
    out.mkdir(parents=True)
    resultpath=out/"G2_EL51_CERTIFICATION_RESULTS.csv"
    with resultpath.open("w",encoding="utf-8-sig",newline="") as target:
        writer=csv.DictWriter(target,fieldnames=list(results[0]));writer.writeheader();writer.writerows(results)
    receipt.update(actual_certification_status=status,execution_timestamp_utc=datetime.now(timezone.utc).isoformat(),
        implementation_manifest_sha256=sha256(args.implementation_manifest),
        original_matrix_sha256=sha256(args.original_matrix),historical_EL20_sha256=sha256(args.historical_config),
        target_membership=list(load_elongation_targets().targets),
        fixture_authority_sha256=sha256(AUTHORITY),output_sha256={str(resultpath.resolve()):sha256(resultpath)},
        command=[sys.executable,*sys.argv],protected_file_count=len(manifest["protected_files"]))
    validate_receipt(receipt,output_paths=[resultpath])
    (out/"G2_EL51_CERTIFICATION_QA.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"actual_certification_status":status,"counts":receipt["execution_counts"],"output_dir":str(out)},indent=2))
    return 0 if status=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())

"""T2: synthetic F/G, CLI refusal and safe legacy compatibility only."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata as U
import unittest

import pandas as pd
import yaml

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.tc_abb_release import sha256
from src.eligibility.release_audit import (
    LABELS, PHENOMENA, audit_stage_g, build_stage_f, normalize_label, run_fg,
    validate_candidates, validate_profile,
)
from test_tc_abb_release_contract import (
    FIXTURE_COMMIT, ROOT, GuardAssertions, SyntheticBundle, write_json,
)


class ReleasedAuditTests(GuardAssertions,unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="SYNTHETIC_A1_T2_")
        self.addCleanup(self.temp.cleanup)
        self.bundle = SyntheticBundle(self.temp.name)

    def execute(self):
        b = self.bundle
        return run_fg(b.package/"manifest.json",b.root/"a2.json",b.root/"a3.json",b.root/"manual.json",
            operator_confirmed=True,code_root=ROOT,code_commit=FIXTURE_COMMIT,
            input_path=b.root/"synthetic.csv",output_dir=b.root/"output",qa_only=True)

    def test_active_EL51_candidate_cannot_replace_archived_frozen_resource(self):
        b = self.bundle
        ref = b.profile["operators"]["elongation"]["configs"]["target"]
        path = b.package/ref["path"]
        path.write_bytes((ROOT/"configs/perturbations/elongation_targets.yaml").read_bytes())
        ref["sha256"] = sha256(path)
        b.sync()
        self.rejects("CONFIG_LIFECYCLE", validate_profile, b.run())

    def test_all_21_cells_zero_cells_and_pinned_denominators(self):
        rows,population,audit = build_stage_f(self.bundle.run())
        self.assertEqual(len(audit),21)
        self.assertEqual(set(zip(audit.phenomenon,audit.label)),{(p,l) for p in PHENOMENA for l in LABELS})
        self.assertTrue((audit.matched_positions==0).any())
        for label in LABELS:
            self.assertTrue((audit.loc[audit.label==label,"source_population"]==int((population.label==label).sum())).all())
        self.assertTrue((audit.human_contextual_eligible=="NOT_ESTABLISHED").all())

    def test_matched_emitted_and_global_union_are_distinct(self):
        rows,population,audit = build_stage_f(self.bundle.run())
        abbr = audit[audit.phenomenon=="abbreviation"]
        self.assertEqual(int(abbr.matched_positions.sum()-abbr.emitted_positions.sum()),5)
        union = len({r["source_id"] for r in rows})
        self.assertGreater(int(audit.matched_sources.sum()),union)
        self.assertLessEqual(union,len(population))

    def test_seven_selector_missing_duplicate_and_alias_are_refused(self):
        for selection in (list(PHENOMENA)[:-1],list(PHENOMENA[:-1])+[PHENOMENA[0]],
                          list(PHENOMENA[:-1])+["spacing"]):
            self.bundle.profile["phenomena"] = selection
            self.bundle.sync()
            run = self.bundle.run()
            self.rejects("SEVEN_PHENOMENA_REQUIRED",validate_profile,run)

    def test_obfuscation_provisional_mask_scope_is_not_promoted(self):
        self.bundle.profile["operators"]["obfuscation"]["mask_policy"]="historical"
        self.bundle.sync()
        self.rejects("OBF_PROVISIONAL_SCOPE_REQUIRED",validate_profile,self.bundle.run())

    def test_provisional_config_cannot_be_relabeled_frozen(self):
        ref = self.bundle.profile["operators"]["obfuscation"]["configs"]["target"]
        path = self.bundle.package/ref["path"]
        cfg = yaml.safe_load(path.read_text("utf-8"))
        cfg["status"]="frozen"
        path.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding="utf-8")
        ref["sha256"] = sha256(path)
        self.bundle.sync()
        self.rejects("CONFIG_LIFECYCLE",validate_profile,self.bundle.run())

    def test_complete_code_profile_required(self):
        self.bundle.manifest["code"]["files"].pop()
        self.bundle.sync()
        self.rejects("COMPLETE_CODE_PINS_REQUIRED",validate_profile,self.bundle.run())

    def test_wrong_input_hash_and_code_file_hash_rejected(self):
        self.bundle.a3["input"]["sha256"]="0"*64
        self.bundle.sync()
        self.rejects("REFERENCE_HASH_MISMATCH",self.bundle.run)
        self.bundle.a3["input"] = self.bundle.ref(self.bundle.root/"synthetic.csv",self.bundle.root)
        self.bundle.manifest["code"]["files"][0]["sha256"]="0"*64
        self.bundle.sync()
        self.rejects("REFERENCE_HASH_MISMATCH",self.bundle.run)

    def test_wrong_population_membership_blocks_before_output(self):
        frame = self.bundle.frame.copy()
        frame.loc[0,"source_id"]="OTHER_SOURCE"
        frame.to_csv(self.bundle.root/"synthetic.csv",index=False)
        self.bundle.a3["input"] = self.bundle.ref(self.bundle.root/"synthetic.csv",self.bundle.root)
        self.bundle.sync()
        self.rejects("POPULATION_MEMBERSHIP",self.execute)
        self.assertFalse((self.bundle.root/"output").exists())

    def test_label_normalization_and_invalid_encodings(self):
        self.assertEqual([normalize_label(v) for v in (0,"0","CLEAN",1,"OFFENSIVE",2,"HATE")],
                         ["CLEAN","CLEAN","CLEAN","OFFENSIVE","OFFENSIVE","HATE","HATE"])
        for value in (True,1.0,"clean","3",None):
            self.rejects("INVALID_LABEL",normalize_label,value)

    def test_candidate_lineage_and_physical_ids_ignore_subtype(self):
        rows,population,audit = build_stage_f(self.bundle.run())
        obf = [r for r in rows if r["phenomenon"]=="obfuscation"]
        self.assertTrue(obf)
        self.assertLess(len({r["position_id"] for r in obf}),len(obf))
        changed = copy.deepcopy(rows)
        changed[0]["position_id"]="bad"
        self.rejects("PHYSICAL_POSITION_ID",validate_candidates,changed,population)
        changed = copy.deepcopy(rows)
        changed[0]["source_id"]="not_in_population"
        self.rejects("CANDIDATE_MEMBERSHIP",validate_candidates,changed,population)

    def test_candidate_never_becomes_human_eligible(self):
        rows,population,_ = build_stage_f(self.bundle.run())
        rows[0]["eligibility_status"]="eligible"
        self.rejects("CONTEXTUAL_ELIGIBILITY_NOT_ESTABLISHED",audit_stage_g,rows,population)

    def test_deterministic_order_and_bytes_before_publication(self):
        run = self.bundle.run()
        first,_,audit1 = build_stage_f(run)
        second,_,audit2 = build_stage_f(run)
        self.assertEqual(first,second)
        self.assertEqual(audit1.to_csv(index=False),audit2.to_csv(index=False))
        keys = [(r["source_id"],r["phenomenon"],r["start_char"],r["end_char"],r["subtype"],r["rule_id"]) for r in first]
        self.assertEqual(keys,sorted(keys))

    def test_synthetic_publication_receipt_and_no_overwrite(self):
        receipt = self.execute()
        output = self.bundle.root/"output"
        self.assertEqual(receipt["execution_scope"],"SYNTHETIC_QA_ONLY")
        self.assertEqual(receipt["approval_semantics"],"HUMAN_MANUALLY_CHECKED_NOT_CRYPTO_AUTHENTICATED")
        self.assertFalse(receipt["downstream_stage_J_or_builder_authority"])
        self.assertEqual(receipt["obfuscation_lifecycle"],"provisional")
        before = {p.name:sha256(p) for p in output.iterdir()}
        for name,digest in receipt["outputs"].items():
            self.assertEqual(sha256(output/name),digest)
        self.rejects("OUTPUT_EXISTS",self.execute)
        self.assertEqual(before,{p.name:sha256(p) for p in output.iterdir()})

    def test_incomplete_manual_record_fails_before_publication(self):
        del self.bundle.manual["verifier"]
        self.bundle.sync()
        self.rejects("MISSING_FIELD",self.execute)
        self.assertFalse((self.bundle.root/"output").exists())

    def test_same_input_wrong_output_approval_fails(self):
        self.bundle.a3["output_dir"] = str(self.bundle.root/"other-output")
        self.bundle.sync()
        self.rejects("OUTPUT_APPROVAL_MISMATCH",self.execute)
        self.assertFalse((self.bundle.root/"output").exists())

    def test_historical_v2_frozen_nfc_nfd_and_schema_unchanged(self):
        rules = load_mapping_rules(ROOT/"tests/fixtures/tc_abb_wave2/teencode_v2.yaml")
        rules += load_mapping_rules(ROOT/"tests/fixtures/tc_abb_wave2/abbreviation_v2.yaml")
        frame = pd.DataFrame([{"source_id":"SAFE_LEGACY","canonical_draft":"Mọi người không được yêu.","label":0}])
        result = detect_mapping_candidates(frame,rules)
        nfd = frame.copy()
        nfd.canonical_draft = nfd.canonical_draft.map(lambda v:U.normalize("NFD",v))
        pd.testing.assert_frame_equal(result,detect_mapping_candidates(nfd,rules))
        self.assertEqual(list(result.columns),CANDIDATE_COLUMNS)
        self.assertEqual(set(result.config_version), {"v2"})
        self.assertEqual(len(result),6)  # v2 adds the nested người abbreviation.
        selected = result[(result.phenomenon=="abbreviation") & (result.canonical_unit=="Mọi người")]
        self.assertEqual(json.loads(selected.iloc[0].candidate_variants),["Mn"])

    def test_cli_default_manual_and_missing_record_guards_no_output(self):
        self.cli_refused(["--output",str(self.bundle.root/"output")],"EXPLICIT_RELEASED_V2_REQUIRED")
        self.cli_refused(["--mode","released_v2"],"MANUAL_CONFIRMATION_REQUIRED")
        args = self.cli_args()
        at = args.index("--a2-record")+1
        args[at] = str(self.bundle.root/"missing.json")
        self.cli_refused(args,"MISSING_RECORD")

    def test_cli_never_accepts_positive_synthetic_fixtures_as_official(self):
        self.cli_refused(self.cli_args(),"EXECUTION_SCOPE_MISMATCH")

    def test_in_memory_profile_and_run_mutation_fail_closed(self):
        run = self.bundle.run()
        run.profile["phenomena"]=["teencode"]
        self.rejects("RUN_RECORD_DRIFT",build_stage_f,run)
        run = self.bundle.run()
        run.a3["source_count"]=1
        self.rejects("RUN_RECORD_DRIFT",build_stage_f,run)

    def test_original_offsets_and_derived_sentence_lineage_are_validated(self):
        rows,population,_ = build_stage_f(self.bundle.run())
        changed = copy.deepcopy(rows)
        changed[0]["input_start_char"] += 1
        self.rejects("ORIGINAL_OFFSET_LINEAGE",validate_candidates,changed,population)
        changed = copy.deepcopy(rows)
        changed[0]["emitted_sentences"]='["forged"]'
        self.rejects("DERIVED_SENTENCE_LINEAGE",validate_candidates,changed,population)

    def test_wrong_profile_approval_hash_is_refused(self):
        self.bundle.a3["profile_sha256"]="0"*64
        write_json(self.bundle.root/"a3.json",self.bundle.a3)
        self.bundle.manual["a3_sha256"]=sha256(self.bundle.root/"a3.json")
        write_json(self.bundle.root/"manual.json",self.bundle.manual)
        self.rejects("PROFILE_APPROVAL_MISMATCH",self.bundle.run)

    def cli_args(self):
        b = self.bundle
        return ["--mode","released_v2","--confirm-manual-approvals-checked",
            "--package-manifest",str(b.package/"manifest.json"),"--a2-record",str(b.root/"a2.json"),
            "--a3-record",str(b.root/"a3.json"),"--manual-check-record",str(b.root/"manual.json"),
            "--input",str(b.root/"synthetic.csv"),"--output",str(b.root/"output"),
            "--verifier","SYNTHETIC_OPERATOR","--verification-date","2026-10-16"]

    def cli_refused(self,args,code):
        command = [sys.executable,"-B",str(ROOT/"scripts/05_run_released_eligibility.py"),*args]
        result = subprocess.run(command,cwd=ROOT,env=os.environ.copy(),capture_output=True,text=True,encoding="utf-8")
        self.assertEqual(result.returncode,2,result.stderr)
        self.assertIn(code+":",result.stderr)
        self.assertFalse((self.bundle.root/"output").exists())
        print("A1_CLI_GUARD="+json.dumps({"test":self.id(),"argv":command,"exit_code":result.returncode,
              "error":result.stderr.strip(),"output_created":False},ensure_ascii=False),flush=True)


if __name__ == "__main__":
    unittest.main()

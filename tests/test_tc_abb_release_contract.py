"""T1: synthetic-only positive branches and real, guard-specific rejections."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import traceback
from unittest import mock
import unicodedata as U
import unittest

import pandas as pd
import yaml

from src.eligibility.candidate_utils import make_position_id
from src.eligibility.mapping_detector import load_mapping_rules
from src.eligibility.tc_abb_release import (
    ReleaseContractError, SYNTHETIC, adapt_reviewed_case, authorize_run,
    canonical_bytes, emit_tc_abb, load_released_package, sha256,
)
from src.eligibility.release_audit import (
    CODE_FILES, PHENOMENA, build_stage_f, population_ids_sha256, validate_population,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_COMMIT = "a" * 40


def write_json(path, value):
    Path(path).write_bytes(canonical_bytes(value))


class SyntheticBundle:
    """These invented approvals/resources never leave isolated unit-test temp."""
    def __init__(self, root):
        self.root = Path(root).resolve()
        if self.root.is_relative_to(ROOT):
            raise AssertionError("Synthetic fixtures must be outside repository")
        self.package = self.root / "SYNTHETIC_QA_ONLY"
        self.package.mkdir()
        (self.package / "resources").mkdir()
        (self.package / "configs").mkdir()
        for name in ("a2_note.txt", "a3_note.txt", "scope_note.txt", "lexical_note.txt"):
            (self.root / name).write_text("SYNTHETIC_QA_ONLY: not a real human approval\n",encoding="utf-8")
        authority = self.ref(self.root / "lexical_note.txt", self.root)
        pairs = []
        for ph,total,carry in (("teencode",25,7),("abbreviation",76,6)):
            for index in range(total):
                suffix = chr(97+index//26)+chr(97+index%26)
                canonical = ("tc" if ph=="teencode" else "abb")+suffix
                variant = "v"+canonical
                group = canonical
                if ph=="teencode" and index in (0,1):
                    canonical,group,variant = ("Mình" if index==0 else "mình"),"mình",("Mk" if index==0 else "mik")
                if ph=="abbreviation" and index==0:
                    canonical,group,variant = "sài gòn","sài gòn","sg"
                if ph=="abbreviation" and index==1:
                    canonical,group,variant = "Anh em","Anh em","A e"
                pairs.append({"mapping_id":f"SYN_{ph}_{index:03d}","phenomenon":ph,
                    "canonical":canonical,"yaml_group":group,"variant":variant,
                    "origin":"FROZEN_V1" if index<carry else "HUMAN_APPROVED_WAVE1",
                    "authority_ref":authority})
        case_pairs = pairs[:19]+pairs[25:27]
        cases = [{"mapping_id":p["mapping_id"],"canonical":p["canonical"],"variant":p["variant"],
                  "decision":"DEFAULT_ADAPT","confirmation":"JOINT_CONFIRMED",
                  "reason":"SYNTHETIC_QA_ONLY case decision"} for p in case_pairs]
        source_rows,holds = [],[]
        for index in range(5):
            sid = f"SYN_HOLD_{index}"
            text,label = "Sài Gòn và sài gòn, mình!",("CLEAN","OFFENSIVE","HATE")[index%3]
            source_rows.append({"source_id":sid,"input_text":text,"label":label})
            holds.append({"source_id":sid,"phenomenon":"abbreviation",
                "position_id":make_position_id(sid,"abbreviation","",0,7),
                "start_char":0,"end_char":7,"input_start_char":0,"input_end_char":7,
                "canonical_unit":"Sài Gòn","source_version":"SYN_POP_V1","label":label,
                "text_sha256":hashlib.sha256(text.encode()).hexdigest(),
                "nfc_text_sha256":hashlib.sha256(text.encode()).hexdigest(),
                "decision":"HOLD_CASE_ONLY","confirmation":"JOINT_CONFIRMED",
                "reason":"SYNTHETIC_QA_ONLY physical occurrence HOLD"})
        source_rows += [
            {"source_id":"SYN_UNICODE","input_text":U.normalize("NFD","Ồ, Mình và Anh em đẹp quá!"),"label":"0"},
            {"source_id":"SYN_EMPTY","input_text":"","label":"2"},
            {"source_id":"SYN_LONG","input_text":"không ngu quá đẹp mọi người","label":"1"}]
        self.frame = pd.DataFrame(source_rows)
        exclusions = [{"mapping_id":f"SYN_EXCLUDED_{i:03d}",
                       "decision":"HOLD" if i<4 else "rejected" if i<62 else "uncertain"}
                      for i in range(83)]
        self.scope = {"schema":"g2-approved-lexical-scope-v1","identities":pairs,
                      "case_decisions":cases,"holds":holds,"exclusions":exclusions}
        lexical = {}
        for ph in ("teencode","abbreviation"):
            mappings = {}
            for p in pairs:
                if p["phenomenon"]==ph:
                    mappings.setdefault(p["yaml_group"],[]).append(p["variant"])
            path = self.package / "resources" / (ph+".yaml")
            path.write_text(yaml.safe_dump({"version":"v2","status":"frozen","phenomenon":ph,
                "fixture_scope":SYNTHETIC,"mappings":mappings},allow_unicode=True),encoding="utf-8")
            lexical[ph] = self.ref(path,self.package)
        operators = {ph:{"mode":"v2" if ph in {"teencode","abbreviation","obfuscation"} else "v1",
                        "configs":{}} for ph in PHENOMENA}
        for ph in lexical:
            operators[ph]["configs"] = {"mapping":lexical[ph]}
        copies = {"elongation":{"target":"elongation_targets.yaml"},
                  "obfuscation":{"leet":"obfuscation_substitution.yaml","target":"obfuscation_targets_v2.yaml"},
                  "spacing_manipulation":{"split":"spacing_split_targets.yaml","merge":"spacing_merge.yaml"}}
        for ph,roles in copies.items():
            for role,name in roles.items():
                path = self.package / "configs" / name
                # Historical release fixtures must not copy the active EL51 candidate.
                origin = (ROOT / "tests/fixtures/elongation_targets_v1.yaml" if ph == "elongation"
                          else ROOT / "configs/perturbations" / name)
                shutil.copyfile(origin,path)
                operators[ph]["configs"][role] = self.ref(path,self.package)
        for ph in ("missing_diacritics","keyboard_error"):
            operators[ph]["rule_version"] = "rules/"+ph+"/v1"
        operators["obfuscation"].update(mask_policy="m9e_refined",lifecycle="provisional")
        self.profile = {"schema":"g2-fg-profile-v1","version":"v1","execution_scope":SYNTHETIC,
            "phenomena":list(PHENOMENA),"operators":operators,
            "provisional_scope":{"obfuscation":"CANDIDATE_DETECTION_ONLY"}}
        self.manifest = {"schema":"g2-released-resource-v1","execution_scope":SYNTHETIC,
            "release_id":"SYN_REL_V2","status":"frozen","version":"v2",
            **{k:copy.deepcopy(self.scope[k]) for k in ("identities","case_decisions","holds","exclusions")},
            "lexical_configs":lexical,
            "code":{"git_commit":FIXTURE_COMMIT,"files":[self.ref(ROOT/p,ROOT) for p in CODE_FILES]}}
        self.a2 = {"schema":"g2-a2-approval-v1","execution_scope":SYNTHETIC,
            "release_id":"SYN_REL_V2","decision":"APPROVE_RESOURCE_RELEASE",
            "approver":"SYNTHETIC_GIANG_NOT_REAL_APPROVAL","approval_date":"2026-10-16",
            "preservation_exception_disposition":"SYNTHETIC_NOT_A_REAL_EXCEPTION",
            "approval_document":self.ref(self.root/"a2_note.txt",self.root),
            "human_scope_signoff":self.ref(self.root/"scope_note.txt",self.root)}
        self.frame.to_csv(self.root/"synthetic.csv",index=False,lineterminator="\n")
        self.a3 = {"schema":"g2-a3-approval-v1","execution_scope":SYNTHETIC,
            "run_id":"SYN_RUN","release_id":"SYN_REL_V2","decision":"APPROVE_OFFICIAL_F_G_RUN",
            "approver":"SYNTHETIC_GIANG_NOT_REAL_APPROVAL","approval_date":"2026-10-16",
            "source_version":"SYN_POP_V1","split_id":"SYNTHETIC","canonical_policy":"NFC_ONLY",
            "label_encoding":"VIHSD_0_1_2_OR_NAMES","text_column":"input_text",
            "source_count":len(self.frame),"population_ids_sha256":population_ids_sha256(self.frame.source_id),
            "input":self.ref(self.root/"synthetic.csv",self.root),"code_commit":FIXTURE_COMMIT,
            "output_dir":str(self.root/"output"),"approval_document":self.ref(self.root/"a3_note.txt",self.root)}
        self.manual = {"schema":"g2-manual-approval-check-v1","execution_scope":SYNTHETIC,
            "checked":True,"verifier":"SYNTHETIC_OPERATOR","verification_date":"2026-10-16",
            "run_id":"SYN_RUN","a2_document_checked":"a2_note.txt","a3_document_checked":"a3_note.txt"}
        self.sync()

    @staticmethod
    def ref(path,root):
        return {"path":Path(path).relative_to(root).as_posix(),"sha256":sha256(path)}

    def sync(self):
        write_json(self.root/"approved_scope.json",self.scope)
        write_json(self.package/"profile.json",self.profile)
        self.manifest["profile"] = self.ref(self.package/"profile.json",self.package)
        write_json(self.package/"manifest.json",self.manifest)
        self.a2["manifest_sha256"] = sha256(self.package/"manifest.json")
        self.a2["approved_scope"] = self.ref(self.root/"approved_scope.json",self.root)
        write_json(self.root/"a2.json",self.a2)
        self.a3.update(a2_sha256=sha256(self.root/"a2.json"),
                       manifest_sha256=sha256(self.package/"manifest.json"),
                       profile_sha256=sha256(self.package/"profile.json"))
        write_json(self.root/"a3.json",self.a3)
        self.manual.update(a2_sha256=sha256(self.root/"a2.json"),a3_sha256=sha256(self.root/"a3.json"))
        write_json(self.root/"manual.json",self.manual)
        if not hasattr(self,"initial_fixture_pins"):
            self.initial_fixture_pins = {"scope":"SYNTHETIC_QA_ONLY",
                "manifest_sha256":sha256(self.package/"manifest.json"),
                "scope_sha256":sha256(self.root/"approved_scope.json"),
                "profile_sha256":sha256(self.package/"profile.json"),
                "input_sha256":sha256(self.root/"synthetic.csv"),"input_rows":len(self.frame)}
            print("A1_SYNTHETIC_FIXTURE_PIN="+json.dumps(self.initial_fixture_pins),flush=True)

    def package_load(self,qa_only=True):
        return load_released_package(self.package/"manifest.json",self.root/"a2.json",qa_only=qa_only)

    def run(self,confirmed=True,commit=FIXTURE_COMMIT):
        return authorize_run(self.package_load(),self.root/"a3.json",self.root/"manual.json",
                             operator_confirmed=confirmed,code_root=ROOT,code_commit=commit)

    def alter_scope(self,field,change):
        change(self.scope[field])
        self.manifest[field] = copy.deepcopy(self.scope[field])
        self.sync()


class GuardAssertions:
    def rejects(self,code,function,*args,**kwargs):
        call = mock.Mock(wraps=function)
        frames = []
        with self.assertRaisesRegex(ReleaseContractError,"^"+code+":") as caught:
            try:
                call(*args,**kwargs)
            except ReleaseContractError as error:
                frames = traceback.extract_tb(error.__traceback__)
                raise
        call.assert_called_once()
        self.assertEqual(caught.exception.code,code)
        self.assertTrue(any("src" in Path(f.filename).parts for f in frames))
        print("A1_NEGATIVE_GUARD="+json.dumps({"test":self.id(),"code":code,"calls":call.call_count,
            "error":str(caught.exception),"origin":{"file":frames[-1].filename,
            "line":frames[-1].lineno,"function":frames[-1].name}},ensure_ascii=False),flush=True)


class ReleaseContractTests(GuardAssertions,unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="SYNTHETIC_A1_T1_")
        self.addCleanup(self.temp.cleanup)
        self.bundle = SyntheticBundle(self.temp.name)

    def test_101_exact_identities_25_76_and_13_88(self):
        package = self.bundle.package_load()
        self.assertEqual(len(package.scope["identities"]),101)
        self.assertEqual(len(package.scope["case_decisions"]),21)
        self.assertEqual(len(package.scope["holds"]),5)
        self.assertTrue(package.qa_only)
        self.assertEqual(package.scope,self.bundle.scope)

    def test_self_declared_synthetic_never_is_official_release(self):
        self.rejects("EXECUTION_SCOPE_MISMATCH",self.bundle.package_load,False)

    def test_missing_and_unapproved_a2_records(self):
        self.rejects("MISSING_RECORD",load_released_package,self.bundle.package/"manifest.json",
                     self.bundle.root/"missing.json",qa_only=True)
        self.bundle.a2["decision"]="PENDING"
        self.bundle.sync()
        self.rejects("A2_APPROVAL_REQUIRED",self.bundle.package_load)

    def test_proposed_manifest_refused(self):
        self.bundle.manifest["status"]="proposed"
        self.bundle.sync()
        self.rejects("FROZEN_V2_REQUIRED",self.bundle.package_load)

    def test_manifest_hash_mismatch(self):
        self.bundle.a2["manifest_sha256"]="0"*64
        write_json(self.bundle.root/"a2.json",self.bundle.a2)
        self.rejects("A2_MANIFEST_MISMATCH",self.bundle.package_load)

    def test_scope_reference_is_independent_and_path_confined(self):
        self.bundle.a2["approved_scope"]["path"]="../outside.json"
        write_json(self.bundle.root/"a2.json",self.bundle.a2)
        self.rejects("UNSAFE_REFERENCE_PATH",self.bundle.package_load)

    def test_manifest_cannot_silently_change_approved_scope(self):
        self.bundle.manifest["identities"][0]["variant"]="forged"
        self.bundle.sync()
        self.rejects("APPROVED_SCOPE_MISMATCH",self.bundle.package_load)

    def test_missing_extra_and_duplicate_identity_guards(self):
        original = copy.deepcopy(self.bundle.scope["identities"])
        for extra in (False,True):
            self.bundle.scope["identities"] = copy.deepcopy(original)
            mutation = (lambda v:v.append(copy.deepcopy(v[-1]))) if extra else (lambda v:v.pop())
            self.bundle.alter_scope("identities",mutation)
            self.rejects("IDENTITY_COUNT",self.bundle.package_load)

    def test_duplicate_identity_and_invalid_provenance_guards(self):
        self.bundle.alter_scope("identities",lambda v:v[1].update(mapping_id=v[0]["mapping_id"]))
        self.rejects("DUPLICATE_IDENTITY",self.bundle.package_load)

    def test_wrong_provenance_counts(self):
        self.bundle.alter_scope("identities",lambda v:v[0].update(origin="UNKNOWN"))
        self.rejects("PROVENANCE_COUNTS",self.bundle.package_load)

    def test_excluded_hold_rejected_uncertain_cannot_leak(self):
        excluded = self.bundle.scope["exclusions"][0]["mapping_id"]
        self.bundle.alter_scope("identities",lambda v:v[-1].update(mapping_id=excluded))
        self.rejects("EXCLUSION_SCOPE",self.bundle.package_load)

    def test_no_unapproved_fixed_case_exception(self):
        self.bundle.alter_scope("case_decisions",lambda v:v[0].update(decision="FIXED_CASE_EXCEPTION"))
        self.rejects("CASE_AUTHORITY",self.bundle.package_load)

    def test_all_21_adaptations_lower_title_upper_nfd(self):
        for c in self.bundle.scope["case_decisions"]:
            canonical = c["canonical"]
            for occurrence in (canonical.lower(),canonical.capitalize(),canonical.upper()):
                with self.subTest(mapping=c["mapping_id"],occurrence=occurrence):
                    self.assertIsNotNone(adapt_reviewed_case(occurrence,c["variant"]))
                    self.assertEqual(adapt_reviewed_case(occurrence,c["variant"]),
                                     adapt_reviewed_case(U.normalize("NFD",occurrence),c["variant"]))
        self.assertIsNone(adapt_reviewed_case("Sài Gòn","sg"))

    def test_exact_five_holds_other_occurrences_and_other_phenomena_survive(self):
        run = self.bundle.run()
        population = validate_population(self.bundle.frame,run.a3)
        rows = emit_tc_abb(population,run)
        ids = {h["position_id"] for h in self.bundle.scope["holds"]}
        self.assertEqual(sum(r["position_id"] in ids for r in rows),5)
        self.assertTrue(all(r["emitted_variant_count"]==0 for r in rows if r["position_id"] in ids))
        for h in self.bundle.scope["holds"]:
            self.assertTrue(any(r["source_id"]==h["source_id"] and r["phenomenon"]=="abbreviation"
                                and r["emitted_variant_count"]>0 for r in rows))
            self.assertTrue(any(r["source_id"]==h["source_id"] and r["phenomenon"]=="teencode"
                                and r["emitted_variant_count"]>0 for r in rows))

    def test_hold_text_label_and_source_version_fail_closed(self):
        run = self.bundle.run()
        for field,value in (("input_text","changed"),("label","HATE")):
            frame = validate_population(self.bundle.frame,run.a3)
            frame.loc[0,field]=value
            self.rejects("HOLD_SOURCE_VERSION_MISMATCH",emit_tc_abb,frame,run)
        self.bundle.a3["source_version"]="OTHER_VERSION"
        self.bundle.sync()
        run = self.bundle.run()
        self.rejects("HOLD_SOURCE_VERSION_MISMATCH",emit_tc_abb,
                     validate_population(self.bundle.frame,run.a3),run)

    def test_hold_physical_identity_guard(self):
        self.bundle.alter_scope("holds",lambda v:v[0].update(position_id="forged"))
        self.rejects("HOLD_POSITION",self.bundle.package_load)

    def test_no_case_adaptation_beyond_21_decisions(self):
        run = self.bundle.run()
        frame = validate_population(self.bundle.frame,run.a3)
        pair = self.bundle.scope["identities"][24]
        frame.loc[frame.source_id=="SYN_LONG","input_text"] = pair["canonical"].upper()
        rows = emit_tc_abb(frame,run)
        selected = [r for r in rows if r["source_id"]=="SYN_LONG"]
        self.assertEqual(len(selected),1)
        self.assertEqual(selected[0]["emitted_variant_count"],0)

    def test_manual_gate_and_record_binding(self):
        self.rejects("MANUAL_CONFIRMATION_REQUIRED",self.bundle.run,False)
        self.bundle.manual["checked"]=False
        self.bundle.sync()
        self.rejects("MANUAL_RECORD_BINDING",self.bundle.run)

    def test_missing_a3_and_wrong_release_split_or_commit(self):
        package = self.bundle.package_load()
        self.rejects("MISSING_RECORD",authorize_run,package,self.bundle.root/"missing.json",
                     self.bundle.root/"manual.json",operator_confirmed=True,code_root=ROOT,code_commit=FIXTURE_COMMIT)
        self.bundle.a3["release_id"]="OTHER_RELEASE"
        self.bundle.sync()
        self.rejects("A3_RELEASE_BINDING",self.bundle.run)

    def test_wrong_split_and_code_pin(self):
        self.bundle.a3["split_id"]="TEST"
        self.bundle.sync()
        self.rejects("SPLIT_IDENTITY",self.bundle.run)
        self.bundle.a3["split_id"]="SYNTHETIC"
        self.bundle.sync()
        self.rejects("CODE_COMMIT_MISMATCH",self.bundle.run,commit="b"*40)

    def test_nfd_raw_char_byte_offsets_and_outside_span(self):
        rows,_,_ = build_stage_f(self.bundle.run())
        rows = [r for r in rows if r["source_id"]=="SYN_UNICODE"]
        self.assertTrue(rows)
        for r in rows:
            start,end = r["input_start_char"],r["input_end_char"]
            self.assertEqual(r["input_start_byte_utf8"],len(r["input_text"][:start].encode()))
            self.assertEqual(r["input_end_byte_utf8"],len(r["input_text"][:end].encode()))
            for variant,sentence in zip(json.loads(r["emitted_variants"]),json.loads(r["emitted_sentences"])):
                self.assertEqual(sentence[:start],r["input_text"][:start])
                self.assertEqual(sentence[start+len(variant):],r["input_text"][end:])

    def test_legacy_proposed_guard_and_no_preview_runtime_import(self):
        for ph in ("teencode","abbreviation"):
            # Keep the guard test runnable without ignored research artifacts.
            config = yaml.safe_load(
                (self.bundle.package / "resources" / f"{ph}.yaml").read_text("utf-8"))
            config["status"] = "proposed"
            proposed = self.bundle.root / f"SYNTHETIC_proposed_{ph}.yaml"
            proposed.write_text(yaml.safe_dump(config,allow_unicode=True),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"status=frozen"):
                load_mapping_rules(proposed)
        source = (ROOT/"src/eligibility/tc_abb_release.py").read_text("utf-8")
        self.assertNotIn("from .tc_abb_preview",source)
        self.assertNotIn("import tc_abb_preview",source)

    def test_synthetic_yaml_proposed_is_rejected_by_real_loader_guard(self):
        ref = self.bundle.manifest["lexical_configs"]["teencode"]
        path = self.bundle.package/ref["path"]
        cfg = yaml.safe_load(path.read_text("utf-8"))
        cfg["status"]="proposed"
        path.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding="utf-8")
        ref["sha256"]=sha256(path)
        self.bundle.sync()
        self.rejects("FROZEN_V2_YAML_REQUIRED",self.bundle.package_load)

    def test_hold_missing_and_malformed_hash(self):
        self.bundle.alter_scope("holds",lambda v:v[0].update(text_sha256="bad"))
        self.rejects("HOLD_HASH_FORMAT",self.bundle.package_load)
        self.bundle.alter_scope("holds",lambda v:v.pop(0))
        self.rejects("HOLD_COUNT",self.bundle.package_load)

    def test_missing_case_decision_rejected(self):
        self.bundle.alter_scope("case_decisions",lambda v:v.pop())
        self.rejects("CASE_DECISION_COUNT",self.bundle.package_load)

    def test_different_approval_documents_and_date_order_required(self):
        self.bundle.a3["approval_document"]=copy.deepcopy(self.bundle.a2["approval_document"])
        self.bundle.sync()
        self.rejects("SEPARATE_A3_DOCUMENT_REQUIRED",self.bundle.run)
        self.bundle.a3["approval_document"]=self.bundle.ref(self.bundle.root/"a3_note.txt",self.bundle.root)
        self.bundle.manual["verification_date"]="2026-10-15"
        self.bundle.sync()
        self.rejects("APPROVAL_DATE_ORDER",self.bundle.run)

    def test_hold_original_offset_mismatch_rejected(self):
        self.bundle.alter_scope("holds",lambda v:v[0].update(input_start_char=1))
        run = self.bundle.run()
        frame = validate_population(self.bundle.frame,run.a3)
        self.rejects("HOLD_OFFSETS_MISMATCH",emit_tc_abb,frame,run)


if __name__ == "__main__":
    unittest.main()

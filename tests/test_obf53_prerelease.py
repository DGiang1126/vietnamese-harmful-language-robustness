"""OBF53 technical pools preserve Human negatives and immutable legacy scopes."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

import pandas as pd
import yaml

from src.eligibility import obf53_prerelease as impl
from src.eligibility.obf35_candidate import screen_obf35_variants
from src.eligibility.obfuscation_detector import detect_obfuscation_candidates
from src.perturbations.obfuscation import mask_variants, mask_variants_refined

ROOT = Path(__file__).resolve().parents[1]


class OBF53Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.a, cls.a35, cls.prov = impl.load_obf53_resource()
        cls.screen = impl.screen_obf53_variants()

    def detect(self, text, sid="SOURCE", label=2):
        return impl.detect_obf53_candidates(pd.DataFrame([
            dict(source_id=sid, canonical_draft=text, label=label)]))

    def temporary_config(self, mutate):
        with tempfile.TemporaryDirectory() as td:
            cfg = copy.deepcopy(self.cfg)
            mutate(cfg)
            p = Path(td)/"config.yaml"
            p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
            return impl.load_obf53_resource(p)

    def test_exact_union_and_original_ids(self):
        targets = self.a["targets"]
        self.assertEqual(len(targets), 53)
        self.assertEqual(self.cfg["approved_targets"],[r["canonical"] for r in targets])
        t18 = {r["canonical"] for r in targets if r["origin"] == "OBF18"}
        t35 = {r["canonical"] for r in targets if r["origin"] == "OBF35"}
        self.assertEqual((len(t18), len(t35), t18 & t35), (18, 35, set()))
        self.assertEqual({r["target_id"] for r in targets if r["origin"] == "OBF35"},
                         {r["proposal_id"] for r in self.a35["lexical_records"]})

    def test_obf18_source_records_are_original_approved_not_release(self):
        for t in self.a["targets"]:
            if t["origin"] == "OBF18":
                r = t["original_target_review_record"]
                self.assertEqual((r["canonical_target"], r["review_status"]), (t["canonical"], "approved"))
                self.assertTrue(r["review_reason"] and r["reviewer"] and r["review_date"])
                self.assertEqual(t["target_lifecycle"], "v2/provisional")

    def test_lifecycle_not_official_approval(self):
        self.assertEqual((self.cfg["version"], self.cfg["status"]), ("v4", "pre_release"))
        for key in ("default_runtime_authorized", "release_authorized", "human_contextual_approved", "official_benchmark_eligible"):
            self.assertIs(self.prov[key], False)

    def test_unified_config_cannot_add_target(self):
        with self.assertRaisesRegex(ValueError, "scope mismatch"):
            self.temporary_config(lambda c: c["approved_targets"].append("mới"))

    def test_unified_config_cannot_change_origin(self):
        with self.assertRaises(ValueError):
            self.temporary_config(lambda c: c.update(targets=[dict(canonical=c["approved_targets"][0],origin="OBF35")]))

    def test_unified_config_cannot_promote_release(self):
        with self.assertRaisesRegex(ValueError, "pre-release"):
            self.temporary_config(lambda c: c.update(status="frozen"))

    def test_global_profile_override_rejected(self):
        with self.assertRaisesRegex(ValueError, "config fields"):
            self.temporary_config(lambda c: c.update(operator_policies={"OBF18_HISTORICAL":{"MASK":"m9e_refined"}}))

    def test_unsafe_authority_path_rejected(self):
        with self.assertRaisesRegex(ValueError, "config fields"):
            self.temporary_config(lambda c: c.update(authority_manifest={"path":"../../outside.json","sha256":"0"*64}))

    def test_authority_sha_before_parse(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"bad.json";p.write_bytes(b'{not JSON')
            with patch.object(impl,"_bound_file",return_value=p):
                with self.assertRaisesRegex(ValueError,"authority SHA mismatch"):
                    impl.load_obf53_resource()

    def test_dependency_drift_fails_closed(self):
        with patch.object(impl, "_sha", return_value="bad"):
            with self.assertRaisesRegex(ValueError, "pin mismatch"):
                impl.load_obf53_resource()

    def test_duplicate_yaml_keys_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"bad.yaml"
            p.write_bytes(impl.DEFAULT_CONFIG.read_bytes()+b"\nversion: v4\n")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                impl.load_obf53_resource(p)

    def test_exact_snapshots_and_explicit_legacy_loading(self):
        for r in self.a["legacy_snapshots"]:
            self.assertEqual((ROOT/r["original_path"]).read_bytes(), (ROOT/r["snapshot_path"]).read_bytes())
            self.assertEqual(hashlib.sha256((ROOT/r["snapshot_path"]).read_bytes()).hexdigest(), r["sha256"])
        df = pd.DataFrame([dict(source_id="LEGACY", canonical_draft="Chết, đĩ!", label=1)])
        snapshot=ROOT/self.a["legacy_snapshots"][0]["snapshot_path"]
        for policy in ("historical", "m9e_refined"):
            live=detect_obfuscation_candidates(df, mode="v2", mask_policy=policy)
            archived=detect_obfuscation_candidates(df, mode="v2", mask_policy=policy, target_config_path=snapshot)
            pd.testing.assert_frame_equal(live, archived)

    def test_legacy_obf35_zero_active_authority_unchanged(self):
        old = screen_obf35_variants(mask_policy="m9e_refined")
        self.assertFalse(old.candidate_active.any())
        self.assertEqual(self.a["preserved_OBF35_authority"]["sha256"],
                         hashlib.sha256((ROOT/"data/manifests/g2/obf35_candidate_authority_v3.json").read_bytes()).hexdigest())

    def test_refined_244_forms_match_immutable_oracle(self):
        fixture=ROOT/"tests/fixtures/obf35_candidate_v3_oracles.json"
        self.assertEqual(hashlib.sha256(fixture.read_bytes()).hexdigest(),
                         "081a5cff080928915a940cbb0d077e12657a3179b9b37ca1a59f96e08a84c20a")
        oracle=json.loads(fixture.read_text("utf-8"))
        for u in oracle["inventory"]:
            actual=self.screen[(self.screen.target_id==u["proposal_id"]) & (self.screen.subtype==u["subtype"])].variant.dropna().tolist()
            self.assertEqual(actual, u["forms"])

    def test_restricted_subtypes_can_enter_technical_pool(self):
        d=self.screen[(self.screen.original_decision=="SUITABLE_WITH_RESTRICTIONS") & (self.screen.collision_status=="NONE")]
        self.assertFalse(d.empty)
        self.assertTrue(d.technical_status.eq(impl.ACTIVE).all())
        self.assertTrue(d.pending_contextual_validation.eq("PENDING_STAGE_J").all())
        for row in d.to_dict("records"):
            src=next(r for r in self.a35["subtype_assessments"] if (r["proposal_id"],r["subtype"])==(row["target_id"],row["subtype"]))
            self.assertEqual(row["restriction_verbatim"],src["human_subtype_reason"])

    def test_uncertain_disabled_and_nonapplicable(self):
        for verdict, status in [("UNCERTAIN","HOLD"),("NOT_SUITABLE","DISABLED"),
                                 ("NOT_APPLICABLE_IN_V3_SCOPE","NOT_APPLICABLE")]:
            rows=self.screen[self.screen.original_decision==verdict]
            self.assertFalse(rows.empty)
            self.assertTrue(rows.technical_status.eq(status).all())
        self.assertTrue(self.screen[self.screen.original_decision=="NOT_APPLICABLE_IN_V3_SCOPE"].variant.isna().all())

    def test_disabled_obf35_subtype_not_generated_at_runtime(self):
        original=impl._forms
        def guard(token,subtype,profile,maps):
            # Inventory replay is allowed for structural audit, but runtime
            # must not execute disabled hỗn LEET with uppercase source surface.
            if token=="HỖN" and subtype=="OBF_SUB_LEET":
                self.fail("Executed disabled subtype")
            return original(token,subtype,profile,maps)
        with patch.object(impl,"_forms",side_effect=guard):
            d=self.detect("HỖN")
        rows=d[d.subtype=="OBF_SUB_LEET"]
        self.assertTrue(rows.num_candidate_variants.eq(0).all())
        self.assertTrue(rows.contextual_validation.eq("NOT_QUEUED").all())

    def test_known_collision_mappings_held_and_alternatives_active(self):
        for surface in ("h*n","đ4m","đ*m","đ*p"):
            r=self.screen[self.screen.variant.eq(surface)]
            self.assertEqual(len(r),2)
            self.assertTrue(r.technical_status.eq("HOLD").all())
        for canonical,form in [("đâm","đâ*"),("đấm","đấ*"),("đạp","đạ*")]:
            r=self.screen[self.screen.canonical.eq(canonical)&self.screen.variant.eq(form)]
            self.assertEqual(r.technical_status.tolist(),[impl.ACTIVE])

    def test_cross_resource_collisions_block_only_affected_mappings(self):
        c={r["surface"]:r for r in self.screen.attrs["collision_audit"] if r["collision_kind"]=="CROSS_RESOURCE"}
        self.assertEqual(set(c),{"c*t","l0n","l*n","đ*t"})
        for r in c.values():
            self.assertEqual({m["origin"] for m in r["mappings"]},{"OBF18","OBF35"})
            self.assertTrue(all(m["technical_status"]=="HOLD" for m in r["mappings"]))

    def test_historical_uncertain_and_rejected_not_promoted(self):
        old=self.screen[self.screen.origin.eq("OBF18")]
        self.assertTrue(old[old.original_decision.eq("uncertain")].technical_status.eq("HOLD").all())
        self.assertTrue(old[old.original_decision.eq("rejected")].technical_status.eq("DISABLED").all())
        self.assertFalse(old[old.original_decision.eq("NOT_HISTORICALLY_REVIEWED")].technical_status.eq(impl.ACTIVE).any())

    def test_historical_operator_retained_with_new_pool_rule_exclusions(self):
        t="chửi"
        self.assertIn("*hửi",mask_variants(t))
        old=self.screen[self.screen.canonical.eq(t)&self.screen.subtype.eq("OBF_MASK")]
        self.assertEqual(old.variant.tolist(),mask_variants(t))
        self.assertTrue(old[old.variant.eq("*hửi")].technical_status.eq("DISABLED").all())
        self.assertEqual(set(mask_variants_refined(t)),set(mask_variants(t))-{ "*hửi" })

    def test_historical_occurrence_negative_including_renamed_copy(self):
        r=next(r for r in self.a["OBF18_contextual_decisions"] if r["occurrence_id"]=="OCC267")
        for sid in (r["source_id"], "RENAMED_COPY"):
            d=self.detect(r["final_canonical"],sid=sid,label=int(r["label"]))
            selected=d[d.start_char.eq(int(r["start_char"])) & d.subtype.eq(r["subtype"])]
            self.assertFalse(selected.empty)
            self.assertTrue(all(r["variant"] not in json.loads(v) for v in selected.candidate_variants))

    def test_real_matching_span_case_unicode_labels_and_replacement(self):
        original="🔥 ĐÂM, đấm! @đâm #đấm https://x/đâm <USER> đâm2 đâm_x"
        d=self.detect(unicodedata.normalize("NFD",original),label="OFFENSIVE")
        self.assertEqual(d.position_id.nunique(),2)
        self.assertTrue(d.label.eq("OFFENSIVE").all())
        self.assertTrue(d.canonical_text.eq(original).all())
        for r in d.to_dict("records"):
            self.assertEqual(original[r["start_char"]:r["end_char"]],r["canonical_unit"])
            note=json.loads(r["review_note"])
            for form,out in zip(json.loads(r["candidate_variants"]),note["candidate_output_sentences"]):
                self.assertEqual(out,original[:r["start_char"]]+form+original[r["end_char"]:])
            self.assertEqual(r["eligibility_status"],"candidate")
            self.assertFalse(r["human_contextual_approved"] or r["official_benchmark_eligible"])

    def test_empty_and_invalid_sources(self):
        d=self.detect("")
        self.assertTrue(d.empty)
        self.assertEqual(d.columns.tolist(),impl.CANDIDATE_COLUMNS+impl.EXTRA_COLUMNS)
        with self.assertRaises(ValueError):self.detect("đâm",label=True)
        with self.assertRaises(ValueError):
            impl.detect_obf53_candidates(pd.DataFrame([dict(source_id="x",canonical_draft="đâm",label=0)]*2))

    def test_no_position_selection_and_disjoint_lifecycle(self):
        d=self.detect("đâm đâm đấm")
        self.assertEqual(d.position_id.nunique(),3)
        self.assertTrue(d[d.num_candidate_variants.gt(0)].contextual_validation.eq("PENDING_STAGE_J").all())
        self.assertTrue(d.groupby(["start_char","end_char"]).position_id.nunique().eq(1).all())

    def test_cli_explicit_prerelease_and_receipt_and_counts(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td);source=td/"in.csv";out=td/"out.csv";counts=td/"counts.csv"
            pd.DataFrame([dict(source_id="ACTIVE",canonical_draft="đâm",label=2),
                          dict(source_id="HOLD_ONLY",canonical_draft="cướp",label=0)]).to_csv(source,index=False)
            cmd=[sys.executable,"-B",str(ROOT/"scripts/05_run_eligibility.py"),"--input",str(source),
                 "--output",str(out),"--counts-output",str(counts),"--detectors","obfuscation",
                 "--obfuscation-mode","obf53_prerelease"]
            p=subprocess.run(cmd,cwd=ROOT,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",GIT_OPTIONAL_LOCKS="0"),capture_output=True,text=True,encoding="utf-8")
            self.assertEqual(p.returncode,0,p.stderr)
            r=json.loads(out.with_suffix(".csv.obf53_receipt.json").read_text("utf-8"))
            self.assertFalse(r["release_authorized"] or r["official_benchmark_eligible"])
            self.assertEqual(r["resource_sha256"],self.prov["resource_sha256"])
            actual=pd.read_csv(out);active=actual[actual.num_candidate_variants.gt(0)]
            c=pd.read_csv(counts)
            self.assertEqual(int(c.candidate_variants.sum()),int(active.num_candidate_variants.sum()))
            self.assertEqual(int(c.unique_sources.sum()),active.source_id.nunique())
            self.assertNotIn(0,c.label.tolist())

    def test_no_new_ai_confirmation_or_observed_variant_invention(self):
        self.assertEqual(len(self.a35["historical_AI_changes"]),18)
        self.assertEqual(len(self.a35["observed_records"]),17)
        self.assertTrue(self.a["methodology_authorization"]["no_new_human_approval"])
        self.assertFalse(self.screen.variant.eq("bi.ến").any())
        self.assertFalse(self.screen.human_contextual_approved.any())
        self.assertTrue(self.screen[self.screen.variant.eq("n*ng")].pending_contextual_validation.eq("PENDING_STAGE_J").all())
        # Ignore observed decisions when deriving the operator inventory. An
        # independently generated shape may be a technical candidate only.
        mutated=copy.deepcopy(self.a35)
        mutated["observed_records"]=[]
        self.assertEqual(impl._inventory(self.a,self.a35),impl._inventory(self.a,mutated))

    def test_all_subtype_inventories_reconcile(self):
        self.assertEqual(len(self.screen.groupby(["target_id","subtype"])),53*3)
        actual=self.screen.variant.notna().sum()
        statuses=self.screen[self.screen.variant.notna()].technical_status.value_counts()
        self.assertEqual(int(statuses.sum()),int(actual))
        self.assertTrue(set(statuses.index).issubset({impl.ACTIVE,"HOLD","DISABLED"}))

    def test_obf35_profile_and_case_surface_exactness(self):
        d=self.detect("ĐÂM")
        self.assertTrue(d.operator_profile.eq("OBF35_M9E_REFINED").all())
        mask=d[d.subtype.eq("OBF_MASK")].iloc[0]
        self.assertEqual(json.loads(mask.candidate_variants),["ĐÂ*"])
        self.assertEqual(mask.technical_disposition,impl.ACTIVE)
        self.assertEqual(mask.contextual_validation,"PENDING_STAGE_J")


if __name__=="__main__":
    unittest.main()

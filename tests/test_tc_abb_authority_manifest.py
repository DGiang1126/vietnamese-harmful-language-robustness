"""Compact config/authority integrity tests; no external research data needed."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

import pandas as pd
import yaml
from src.eligibility import mapping_detector as implementation

ROOT=Path(__file__).resolve().parents[1]
REL=implementation.AUTHORITY_MANIFEST_PATH


class AuthorityManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.authority_bytes=(ROOT/REL).read_bytes()
        cls.authority=json.loads(cls.authority_bytes)
        cls.configs={ph:yaml.safe_load((ROOT/f"configs/perturbations/{ph}.yaml").read_text("utf-8"))
                     for ph in ("teencode","abbreviation")}

    def load_fixture(self,*,ph="abbreviation",mutate_authority=None,mutate_yaml=None,
                     manifest_bytes=None,digest=None,missing=False):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cfg=copy.deepcopy(self.configs[ph]);authority=copy.deepcopy(self.authority)
            if mutate_authority:mutate_authority(authority)
            raw=manifest_bytes if manifest_bytes is not None else (json.dumps(authority,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode()
            path=root/REL;path.parent.mkdir(parents=True)
            if not missing:path.write_bytes(raw)
            cfg["authority_manifest"]["sha256"]=digest or hashlib.sha256(raw).hexdigest()
            if mutate_yaml:mutate_yaml(cfg)
            config_path=root/"candidate.yaml"
            config_path.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding="utf-8")
            with patch.object(implementation,"REPO_ROOT",root):
                return implementation.load_mapping_rules(config_path)

    def test_operational_YAML_has_only_six_fields_and_same_manifest(self):
        for cfg in self.configs.values():
            self.assertEqual(set(cfg),{"version","status","phenomenon","provenance","authority_manifest","mappings"})
            self.assertNotIn("candidate_scope",cfg)
            self.assertEqual((cfg["version"],cfg["status"]),("v4","candidate"))
        self.assertEqual(self.configs["teencode"]["authority_manifest"],self.configs["abbreviation"]["authority_manifest"])
        self.assertEqual(self.configs["teencode"]["authority_manifest"],
                         {"path":REL,"sha256":hashlib.sha256(self.authority_bytes).hexdigest()})

    def test_manifest_load_needs_no_historical_workbook_or_external_archive(self):
        for ph,count in [("teencode",32),("abbreviation",135)]:
            rules=self.load_fixture(ph=ph)
            self.assertEqual(sum(len(r.variants) for r in rules),count)
            # Fixture root only contained concise YAML and authority JSON.
            self.assertTrue(all(r.authority_manifest_path==REL for r in rules))

    def test_scoped_exclusions_preserve_both_83_entry_lists(self):
        history=json.loads((ROOT/"tests/fixtures/tc_abb_wave2/historical_authority.json").read_text("utf-8"))
        expected=[r["mapping_id"] for r in history["exclusions"]]
        for ph in self.configs:
            ids=self.authority["resources"][ph]["historical_excluded_mapping_ids"]
            self.assertEqual(ids,expected);self.assertEqual(len(ids),83)
        self.assertEqual(sum(len(r["historical_excluded_mapping_ids"]) for r in self.authority["resources"].values()),166)
        self.assertEqual(len(set(expected)),83)

    def test_manifest_hash_has_no_final_YAML_hash_cycle(self):
        text=self.authority_bytes.decode("utf-8")
        for ph in self.configs:
            self.assertNotIn(hashlib.sha256((ROOT/f"configs/perturbations/{ph}.yaml").read_bytes()).hexdigest(),text)
        self.assertFalse(self.authority["release_authorized"])

    def test_missing_manifest_refused(self):
        with self.assertRaisesRegex(ValueError,"Missing"):self.load_fixture(missing=True)

    def test_manifest_hash_mismatch_before_parsing(self):
        with self.assertRaisesRegex(ValueError,"SHA-256 mismatch"):
            self.load_fixture(manifest_bytes=b"not JSON",digest="0"*64)

    def test_duplicate_JSON_key_refused_even_with_matching_file_hash(self):
        raw=b'{"schema_version":"g2-tc-abb-candidate-authority-v3","schema_version":"duplicate"}'
        with self.assertRaisesRegex(ValueError,"Duplicate authority JSON key"):
            self.load_fixture(manifest_bytes=raw)

    def test_nonstandard_JSON_constant_refused(self):
        with self.assertRaisesRegex(ValueError,"Invalid authority JSON constant"):
            self.load_fixture(manifest_bytes=b'{"unexpected":NaN}')

    def test_unsupported_schema_refused(self):
        with self.assertRaisesRegex(ValueError,"schema/lifecycle"):
            self.load_fixture(mutate_authority=lambda m:m.update(schema_version="future-v4"))

    def test_missing_resource_family_refused(self):
        with self.assertRaisesRegex(ValueError,"phenomenon scope"):
            self.load_fixture(mutate_authority=lambda m:m["resources"].pop("teencode"))

    def test_wrong_phenomenon_association_refused(self):
        with self.assertRaisesRegex(ValueError,"phenomenon binding"):
            self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"]["identities"][0].update(phenomenon="teencode"))

    def test_duplicate_mapping_ID_refused(self):
        def change(m):
            ids=m["resources"]["abbreviation"]["identities"];ids[-1]["mapping_id"]=ids[0]["mapping_id"]
        with self.assertRaisesRegex(ValueError,"Duplicate.*ID"):self.load_fixture(mutate_authority=change)

    def test_duplicate_exact_identity_refused(self):
        def change(m):
            ids=m["resources"]["abbreviation"]["identities"]
            for k in ("phenomenon","canonical","variant"):ids[-1][k]=ids[0][k]
        with self.assertRaisesRegex(ValueError,"Duplicate identity"):self.load_fixture(mutate_authority=change)

    def test_changed_mapping_ID_refused_with_coordinated_file_hash(self):
        with self.assertRaisesRegex(ValueError,"metadata/constraint"):
            self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"]["identities"][-1].update(mapping_id="UNAPPROVED_ID"))

    def test_missing_approved_identity_refused(self):
        with self.assertRaises(ValueError):self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"]["identities"].pop())

    def test_changed_canonical_variant_association_refused(self):
        with self.assertRaises(ValueError):
            self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"]["identities"][-1].update(canonical="new",variant="nv"))

    def test_extra_YAML_variant_refused(self):
        with self.assertRaisesRegex(ValueError,"exact identity/provenance/constraint"):
            self.load_fixture(mutate_yaml=lambda c:c["mappings"]["không sao"].append("unapproved"))

    def test_coordinated_YAML_and_manifest_mapping_tamper_refused(self):
        def change(m):m["resources"]["abbreviation"]["identities"][-1]["variant"]="unauthorised"
        with self.assertRaises(ValueError):
            self.load_fixture(mutate_authority=change,mutate_yaml=lambda c:c["mappings"]["Anh em"].__setitem__(-1,"unauthorised"))

    def test_deleted_Wave2_restriction_refused(self):
        def change(m):
            p=next(p for p in m["resources"]["abbreviation"]["identities"] if p["origin"]=="HUMAN_APPROVED_WAVE2")
            p.pop("contextual_restriction_exact")
        with self.assertRaisesRegex(ValueError,"metadata/constraint"):self.load_fixture(mutate_authority=change)

    def test_missing_historical_case_decision_refused(self):
        with self.assertRaises(ValueError):self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"]["case_decisions"].pop())

    def test_modified_occurrence_HOLD_refused(self):
        def change(m):m["resources"]["abbreviation"]["holds"][0]["end_char"]+=1
        with self.assertRaises(ValueError):self.load_fixture(mutate_authority=change)

    def test_reblocked_resolved_ID_refused(self):
        with self.assertRaises(ValueError):self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"].update(blocked_wave2_ids=["G2M_UNIT_002004"]))

    def test_missing_resolution_disposition_refused(self):
        with self.assertRaises(ValueError):
            self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"].update(blocked_wave2_dispositions=[]))

    def test_formerly_blocked_mapping_is_resolved_with_ambiguous_evidence(self):
        record=self.authority["resources"]["abbreviation"]["blocked_wave2_dispositions"]
        self.assertEqual(len(record),1)
        r=record[0]
        self.assertEqual((r["candidate_id"],r["canonical"],r["variant"],r["original_human_decision"],r["candidate_integration_status"]),
                         ("G2M_UNIT_002004","không sao","kh s","APPROVE","RESOLVED"))
        self.assertEqual(r["previous_candidate_integration_status"],"BLOCKED_EVIDENCE")
        self.assertEqual(r["resolution_basis"],"HUMAN_ACCEPTED_CANDIDATE_INTEGRATION")
        self.assertEqual(r["evidence_reference"],"VLXSUP_000008")
        self.assertEqual(r["evidence_verification"],"AMBIGUOUS_ALIGNMENT")
        self.assertTrue(r["candidate_active"])
        self.assertTrue(r["context_review_required"])
        self.assertFalse(r["release_authorized"])
        self.assertEqual(self.authority["resources"]["abbreviation"]["blocked_wave2_ids"],[])
        active=next(p for p in self.authority["resources"]["abbreviation"]["identities"] if p["mapping_id"]==r["candidate_id"])
        self.assertEqual(active["candidate_integration_authority"],r["candidate_integration_authority"])
        self.assertEqual(active["contextual_restriction_exact"],r["contextual_restriction_exact"])

    def test_resolution_authority_or_evidence_reclassification_tamper_refused(self):
        for update in [{"resolution_basis":"VERIFIED_EVIDENCE"},{"evidence_verification":"VERIFIED"},
                       {"release_authorized":True},{"candidate_integration_status":"BLOCKED_EVIDENCE"}]:
            with self.subTest(update=update),self.assertRaisesRegex(ValueError,"metadata/constraint"):
                self.load_fixture(mutate_authority=lambda m:m["resources"]["abbreviation"]["blocked_wave2_dispositions"][0].update(update))

    def test_missing_resolved_identity_or_authority_refused(self):
        for field in ["identity","candidate_integration_authority"]:
            def change(m):
                ids=m["resources"]["abbreviation"]["identities"]
                if field=="identity":ids[:]=[p for p in ids if p["mapping_id"]!="G2M_UNIT_002004"]
                else:next(p for p in ids if p["mapping_id"]=="G2M_UNIT_002004").pop(field)
            with self.subTest(field=field),self.assertRaises(ValueError):self.load_fixture(mutate_authority=change)

    def test_altered_nonselected_family_also_refused(self):
        with self.assertRaisesRegex(ValueError,"abbreviation"):
            self.load_fixture(ph="teencode",mutate_authority=lambda m:m["resources"]["abbreviation"].update(holds=[]))

    def test_unsafe_relative_and_absolute_paths_refused(self):
        for name in ["../outside.json","data/manifests/g2/../tc_abb_candidate_authority_v3.json", "/tmp/authority.json",
                     r"C:\Users\pc\authority.json",r"\\server\share\authority.json",REL.replace("/","\\"),"./"+REL]:
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"authority path"):
                self.load_fixture(mutate_yaml=lambda c:c["authority_manifest"].update(path=name))

    def test_wrong_authority_descriptor_refused(self):
        for value in [None,{}, {"path":REL,"sha256":"invalid"}]:
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.load_fixture(mutate_yaml=lambda c:c.update(authority_manifest=value))

    def test_candidate_lifecycle_cannot_be_relabelled(self):
        for change in [{"status":"frozen"},{"status":"released"},{"version":"v2","status":"frozen"}]:
            with self.subTest(change=change),self.assertRaises(ValueError):self.load_fixture(mutate_yaml=lambda c:c.update(change))
        with self.assertRaises(ValueError):self.load_fixture(mutate_authority=lambda m:m.update(resource_status="frozen"))
        with self.assertRaises(ValueError):self.load_fixture(mutate_authority=lambda m:m.update(release_authorized=True))

    def test_manifest_mismatch_between_TC_and_ABB_refused(self):
        first=self.load_fixture(ph="teencode");second=self.load_fixture(ph="abbreviation")
        second=[replace(r,authority_manifest_sha256="0"*64) for r in second]
        df=pd.DataFrame([dict(source_id="SYN",canonical_draft="tôi anh em",label=0)])
        with self.assertRaisesRegex(ValueError,"references differ"):
            implementation.detect_mapping_candidates(df,first+second)
        with self.assertRaisesRegex(ValueError,"SHA-256 mismatch"):
            self.load_fixture(mutate_yaml=lambda c:c["authority_manifest"].update(sha256="0"*64))

    def test_real_directory_symlink_or_junction_escape_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve();root=base/"repo";outside=base/"outside"
            outside.mkdir();(outside/Path(REL).name).write_bytes(self.authority_bytes)
            link=root/"data/manifests/g2";link.parent.mkdir(parents=True)
            try:os.symlink(outside,link,target_is_directory=True)
            except OSError:
                if os.name!="nt":raise
                env=dict(os.environ,G2_TEST_LINK=str(link),G2_TEST_TARGET=str(outside))
                proc=subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",
                    "New-Item -ItemType Junction -Path $env:G2_TEST_LINK -Target $env:G2_TEST_TARGET -ErrorAction Stop | Out-Null"],
                    env=env,capture_output=True,text=True,timeout=30)
                self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual(link.resolve(),outside.resolve())
            cfg=copy.deepcopy(self.configs["abbreviation"])
            p=root/"candidate.yaml";p.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding="utf-8")
            with patch.object(implementation,"REPO_ROOT",root),self.assertRaisesRegex(ValueError,"outside-scope"):
                implementation.load_mapping_rules(p)


if __name__=="__main__":unittest.main()

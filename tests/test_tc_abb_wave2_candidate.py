"""Mechanical candidate certification from pinned human-authority literals.

No corpus coverage/semantic evaluation or official F/G is executed. The five
historical held sources are the only original-source examples in these fixtures.
"""
import copy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata as U
import unittest
from dataclasses import replace
from unittest.mock import patch

import pandas as pd
import yaml
from src.eligibility.candidate_utils import CANDIDATE_COLUMNS, make_position_id
from src.eligibility.mapping_detector import MappingRule, load_mapping_rules, detect_mapping_candidates
from src.eligibility import mapping_detector as mapping_implementation

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT/"tests/fixtures/tc_abb_wave2"
BASELINE = ROOT/"tests/fixtures/tc_abb_ready35/baseline_v3"
V3_AUTHORITY = mapping_implementation.CANDIDATE_PROFILES[("v3", "candidate")]["path"]
PINS = {
    "abbreviation_v2.yaml": "100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38",
    "case_policy_oracles.csv": "0fe1c17c33624d71bd8431ec7097e8273f94403f1da79ec60ed49efcbd1303af",
    "historical_authority.json": "e5717b1986938044f6599e5ab8b480e0aeca5c3a2daacb81a412a4d07345c124",
    "historical_five_holds.csv": "4e11353066e9bb1f30c58e0e3db7c9f29fc50f795385c2b65cc427f3ad47a63b",
    "teencode_v2.yaml": "924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8",
    "wave2_approved_oracles.csv": "c2f68bf2ca3c30bd006104e04ce78c0bcb6899dfe71d97fcb5e81afe6f779b98",
}


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


HISTORY = json.loads((FIX/"historical_authority.json").read_text("utf-8"))
WAVE2 = csv_rows(FIX/"wave2_approved_oracles.csv")
CASES = csv_rows(FIX/"case_policy_oracles.csv")
HOLDS = csv_rows(FIX/"historical_five_holds.csv")


class TCABBWave2CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name,digest in PINS.items():
            if hashlib.sha256((FIX/name).read_bytes()).hexdigest()!=digest:
                raise AssertionError("Pinned independent fixture changed: "+name)
        cls.rules=[];cls.configs={};cls.operational_configs={}
        for ph in ("teencode","abbreviation"):
            p=BASELINE/f"{ph}.yaml"
            cls.operational_configs[ph]=yaml.safe_load(p.read_text("utf-8"))
            loaded=load_mapping_rules(p)
            # Test the actual compact loader; retain the old assertion shape
            # from its verified internal projection, never fabricated metadata.
            cls.configs[ph]=json.loads(loaded[0].candidate_config_json)
            cls.rules+=loaded

    def detect(self,text,sid="SYN_WAVE2",label=0,rules=None):
        return detect_mapping_candidates(pd.DataFrame([dict(source_id=sid,canonical_draft=text,label=label)]),
                                         self.rules if rules is None else rules)

    def pair_result(self,text,mapping_id,sid="SYN_IDENTITY",label=0):
        found=[]
        for row in self.detect(text,sid,label).to_dict("records"):
            note=json.loads(row["review_note"])
            for pair in note["lexical_identities"]:
                if pair["mapping_id"]==mapping_id:
                    found.append((row,note,pair))
        self.assertEqual(len(found),1,(mapping_id,text,found))
        return found[0]

    def load_mutation(self,config,raw=None):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"candidate.yaml"
            if raw is not None:
                p.write_text(raw,encoding="utf-8")
            else:
                ph=config["candidate_scope"]["identities"][0]["phenomenon"]
                authority=json.loads((ROOT/V3_AUTHORITY).read_text("utf-8"))
                authority["resources"][ph].update(copy.deepcopy(config["candidate_scope"]))
                authority["resources"][ph]["provenance"]=copy.deepcopy(config["provenance"])
                path=root/V3_AUTHORITY
                path.parent.mkdir(parents=True)
                path.write_bytes((json.dumps(authority,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode("utf-8"))
                compact=copy.deepcopy(self.operational_configs[ph])
                compact.update({k:config[k] for k in ("version","status","phenomenon","mappings")})
                compact["authority_manifest"]["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
                p.write_text(yaml.safe_dump(compact,allow_unicode=True),encoding="utf-8")
            with patch.object(mapping_implementation,"REPO_ROOT",root):
                return load_mapping_rules(p)

    def test_exact_132_identities_and_all101_unchanged(self):
        scopes=[c["candidate_scope"] for c in self.configs.values()]
        identities=[r for s in scopes for r in s["identities"]]
        self.assertEqual(len(identities),132)
        self.assertEqual(len({r["mapping_id"] for r in identities}),132)
        self.assertEqual({ph:sum(r["phenomenon"]==ph for r in identities) for ph in self.configs},
                         {"teencode":32,"abbreviation":100})
        byid={p["mapping_id"]:p for p in identities}
        for old in HISTORY["identities"]:
            self.assertEqual(byid[old["mapping_id"]],old)
        self.assertEqual([r for s in scopes for r in s["case_decisions"]],HISTORY["case_decisions"])
        self.assertEqual([r for s in scopes for r in s["holds"]],HISTORY["holds"])
        excluded={r["mapping_id"] for r in HISTORY["exclusions"]}
        self.assertFalse(excluded.intersection(byid))

    def test_candidate_lifecycle_and_no_unauthorised_identity(self):
        approved={r["candidate_id"] for r in WAVE2}
        active={p["mapping_id"] for c in self.configs.values() for p in c["candidate_scope"]["identities"]
                if p["origin"]=="HUMAN_APPROVED_WAVE2"}
        self.assertEqual(approved,active)
        self.assertEqual(len(active),31)
        for c in self.configs.values():
            self.assertEqual((c["version"],c["status"]),("v3","candidate"))
            self.assertFalse(c["candidate_scope"]["release_authorized"])
            self.assertEqual(c["candidate_scope"]["contextual_eligibility"],"NOT_ESTABLISHED")
            self.assertEqual(len(c["mappings"]),len({k.casefold() for k in c["mappings"]}))

    def test_anh_em_group_keeps_exact_reviewed_case_identities(self):
        c=self.configs["abbreviation"]
        self.assertIn("Anh em",c["mappings"]);self.assertNotIn("anh em",c["mappings"])
        expected={"anh em":["ae","anh e"],"Anh em":["A e"],"ANH EM":[],"Anh Em":[]}
        for text,variants in expected.items():
            out=self.detect(text)
            self.assertEqual(len(out),1)
            row=out.iloc[0];note=json.loads(row.review_note)
            self.assertEqual(json.loads(row.candidate_variants),variants)
            self.assertEqual(len(note["lexical_identities"]),3)
            self.assertEqual({p["canonical"] for p in note["lexical_identities"]},{"Anh em","anh em"})
            self.assertFalse(note["human_contextual_eligible"])
            self.assertEqual(note["emission_status"],"CASE_PENDING")

    def test_shared_thg_does_not_merge_targets_or_source_positions(self):
        out=self.detect("thằng thường")
        self.assertEqual(out.canonical_unit.tolist(),["thằng","thường"])
        self.assertEqual(out.position_id.nunique(),2)
        for word,cid in [("thằng","G2M_UNIT_000131"),("thường","G2M_UNIT_000954")]:
            row=out[out.canonical_unit==word].iloc[0];note=json.loads(row.review_note)
            self.assertIn("thg",json.loads(row.candidate_variants))
            identity=next(p for p in note["lexical_identities"] if p["mapping_id"]==cid)
            self.assertEqual((identity["canonical"],identity["surface"]),(word,"thg"))
            self.assertTrue(identity["contextual_restriction_exact"])
            self.assertFalse(note["human_contextual_eligible"])

    def test_multiword_literal_replacement_keeps_surrounding_text(self):
        row,note,pair=self.pair_result("bị làm sao?","G2M_UNIT_002067")
        self.assertEqual((row["start_char"],row["end_char"]),(3,10))
        self.assertEqual(pair["surface"],"lm s")
        self.assertIn("bị lm s?",note["derived_sentences"])
        self.assertIn('đi sau cấu trúc "bị"',pair["contextual_restriction_exact"])

    def test_whitespace_flexible_match_does_not_grant_new_case_scope(self):
        row,note,pair=self.pair_result("🙂 bình  thường!","G2M_UNIT_001113")
        self.assertEqual(row["canonical_unit"],"bình  thường")
        self.assertEqual((row["start_char"],row["end_char"]),(2,14))
        self.assertIsNone(pair["surface"])
        self.assertIn(pair["mapping_id"],note["pending_mapping_ids"])
        self.assertEqual(json.loads(row["candidate_variants"]),[])
        row,note,pair=self.pair_result("quan\t hệ","G2M_UNIT_002565")
        self.assertEqual(pair["surface"],"qh")  # existing21 adaptation, not Wave2 authority
        self.assertIn("qh",note["derived_sentences"])

    def test_nfd_source_offsets_and_original_prefix_preserved(self):
        raw="a\u0301! to\u0302i,"
        row,note,pair=self.pair_result(raw,"G2M_UNIT_000171")
        self.assertEqual(row["canonical_text"],"á! tôi,")
        self.assertEqual((row["start_char"],row["end_char"]),(3,6))
        self.assertEqual((note["input_start_char"],note["input_end_char"]),(4,8))
        self.assertEqual(pair["surface"],"tui")
        self.assertIn("a\u0301! tui,",note["derived_sentences"])
        self.assertEqual(raw[note["input_start_char"]:note["input_end_char"]],"to\u0302i")

    def test_boundaries_and_residual_combining_mark(self):
        text="xtôi tôi2 tôi_ _tôi tôi\u0338 (tôi)!"
        out=self.detect(text)
        self.assertEqual(out.canonical_unit.tolist(),["tôi"])
        self.assertEqual(out.iloc[0].start_char,text.index("(tôi)")+1)
        self.assertEqual(json.loads(out.iloc[0].candidate_variants),["toy","tui"])

    def test_all_special_guards_and_multiword_partial_overlap(self):
        text="tôi @tôi #tôi https://x.vn/tôi <URL> <USER> tôi"
        out=self.detect(text)
        self.assertEqual(out.start_char.tolist(),[0,len(text)-3])
        text="@bình thường #bình thường https://x/bình thường bình thường"
        out=self.detect(text)
        phrase=out[out.canonical_unit=="bình thường"]
        self.assertEqual(phrase.start_char.tolist(),[len(text)-11])
        self.assertEqual(json.loads(phrase.iloc[0].candidate_variants),["bth","bthg","bthuong","bt"])

    def test_no_new_email_or_arbitrary_angle_entity_guard(self):
        out=self.detect("tôi@example.vn <tôi>")
        self.assertEqual(out.canonical_unit.tolist(),["tôi","tôi"])
        self.assertEqual(out.start_char.tolist(),[0,16])

    def test_context_restrictions_are_not_automatic_semantic_classification(self):
        for text,cid in [("thường","G2M_UNIT_000954"),("trong","G2M_UNIT_000331"),("thôi","G2M_UNIT_000132")]:
            row,note,pair=self.pair_result(text,cid)
            self.assertIsNotNone(pair["surface"])
            self.assertTrue(pair["contextual_restriction_exact"])
            self.assertTrue(pair["context_review_required"])
            self.assertEqual(row["eligibility_status"],"candidate")
            self.assertFalse(note["human_contextual_eligible"])

    def test_resolved_31st_mapping_preserves_baseline_and_requires_context(self):
        cid="G2M_UNIT_002004"
        literal=next(p for p in WAVE2 if p["candidate_id"]==cid)
        self.assertEqual(literal["integration_status"],"RESOLVED")
        for label in (0,1,2,"CLEAN","OFFENSIVE","HATE"):
            row,note,pair=self.pair_result("không sao",cid,label=label)
            self.assertEqual(json.loads(row["candidate_variants"]),["ksao","kh s"])
            self.assertEqual((pair["canonical"],pair["variant"],pair["surface"]),("không sao","kh s","kh s"))
            self.assertEqual(pair["contextual_restriction_exact"],literal["contextual_restriction_exact"])
            self.assertTrue(pair["context_review_required"])
            self.assertEqual(row["eligibility_status"],"candidate")
            self.assertFalse(note["human_contextual_eligible"])
            self.assertFalse(note["release_authorized"])
        scope=self.configs["abbreviation"]["candidate_scope"]
        self.assertNotIn(cid,scope["blocked_wave2_ids"])
        self.assertNotIn(cid,{p["mapping_id"] for p in scope["case_decisions"]})

    def test_resolved_31st_mapping_has_no_new_case_or_spacing_adaptation(self):
        for text in ["Không sao","KHÔNG SAO","Không Sao","không  sao","không\tsao"]:
            with self.subTest(text=text):
                row,note,pair=self.pair_result(text,"G2M_UNIT_002004")
                self.assertIsNone(pair["surface"])
                self.assertIn("G2M_UNIT_002004",note["pending_mapping_ids"])
                self.assertNotIn("kh s",json.loads(row["candidate_variants"]))

    def test_resolved_31st_mapping_multiword_guards_NFD_and_original_offsets(self):
        raw="a\u0301! kho\u0302ng sao,"
        row,note,pair=self.pair_result(raw,"G2M_UNIT_002004")
        self.assertEqual((row["start_char"],row["end_char"]),(3,12))
        self.assertEqual((note["input_start_char"],note["input_end_char"]),(4,14))
        self.assertEqual(raw[note["input_start_char"]:note["input_end_char"]],"kho\u0302ng sao")
        self.assertEqual(note["derived_sentences"],["a\u0301! ksao,","a\u0301! kh s,"])
        self.assertEqual(pair["surface"],"kh s")
        for text in ["xkhông sao","không sao2","_không sao","không sao_","không sao\u0338",
                     "@không sao","#không sao","https://x/không sao"]:
            with self.subTest(text=text):
                for r in self.detect(text).itertuples():
                    self.assertNotIn("G2M_UNIT_002004",{p["mapping_id"] for p in json.loads(r.review_note)["lexical_identities"]})

    def test_uncleared_case_has_zero_usable_variant(self):
        row,note,pair=self.pair_result("TÔI","G2M_UNIT_000171")
        self.assertIsNone(pair["surface"])
        self.assertEqual(json.loads(row["candidate_variants"]),[])
        self.assertEqual(row["num_candidate_variants"],0)
        self.assertEqual(note["derived_sentences"],[])
        self.assertEqual(note["emission_status"],"CASE_PENDING")

    def test_determinism_schema_and_physical_id_convention(self):
        df=pd.DataFrame([dict(source_id=s,canonical_draft="tôi anh em",label=0) for s in ("SYN_A","SYN_B")])
        a=detect_mapping_candidates(df,self.rules)
        b=detect_mapping_candidates(df.iloc[::-1],self.rules[::-1])
        self.assertEqual(list(a),CANDIDATE_COLUMNS)
        pd.testing.assert_frame_equal(a.sort_values("position_id").reset_index(drop=True),b.sort_values("position_id").reset_index(drop=True))
        for r in a.to_dict("records"):
            self.assertEqual(r["position_id"],make_position_id(r["source_id"],r["phenomenon"],"",r["start_char"],r["end_char"]))

    def test_historical_frozen_loader_remains_explicitly_available(self):
        for ph,count in [("teencode",25),("abbreviation",76)]:
            rules=load_mapping_rules(FIX/f"{ph}_v2.yaml")
            self.assertEqual(sum(len(r.variants) for r in rules),count)
            self.assertTrue(all((r.config_version,r.config_status)==("v2","frozen") for r in rules))

    def test_invalid_configs_cannot_expand_scope_or_release(self):
        cfg=self.configs["abbreviation"]
        for change in [{"version":"v4"},{"status":"frozen"},{"status":"proposed"},
                       {"version":"v2","status":"frozen"},{"phenomenon":"teencode"}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.load_mutation(cfg|change)
        mutations=[]
        bad=copy.deepcopy(cfg);bad["mappings"]["không sao"].append("unapproved");mutations.append(bad)
        bad=copy.deepcopy(cfg);bad["mappings"]["anh em"]=["ae"];mutations.append(bad)
        bad=copy.deepcopy(cfg);bad["mappings"]["Anh em"].append("ae");mutations.append(bad)
        bad=copy.deepcopy(cfg);bad["candidate_scope"]["identities"].append(copy.deepcopy(bad["candidate_scope"]["identities"][0]));mutations.append(bad)
        bad=copy.deepcopy(cfg);bad["candidate_scope"]["holds"]=[];mutations.append(bad)
        bad=copy.deepcopy(cfg);bad["candidate_scope"]["case_decisions"]=[];mutations.append(bad)
        bad=copy.deepcopy(cfg);bad["candidate_scope"]["release_authorized"]=True;mutations.append(bad)
        for bad in mutations:
            with self.assertRaises(ValueError):self.load_mutation(bad)
        raw=yaml.safe_dump(cfg,allow_unicode=True)+'\nstatus: candidate\n'
        with self.assertRaisesRegex(ValueError,"Duplicate YAML key"):self.load_mutation(cfg,raw)

    def test_mutated_in_memory_candidate_rule_cannot_bypass_scope(self):
        r=self.rules[0]
        for bad in [replace(r,variants=("unapproved",)),replace(r,canonical="unapproved"),
                    replace(r,config_version="v2",config_status="frozen"),
                    replace(r,candidate_config_json="{}")]:
            with self.assertRaises(ValueError):self.detect("tôi",rules=[bad])

    def test_v3_rule_does_not_silently_mix_with_same_legacy_group(self):
        old=load_mapping_rules(FIX/"teencode_v2.yaml")
        with self.assertRaises(ValueError):self.detect("tôi",rules=self.rules+old)

    def test_shared_input_validation_and_empty_candidate_schema(self):
        for value in [None,"", " "]:
            out=self.detect(value);self.assertTrue(out.empty);self.assertEqual(list(out),CANDIDATE_COLUMNS)
        for update in [{"source_id":""},{"label":3},{"canonical_draft":42}]:
            row=dict(source_id="SYN",canonical_draft="tôi",label=0)|update
            with self.assertRaises(ValueError):detect_mapping_candidates(pd.DataFrame([row]),self.rules)

    def test_official_release_loader_refuses_candidate_configs(self):
        from test_tc_abb_release_contract import SyntheticBundle
        from contextlib import redirect_stdout
        import io
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            b=SyntheticBundle(tmp)
            self.assertEqual(len(b.package_load().scope["identities"]),101)
            for ph in ("teencode","abbreviation"):
                ref=b.manifest["lexical_configs"][ph];p=b.package/ref["path"]
                original=p.read_bytes();p.write_bytes((ROOT/f"configs/perturbations/{ph}.yaml").read_bytes())
                ref["sha256"]=hashlib.sha256(p.read_bytes()).hexdigest();b.sync()
                with self.assertRaisesRegex(ValueError,"FROZEN_V2_YAML_REQUIRED"):b.package_load()
                p.write_bytes(original);ref["sha256"]=hashlib.sha256(original).hexdigest();b.sync()

    def test_candidate_cli_records_resources_and_keeps_noneligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"in.csv";out=root/"out.csv";counts=root/"counts.csv"
            pd.DataFrame([dict(source_id="0001",canonical_draft="tôi anh em thằng thường không sao",label=0)]).to_csv(source,index=False)
            cmd=[sys.executable,"-B","-X","utf8",str(ROOT/"scripts/05_run_eligibility.py"),"--input",str(source),
                 "--output",str(out),"--counts-output",str(counts),
                 "--configs",str(BASELINE/"teencode.yaml"),str(BASELINE/"abbreviation.yaml")]
            proc=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,encoding="utf-8")
            self.assertEqual(proc.returncode,0,proc.stderr)
            df=pd.read_csv(out,dtype={"source_id":str})
            self.assertEqual(len(df),7);self.assertEqual(set(df.source_id),{"0001"})
            whole=df[df.canonical_unit=="không sao"].iloc[0]
            self.assertEqual(json.loads(whole.candidate_variants),["ksao","kh s"])
            self.assertIn("G2M_UNIT_002004",{p["mapping_id"] for p in json.loads(whole.review_note)["lexical_identities"]})
            self.assertEqual(set(df.config_version),{"v3"});self.assertEqual(set(df.eligibility_status),{"candidate"})
            receipt=json.loads(out.with_suffix(".csv.tc_abb_receipt.json").read_text("utf-8"))
            self.assertFalse(receipt["human_contextual_eligible"]);self.assertFalse(receipt["release_authorized"])
            self.assertEqual(sorted(r["mapping_count"] for r in receipt["resource_pins"]),[32,100])
            for ref in receipt["resource_pins"]:
                self.assertEqual(ref["sha256"],hashlib.sha256(Path(ref["path"]).read_bytes()).hexdigest())
                self.assertEqual((ref["version"],ref["status"]),("v3","candidate"))
                self.assertEqual(ref["authority_manifest"],self.operational_configs["teencode"]["authority_manifest"])
            self.assertEqual(receipt["input"]["sha256"],hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual(receipt["outputs"],{str(p.resolve()):hashlib.sha256(p.read_bytes()).hexdigest() for p in [out,counts]})
            for p,h in receipt["code_sha256"].items():self.assertEqual(hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),h)

    def test_current_seven_detector_cli_composition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"in.csv";out=root/"out.csv";counts=root/"counts.csv"
            pd.DataFrame([dict(source_id="SYN_SEVEN",canonical_draft="tôi anh em không đẹp ngu chia tay",label=0)]).to_csv(source,index=False)
            cmd=[sys.executable,"-B","-X","utf8",str(ROOT/"scripts/05_run_eligibility.py"),"--input",str(source),
                 "--output",str(out),"--counts-output",str(counts),"--detectors","teencode","abbreviation",
                 "missing_diacritics","keyboard","elongation","obfuscation","spacing",
                 "--configs",str(BASELINE/"teencode.yaml"),str(BASELINE/"abbreviation.yaml")]
            proc=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,encoding="utf-8")
            self.assertEqual(proc.returncode,0,proc.stderr)
            df=pd.read_csv(out,keep_default_na=False)
            self.assertEqual(list(df),CANDIDATE_COLUMNS)
            self.assertEqual(set(df.phenomenon),{"teencode","abbreviation","missing_diacritics","keyboard_error",
                                                "elongation","obfuscation","spacing_manipulation"})
            self.assertEqual(set(df.eligibility_status),{"candidate"})
            self.assertEqual(set(df.loc[df.phenomenon.isin(["teencode","abbreviation"]),"config_version"]),{"v3"})
            self.assertEqual(set(df.loc[df.phenomenon=="elongation","config_version"]),{"v2"})
            for r in df[df.phenomenon.isin(["teencode","abbreviation"])].itertuples():
                self.assertFalse(json.loads(r.review_note)["human_contextual_eligible"])
            self.assertTrue(out.with_suffix(".csv.tc_abb_receipt.json").is_file())
            self.assertTrue(out.with_suffix(".csv.elongation_receipt.json").is_file())


def historical_identity_test(pair):
    def test(self):
        row,note,actual=self.pair_result(pair["canonical"],pair["mapping_id"])
        self.assertEqual((actual["canonical"],actual["variant"],actual["yaml_group"]),
                         (pair["canonical"],pair["variant"],pair["yaml_group"]))
        self.assertEqual(actual["surface"],pair["variant"])
        self.assertIn(pair["variant"],json.loads(row["candidate_variants"]))
        self.assertEqual(row["eligibility_status"],"candidate")
        self.assertFalse(note["human_contextual_eligible"])
    return test


def wave2_identity_test(pair):
    def test(self):
        self.assertIn(pair["integration_status"],{"INTEGRATED_CANDIDATE","RESOLVED"})
        row,note,actual=self.pair_result(pair["canonical"],pair["candidate_id"])
        self.assertEqual((actual["canonical"],actual["variant"],actual["surface"]),
                         (pair["canonical"],pair["variant"],pair["variant"]))
        self.assertEqual(actual["contextual_restriction_exact"],pair["contextual_restriction_exact"])
        self.assertEqual(row["canonical_unit"],pair["canonical"])
        self.assertIn(pair["variant"],note["derived_sentences"])
        self.assertFalse(note["release_authorized"])
    return test


def case_test(case):
    def test(self):
        row,note,pair=self.pair_result(case["source"],case["mapping_id"])
        self.assertEqual(pair["surface"],case["expected_surface"] or None)
        if case["expected_surface"]:
            self.assertIn(case["expected_surface"],json.loads(row["candidate_variants"]))
        else:self.assertIn(case["mapping_id"],note["pending_mapping_ids"])
        self.assertFalse(note["human_contextual_eligible"])
    return test


def hold_test(held,drift=False):
    def test(self):
        if drift:
            for text,label in [(held["canonical_draft"]+"!",int(held["label"])),("",int(held["label"])),
                               (held["canonical_draft"],(int(held["label"])+1)%3)]:
                with self.assertRaisesRegex(ValueError,"HOLD source"):
                    self.detect(text,sid=held["source_id"],label=label)
            return
        source=next(h for h in HISTORY["holds"] if h["source_id"]==held["source_id"])
        out=self.detect(held["canonical_draft"],sid=held["source_id"],label=int(held["label"]))
        matches=out[out.position_id==source["position_id"]]
        self.assertEqual(len(matches),1);row=matches.iloc[0];note=json.loads(row.review_note)
        self.assertEqual(row.canonical_unit,source["canonical_unit"])
        self.assertEqual(json.loads(row.candidate_variants),[])
        self.assertEqual(row.num_candidate_variants,0)
        self.assertEqual(note["derived_sentences"],[])
        self.assertEqual(note["emission_status"],"HOLD_CASE_ONLY")
        self.assertEqual(note["human_hold_reference"],source["review_record_id"])
    return test


for i,pair in enumerate(HISTORY["identities"],1):
    setattr(TCABBWave2CandidateTests,f"test_HIST101_{i:03d}",historical_identity_test(pair))
for pair in WAVE2:
    setattr(TCABBWave2CandidateTests,"test_WAVE2_"+pair["candidate_id"],wave2_identity_test(pair))
for case in CASES:
    setattr(TCABBWave2CandidateTests,"test_"+case["test_id"],case_test(case))
for i,held in enumerate(HOLDS,1):
    setattr(TCABBWave2CandidateTests,f"test_HOLD_{i}",hold_test(held))
    setattr(TCABBWave2CandidateTests,f"test_HOLD_DRIFT_{i}",hold_test(held,True))


if __name__=="__main__":unittest.main()

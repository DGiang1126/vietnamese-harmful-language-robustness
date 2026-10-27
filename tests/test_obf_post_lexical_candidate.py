"""Candidate v5 invariants: immutable v4, exact final W/X and fail-closed guards."""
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

from src.eligibility import obf_post_lexical_candidate as impl
from src.eligibility import obf_post_lexical_policy as policy
from src.eligibility.obf53_prerelease import detect_obf53_candidates, screen_obf53_variants
from src.eligibility.obfuscation_detector import load_obfuscation_leet_config

ROOT=Path(__file__).resolve().parents[1]


class PostLexicalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg,cls.a,cls.prov=impl.load_resource()
        cls.inventory=impl.screen_variants()

    def detect(self,text,sid='V5_TEST',label=0):
        return impl.detect_candidates(pd.DataFrame([dict(source_id=sid,canonical_draft=text,label=label)]))

    def test_exact_identity_union_and_193_source_records(self):
        self.assertEqual(len(self.cfg['approved_targets']),245)
        self.assertEqual(len(self.a['final_review_records']),287)
        links=[(r['sheet'],r['target_id']) for t in self.a['targets'] for r in t.get('review_records',[])]
        approved={(r['sheet'],r['target_id']) for r in self.a['final_review_records'] if r['decision']=='APPROVE'}
        self.assertEqual(len(links),193);self.assertEqual(set(links),approved)
        self.assertEqual(len(set(self.cfg['approved_targets'])),245)

    def test_final_records_and_reasons_not_firstpass_selection(self):
        final={(r['sheet'],r['target_id']):r for r in self.a['final_review_records']}
        for t in self.a['targets']:
            for r in t.get('review_records',[]):
                self.assertEqual(r,final[(r['sheet'],r['target_id'])])
                self.assertEqual(r['original_record']['Final_Reason'],r['final_reason'])
                self.assertEqual(r['original_record']['Final_Decision'],'APPROVE')
        surfaces={s for t in self.a['targets'] for s in t['surface_aliases']}
        self.assertNotIn('đồ bỏ',surfaces)
        for target in ['đá phò','dâm','vãi đái','bắc kì','nam kì']:self.assertIn(target,surfaces)

    def test_two_explicit_alias_groups_no_sense_merge(self):
        for alias,canonical in [('bắc kì','bắc kỳ'),('nam kì','nam kỳ')]:
            t=next(t for t in self.a['targets'] if alias in t['surface_aliases'])
            self.assertEqual(t['canonical'],canonical);self.assertEqual(len(t['review_records']),2)
            self.assertNotIn(alias,self.cfg['approved_targets'])

    def test_all_v4_payloads_and_dispositions_unchanged(self):
        old=screen_obf53_variants().to_dict('records')
        carried=[r['baseline_payload'] for r in self.a['technical_inventory'] if r['origin'] in ['OBF18','OBF35']]
        self.assertEqual(carried,old)
        self.assertEqual(sum(r['technical_status']=='PRE_STAGE_H_TECHNICAL_CANDIDATE' for r in carried),257)
        self.assertEqual(sum(r['technical_status']=='HOLD' for r in carried),100)
        self.assertEqual(sum(r['technical_status']=='DISABLED' for r in carried),27)
        self.assertEqual(sum(r['technical_status']=='NOT_APPLICABLE' for r in carried),7)

    def test_buoi_lexical_included_all_specific_mappings_hold(self):
        ts=[t for t in self.a['targets'] if t['canonical']=='buồi'];self.assertEqual(len(ts),1)
        self.assertEqual(ts[0]['target_id'],'G2M_UNIT_008933')
        rows=self.inventory[self.inventory.canonical.eq('buồi') & self.inventory.variant.notna()]
        self.assertGreater(len(rows),0);self.assertTrue(rows.status.eq(policy.HOLD).all())
        self.assertTrue(all('HISTORICAL_BUOI_TECHNICAL_HOLD_UNRESOLVED' in x for x in rows.reasons))
        self.assertTrue(self.detect('buồi').num_candidate_variants.eq(0).all())

    def test_no_multi_token_operator_execution_or_positive_positions(self):
        original=policy.forms
        def guarded(token,*args):
            self.assertNotIn(' ',token);return original(token,*args)
        with patch.object(policy,'forms',side_effect=guarded):out=self.detect('mất dạy')
        phrase=out[out.canonical_target.eq('mất dạy')]
        self.assertEqual(phrase.position_id.nunique(),1)
        self.assertTrue(phrase.num_candidate_variants.eq(0).all());self.assertTrue(phrase.diagnostic_only.all())
        held=self.inventory[self.inventory.record_type.eq('OPERATOR_POLICY_HOLD_NO_GENERATION')]
        self.assertEqual(len(held),159*3);self.assertTrue(held.variant.isna().all());self.assertTrue(held.status.eq(policy.HOLD).all())

    def test_components_dam_dan_never_naively_transformed(self):
        for target,text in [('dâm','hiếp dâm'),('dâm','mại dâm'),('dâm','dâm dục'),('dâm','thông dâm'),('đần','đần độn')]:
            out=self.detect(text);r=out[out.canonical_target.eq(target)];self.assertFalse(r.empty)
            self.assertTrue(r.num_candidate_variants.eq(0).all())
            self.assertTrue(r.source_word_boundary_status.eq('COMPONENT_HOLD').all())

    def test_unicode_case_special_boundaries_and_replacement(self):
        text='🔥 XẠO, xạo! @xạo #xạo https://x/xạo <USER> xạo2 xạo_x'
        out=self.detect(unicodedata.normalize('NFD',text),label='OFFENSIVE')
        rows=out[out.canonical_target.eq('xạo')];self.assertEqual(rows.position_id.nunique(),2)
        self.assertTrue(rows.label.eq('OFFENSIVE').all())
        for r in rows.to_dict('records'):
            self.assertEqual(r['canonical_text'],text)
            self.assertEqual(text[r['start_char']:r['end_char']],r['canonical_unit'])
            note=json.loads(r['review_note'])
            for form,sentence in zip(json.loads(r['candidate_variants']),note['candidate_output_sentences']):
                self.assertEqual(sentence,text[:r['start_char']]+form+text[r['end_char']:])

    def test_all_new_forms_independent_shapes_NFD_uppercase_and_dedup(self):
        maps=load_obfuscation_leet_config().symbol_mappings
        for t in self.a['targets']:
            if t['origin'] in ['OBF18','OBF35'] or t['scope']!='SINGLE_TOKEN':continue
            for sub in policy.SUBTYPES:
                expected=policy.forms(t['canonical'],sub,maps)
                self.assertEqual(len(expected),len(set(expected)))
                self.assertTrue(all(policy.valid_shape(t['canonical'],sub,f,maps) for f in expected))
                self.assertEqual(policy.forms(unicodedata.normalize('NFD',t['canonical']),sub,maps),expected)
                self.assertEqual(policy.forms(t['canonical'].upper(),sub,maps),[f.upper() for f in expected])

    def test_invalid_shapes_and_unknown_operator_fail(self):
        maps=load_obfuscation_leet_config().symbol_mappings
        self.assertFalse(policy.valid_shape('xạo','OBF_SEP','x.ạo',maps))
        self.assertFalse(policy.valid_shape('xạo','OBF_MASK','*ạo',maps))
        self.assertFalse(policy.valid_shape('dơ','OBF_MASK','d*',maps))
        self.assertFalse(policy.valid_shape('xạo','OBF_SUB_LEET','xao',maps))
        with self.assertRaises(ValueError):policy.forms('xạo','UNKNOWN',maps)

    def test_collisions_hold_only_new_affected_mappings(self):
        byid={r['mapping_id']:r for r in self.a['technical_inventory']}
        for c in self.a['new_collision_audit']:
            self.assertEqual(byid[c['mapping_id']]['status'],policy.HOLD)
            self.assertTrue(c['action'].startswith('HOLD_NEW_MAPPING_ONLY'))
        # Negative control: fabricated operators cannot bypass independent gates.
        a=copy.deepcopy(self.a);t=next(t for t in a['targets'] if t['canonical']=='xạo')
        with patch.object(policy,'forms',return_value=['x.ạo']):
            rows,_=policy.screen(a,load_obfuscation_leet_config().symbol_mappings)
        r=[r for r in rows if r['canonical']=='xạo' and r['variant']=='x.ạo'];self.assertTrue(r)
        self.assertTrue(all(x['status']==policy.DISABLED for x in r))

    def test_v4_runtime_full_field_parity_including_negative_context(self):
        from src.eligibility.obf53_prerelease import CANDIDATE_COLUMNS,EXTRA_COLUMNS
        from src.eligibility.obf53_prerelease import load_obf53_resource
        _,old,_,_=load_obf53_resource()
        negative=next(r for r in old['OBF18_contextual_decisions'] if r['occurrence_id']=='OCC267')
        frame=pd.DataFrame([dict(source_id='LEGACY',canonical_draft='chó chửi cướp đâm đấm',label=2),
            dict(source_id=negative['source_id'],canonical_draft=negative['final_canonical'],label=int(negative['label']))])
        a=detect_obf53_candidates(frame).reset_index(drop=True)
        b=impl.detect_candidates(frame);b=b[b.config_version.eq('v4')][CANDIDATE_COLUMNS+EXTRA_COLUMNS].reset_index(drop=True)
        pd.testing.assert_frame_equal(a,b,check_dtype=False)

    def test_lifecycle_remains_candidate_and_no_default_activation(self):
        for key in ['release_authorized','default_runtime_authorized','human_contextual_approved','official_benchmark_eligible']:
            self.assertIs(self.prov[key],False)
        self.assertEqual(self.prov['complete_historical_certification'],'PIN_BLOCKED')

    def test_config_tamper_duplicate_keys_order_and_scope_fail_closed(self):
        variants=[]
        c=copy.deepcopy(self.cfg);c['approved_targets'].reverse();variants.append(yaml.safe_dump(c,allow_unicode=True))
        c=copy.deepcopy(self.cfg);c['status']='released';variants.append(yaml.safe_dump(c,allow_unicode=True))
        variants.append((ROOT/'configs/perturbations/obfuscation_targets_v5_candidate.yaml').read_text('utf8')+'\nversion: v5\n')
        for body in variants:
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/'v5.yaml';p.write_text(body,encoding='utf8')
                with self.assertRaises(ValueError):impl.load_resource(p)

    def test_authority_byte_hash_and_semantic_seal_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);p=root/impl.AUTHORITY_PATH;p.parent.mkdir(parents=True)
            changed=copy.deepcopy(self.a);changed['release_authorized']=True
            body=json.dumps(changed,ensure_ascii=False).encode();p.write_bytes(body)
            with patch.object(impl,'REPO_ROOT',root):
                with self.assertRaisesRegex(ValueError,'authority SHA'):impl.load_resource()
                with patch.object(impl,'AUTHORITY_SHA256',hashlib.sha256(body).hexdigest()):
                    with self.assertRaisesRegex(ValueError,'semantic seal'):impl.load_resource()

    def test_dependency_confined_and_missing_or_changed_bytes_fail_closed(self):
        with self.assertRaises(ValueError):impl._file('../outside')
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);p=root/impl.AUTHORITY_PATH;p.parent.mkdir(parents=True);shutil.copyfile(ROOT/impl.AUTHORITY_PATH,p)
            with patch.object(impl,'REPO_ROOT',root):
                with self.assertRaisesRegex(ValueError,'Missing/outside'):impl.load_resource()

    def test_invalid_duplicate_sources_and_empty_no_outputs(self):
        frame=pd.DataFrame([dict(source_id='x',canonical_draft='xạo',label=0)]*2)
        with self.assertRaises(ValueError):impl.detect_candidates(frame)
        with self.assertRaises(ValueError):self.detect('xạo',label=True)
        self.assertTrue(self.detect('').empty)

    def test_cli_requires_optin_and_produces_candidate_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td);source=td/'input.csv';output=td/'out.csv'
            pd.DataFrame([dict(source_id='x',canonical_draft='xạo mất dạy buồi',label=0)]).to_csv(source,index=False)
            base=[sys.executable,'-B',str(ROOT/'scripts/run_obf_post_lexical_candidate.py'),'--input',str(source),'--output',str(output)]
            env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',GIT_OPTIONAL_LOCKS='0')
            p=subprocess.run(base,cwd=ROOT,env=env,capture_output=True,text=True);self.assertNotEqual(p.returncode,0);self.assertFalse(output.exists())
            p=subprocess.run(base+['--mode','obf_post_lexical_v5_candidate'],cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            receipt=json.loads(output.with_suffix('.csv.candidate_receipt.json').read_text('utf8'))
            self.assertFalse(receipt['release_authorized'] or receipt['Stage_H_I_J'] or receipt['Part1_builder'])


if __name__=='__main__':unittest.main()

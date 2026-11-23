"""Candidate-only OBF35 guards, from immutable pre-integration audit oracles."""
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
from src.eligibility import obf35_candidate as impl
from src.eligibility.candidate_utils import CANDIDATE_COLUMNS
from src.eligibility.obfuscation_detector import load_obfuscation_target_config
from src.perturbations.obfuscation import separator_variants, leet_variants, mask_variants_refined

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'tests/fixtures/obf35_candidate_v3_oracles.json'
FIX_SHA='081a5cff080928915a940cbb0d077e12657a3179b9b37ca1a59f96e08a84c20a'


class OBF35CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert hashlib.sha256(FIX.read_bytes()).hexdigest()==FIX_SHA
        cls.oracle=json.loads(FIX.read_text('utf-8'))
        cls.cfg,cls.auth,cls.prov=impl.load_obf35_resource(mask_policy='m9e_refined')
        cls.screen=impl.screen_obf35_variants(mask_policy='m9e_refined')
        cls.assess={(r['proposal_id'],r['subtype']):r for r in cls.oracle['assessments']}

    def detect(self,text,**kwargs):
        return impl.detect_obf35_candidates(pd.DataFrame([dict(source_id='OBF35_TEST',canonical_draft=text,label=0)]),
                                            mask_policy='m9e_refined',**kwargs)

    def mutated(self,change=None,cfgchange=None,raw=None,missing=False,dependency=False):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);authority=copy.deepcopy(self.auth);cfg=copy.deepcopy(self.cfg)
            for relative in authority['operator_binding']['files_sha256']:
                dest=root/relative;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,dest)
            if change:change(authority)
            path=root/impl.AUTHORITY_PATH;path.parent.mkdir(parents=True,exist_ok=True)
            body=raw if raw is not None else (json.dumps(authority,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
            if not missing:path.write_bytes(body)
            cfg['authority_manifest']['sha256']=hashlib.sha256(body).hexdigest()
            if cfgchange:cfgchange(cfg)
            if dependency:(root/'src/perturbations/obfuscation.py').write_bytes(b'changed')
            yp=root/'candidate.yaml';yp.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
            with patch.object(impl,'REPO_ROOT',root):
                return impl.load_obf35_resource(yp,mask_policy='m9e_refined')

    def test_load_exact35_and_no_new_targets(self):
        self.assertEqual([(r['proposal_id'],r['canonical_target']) for r in self.auth['lexical_records']],
                         [(r['proposal_id'],r['canonical_target']) for r in self.oracle['lexical']])
        self.assertEqual(len(self.cfg['approved_targets']),35)
        self.assertEqual((self.cfg['version'],self.cfg['status']),('v3','candidate'))
        self.assertFalse(self.prov['release_authorized'])

    def test_original_lexical_and_firstpass_reasons_verbatim(self):
        byid={r['proposal_id']:r for r in self.auth['lexical_records']}
        for r in self.oracle['lexical']:
            for who in ['Giang','Tin']:
                self.assertEqual(hashlib.sha256(byid[r['proposal_id']][who+'_reason_verbatim'].encode()).hexdigest(),r[who+'_reason_sha256'])
        for r in self.auth['subtype_assessments']:
            expected=self.assess[r['proposal_id'],r['subtype']]
            self.assertEqual(r['human_subtype_assessment'],expected['decision'])
            self.assertEqual(hashlib.sha256(r['human_subtype_reason'].encode()).hexdigest(),expected['reason_sha256'])

    def test_105_structural_and_315_Unicode_case_oracles(self):
        maps={'a':['4'],'e':['3'],'i':['1','!'],'o':['0'],'s':['5'],'t':['7']}
        for unit in self.oracle['inventory']:
            op=lambda t:separator_variants(t) if unit['subtype']=='OBF_SEP' else leet_variants(t,maps) if unit['subtype']=='OBF_SUB_LEET' else mask_variants_refined(t)
            self.assertEqual(op(unit['canonical_target']),unit['forms'])
            for token,expected in [(unicodedata.normalize('NFD',unit['canonical_target']),unit['forms']),
                                   (unit['canonical_target'].upper(),[s.upper() for s in unit['forms']]),
                                   (unicodedata.normalize('NFD',unit['canonical_target'].upper()),[s.upper() for s in unit['forms']])]:
                with self.subTest(token=token,subtype=unit['subtype']):self.assertEqual(op(token),expected)

    def test_disposition_counts_derived_from_inventory_and_decisions(self):
        expected=sum(len(u['forms']) for u in self.oracle['inventory'])
        actual=self.screen[self.screen.form.notna()]
        self.assertEqual(len(actual),expected)
        self.assertEqual(int(self.screen.before_filter_count.sum()),expected)
        self.assertEqual(len(self.screen[self.screen.disposition=='NOT_APPLICABLE']),sum(not u['forms'] for u in self.oracle['inventory']))
        for row in actual.to_dict('records'):
            self.assertEqual(row['disposition'],'HOLD')
            self.assertTrue(row['hold_reasons'])
        self.assertEqual(len(self.screen[self.screen.disposition=='ACTIVE_CANDIDATE']),sum(not r for r in actual.hold_reasons))

    def test_all_four_collision_surfaces_casefolded_and_traced(self):
        found=self.screen[self.screen.form.isin(self.oracle['collision_surfaces'])]
        self.assertEqual(set(found.form),set(self.oracle['collision_surfaces']))
        self.assertEqual(len(found),8)
        for row in found.to_dict('records'):
            self.assertEqual(row['disposition'],'HOLD')
            self.assertIn('HOLD_EXACT_COLLISION',row['hold_reasons'])
            self.assertTrue(impl.collision_held(row['form'].upper(),self.oracle['collision_surfaces']))

    def test_noncolliding_alternatives_retained_without_blanket_target_exclusion(self):
        for token,surface in [('hèn','hè*'),('hỗn','hỗ*'),('đâm','đâ*'),('đấm','đấ*'),('đạp','đạ*'),('đớp','đớ*')]:
            row=self.screen[(self.screen.canonical_target==token)&(self.screen.form==surface)].iloc[0]
            self.assertNotIn('HOLD_EXACT_COLLISION',row.hold_reasons)
            self.assertIn(token,self.cfg['approved_targets'])
            self.assertEqual(row.structural_status,'TECH_PASS')
            self.assertTrue(len(self.detect(token)))

    def test_uncertain_never_auto_promoted(self):
        rows=self.screen[self.screen.original_Tin_decision=='UNCERTAIN']
        self.assertTrue(len(rows))
        self.assertTrue(all('HOLD_TIN_UNCERTAIN' in r for r in rows.hold_reasons))

    def test_not_suitable_subtype_disabled_without_runtime_operator(self):
        with patch.object(impl,'_forms',wraps=impl._forms) as op:
            result=self.detect('hỗn')
        self.assertNotIn('OBF_SUB_LEET',[c.args[1] for c in op.call_args_list])
        row=result[result.subtype=='OBF_SUB_LEET'].iloc[0]
        self.assertEqual(json.loads(row.candidate_variants),[])
        details=json.loads(row.review_note)['variant_dispositions']
        self.assertTrue(all(not r['mechanical_generation_enabled'] and not r['candidate_active']
                            and r['subtype_activation_status']=='DISABLED_NOT_SUITABLE'
                            and r['surface'] is None for r in details))

    def test_nonapplicable_never_generates(self):
        with patch.object(impl,'_forms',wraps=impl._forms) as op:
            result=self.detect('bú xử')
        self.assertEqual({c.args[1] for c in op.call_args_list},{'OBF_SEP'})
        self.assertEqual(set(result.subtype),{'OBF_SEP'})

    def test_suitable_restrictions_fail_closed_not_discarded(self):
        rows=self.screen[self.screen.original_Tin_decision=='SUITABLE_WITH_RESTRICTIONS']
        self.assertTrue(all('HOLD_UNENFORCEABLE_CONTEXT_RESTRICTIONS' in r for r in rows.hold_reasons))
        for row in rows.to_dict('records'):self.assertTrue(row['original_Tin_reason_verbatim'])

    def test_observed_forms_not_promoted(self):
        self.assertTrue(self.detect('CH!CH n*ng bi.ến đ.ấ.m').empty)
        self.assertEqual(len(self.auth['observed_records']),17)
        self.assertEqual(len(self.auth['historical_AI_changes']),18)
        self.assertTrue(all(not r['new_Tin_confirmation_verified'] for r in self.auth['historical_AI_changes']))

    def test_schema_boundaries_special_tokens_and_shared_position(self):
        text='hèn @hèn #hèn https://x/hèn <URL> xhèn hèn2 hèn_ (hèn)!'
        out=self.detect(text)
        self.assertEqual(list(out),CANDIDATE_COLUMNS)
        self.assertEqual(set(out.start_char),{0,text.index('(hèn)')+1})
        self.assertEqual(out.groupby(['start_char','end_char']).position_id.nunique().tolist(),[1,1])
        self.assertTrue(all(out.eligibility_status=='candidate'))
        self.assertTrue(all(out.num_candidate_variants==0))

    def test_NFD_offsets_and_HOLD_outputs(self):
        out=self.detect('a\u0301! đa\u0302m,')
        self.assertTrue(all(out.canonical_text=='á! đâm,'))
        self.assertEqual(set(zip(out.start_char,out.end_char)),{(3,6)})
        for row in out.itertuples():
            note=json.loads(row.review_note)
            self.assertEqual(note['offset_domain'],'NFC_PYTHON_CODEPOINTS_HALF_OPEN')
            self.assertEqual(note['candidate_output_sentences'],[])
            self.assertFalse(note['human_contextual_eligible'])
            self.assertFalse(note['release_authorized'])

    def test_deterministic_and_label_propagation(self):
        frame=pd.DataFrame([dict(source_id=s,canonical_draft='hèn đấm bú',label=label) for s,label in [('A',0),('B','HATE')]])
        a=impl.detect_obf35_candidates(frame,mask_policy='m9e_refined')
        b=impl.detect_obf35_candidates(frame.iloc[::-1],mask_policy='m9e_refined')
        cols=['source_id','start_char','subtype']
        pd.testing.assert_frame_equal(a.sort_values(cols).reset_index(drop=True),b.sort_values(cols).reset_index(drop=True))
        self.assertEqual(set(a[a.source_id=='B'].label),{'HATE'})

    def test_empty_inputs_and_invalid_sources(self):
        for text in [None,'',' ']:self.assertEqual(list(self.detect(text)),CANDIDATE_COLUMNS)
        for patchrow in [{'source_id':''},{'label':3},{'canonical_draft':42}]:
            with self.assertRaises(ValueError):impl.detect_obf35_candidates(pd.DataFrame([dict(source_id='A',label=0,canonical_draft='hèn')|patchrow]),mask_policy='m9e_refined')

    def test_explicit_profile_required(self):
        with self.assertRaises(TypeError):impl.load_obf35_resource()
        for policy in ['historical','future',None]:
            with self.assertRaises(ValueError):impl.load_obf35_resource(mask_policy=policy)

    def test_legacy_loader_rejects_candidate_and_history_loads18(self):
        self.assertEqual(len(load_obfuscation_target_config().approved_targets),18)
        with self.assertRaises(ValueError):load_obfuscation_target_config(impl.DEFAULT_CONFIG)

    def test_wrong_lifecycle_profile_and_scope_refused(self):
        for change in [{'status':'frozen'},{'version':'v2'},{'operator_profile':'historical'},
                       {'resource_id':'OTHER'},{'approved_targets':['hèn']}]:
            with self.subTest(change=change),self.assertRaises(ValueError):self.mutated(cfgchange=lambda c:c.update(change))

    def test_missing_manifest(self):
        with self.assertRaisesRegex(ValueError,'Missing'):self.mutated(missing=True)

    def test_hash_before_parse(self):
        with self.assertRaisesRegex(ValueError,'SHA mismatch'):
            self.mutated(raw=b'not json',cfgchange=lambda c:c['authority_manifest'].update(sha256='0'*64))

    def test_duplicate_JSON_and_nonstandard_constants(self):
        for raw in [b'{"key":1,"key":2}',b'{"x":NaN}']:
            with self.assertRaises(ValueError):self.mutated(raw=raw)

    def test_YAML_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'duplicate.yaml';p.write_text(yaml.safe_dump(self.cfg)+'\nstatus: candidate\n',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Duplicate'):impl.load_obf35_resource(p,mask_policy='m9e_refined')

    def test_coordinated_scope_restriction_and_guard_tampering(self):
        mutations=[lambda a:a['lexical_records'].pop(),lambda a:a['subtype_assessments'][0].update(human_subtype_assessment='APPROVE'),
                   lambda a:a['subtype_assessments'][0].update(human_subtype_reason='unrestricted'),
                   lambda a:a['guard_policy'].update(collision_surfaces=[]),
                   lambda a:a.update(release_authorized=True),lambda a:a['historical_AI_changes'][0].update(new_Tin_confirmation_verified=True),
                   lambda a:a['observed_records'].pop()]
        for change in mutations:
            with self.assertRaisesRegex(ValueError,'seal mismatch'):self.mutated(change=change)

    def test_dependency_byte_change_refused(self):
        with self.assertRaisesRegex(ValueError,'dependency pin mismatch'):self.mutated(dependency=True)

    def test_unsafe_paths_refused(self):
        for name in ['../outside.json','C:/outside.json','/outside.json',r'\\server\outside.json','./'+impl.AUTHORITY_PATH]:
            with self.assertRaisesRegex(ValueError,'Unsafe'):self.mutated(cfgchange=lambda c:c['authority_manifest'].update(path=name))

    def test_real_symlink_or_junction_escape_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'repo';outside=Path(tmp)/'outside';outside.mkdir()
            (outside/'obf35_candidate_authority_v3.json').write_text(json.dumps(self.auth),encoding='utf-8')
            link=root/'data/manifests/g2';link.parent.mkdir(parents=True)
            try:os.symlink(outside,link,target_is_directory=True)
            except OSError:
                if os.name!='nt':raise
                proc=subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',
                    'New-Item -ItemType Junction -Path $env:OBF35_LINK -Target $env:OBF35_OUT | Out-Null'],
                    env=dict(os.environ,OBF35_LINK=str(link),OBF35_OUT=str(outside)),capture_output=True)
                self.assertEqual(proc.returncode,0,proc.stderr)
            yp=root/'candidate.yaml';yp.write_text(yaml.safe_dump(self.cfg,allow_unicode=True),encoding='utf-8')
            with patch.object(impl,'REPO_ROOT',root),self.assertRaisesRegex(ValueError,'outside-scope'):
                impl.load_obf35_resource(yp,mask_policy='m9e_refined')

    def test_in_memory_operator_drift_refused(self):
        with patch.object(impl,'_forms',return_value=['unauthorized']),self.assertRaisesRegex(ValueError,'drift'):
            self.detect('hèn')

    def test_CLI_actual_resource_receipt_and_fail_closed_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inp=root/'input.csv';out=root/'out.csv';counts=root/'counts.csv'
            pd.DataFrame([dict(source_id='0001',canonical_draft='hèn đâm bú',label=0)]).to_csv(inp,index=False)
            base=[sys.executable,'-B','-X','utf8',str(ROOT/'scripts/05_run_eligibility.py'),'--input',str(inp),'--output',str(out),'--counts-output',str(counts),'--detectors','obfuscation','--obfuscation-mode','v3_candidate']
            bad=subprocess.run(base,cwd=ROOT,capture_output=True);self.assertNotEqual(bad.returncode,0);self.assertFalse(out.exists())
            good=subprocess.run(base+['--obfuscation-mask-policy','m9e_refined'],cwd=ROOT,capture_output=True)
            self.assertEqual(good.returncode,0,good.stderr)
            frame=pd.read_csv(out,dtype={'source_id':str});self.assertEqual(list(frame),CANDIDATE_COLUMNS)
            self.assertTrue(len(frame));self.assertEqual(set(frame.source_id),{'0001'});self.assertTrue(all(frame.num_candidate_variants==0))
            receipt=json.loads(out.with_suffix('.csv.obf35_receipt.json').read_text('utf-8'))
            self.assertEqual(receipt['resource_sha256'],hashlib.sha256(impl.DEFAULT_CONFIG.read_bytes()).hexdigest())
            self.assertEqual(receipt['mask_policy'],'m9e_refined');self.assertFalse(receipt['release_authorized'])
            for p,h in receipt['outputs'].items():self.assertEqual(hashlib.sha256(Path(p).read_bytes()).hexdigest(),h)


if __name__=='__main__':unittest.main()

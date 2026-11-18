"""Independent READY35 literals and candidate-only mechanics, without corpora."""
import ast
import copy
import csv
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata as U
import unittest
from unittest.mock import patch

import pandas as pd
import yaml

from src.eligibility import mapping_detector as impl
from src.eligibility.candidate_utils import CANDIDATE_COLUMNS
from src.analysis.tc_abb_candidate_coverage import (
    audit_profile, serialize_previews, summarize, validate_readback,
)

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT/'tests/fixtures/tc_abb_ready35'
with (FIX/'ready35_oracles.csv').open(encoding='utf-8-sig', newline='') as stream:
    ORACLES = list(csv.DictReader(stream))
ORACLE_SHA = '1e9eb08b42fcdd02c4f700f780c6d5d5dcd6de6ace14e8fa36989d70d50f968c'


def load_profile(base):
    return [r for ph in ['teencode', 'abbreviation'] for r in impl.load_mapping_rules(base/f'{ph}.yaml')]


def frame(text, sid='SYN_READY35', label=0):
    return pd.DataFrame([dict(source_id=sid,canonical_draft=text,label=label)])


class Ready35CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v3 = load_profile(FIX/'baseline_v3')
        cls.v4 = load_profile(ROOT/'configs/perturbations')
        cls.a3 = json.loads((ROOT/impl.CANDIDATE_PROFILES[('v3','candidate')]['path']).read_text('utf-8'))
        cls.a4 = json.loads((ROOT/impl.AUTHORITY_MANIFEST_PATH).read_text('utf-8'))

    def detect(self, text, rules=None, sid='SYN_READY35', label=0):
        return impl.detect_mapping_candidates(frame(text,sid,label), self.v4 if rules is None else rules)

    def pair(self, text, mapping_id):
        found = [(r,json.loads(r['review_note']),p)
                 for r in self.detect(text).to_dict('records')
                 for p in json.loads(r['review_note'])['lexical_identities'] if p['mapping_id']==mapping_id]
        self.assertEqual(len(found),1,(mapping_id,text))
        return found[0]

    def test_independent_oracle_pin_and_exact_delta_order(self):
        self.assertEqual(hashlib.sha256((FIX/'ready35_oracles.csv').read_bytes()).hexdigest(),ORACLE_SHA)
        self.assertEqual(len(ORACLES),35)
        for ph, count in [('teencode',32),('abbreviation',135)]:
            old,new = self.a3['resources'][ph],self.a4['resources'][ph]
            self.assertEqual(new['identities'][:len(old['identities'])],old['identities'])
            self.assertEqual(len(new['identities']),count)
            for key in ['case_decisions','holds','historical_excluded_mapping_ids','blocked_wave2_ids','blocked_wave2_dispositions']:
                self.assertEqual(old[key],new[key])
        self.assertEqual(self.a3['resources']['teencode'],self.a4['resources']['teencode'])
        new=self.a4['resources']['abbreviation']['identities'][100:]
        self.assertEqual([(p['mapping_id'],p['canonical'],p['variant']) for p in new],
                         [(r['mapping_id'],r['canonical_target'],r['noisy_variant']) for r in ORACLES])
        for p,r in zip(new,ORACLES):
            self.assertEqual(p['proposal_snapshot_before_authorization'],r)
            self.assertEqual(json.loads(p['contextual_restriction_exact']),{
                'source_restrictions_exact':r['original_contextual_restrictions_exact'],
                'giang_restrictions_exact':r['Giang_restrictions_exact'],'tin_restrictions_exact':r['Tin_restrictions_exact']})
            self.assertEqual(p['case_authority'],'EXACT_REVIEWED_BASE_ONLY')
            self.assertFalse(p['release_authorized'])
        for ph,pin in [('teencode','0e335fa1f98ee994c027932e036d44e5a6fe30cd8bc8880e08600aad20f60a3a'),
                       ('abbreviation','c181b5d78d17ddadb6b708ccba5fd10789fcce77af883508300d3fbe81f3660a')]:
            self.assertEqual(hashlib.sha256((FIX/'baseline_v3'/f'{ph}.yaml').read_bytes()).hexdigest(),pin)
        self.assertEqual(len({p['mapping_id'] for r in self.a4['resources'].values() for p in r['identities']}),167)
        self.assertEqual(sum(len(r['case_decisions']) for r in self.a4['resources'].values()),21)
        self.assertEqual(sum(len(r['holds']) for r in self.a4['resources'].values()),5)
        history=json.loads((ROOT/'tests/fixtures/tc_abb_wave2/historical_authority.json').read_text('utf-8'))
        excluded=history['exclusions']; self.assertEqual(len(excluded),83)
        included={p['mapping_id'] for r in self.a4['resources'].values() for p in r['identities']}
        self.assertTrue(included.isdisjoint(p['mapping_id'] for p in excluded))
        pairs={(p['canonical'].casefold(),p['variant'].casefold()) for p in excluded if p['variant']}
        self.assertEqual(len([p for p in excluded if p['variant']]),49)
        self.assertTrue(all((p['canonical'].casefold(),p['variant'].casefold()) not in pairs for p in new))
        for ph,groups in [('teencode',16),('abbreviation',96)]:
            c=yaml.safe_load((ROOT/f'configs/perturbations/{ph}.yaml').read_text('utf-8'))
            b=yaml.safe_load((FIX/f'baseline_v3/{ph}.yaml').read_text('utf-8'))
            self.assertEqual(len(c['mappings']),groups)
            self.assertEqual(list(c['mappings'])[:len(b['mappings'])],list(b['mappings']))
            for target,variants in b['mappings'].items():
                self.assertEqual(c['mappings'][target][:len(variants)],variants)

    def test_all_old132_identity_behaviors_case_spacing_and_holds(self):
        old_ids={p['mapping_id'] for resource in self.a3['resources'].values() for p in resource['identities']}
        def projected(text,rules,sid='SYN_PARITY',label=0):
            result=[]
            for row in impl.detect_mapping_candidates(frame(text,sid,label),rules).to_dict('records'):
                note=json.loads(row['review_note'])
                old=[p for p in note['lexical_identities'] if p['mapping_id'] in old_ids]
                if old:
                    result.append((row['position_id'],row['start_char'],row['end_char'],row['canonical_unit'],
                                   note['input_start_char'],note['input_end_char'],note['human_hold_reference'],old))
            return result
        for resource in self.a3['resources'].values():
            for p in resource['identities']:
                for text in [p['canonical'],p['canonical'].upper(),p['canonical'].capitalize(),p['canonical'].replace(' ','  ')]:
                    with self.subTest(id=p['mapping_id'],text=text):
                        self.assertEqual(projected(text,self.v3),projected(text,self.v4))
        with (ROOT/'tests/fixtures/tc_abb_wave2/historical_five_holds.csv').open(encoding='utf-8-sig',newline='') as f:
            holds=list(csv.DictReader(f))
        for h in holds:
            text=h.get('canonical_text',h.get('text',''))
            # Fixture text column is defined by the frozen independent HOLD oracle.
            text=h['canonical_draft'] if 'canonical_draft' in h else text
            label=int(h['label'])
            self.assertEqual(projected(text,self.v3,h['source_id'],label),projected(text,self.v4,h['source_id'],label))
            for update in [dict(canonical_draft=text+'!'),dict(label=(label+1)%3)]:
                row=dict(source_id=h['source_id'],canonical_draft=text,label=label)|update
                with self.assertRaises(ValueError):impl.detect_mapping_candidates(pd.DataFrame([row]),self.v4)

    def test_closed_profiles_mixing_future_laundering_and_descriptor_binding(self):
        for rules in [self.v3[:1]+self.v4,self.v4[:1]+self.v3]:
            with self.assertRaisesRegex(ValueError,'Mixed'):self.detect('tôi làm',rules)
        for version,status,remove in [('v5','candidate',False),('v4','frozen',False),('v4','frozen',True),('v3','frozen',True)]:
            cfg=yaml.safe_load((ROOT/'configs/perturbations/abbreviation.yaml').read_text('utf-8'))
            cfg.update(version=version,status=status)
            if remove:cfg.pop('authority_manifest')
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/'bad.yaml';p.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
                with self.assertRaises(ValueError):impl.load_mapping_rules(p)
        cfg=yaml.safe_load((ROOT/'configs/perturbations/abbreviation.yaml').read_text('utf-8'))
        cfg['authority_manifest']['path']=impl.CANDIDATE_PROFILES[('v3','candidate')]['path']
        with self.assertRaisesRegex(ValueError,'authority path'):impl._load_candidate_authority(cfg)
        for bad in [replace(self.v4[0],variants=(self.v4[0].canonical,)),replace(self.v4[0],rule_id='')]:
            with self.assertRaises(ValueError):self.detect('tôi',[bad])

    def test_shared_target_pending_preserves_usable_legacy_surface(self):
        for text,expected in [('mọi người',['mn','mng','mnguoi']),('Mọi người',['Mn']),('MỌI NGƯỜI',['MN']),
                              ('mọi  người',['mn']),('mọi\tngười',['mn'])]:
            r=self.detect(text).query("phenomenon == 'abbreviation'").iloc[0]
            self.assertEqual(json.loads(r.candidate_variants),expected)
            if text!='mọi người':self.assertEqual(r.reason_code,'CANDIDATE_CASE_PENDING')

    def test_boundaries_special_tokens_graphemes_and_all_overlaps(self):
        for text in ['xlàm','làm2','_làm','làm_','làmm','làm\u0301','@học','#video','https://x.test/làm','www.x.test/video']:
            self.assertTrue(self.detect(text).empty,text)
        self.assertFalse(self.detect('(làm),').empty)
        self.assertFalse(any(r.canonical_unit=='người ta' for r in self.detect('người, ta').itertuples()))
        rows=self.detect('người yêu cũ; không biết; người ta')
        for unit in ['người','người yêu','người yêu cũ','không','không biết','người ta']:
            self.assertIn(unit,set(rows.canonical_unit))
        self.assertEqual(len(rows.position_id),rows.position_id.nunique())
        # Existing token policy excludes literal placeholders, without inventing all-angle/email rules.
        self.assertTrue(self.detect('<URL> <USER>').empty)
        self.assertFalse(self.detect('<video>').empty)

    def test_nfd_raw_offsets_and_one_parent_per_serialized_preview(self):
        text=U.normalize('NFD','ễ điện thoại')+'; làm ... làm'
        sources=frame(text); candidates=self.detect(text)
        previews=serialize_previews(sources,candidates,self.v4,'synthetic')
        self.assertEqual(len(candidates[candidates.canonical_unit=='làm']),2)
        self.assertTrue(any(p.variant_surface=='đth' for p in previews.itertuples()))
        for p in previews.itertuples():
            self.assertEqual(p.generated_variant_sentence,text[:p.input_start_char]+p.variant_surface+text[p.input_end_char:])
            self.assertEqual(p.matched_original_surface,text[p.input_start_char:p.input_end_char])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'ledger.csv';previews.to_csv(p,index=False,lineterminator='\n')
            validate_readback(p,previews,sources)
            first=p.read_bytes();previews.to_csv(p,index=False,lineterminator='\n');self.assertEqual(first,p.read_bytes())

    def test_serialization_provenance_partial_pending_counts_and_fail_closed(self):
        sources=pd.DataFrame([dict(source_id='S1',canonical_draft='Mọi người làm',label=0),
                              dict(source_id='S2',canonical_draft='',label=2)])
        candidates=impl.detect_mapping_candidates(sources,self.v4)
        previews=serialize_previews(sources,candidates,self.v4,'audit')
        counts=summarize(sources,candidates,previews)
        self.assertEqual(counts['by_label']['ALL']['population'],2)
        self.assertEqual(counts['by_label']['ALL']['phenomena']['abbreviation']['serialized_sources'],1)
        self.assertEqual(counts['non_emission']['partially_pending_with_usable'],1)
        damaged=candidates.copy();note=json.loads(damaged.loc[0,'review_note']);note['derived_sentences']=['BROKEN']
        damaged.loc[0,'review_note']=json.dumps(note)
        with self.assertRaisesRegex(ValueError,'reconstruction'):serialize_previews(sources,damaged,self.v4,'audit')
        # Duplicate provenance is preserved when distinct identities admit one surface.
        modified=candidates.copy();note=json.loads(modified.loc[0,'review_note'])
        existing=next(p for p in note['lexical_identities'] if p['surface'] is not None)
        note['lexical_identities'].append(dict(existing,mapping_id='SYN_SECOND_ID'))
        modified.loc[0,'review_note']=json.dumps(note)
        output=serialize_previews(sources,modified,self.v4,'audit')
        self.assertEqual(len(output),len(previews));self.assertIn('SYN_SECOND_ID',output.iloc[0].mapping_ids_json)
        with tempfile.TemporaryDirectory() as tmp:
            with patch('src.analysis.tc_abb_candidate_coverage.validate_readback',side_effect=ValueError('SYN_FAILURE')):
                with self.assertRaisesRegex(ValueError,'SYN_FAILURE'):
                    audit_profile(sources,[ROOT/f'configs/perturbations/{ph}.yaml' for ph in ['teencode','abbreviation']],
                                  'synthetic',Path(tmp)/'failed')
            self.assertFalse((Path(tmp)/'failed/receipt.json').exists())

    def test_current_seven_detector_cli_and_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);frame('tôi mọi người làm không đẹp ngu chia tay').to_csv(p/'in.csv',index=False)
            cmd=[sys.executable,'-B','-X','utf8',str(ROOT/'scripts/05_run_eligibility.py'),'--input',str(p/'in.csv'),
                 '--output',str(p/'out.csv'),'--counts-output',str(p/'counts.csv'),'--detectors','teencode','abbreviation',
                 'missing_diacritics','keyboard','elongation','obfuscation','spacing']
            proc=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
            self.assertEqual(proc.returncode,0,proc.stderr)
            output=pd.read_csv(p/'out.csv',keep_default_na=False)
            self.assertEqual(list(output),CANDIDATE_COLUMNS);self.assertEqual(output.phenomenon.nunique(),7)
            self.assertEqual(set(output[output.phenomenon.isin(['teencode','abbreviation'])].config_version),{'v4'})
            receipt=json.loads((p/'out.csv.tc_abb_receipt.json').read_text('utf-8'))
            self.assertEqual(sorted(r['mapping_count'] for r in receipt['resource_pins']),[32,135])
            self.assertFalse(receipt['official_benchmark_authorized'])


def mapping_test(oracle):
    def test(self):
        text='('+oracle['canonical_target']+'),'
        row,note,pair=self.pair(text,oracle['mapping_id'])
        self.assertEqual((row['start_char'],row['end_char']),(1,1+len(oracle['canonical_target'])))
        self.assertEqual(pair['surface'],oracle['noisy_variant'])
        self.assertEqual(pair['contextual_restriction_exact'],next(
            p['contextual_restriction_exact'] for p in self.a4['resources']['abbreviation']['identities'] if p['mapping_id']==oracle['mapping_id']))
        self.assertIn('('+oracle['noisy_variant']+'),',note['derived_sentences'])
        self.assertFalse(note['human_contextual_eligible']);self.assertFalse(note['release_authorized'])
    return test


def forbidden_case_test(oracle):
    def test(self):
        canonical=oracle['canonical_target']
        for source in [canonical.capitalize(),canonical.upper(),canonical.title(),canonical[:-1]+canonical[-1].upper()]:
            row,note,pair=self.pair(source,oracle['mapping_id'])
            self.assertIsNone(pair['surface'])
            self.assertIn(oracle['mapping_id'],note['pending_mapping_ids'])
            self.assertNotIn(oracle['noisy_variant'].upper(),json.loads(row['candidate_variants']))
    return test


for oracle in ORACLES:
    setattr(Ready35CandidateTests,'test_R35_MAP_'+oracle['mapping_id'],mapping_test(oracle))
    setattr(Ready35CandidateTests,'test_R35_CASE_'+oracle['mapping_id'],forbidden_case_test(oracle))


if __name__=='__main__':unittest.main()

"""Controlled technical fixtures only. No Draft6680 audit or Human decisions."""
import copy
import csv
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unicodedata as U
from unittest.mock import patch

import pandas as pd
import pytest
import yaml

from src.eligibility import mapping_detector as impl
from src.eligibility.tc_abb_release import adapt_reviewed_case

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT/'tests/fixtures/tc_abb_consolidated147'
ORACLE_SHA = 'f40bda2f0d8df1c2c2c289162afdadef4fe005da2662955da06576f5c9f2f24c'
ORACLE = json.loads((FIX/'oracles.json').read_text(encoding='utf-8'))
ORACLES = ORACLE['mappings']
IDS = [o['mapping_id'] for o in ORACLES]
WATER = 'BL355_fb2b7d334095'
SOCIAL = 'BL355_9d7459c9620f'
METRE = 'BL355_f12b39da6e6b'
VND = 'BL355_df01894849f5'


def load(version):
    base = ROOT/'configs/perturbations' if version == 'v5' else FIX/'baseline_v4'
    return [r for ph in ['teencode', 'abbreviation'] for r in impl.load_mapping_rules(
        base/(f'{ph}_v5_candidate.yaml' if version == 'v5' else f'{ph}.yaml'))]


@pytest.fixture(scope='module')
def profiles():
    return {v: load(v) for v in ['v4', 'v5']}


@pytest.fixture(scope='module')
def candidate_config(profiles):
    return impl._candidate_config(next(r for r in profiles['v5'] if r.phenomenon == 'abbreviation').candidate_config_json)


def detect(text, rules, sid='SYN_C147', label=0):
    return impl.detect_mapping_candidates(pd.DataFrame([
        dict(source_id=sid, canonical_draft=text, label=label)]), rules)


def pairs(frame, mid):
    return [(r, json.loads(r['review_note']), p) for r in frame.to_dict('records')
            for p in json.loads(r['review_note'])['lexical_identities'] if p['mapping_id'] == mid]


def amount(o):
    return '10 ' if o['mapping_id'] == METRE else '8100 tỷ ' if o['mapping_id'] == VND else ''


@pytest.fixture(scope='module')
def mechanical(profiles):
    # One short, explicitly synthetic source per mapping/mode, not corpus coverage.
    result = {}
    for mode in ['base', 'NFD', 'upper', 'initial', 'mixed', 'spaces', 'inside_left', 'inside_right', 'special', 'repeat']:
        sources = []
        for i, o in enumerate(ORACLES):
            c = o['canonical']
            text = amount(o)+c
            if mode == 'NFD': text = U.normalize('NFD', 'ễ '+text)
            if mode == 'upper': text = amount(o)+c.upper()
            if mode == 'initial': text = amount(o)+c.capitalize()
            if mode == 'mixed': text = amount(o)+c[:1]+c[1:2].upper()+c[2:]
            if mode == 'spaces': text = amount(o)+c.replace(' ', '  ')
            if mode == 'inside_left': text = amount(o)+'x'+c
            if mode == 'inside_right': text = amount(o)+c+'x'
            if mode == 'special': text = amount(o)+'@'+c
            if mode == 'repeat': text = text+' ; '+text
            sources.append(dict(source_id='SYN_C147_'+o['mapping_id'], canonical_draft=text, label=i % 3))
        frame = pd.DataFrame(sources)
        found = impl.detect_mapping_candidates(frame, profiles['v5'])
        result[mode] = (frame.set_index('source_id').to_dict('index'),
                        {sid: g for sid, g in found.groupby('source_id', sort=False)})
    return result


@pytest.mark.parametrize('o', ORACLES, ids=IDS)
def test_admission_exact_final_row(o, candidate_config):
    p = next(p for p in candidate_config['candidate_scope']['identities'] if p['mapping_id'] == o['mapping_id'])
    assert (p['canonical'], p['variant'], p['phenomenon']) == (o['canonical'], o['variant'], 'abbreviation')
    assert p['Final_authority_row_exact'] == o['approved_row_exact']
    assert p['original_preflight_audit_exact'] == o['audit_row_exact']
    assert p['original_preflight_disposition'] == 'HOLD_GUARD_REQUIRED'
    assert p['Final_authority_row_exact']['final_decision'] == 'APPROVE'
    expected = {k:o['triage_row_exact'][key] for k,key in [
        ('source_restrictions_exact','original_contextual_restrictions'),
        ('giang_restrictions_exact','giang_restrictions'), ('tin_restrictions_exact','tin_restrictions')]}
    assert json.loads(p['contextual_restriction_exact']) == expected
    assert p['evidence_provenance']['C5_view'] == o['triage_row_exact']['C5_view']
    assert p['contextual_risk_flags']['annotated_same_noisy_surface_expansions_json'] == o['triage_row_exact']['annotated_same_noisy_surface_expansions_json']
    assert p['human_review_status'] == 'NOT_YET_CONTEXTUALLY_VALIDATED'
    assert p['release_authorized'] is False


@pytest.mark.parametrize('mode', ['base','NFD','upper','initial','mixed','spaces','inside_left','inside_right','special','repeat'])
@pytest.mark.parametrize('o', ORACLES, ids=IDS)
def test_per_identity_mechanical_contract(o, mode, mechanical):
    sources, frames = mechanical[mode]; sid='SYN_C147_'+o['mapping_id']
    source=sources[sid]; raw=source['canonical_draft']
    found=pairs(frames[sid],o['mapping_id']) if sid in frames else []
    if mode in ['inside_left','inside_right','special']:
        assert not found
        return
    assert len(found) == (2 if mode=='repeat' else 1)
    for row,note,p in found:
        if mode in ['base','NFD','repeat'] or (mode=='spaces' and ' ' not in o['canonical']): expected=o['variant']
        elif o['mapping_id']==WATER and mode in ['upper','initial']: expected='NC' if mode=='upper' else 'Nc'
        else: expected=None
        assert p['surface']==expected
        assert p['human_review_status']=='NOT_YET_CONTEXTUALLY_VALIDATED'
        assert p['case_policy']==('GIANG_C147_WATER_DEFAULT_ADAPT_V1' if o['mapping_id']==WATER else 'EXACT_REVIEWED_BASE_ONLY')
        assert p['evidence_provenance']['primary_reference']==json.loads(o['approved_row_exact']['primary_evidence_reference'])
        assert row['eligibility_status']=='candidate'
        assert row['label']==source['label']
        assert note['human_contextual_eligible'] is False and note['release_authorized'] is False
        start,end=note['input_start_char'],note['input_end_char']
        assert U.normalize('NFC',raw[start:end])==row['canonical_unit']
        variants=json.loads(row['candidate_variants'])
        assert len(variants)==len(set(variants))==row['num_candidate_variants']
        assert note['derived_sentences']==[raw[:start]+v+raw[end:] for v in variants]
        if expected is not None: assert raw[:start]+expected+raw[end:] in note['derived_sentences']


def test_scope_oracle_counts_v4_bytes_and_case_authority():
    assert hashlib.sha256((FIX/'oracles.json').read_bytes()).hexdigest()==ORACLE_SHA
    a4=json.loads((ROOT/'data/manifests/g2/tc_abb_candidate_authority_v4.json').read_text())
    a5=json.loads((ROOT/'data/manifests/g2/tc_abb_candidate_authority_v5.json').read_text())
    assert len(IDS)==len(set(IDS))==147
    for ph,n in [('teencode',32),('abbreviation',282)]:
        old,new=a4['resources'][ph],a5['resources'][ph]
        assert len(new['identities'])==n
        assert new['identities'][:len(old['identities'])]==old['identities']
        for k in ['case_decisions','holds','historical_excluded_mapping_ids','blocked_wave2_ids','blocked_wave2_dispositions']:
            assert new[k]==old[k]
    added=a5['resources']['abbreviation']['identities'][135:]
    assert [(p['mapping_id'],p['canonical'],p['variant']) for p in added]==[(o['mapping_id'],o['canonical'],o['variant']) for o in ORACLES]
    ready=a4['resources']['abbreviation']['identities'][100:]
    assert len(ready)+len(added)==182
    assert len({p['mapping_id'] for res in a5['resources'].values() for p in res['identities']})==314
    assert sum(len(res['case_decisions']) for res in a5['resources'].values())==21
    policy=a5['resources']['abbreviation']['provenance']['consolidated147']['technical_policies']
    assert [p['mapping_id'] for p in policy['scoped_case_decisions']]==[WATER]
    assert policy['scoped_case_decisions'][0]['authority']['not_original_joint21'] is True
    assert policy['new_mapping_ids']==IDS
    assert [p['mapping_id'] for p in policy['numeric_guards']]==[METRE,VND]
    for ph,pin in [('teencode','0691876bb59e29160316e677efd652da8340fda396e15b104d97419c1a047901'),
                   ('abbreviation','3ec3553caac60ea99b2a50b5efbbee744481b1162e04ca3f4bdcb8ac4e6d9c43')]:
        assert hashlib.sha256((ROOT/f'configs/perturbations/{ph}.yaml').read_bytes()).hexdigest()==pin
        assert (FIX/f'baseline_v4/{ph}.yaml').read_bytes()==(ROOT/f'configs/perturbations/{ph}.yaml').read_bytes()
    assert hashlib.sha256((ROOT/'data/manifests/g2/tc_abb_candidate_authority_v4.json').read_bytes()).hexdigest()=='e636df1eb05ceba4707e8add8530944cc3099de9beb53414a7294d0256c75aa7'
    assert a5['resources']['teencode']==a4['resources']['teencode']
    assert len(yaml.safe_load((ROOT/'configs/perturbations/abbreviation_v5_candidate.yaml').read_text())['mappings'])==226


@pytest.mark.parametrize('text,expected',[('nước','nc'),('Nước','Nc'),('NƯỚC','NC'),('nƯớc',None)])
def test_water_scoped_case_and_exact_historical_exclusion(text,expected,profiles):
    row,note,p=pairs(detect(text,profiles['v5']),WATER)[0]
    assert p['surface']==expected
    assert not (row['canonical_unit']=='Nước' and p['surface']=='NC')
    assert p['case_authority']['not_original_joint21'] is True
    assert all(x['mapping_id']!='G2M_UNIT_003309' for x in note['lexical_identities'])


def test_social_historical_case_and_evidence_concern(profiles):
    for text,expected in [('xã hội','xh'),('Xã hội',None),('XÃ HỘI',None),('Xã Hội',None)]:
        _,note,p=pairs(detect(text,profiles['v5']),SOCIAL)[0]
        assert p['surface']==expected
        assert all(x['mapping_id']!='G2M_UNIT_003321' for x in note['lexical_identities'])
    oracle=next(o for o in ORACLES if o['canonical']=='tiếp')
    _,_,p=pairs(detect('tiếp',profiles['v5']),oracle['mapping_id'])[0]
    assert p['surface']=='típ'
    assert p['contextual_risk_flags']['tin_evidence_issue']==oracle['triage_row_exact']['tin_evidence_issue']
    assert 'betting' in json.dumps(oracle,ensure_ascii=False).lower() or 'tip' in json.dumps(oracle,ensure_ascii=False).lower()


NUMERIC=[
    (METRE,'10 mét',True),(METRE,'0 mét',True),(METRE,'100 mét xa',True),
    (METRE,' 0010 mét',True),(METRE,'10 Mét',False),(METRE,'mét',False),
    (METRE,'10.5 mét',False),(METRE,'1e3 mét',False),(METRE,'-10 mét',False),
    (METRE,'+10 mét',False),(METRE,'10,000 mét',False),(METRE,'10  mét',False),
    (METRE,'10\tmét',False),(METRE,'10\nmét',False),(METRE,'１０ mét',False),
    (METRE,'a10 mét',False),(METRE,'http://x/10 mét',False),(METRE,'#10 mét',False),
    (METRE,'10\u00a0mét',False),(METRE,'10. mét',False),
    (VND,'8100 tỷ việt nam đồng',True),(VND,'100 việt nam đồng',True),
    (VND,'0 tỷ việt nam đồng',True),(VND,'\t100 việt nam đồng',True),
    (VND,'việt nam đồng',False),(VND,'8100 tỷ Việt Nam Đồng',False),
    (VND,'8.100 tỷ việt nam đồng',False),(VND,'1e3 việt nam đồng',False),
    (VND,'#ERROR! tỷ việt nam đồng',False),(VND,'-100 việt nam đồng',False),
    (VND,'100  tỷ việt nam đồng',False),(VND,'100 tỷ  việt nam đồng',False),
    (VND,'100 TỶ việt nam đồng',False),(VND,'100 triệu việt nam đồng',False),
    (VND,'http://x/100 tỷ việt nam đồng',False),(VND,'100\ttỷ việt nam đồng',False),
]


@pytest.mark.parametrize('mid,text,allowed',NUMERIC)
def test_numeric_literal_prefix_grammar(mid,text,allowed,profiles):
    row,note,p=pairs(detect(text,profiles['v5']),mid)[0]
    assert p['surface']==(('m' if mid==METRE else 'vnd') if allowed else None)
    if allowed:
        start,end=note['input_start_char'],note['input_end_char']
        assert text[:start]+p['surface']+text[end:] in note['derived_sentences']
    elif p['technical_guard_status']=='BLOCKED_NUMERIC_CONTEXT':
        assert mid in note['technical_guard_blocked_ids']
        assert row['reason_code']=='CANDIDATE_TECHNICAL_GUARD_BLOCKED'


def test_numeric_full_units_and_no_generalization(profiles):
    assert not pairs(detect('10km 10 mày 10 métx',profiles['v5']),METRE)
    assert not pairs(detect('8100 tỷ đồng',profiles['v5']),VND)
    row,_,p=pairs(detect('triệu',profiles['v5']),'BL355_ae5f2f4f235d')[0]
    assert p['surface']=='tr' and p['technical_guard']=='EXISTING_LITERAL_SPAN_GUARDS'
    raw=U.normalize('NFD','ễ 8100 tỷ việt nam đồng!')
    _,note,p=pairs(detect(raw,profiles['v5']),VND)[0]
    assert p['surface']=='vnd'
    assert U.normalize('NFD','ễ 8100 tỷ ')+'vnd!' in note['derived_sentences']


def test_all167_baseline_projection_and21_case_policies(profiles):
    a4=json.loads((ROOT/'data/manifests/g2/tc_abb_candidate_authority_v4.json').read_text())
    old=[p for res in a4['resources'].values() for p in res['identities']];ids={p['mapping_id'] for p in old}
    sources=[]
    for i,p in enumerate(old):
        for j,text in enumerate([p['canonical'],p['canonical'].upper(),p['canonical'].capitalize(),p['canonical'].replace(' ','  '),U.normalize('NFD',p['canonical'])]):
            sources.append(dict(source_id=f'SYN_OLD167_{i}_{j}',canonical_draft=text,label=i%3))
    frame=pd.DataFrame(sources)
    def projection(rules):
        return [(r['source_id'],r['position_id'],r['canonical_unit'],r['start_char'],r['end_char'],
                 n['input_start_char'],n['input_end_char'],n['human_hold_reference'],p)
                for r in impl.detect_mapping_candidates(frame,rules).to_dict('records')
                for n in [json.loads(r['review_note'])] for p in n['lexical_identities'] if p['mapping_id'] in ids]
    assert projection(profiles['v5'])==projection(profiles['v4'])
    cases=a4['resources']['abbreviation']['case_decisions']
    for case in cases:
        p=next(p for p in old if p['mapping_id']==case['mapping_id'])
        for text in [p['canonical'].lower(),p['canonical'].capitalize(),p['canonical'].upper()]:
            _,_,pair=pairs(detect(text,profiles['v5']),p['mapping_id'])[0]
            assert pair['surface']==adapt_reviewed_case(text,p['variant'])


def test_five_occurrence_holds_and_known_source_drift(profiles):
    with (ROOT/'tests/fixtures/tc_abb_wave2/historical_five_holds.csv').open(encoding='utf-8-sig',newline='') as f: holds=list(csv.DictReader(f))
    assert len(holds)==5
    for h in holds:
        text=h['canonical_draft'];label=int(h['label'])
        for r in detect(text,profiles['v5'],h['source_id'],label).to_dict('records'):
            n=json.loads(r['review_note'])
            if n['human_hold_reference']: assert json.loads(r['candidate_variants'])==[]
        for changed_text,changed_label in [(text+'!',label),(text,(label+1)%3)]:
            with pytest.raises(ValueError,match='Known HOLD source'):
                detect(changed_text,profiles['v5'],h['source_id'],changed_label)


def test_overlaps_special_boundaries_and_deterministic_one_position(profiles):
    text='số điện thoại của An 090; điện thoại; căn cước công dân; trung tâm giáo dục thường xuyên'
    first=detect(text,profiles['v5']);second=detect(text,profiles['v5'])
    pd.testing.assert_frame_equal(first,second)
    assert first.position_id.is_unique
    for unit in ['số điện thoại','điện thoại','công','căn cước công dân','trung','thường','trung tâm giáo dục thường xuyên']:
        assert unit in set(first.canonical_unit)
    for r in first.to_dict('records'):
        n=json.loads(r['review_note']);start,end=n['input_start_char'],n['input_end_char']
        assert n['derived_sentences']==[text[:start]+v+text[end:] for v in json.loads(r['candidate_variants'])]
    for text in ['@nước','#nước','https://x.test/nước','nước\u0301']:
        assert not pairs(detect(text,profiles['v5']),WATER)
    assert not any(x.canonical_unit in ['<URL>','<USER>'] for x in detect('<URL> <USER>',profiles['v5']).itertuples())
    text='điện\tthoại'
    assert pairs(detect(text,profiles['v5']),'BL355_880f8a4762cc')[0][2]['surface'] is None


def test_closed_v3_v4_v5_mixing_and_unknown_profile(profiles,tmp_path):
    v3=[r for ph in ['teencode','abbreviation'] for r in impl.load_mapping_rules(ROOT/f'tests/fixtures/tc_abb_ready35/baseline_v3/{ph}.yaml')]
    assert sum(len(r.variants) for r in v3)==132
    for other in [v3,profiles['v4']]:
        with pytest.raises(ValueError,match='Mixed'):detect('nước',profiles['v5']+other)
    for version,status in [('v6','candidate'),('v5','frozen')]:
        cfg=yaml.safe_load((ROOT/'configs/perturbations/abbreviation_v5_candidate.yaml').read_text());cfg.update(version=version,status=status)
        p=tmp_path/'bad.yaml';p.write_text(yaml.safe_dump(cfg,allow_unicode=True))
        with pytest.raises(ValueError):impl.load_mapping_rules(p)
    with pytest.raises(ValueError):detect('nước',[replace(profiles['v5'][0],config_version='v4')])


@pytest.mark.parametrize('field',['identities','case_policy','numeric','exclusions','restriction','unknown_id'])
def test_coordinated_manifest_tampering_rejected(field,tmp_path):
    profile=impl.CANDIDATE_PROFILES[('v5','candidate')]
    auth=json.loads((ROOT/profile['path']).read_text());res=auth['resources']['abbreviation'];policy=res['provenance']['consolidated147']['technical_policies']
    if field=='identities':res['identities'].pop()
    if field=='case_policy':policy['scoped_case_decisions'].append(dict(policy['scoped_case_decisions'][0],mapping_id=SOCIAL))
    if field=='numeric':policy['numeric_guards'].clear()
    if field=='exclusions':policy['historical_exact_excluded_pairs'].clear()
    if field=='restriction':res['identities'][-1]['contextual_restriction_exact']=''
    if field=='unknown_id':res['identities'][-1]['mapping_id']='UNAUTHORIZED'
    p=tmp_path/profile['path'];p.parent.mkdir(parents=True);p.write_text(json.dumps(auth,ensure_ascii=False),encoding='utf-8')
    cfg=yaml.safe_load((ROOT/'configs/perturbations/abbreviation_v5_candidate.yaml').read_text());cfg['authority_manifest']['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    cp=tmp_path/'bad.yaml';cp.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
    with patch.object(impl,'REPO_ROOT',tmp_path),pytest.raises(ValueError,match='metadata/constraint'):
        impl.load_mapping_rules(cp)


def test_opt_in_cli_receipt_default_v4_and_official_boundary(tmp_path):
    source=tmp_path/'input.csv';pd.DataFrame([dict(source_id='SYN_C147_CLI',canonical_draft='mọi người làm Nước NƯỚC 10 mét xã hội tiếp',label=2)]).to_csv(source,index=False)
    for v in ['v4','v5']:
        out=tmp_path/f'{v}.csv';cmd=[sys.executable,'-B','-X','utf8',str(ROOT/'scripts/05_run_eligibility.py'),'--input',str(source),'--output',str(out),'--counts-output',str(tmp_path/f'{v}.counts.csv'),'--detectors','teencode','abbreviation']
        if v=='v5':cmd+=['--configs',*[str(ROOT/f'configs/perturbations/{ph}_v5_candidate.yaml') for ph in ['teencode','abbreviation']]]
        p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        assert p.returncode==0,p.stderr
        assert 'CANDIDATE_ONLY' in p.stderr
        assert 'Not Official A2 activation or A3 execution' in p.stderr
        assert 'original external manifest, approvals and authority controls' in p.stderr
        receipt=json.loads(out.with_suffix('.csv.tc_abb_receipt.json').read_text());result=pd.read_csv(out,keep_default_na=False)
        assert set(result.config_version)=={v}
        assert sorted(r['mapping_count'] for r in receipt['resource_pins'])==[32,135 if v=='v4' else 282]
        assert receipt['human_contextual_eligible'] is False and receipt['release_authorized'] is False
        assert receipt['official_benchmark_authorized'] is False
        if v=='v5':assert 'src/eligibility/tc_abb_consolidated147.py' in receipt['code_sha256']
    help_result=subprocess.run([sys.executable,'-B',str(ROOT/'scripts/05_run_eligibility.py'),'--help'],cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
    assert help_result.returncode==0
    assert 'external official-run approvals remain required' in ' '.join(help_result.stdout.split())

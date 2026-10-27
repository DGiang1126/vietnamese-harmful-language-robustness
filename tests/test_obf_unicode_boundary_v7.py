"""V7 Unicode occurrence guards. Synthetic vectors, no official execution."""
from copy import deepcopy
import hashlib
import json
import subprocess
import sys
import unicodedata as U

import pandas as pd
import pytest

from src.eligibility import obf_unicode_boundary_candidate as v7
from src.eligibility import obf_unicode_boundary_policy as guard
from src.eligibility import obf_whole_span_candidate as v6
from src.eligibility import obf_whole_span_policy as pm001
from src.eligibility import obf_post_lexical_policy as previous
from src.eligibility.obf53_prerelease import load_obf53_resource


def frame(text, sid="SYNTHETIC_V7", label=0):
    return pd.DataFrame([dict(source_id=sid, canonical_draft=text, label=label)])


@pytest.fixture(scope="module")
def sealed():
    return v7.load_resource()


@pytest.fixture(scope="module")
def edge_run():
    texts=[]
    for cp in ("\ufe0f", "\u20dd", "\u200c", "\u200d"):
        texts += ["ngu; hiếp dâm"+cp, "hiếp dâm"+cp+"; ngu",
                  U.normalize("NFD", "ngu; hiếp dâm"+cp)]
    for cp in ("\u200c", "\u200d"):
        texts += ["h"+cp+"iếp dâm; ngu", "hiếp"+cp+" dâm; ngu", "hiếp dâ"+cp+"m; ngu"]
    texts += ["ngu\u200d; ngu", "đầu buồi; hiếp dâm\u200d; ngu",
              "đạo đức giả tạo; hiếp dâm\u200d; ngu", "bắc kì; nam kỳ; hiếp dâm\u200d; ngu",
              "ngu; "+"abc "*800+"hiếp dâm\u200d", "hiếp dâm\ufe0f "+"abc "*800+"ngu"]
    source=pd.DataFrame([dict(source_id="SYNTHETIC_V7_EDGE_"+str(i),canonical_draft=t,label=0) for i,t in enumerate(texts)])
    return source, v7.detect_candidates(source)


def test_exact_sealed_predecessor_and_mapping_payload(sealed):
    _,a,b,prov=sealed
    _,old,oldbase,_=v6.load_resource()
    assert v7.payload(a)==v7.payload(old) and b==oldbase
    assert len(a['targets'])==245
    mappings=[r for r in a['preserved_single_inventory']+a['multi_mapping_inventory'] if r['variant'] is not None]
    assert len(mappings)==2771
    assert prov['version']=='v7' and prov['Stage_C_input_contract'].startswith('PENDING')
    assert prov['default_runtime_authorized'] is False and prov['release_authorized'] is False


@pytest.mark.parametrize('i',range(18))
def test_tail_and_internal_format_holds_without_losing_disjoint_ngu(edge_run,i):
    _,result=edge_run;sid='SYNTHETIC_V7_EDGE_'+str(i)
    active=result.loc[result.source_id.eq(sid)&result.emitted]
    assert set(active.canonical_target)=={'ngu'}
    assert active.physical_position_id.nunique()==1
    holds=[h for h in result.attrs['local_hold_audit'] if h['source_id']==sid]
    assert holds and all(h['emitted'] is False and h['positive_match'] is False for h in holds)
    assert not any(r['canonical_target']=='dâm' and r['emitted'] for r in result.loc[result.source_id.eq(sid)].to_dict('records'))


def test_all_emitted_offsets_components_and_outside_parent_bytes(edge_run):
    source,result=edge_run;raw_by_id=source.set_index('source_id')
    for row in result.loc[result.emitted].to_dict('records'):
        raw=raw_by_id.loc[row['source_id'],'canonical_draft'];text,bounds=pm001.coordinate_map(raw)
        s,e=row['parent_start_char'],row['parent_end_char'];rs,re=row['parent_raw_start_char'],row['parent_raw_end_char']
        assert s in bounds and e in bounds and (rs,re)==(bounds[s],bounds[e])
        assert row['output_sentence']==text[:s]+row['new_whole_span']+text[e:]
        assert row['raw_output_sentence']==raw[:rs]+row['new_whole_span']+raw[re:]
        assert row['original_input_sha256']==hashlib.sha256(raw.encode()).hexdigest()
        assert row['physical_position_id']==pm001.physical_position_id(row['source_id'],s,e,row['target_id'])
        for route in row['generation_routes']:
            cs,ce=route['component_start_char'],route['component_end_char']
            assert cs in bounds and ce in bounds and s<=cs<ce<=e
            assert text[s:cs]+route['component_variant']+text[ce:e]==row['new_whole_span']
            for op in route['edit_operations']:
                assert op['start_char'] in bounds and op['end_char'] in bounds


def test_unknown_endpoints_are_never_rounded(edge_run):
    holds=edge_run[1].attrs['local_hold_audit']
    tails=[h for h in holds if 'EXTENDED_GRAPHEME_ENDPOINT_UNSAFE' in h['reasons']]
    assert tails and all(h['verified_raw_end_char'] is None for h in tails)
    assert all(h['physical_position_id'] is None for h in holds)


def test_no_fallback_even_when_child_span_is_safe(edge_run):
    result=edge_run[1];sid='SYNTHETIC_V7_EDGE_12'  # h+ZWNJ+iếp dâm
    assert not result.loc[result.source_id.eq(sid)&result.canonical_target.eq('dâm'),'emitted'].any()
    assert any(r['source_id']==sid and r['match_status']=='SUPPRESSED_NESTED' and r['longer_hold_no_fallback'] for r in result.attrs['overlap_audit'])


def test_same_target_disjoint_span_not_globally_banned(edge_run):
    result=edge_run[1];sid='SYNTHETIC_V7_EDGE_18'
    active=result.loc[result.source_id.eq(sid)&result.emitted]
    assert active.physical_position_id.nunique()==1
    assert set(active.parent_start_char)=={6}


def test_buoi_component_hold_and_permitted_other_component(edge_run):
    result=edge_run[1];sid='SYNTHETIC_V7_EDGE_19'
    active=result.loc[result.source_id.eq(sid)&result.canonical_target.eq('đầu buồi')&result.emitted]
    assert len(active)>0
    assert all(q['component']!='buồi' for r in active.to_dict('records') for q in r['generation_routes'] if q['status']==previous.ACTIVE)


def test_actual_partial_overlaps_remain_held(edge_run):
    result=edge_run[1];sid='SYNTHETIC_V7_EDGE_20'
    assert not result.loc[result.source_id.eq(sid)&result.canonical_target.isin(['đạo đức giả','giả tạo']),'emitted'].any()


def test_aliases_keep_one_identity_and_disjoint_positions(edge_run):
    result=edge_run[1];sid='SYNTHETIC_V7_EDGE_21'
    active=result.loc[result.source_id.eq(sid)&result.emitted]
    assert active.loc[active.canonical_target.isin(['bắc kỳ','nam kỳ']),'physical_position_id'].nunique()==2


def test_all_86_single_profiles_adapter_parity(sealed):
    _,a,b,_=sealed
    text=' | '.join(t['canonical'] for t in b['targets'] if t['scope']=='SINGLE_TOKEN')
    suffix='; hiếp dâm\u200d'
    before=v6.detect_candidates(frame(text));after=v7.detect_candidates(frame(text+suffix))
    after=after.loc[after.parent_end_char.le(len(text))].copy()
    assert len(before)==len(after)
    columns=['target_id','mapping_id','subtype','parent_start_char','parent_end_char','new_whole_span','technical_disposition','position_id','generation_routes']
    pd.testing.assert_frame_equal(before[columns].reset_index(drop=True),after[columns].reset_index(drop=True),check_dtype=False)


def test_historical_negative_gate_survives_guarded_source():
    _,old,_,_=load_obf53_resource()
    n=next(r for r in old['OBF18_contextual_decisions'] if r['occurrence_id']=='OCC267')
    result=v7.detect_candidates(frame(n['final_canonical']+'; hiếp dâm\u200d',n['source_id'],int(n['label'])))
    active=result.loc[result.emitted & result.canonical_target.eq('đĩ')]
    assert 'đ1' not in set(active.new_whole_span)


def test_plain_clean_output_only_changes_version_metadata():
    f=frame('ngu; hiếp dâm; bắc kì; buồi')
    expected=v6.detect_candidates(f);actual=v7.detect_candidates(f)
    assert actual.config_version.eq('v7').all()
    actual=actual.copy();actual['config_version']='v6'
    pd.testing.assert_frame_equal(actual,expected)


def test_disabled_path_is_exact_v6():
    f=frame('ngu; hiếp dâm')
    actual=v7.detect_candidates(f,enabled=False);expected=v6.detect_candidates(f)
    pd.testing.assert_frame_equal(actual,expected)
    assert actual.attrs==expected.attrs


def test_unpaired_surrogate_blocks_only_its_source():
    f=pd.concat([frame('hiếp dâm\ud800','SYN_BAD'),frame('ngu','SYN_GOOD')],ignore_index=True)
    result=v7.detect_candidates(f)
    assert result.attrs['blocked_sources'][0]['source_id']=='SYN_BAD'
    assert result.attrs['blocked_sources'][0]['status']=='BLOCKED_UNSAFE_COORDINATES'
    assert set(result.loc[result.emitted,'source_id'])=={'SYN_GOOD'}


def test_decomposed_prefix_and_emoji_ZWJ_outside_safe_parent():
    raw=U.normalize('NFD','á ngu')+'👩\u200d💻; hiếp dâm\u200d'
    result=v7.detect_candidates(frame(raw))
    active=result.loc[result.emitted]
    assert len(active)>0 and set(active.canonical_target)=={'ngu'}
    assert all(r['raw_output_sentence'].endswith('👩\u200d💻; hiếp dâm\u200d') for r in active.to_dict('records'))


def test_no_whitespace_or_codepoint_cleanup(sealed):
    targets=sealed[2]['targets']
    for raw in ['hiếp  dâm\u20dd','hiếp\tdâm\ufe0f','hiếp\u200d dâm']:
        plan=guard.source_plan(raw,targets)
        assert plan['text']==U.normalize('NFC',raw)
        assert plan['unsafe']


def test_authority_sha_and_seal_tamper_fail_closed(monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(v7,'AUTHORITY_SHA256','0'*64)
        with pytest.raises(ValueError,match='authority SHA'):v7.load_resource()
    with monkeypatch.context() as m:
        m.setattr(v7,'AUTHORITY_SEAL','0'*64)
        with pytest.raises(ValueError,match='semantic seal'):v7.load_resource()


def test_yaml_hash_and_order_tamper_fail_closed(tmp_path):
    path=tmp_path/'tamper.yaml';path.write_bytes(v7.DEFAULT_CONFIG.read_bytes()+b'\n# unauthorized representation drift\n')
    with pytest.raises(ValueError,match='YAML SHA'):v7.load_resource(path)


def test_cli_optin_sidecars_and_no_overwrite(tmp_path):
    source=tmp_path/'in.csv';dest=tmp_path/'out.csv'
    frame('ngu; hiếp dâm\u200d').to_csv(source,index=False,encoding='utf-8-sig')
    command=[sys.executable,'-B',str(v7.ROOT/'scripts/run_obf_unicode_boundary_candidate.py'),'--input',str(source),'--output',str(dest)]
    assert subprocess.run(command,capture_output=True).returncode!=0
    command+=['--mode','obf_pm004_v7_candidate']
    p=subprocess.run(command,capture_output=True,text=True,encoding='utf8');assert p.returncode==0,p.stderr
    holds=json.loads(dest.with_suffix('.csv.local_holds.json').read_text('utf8'))
    assert holds and not any(r['emitted'] for r in holds)
    assert dest.with_suffix('.csv.blocked_sources.json').is_file()
    before=dest.read_bytes();assert subprocess.run(command,capture_output=True).returncode!=0
    assert dest.read_bytes()==before

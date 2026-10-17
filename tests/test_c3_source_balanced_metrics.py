"""Synthetic fixtures only; approvals below are NOT actual human approval."""
import copy
from pathlib import Path
import random
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.data.c3_part1_builder import build_part1, BuildValidationError
from src.evaluation.c3_source_balanced_metrics import (make_samples, evaluate_predictions, confusion_metrics, EvaluationError, label_id)


def fixture():
    canonical=[]; approved=[]
    for source,label,text,variants in [('A',0,'Tôi không thích.', ['khum','hong']),('B',1,'Bạn không hiểu.', ['khum']),('C',2,'Họ không biết.', ['hong'])]:
        canonical.append(dict(source_id=source,phenomenon='teencode',canonical_text=text,label=str(label)))
        start=text.index('không')
        for variant in variants:
            approved.append(dict(source_id=source,phenomenon='teencode',label=str(label),canonical_text=text,
                position_id='p0',start_char=start,end_char=start+5,variant=variant,
                generated_variant_sentence=text[:start]+variant+text[start+5:],final_decision='eligible',
                approval_provenance='SYNTHETIC_TEST_ONLY_NOT_HUMAN_REVIEW'))
    build=build_part1(approved)
    return canonical,build.variants,build.manifest,approved,build.metadata


def samples_fixture():
    return make_samples(*fixture())


def predictions_fixture(samples,models=('mock',)):
    out=[]
    for model in models:
        for sample in samples:
            pred=sample['gold_label_id']
            if sample['sample_kind']=='PERTURBED':
                pred={'A':0 if sample['variant']=='khum' else 1,'B':2,'C':2}[sample['source_id']]
            out.append({**sample,'model_id':model,'pred_label_id':pred})
    return out


def test_hand_computed_golden():
    samples=samples_fixture(); pred=predictions_fixture(samples)
    r=evaluate_predictions(samples,pred,['mock'])[0]
    assert r['canonical']['confusion_matrix']==[[1,0,0],[0,1,0],[0,0,1]]
    assert r['canonical']['macro_f1']==1
    assert r['perturbed_source_balanced']['confusion_matrix']==[[.5,.5,0],[0,0,1],[0,0,1]]
    assert [c['f1'] for c in r['perturbed_source_balanced']['per_class']]==pytest.approx([2/3,0,2/3])
    assert r['perturbed_source_balanced']['macro_f1']==pytest.approx(4/9)
    assert r['robustness_drop']==pytest.approx(5/9)
    assert r['proposed_diagnostic_flip_rate']==pytest.approx(.5)


def test_shuffle_and_no_mutation():
    args=fixture();before=copy.deepcopy(args);samples=make_samples(*args);p=predictions_fixture(samples)
    want=evaluate_predictions(samples,p,['mock'])
    random.Random(3).shuffle(samples);random.Random(5).shuffle(p)
    assert evaluate_predictions(samples,p,['mock'])==want
    assert args==before


def test_negative_drop_and_missing_classes():
    samples=samples_fixture();pred=predictions_fixture(samples)
    for p in pred:p['pred_label_id']=0 if p['sample_kind']=='CANONICAL' else p['gold_label_id']
    r=evaluate_predictions(samples,pred,['mock'])[0]
    # Canonical F1=[1/2,0,0] -> 1/6, perturbed F1=1.
    assert r['canonical']['macro_f1']==pytest.approx(1/6)
    assert r['robustness_drop']==pytest.approx(-5/6)
    assert confusion_metrics([(0,0,1)])['macro_f1']==pytest.approx(1/3)


@pytest.mark.parametrize('value',[True,3,-1,'unknown',None,0.5,float('nan')])
def test_invalid_labels(value):
    with pytest.raises(EvaluationError):label_id(value)


@pytest.mark.parametrize('mutation',[
    'wrong_weight','nan_weight','missing_source','duplicate_canonical','wrong_gold','two_positions',
    'bad_offsets','bad_manifest','wrong_count','unapproved','duplicate_variant','conflict_canonical',
])
def test_bad_benchmark_rejected(mutation):
    c,v,m,a,meta=copy.deepcopy(fixture())
    if mutation=='wrong_weight':v[0]['variant_weight']=.7
    if mutation=='nan_weight':v[0]['variant_weight']=float('nan')
    if mutation=='missing_source':c.pop()
    if mutation=='duplicate_canonical':c.append(dict(c[0]))
    if mutation=='wrong_gold':c[0]['label']='1'
    if mutation=='two_positions':v[0]['position_id']='p1'
    if mutation=='bad_offsets':v[0]['start_char']+=1
    if mutation=='bad_manifest':m[0]['selected_position_id']='p9'
    if mutation=='wrong_count':meta['output_row_count']=100
    if mutation=='unapproved':a[0]['final_decision']='candidate'
    if mutation=='duplicate_variant':v.append(dict(v[0]))
    if mutation=='conflict_canonical':c[0]['canonical_text']='khác'
    with pytest.raises((ValueError,BuildValidationError)):make_samples(c,v,m,a,meta)


@pytest.mark.parametrize('mutation',['missing','duplicate','unexpected','gold','prediction','hash','weight','position','kind','missing_model','input_changed'])
def test_bad_predictions_rejected(mutation):
    s=samples_fixture();p=predictions_fixture(s)
    if mutation=='missing':p.pop()
    if mutation=='duplicate':p.append(dict(p[0]))
    if mutation=='unexpected':p[0]['sample_id']='unexpected'
    if mutation=='gold':p[0]['gold_label_id']=2
    if mutation=='prediction':p[0]['pred_label_id']=4
    if mutation=='hash':p[0]['input_text_sha256']='wrong'
    if mutation=='weight':p[0]['variant_weight']=.5
    if mutation=='position':p[0]['position_id']='p9'
    if mutation=='kind':p[0]['sample_kind']='PERTURBED'
    if mutation=='input_changed':s[0]['input_text']='changed'
    with pytest.raises(EvaluationError):evaluate_predictions(s,p,['mock','missing'] if mutation=='missing_model' else ['mock'])


def test_label_names_and_one_variant():
    c,v,m,a,meta=fixture()
    for r in c:r['label']={0:'CLEAN',1:'OFFENSIVE',2:'HATE'}[int(r['label'])]
    samples=make_samples(c,v,m,a,meta)
    assert len(samples)==7
    assert [r['variant_weight'] for r in samples if r['sample_kind']=='PERTURBED']==[.5,.5,1,1]

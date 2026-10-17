"""Mock checkpoint files never represent real weights or real-model smoke."""
import contextlib
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.models.c3_frozen_inference import (verify_checkpoint, FrozenClassifier, InferenceError,
    validate_logits, tokenizer_compat_kwargs, EXPECTED_LABELS)


def mock_snapshot(tmp_path,model='ViSoBERT'):
    key='XLM_R' if model=='XLM-R' else model
    folder=tmp_path/key/'best_model';folder.mkdir(parents=True)
    files={'config.json':json.dumps({'id2label':EXPECTED_LABELS,'label2id':{v:k for k,v in EXPECTED_LABELS.items()},'num_labels':3,'architectures':['XLMRobertaForSequenceClassification']}),
           'tokenizer_config.json':'{"extra_special_tokens":["<s>","</s>"]}',
           'model.safetensors':'MOCK_NOT_REAL_WEIGHTS'}
    files.update({'vocab.txt':'MOCK','bpe.codes':'MOCK'} if model=='PhoBERT' else {'tokenizer.json':'MOCK'})
    rows=[]
    for name,content in files.items():
        p=folder/name;p.write_text(content)
        rows.append(dict(model=key,relative_path=f'{key}/best_model/{name}',bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    path=tmp_path/'manifest.json';path.write_text(json.dumps({'snapshot_status':'SNAPSHOT_COMPLETE','frozen_root':str(tmp_path),'files':rows}))
    return path,folder


@pytest.mark.parametrize('model',['PhoBERT','ViSoBERT','XLM-R'])
def test_verified_components(model,tmp_path):
    p,folder=mock_snapshot(tmp_path,model)
    assert verify_checkpoint(p,model)[0]==folder


@pytest.mark.parametrize('mutation',['missing_weight','missing_tokenizer','tamper','extra_file','mapping','num_labels','architecture','traversal','duplicate','incomplete','bad_hash'])
def test_fail_before_model_load(mutation,tmp_path):
    p,folder=mock_snapshot(tmp_path);d=json.loads(p.read_text())
    if mutation=='missing_weight':(folder/'model.safetensors').unlink()
    if mutation=='missing_tokenizer':(folder/'tokenizer.json').unlink()
    if mutation=='tamper':(folder/'tokenizer.json').write_text('tampered')
    if mutation=='extra_file':(folder/'unknown.json').write_text('{}')
    if mutation in ['mapping','num_labels','architecture']:
        c=json.loads((folder/'config.json').read_text())
        if mutation=='mapping':c['id2label']['0']='HATE'
        if mutation=='num_labels':c['num_labels']=2
        if mutation=='architecture':c['architectures']=['XLMRobertaModel']
        f=folder/'config.json';f.write_text(json.dumps(c))
        row=next(r for r in d['files'] if r['relative_path'].endswith('/config.json'))
        row.update(bytes=f.stat().st_size,sha256=hashlib.sha256(f.read_bytes()).hexdigest())
    if mutation=='traversal':d['files'][0]['relative_path']='../escape'
    if mutation=='duplicate':d['files'].append(dict(d['files'][0]))
    if mutation=='incomplete':d['snapshot_status']='INCOMPLETE'
    if mutation=='bad_hash':d['files'][0]['sha256']=''
    p.write_text(json.dumps(d))
    with pytest.raises((InferenceError,FileNotFoundError)):verify_checkpoint(p,'ViSoBERT')


def test_no_base_fallback_missing_manifest(tmp_path):
    with pytest.raises(FileNotFoundError):FrozenClassifier(tmp_path/'missing.json','ViSoBERT')


def test_special_token_compat_preserves_names():
    config={'extra_special_tokens':['<s>','</s>'],'additional_special_tokens':['<other>','<s>']}
    assert tokenizer_compat_kwargs(config)=={'extra_special_tokens':{},'additional_special_tokens':['<other>','<s>','</s>']}
    assert config['extra_special_tokens']==['<s>','</s>']


@pytest.mark.parametrize('rows,count', [([],1),([[1,2]],1),([[1,float('nan'),2]],1),([[1,2,3]],2)])
def test_invalid_logits(rows,count):
    with pytest.raises(InferenceError):validate_logits(rows,count)


def test_mock_batched_inference_preserves_order_and_text():
    class Encoded(dict):
        def to(self,device):return self
    calls=[]
    def tokenizer(texts,**kwargs):
        calls.append((list(texts),kwargs));return Encoded(texts=texts)
    class Tensor:
        def __init__(self,rows):self.rows=rows
        def float(self):return self
        def cpu(self):return self
        def tolist(self):return self.rows
    class Model:
        def __call__(self,texts):return SimpleNamespace(logits=Tensor([[0,5,1] if t=='giữ  😃' else [5,0,1] for t in texts]))
    obj=FrozenClassifier.__new__(FrozenClassifier)
    obj.tokenizer=tokenizer;obj.model=Model();obj.torch=SimpleNamespace(inference_mode=contextlib.nullcontext)
    obj.batch_size=2;obj.max_length=128;obj.device='cpu'
    pred=obj.predict(['giữ  😃','KHÔNG!','giữ  😃'])
    assert [r['pred_label_id'] for r in pred]==[1,0,1]
    assert [t for batch,_ in calls for t in batch]==['giữ  😃','KHÔNG!','giữ  😃']
    assert len(calls)==2
    assert all(k['truncation'] and k['padding'] and k['max_length']==128 for _,k in calls)
    with pytest.raises(InferenceError):obj.predict([])
    with pytest.raises(InferenceError):obj.predict([''])

@pytest.mark.parametrize('problem',[None,'missing_head','wrong_head','vocab_too_big'])
def test_loader_uses_verified_local_files_and_checks_head(tmp_path,monkeypatch,problem):
    path,folder=mock_snapshot(tmp_path);calls=[]
    class Tokenizer:
        def __len__(self):return 10
    class Model:
        config=SimpleNamespace(num_labels=2 if problem=='wrong_head' else 3,id2label=EXPECTED_LABELS)
        def get_input_embeddings(self):return SimpleNamespace(num_embeddings=5 if problem=='vocab_too_big' else 10)
        def to(self,device):return self
        def eval(self):return self
    class AutoTok:
        @staticmethod
        def from_pretrained(location,**kw):calls.append(('tokenizer',location,kw));return Tokenizer()
    class AutoModel:
        @staticmethod
        def from_pretrained(location,**kw):
            calls.append(('model',location,kw))
            return Model(),{'missing_keys':['classifier.weight'] if problem=='missing_head' else []}
    monkeypatch.setitem(sys.modules,'torch',SimpleNamespace())
    monkeypatch.setitem(sys.modules,'transformers',SimpleNamespace(AutoTokenizer=AutoTok,AutoModelForSequenceClassification=AutoModel,set_seed=lambda seed:None))
    if problem:
        with pytest.raises(InferenceError):FrozenClassifier(path,'ViSoBERT')
    else:
        loaded=FrozenClassifier(path,'ViSoBERT')
        assert loaded.provenance['max_length']==128
    assert all(location==str(folder) and kw['local_files_only'] is True and kw['trust_remote_code'] is False for _,location,kw in calls)
    assert len(calls)==2

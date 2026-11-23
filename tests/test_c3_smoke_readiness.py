"""Synthetic CLI QA; never real model smoke."""
import importlib.util,json,shutil,subprocess,sys,uuid
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).parent))
from test_c3_source_balanced_metrics import fixture,predictions_fixture
from src.evaluation.c3_source_balanced_metrics import make_samples
from src.models.c3_frozen_inference import MODEL_IDS,sha256_file
spec=importlib.util.spec_from_file_location('smoke_cli',ROOT/'scripts/c3_smoke_readiness.py')
cli=importlib.util.module_from_spec(spec);spec.loader.exec_module(cli)

@pytest.mark.parametrize('builder_format',['LF','CRLF','modified'])
def test_builder_checksum_line_endings_and_content(monkeypatch,builder_format):
 builder_path=ROOT/'src/data/c3_part1_builder.py'
 builder_lf=builder_path.read_bytes().replace(b'\r\n',b'\n')
 builder_bytes=builder_lf.replace(b'\n',b'\r\n') if builder_format=='CRLF' else builder_lf
 if builder_format=='modified':builder_bytes+=b'\n# modified Builder\n'
 original_read_bytes=Path.read_bytes;reads=[]
 def read_builder(path):
  if path==builder_path:
   reads.append(path);return builder_bytes
  return original_read_bytes(path)
 monkeypatch.setattr(Path,'read_bytes',read_builder)
 # LF/CRLF must pass the checksum and reach the next, output-path guard.
 args=cli.parser().parse_args(arguments(cli.TMP));args.output_dir=cli.TMP
 expected=('Generic Builder differs from observed Giang base' if builder_format=='modified'
           else 'Use a NEW output directory')
 with pytest.raises(cli.EvaluationError,match=expected):cli.run(args)
 assert reads==[builder_path]

@pytest.fixture
def workspace():
 p=cli.TMP/f'test-{uuid.uuid4().hex}';p.mkdir(parents=True)
 yield p
 shutil.rmtree(p)
def write_fixture(p):
 c,v,m,a,meta=fixture()
 for name,rows in [('canonical.csv',c),('part1_variants.csv',v),('part1_selection_manifest.csv',m),('approved_input.csv',a)]:cli.write_csv(p/name,rows)
 meta['input_sha256']=sha256_file(p/'approved_input.csv');cli.write_json(p/'part1_build_metadata.json',meta)
 s=make_samples(c,v,m,a,meta)
 cli.write_json(p/'fixture_predictions.json',[{k:r[k] for k in ['model_id','sample_id','pred_label_id']} for r in predictions_fixture(s,MODEL_IDS)])
 return s
def arguments(p):
 return ['--mode','synthetic','--input-kind','SYNTHETIC','--canonical',str(p/'canonical.csv'),'--variants',str(p/'part1_variants.csv'),'--selection-manifest',str(p/'part1_selection_manifest.csv'),'--approved-input',str(p/'approved_input.csv'),'--builder-metadata',str(p/'part1_build_metadata.json'),'--fixture-predictions',str(p/'fixture_predictions.json'),'--output-dir',str(p/'output')]
def test_cli_end_to_end_golden(workspace):
 write_fixture(workspace)
 p=subprocess.run([sys.executable,str(ROOT/'scripts/c3_smoke_readiness.py'),*arguments(workspace)],capture_output=True,text=True)
 assert p.returncode==0,p.stderr
 m=json.loads((workspace/'output/smoke_manifest.json').read_text())
 assert m['status']=='SYNTHETIC_LOGIC_QA_PASS' and m['prediction_count']==21 and m['source_group_count']==3
 assert m['scope']=='SMOKE_QA_ONLY_NOT_OFFICIAL_C3'
 for r in json.loads((workspace/'output/metrics.json').read_text()):
  assert r['canonical']['macro_f1']==1
  assert r['perturbed_source_balanced']['macro_f1']==pytest.approx(4/9)
  assert r['robustness_drop']==pytest.approx(5/9)
 hashes=json.loads((workspace/'output/output_sha256.json').read_text())
 assert all(sha256_file(workspace/'output'/n)==h for n,h in hashes.items())
def test_rerun_metrics_deterministic(workspace):
 write_fixture(workspace);args=cli.parser().parse_args(arguments(workspace));assert cli.run(args)==0
 first=json.loads((workspace/'output/metrics.json').read_text());args.output_dir=workspace/'output2'
 assert cli.run(args)==0
 assert json.loads((workspace/'output2/metrics.json').read_text())==first
 with pytest.raises(ValueError):cli.run(args)

@pytest.mark.parametrize('git_state',['available','missing_origin','missing_head','no_git'])
def test_manifest_distinguishes_historical_and_observed_git_refs(workspace,monkeypatch,git_state):
 write_fixture(workspace);args=cli.parser().parse_args(arguments(workspace));queries=[]
 commits={'HEAD':'1'*40,'origin/Giang':'2'*40}
 def observe(command,**kwargs):
  ref=command[-1].removesuffix('^{commit}');queries.append(ref)
  assert command==['git','--no-optional-locks','rev-parse','--verify',ref+'^{commit}']
  assert kwargs['cwd']==ROOT
  if git_state=='no_git':raise FileNotFoundError('Git unavailable')
  if (git_state=='missing_origin' and ref=='origin/Giang') or (git_state=='missing_head' and ref=='HEAD'):
   raise subprocess.CalledProcessError(128,command)
  return commits[ref]+'\n'
 monkeypatch.setattr(cli.subprocess,'check_output',observe)
 assert cli.run(args)==0
 manifest=json.loads((args.output_dir/'smoke_manifest.json').read_text())
 assert queries==['HEAD','origin/Giang']
 assert manifest['historical_development_base_sha']=='a5bd7dbbcd080828171afc17f8f1ebe18e75b7e5'
 assert manifest['base_ref']=='origin/Giang'
 assert manifest['base_ref_observation']=='LOCAL_REMOTE_TRACKING_REF_NO_FETCH'
 for field,ref in [('local_head','HEAD'),('observed_base_sha','origin/Giang')]:
  unavailable=(git_state=='no_git' or (git_state=='missing_origin' and ref=='origin/Giang')
               or (git_state=='missing_head' and ref=='HEAD'))
  assert manifest[field]==(None if unavailable else commits[ref])
  assert manifest[field+'_status']==('UNAVAILABLE' if unavailable else 'AVAILABLE')
  if unavailable:assert manifest[field+'_error']==('FileNotFoundError' if git_state=='no_git' else 'CalledProcessError')

@pytest.mark.parametrize('mutation',['input_hash','missing_prediction','duplicate_prediction','wrong_position','canonical_source','duplicate_header','extra_cell','mock_as_pilot','output_outside_tmp'])
def test_cli_rejects_invalid_input(workspace,mutation):
 write_fixture(workspace);args=cli.parser().parse_args(arguments(workspace))
 if mutation=='input_hash':(workspace/'approved_input.csv').write_text('tampered')
 if mutation in ['missing_prediction','duplicate_prediction']:
  p=json.loads(args.fixture_predictions.read_text())
  if mutation=='missing_prediction':p.pop()
  else:p.append(dict(p[0]))
  cli.write_json(args.fixture_predictions,p)
 if mutation=='wrong_position':
  rows=cli.read_csv(args.selection_manifest);rows[0]['selected_position_id']='wrong';cli.write_csv(args.selection_manifest,rows)
 if mutation=='canonical_source':
  rows=cli.read_csv(args.canonical);rows.pop();cli.write_csv(args.canonical,rows)
 if mutation=='duplicate_header':args.canonical.write_text('source_id,source_id\nA,A\n')
 if mutation=='extra_cell':args.canonical.write_text('source_id\nA,B\n')
 if mutation=='mock_as_pilot':args.input_kind='PILOT_QA_ONLY'
 if mutation=='output_outside_tmp':args.output_dir=ROOT/'results/SHOULD_NOT_EXIST'
 with pytest.raises(Exception):cli.run(args)
 assert not args.output_dir.exists()
def real_arguments(p):
 args=cli.parser().parse_args(arguments(p));args.mode='real';args.fixture_predictions=None;args.checkpoint_manifest=p/'frozen.json'
 cli.write_json(args.checkpoint_manifest,{'baseline_approval':'PENDING_GIANG_CONFIRMATION'})
 return args
def test_three_models_same_inputs_test_double_labeled_synthetic(workspace):
 samples=write_fixture(workspace);args=real_arguments(workspace);calls=[];lookup={r['input_text']:r['gold_label_id'] for r in samples}
 class Fake:
  def __init__(self,manifest,model,**kwargs):self.model=model;self.provenance={'test_double':True}
  def predict(self,texts):
   calls.append((self.model,list(texts)));return [{'pred_label_id':lookup[t]} for t in texts]
 assert cli.run(args,classifier_factory=Fake)==0
 assert [m for m,_ in calls]==list(MODEL_IDS) and all(texts==calls[0][1] for _,texts in calls)
 assert json.loads((args.output_dir/'smoke_manifest.json').read_text())['status']=='SYNTHETIC_LOGIC_QA_PASS'
 assert all(r['prediction_origin']=='SYNTHETIC_TEST_DOUBLE' for r in cli.read_csv(args.output_dir/'predictions.csv'))
def test_model_failure_no_metrics_on_reduced_coverage(workspace):
 write_fixture(workspace);args=real_arguments(workspace)
 class Fake:
  def __init__(self,manifest,model,**kwargs):
   if model=='PhoBERT':raise FileNotFoundError('mock missing checkpoint')
   self.provenance={'test_double':True}
  def predict(self,texts):return [{'pred_label_id':0} for t in texts]
 assert cli.run(args,classifier_factory=Fake)==2
 m=json.loads((args.output_dir/'smoke_manifest.json').read_text())
 assert m['model_statuses']['PhoBERT']['status']=='FAIL' and len(m['model_statuses'])==3
 assert json.loads((args.output_dir/'metrics.json').read_text())==[]
def test_real_cli_requires_frozen_manifest(workspace):
 write_fixture(workspace);args=real_arguments(workspace);args.checkpoint_manifest=None
 with pytest.raises(ValueError):cli.run(args)
def test_real_cli_never_accepts_mock_predictions(workspace):
 write_fixture(workspace);args=real_arguments(workspace);args.fixture_predictions=workspace/'fixture_predictions.json'
 with pytest.raises(ValueError):cli.run(args)

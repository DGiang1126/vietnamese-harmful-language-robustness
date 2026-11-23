"""TEST_ONLY Full gate fixtures. No real approvals, checkpoints or inference.

Positive contract tests mock ONLY the production data/authority reader boundary;
they are not production authority PASS. Real Windows probes use disposable files.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from src.models import c3_full_code_gate as gate
from src.models import c3_smoke_code_gate as smoke

ROOT = Path(__file__).resolve().parents[1]


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return gate.sha256(path)


@pytest.fixture(scope="session")
def skeleton(tmp_path_factory):
    root = tmp_path_factory.mktemp("TEST_ONLY_full_source")
    names = set()
    for part in gate.ENTRIES:
        names.update(gate.executable_inventory(ROOT, part)["code_sha256"])
    for name in names:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((ROOT / name).read_bytes())
    return root


@pytest.fixture
def fixture(tmp_path, skeleton, monkeypatch):
    root = tmp_path / "TEST_ONLY_repo"
    shutil.copytree(skeleton, root)
    monkeypatch.setattr(gate.subprocess, "check_output", lambda *a, **k: "TEST_ONLY_HEAD\n")
    monkeypatch.setattr(gate, "verify_runtime", lambda document: None)
    monkeypatch.setattr(gate, "resource_snapshot", lambda path: {"physical_available_bytes": 100,
        "available_commit_bytes": 100, "disk_free_bytes": 100})
    production_calls = []
    def test_only_production(*args):
        production_calls.append(True)
        return {"protected_files": {}, "expected_context": {"TEST_ONLY": True, "model_ids": ["TEST_ONLY_MODEL"]}, "benchmark": SimpleNamespace(by_condition={})}
    monkeypatch.setattr(gate, "validate_production", test_only_production)
    authority = tmp_path / "TEST_ONLY_F1.json"
    a = {"TEST_ONLY": True, "schema_version": "c3-part1-v2-c1-authority-v1", "owner": "Giang", "decision": "APPROVED",
         "baseline_id": gate.BASELINE, "run_id": gate.RUN, "approved_modes": ["full"]}
    c1_pin = save(authority, a)
    bootstrap_path = tmp_path / "TEST_ONLY_bootstrap.json"
    bootstrap = {"TEST_ONLY": True, "schema_version": gate.BOOTSTRAP_SCHEMA, "owner": "Giang", "decision": "APPROVED",
        "repository": str(root), "part": "part1", "python_executable": str(Path(sys.executable).resolve()), **gate.executable_inventory(root, "part1")}
    bootstrap_pin = save(bootstrap_path, bootstrap)
    d = {"TEST_ONLY": True, "schema_version": gate.SCHEMA, "owner": "Giang", "decision": "APPROVED", "part": "part1", "mode": "full",
        "baseline_id": gate.BASELINE, "run_id": gate.RUN, "population": deepcopy(gate.POPULATIONS["part1"]), "execution": dict(gate.PROFILE),
        "repository": str(root), "git_head": "TEST_ONLY_HEAD", "python_executable": sys.executable, "python_version": "3.13.16", "runtime_packages": gate.RUNTIME,
        "runtime_files": {}, "durable_root": str(tmp_path), "output_dir": str(tmp_path / "TEST_ONLY_fresh_output"),
        "checkpoint_root": str(tmp_path / "TEST_ONLY_models"), "benchmark_root": str(tmp_path / "TEST_ONLY_benchmark"),
        "c1_authority": {"path": str(authority), "sha256": c1_pin},
        "bootstrap": {"path": str(bootstrap_path), "sha256": bootstrap_pin},
        "resource_policy": {"minimum_physical_bytes": 10, "minimum_commit_bytes": 10, "minimum_disk_bytes": 10, "sampling_seconds": 1},
        **gate.executable_inventory(root, "part1")}
    d["runner_argv"] = [str(root / gate.ENTRIES["part1"]), "--mode", "full", "--benchmark-dir", d["benchmark_root"],
        "--output-dir", d["output_dir"], "--c1-authority", str(authority), "--c1-authority-sha256", c1_pin,
        "--checkpoint-root", d["checkpoint_root"], "--device", "cpu", "--batch-size", "8"]
    path = tmp_path / "TEST_ONLY_F4.json"
    def checked(**kwargs):
        pin = save(path, d)
        return gate.verify_launch(root, path, pin, d["c1_authority"]["sha256"], bootstrap_path, d["bootstrap"]["sha256"], **kwargs)
    return SimpleNamespace(root=root, directory=tmp_path, document=d, authority=a, authority_path=authority,
        bootstrap=bootstrap, bootstrap_path=bootstrap_path, path=path, checked=checked, production_calls=production_calls)


def test_positive_TEST_ONLY_contract_check_is_not_execution(fixture):
    checked = fixture.checked()
    assert checked["runner_argv"] == fixture.document["runner_argv"]
    assert fixture.production_calls == [True]
    assert not Path(fixture.document["output_dir"]).exists()


@pytest.mark.parametrize("change", ["draft", "missing", "smoke_schema", "smoke_mode", "population", "baseline", "batch", "precision", "bool_population", "argv", "code", "absent", "head", "bootstrap", "c1_pin", "c1_smoke"])
def test_fail_closed_owner_contract_changes(fixture, change):
    d = fixture.document
    if change == "draft": d["decision"] = "DRAFT"
    elif change == "missing": d.pop("schema_version")
    elif change == "smoke_schema": d["schema_version"] = smoke.SCHEMA
    elif change == "smoke_mode": d["mode"] = "real-smoke"
    elif change == "population": d["population"]["inputs_per_model"] = 80
    elif change == "baseline": d["baseline_id"] = "OTHER"
    elif change == "batch": d["execution"]["batch_size"] = 16
    elif change == "precision": d["execution"]["dtype"] = "float16"
    elif change == "bool_population": d["population"]["models"] = True
    elif change == "argv": d["runner_argv"] += ["--resume"]
    elif change == "code": d["code_sha256"].pop("src/data/c3_part1_builder.py")
    elif change == "absent": d["absent_paths"].pop()
    elif change == "head": d["git_head"] = "OTHER"
    elif change == "bootstrap": d["bootstrap"]["sha256"] = "0" * 64
    elif change == "c1_pin": d["c1_authority"]["sha256"] = "0" * 64
    else:
        fixture.authority["approved_modes"] = ["real-smoke"]
        d["c1_authority"]["sha256"] = save(fixture.authority_path, fixture.authority)
    with pytest.raises((gate.FullGateError, KeyError)):
        fixture.checked()


@pytest.mark.parametrize("pin", [None, "DRAFT", "x" * 64, "0" * 64])
def test_missing_or_wrong_document_sha(tmp_path, pin):
    p = tmp_path / "TEST_ONLY.json"
    save(p, {})
    with pytest.raises(gate.FullGateError): gate.pinned_json(p, pin)


@pytest.mark.parametrize("payload", ['{"a":1,"a":2}', '{"value":NaN}', '[]'])
def test_malformed_json_is_rejected(tmp_path, payload):
    p = tmp_path / "TEST_ONLY.json";p.write_text(payload)
    with pytest.raises(gate.FullGateError):gate.strict_json(p)


@pytest.mark.parametrize("path", ["src/models/c3_c1_v2_adapter.py", "src/data/c3_part1_builder.py", "src/models/c3_part2_shards.py"])
@pytest.mark.parametrize("missing", [True, False])
def test_transitive_full_resume_or_local_import_mutation(fixture, path, missing):
    p = fixture.root / path
    if missing:p.unlink()
    else:p.write_bytes(p.read_bytes() + b"\n# TEST_ONLY tamper\n")
    with pytest.raises(gate.FullGateError):fixture.checked()


@pytest.mark.parametrize("name", ["src/__init__.py", "json.py", "scripts/json.pyc", "src/models.py", "torch"])
def test_namespace_and_import_shadow_injection(fixture, name):
    p = fixture.root / name
    if name == "torch":p.mkdir()
    else:p.write_text("# TEST_ONLY injection\n")
    with pytest.raises(gate.FullGateError):fixture.checked()


def test_dynamic_import_rejected(fixture):
    p = fixture.root / "src/data/c3_part1_builder.py"
    p.write_bytes(p.read_bytes() + b"\n__import__('unreviewed')\n")
    with pytest.raises(gate.FullGateError, match="dynamic"):gate.executable_inventory(fixture.root, "part1")


@pytest.mark.parametrize("bad", ["../escape.py", "/escape.py", "C:/escape.py", "a\\b.py"])
def test_relative_code_path_escape(fixture, bad):
    with pytest.raises(gate.FullGateError):gate.relative_path(fixture.root, bad)


@pytest.mark.parametrize("kind", ["outside", "inside_models", "existing"])
def test_unauthorized_output_paths(fixture, kind):
    if kind == "outside":fixture.document["output_dir"] = str(fixture.directory.parent / "TEST_ONLY_escape")
    elif kind == "inside_models":fixture.document["output_dir"] = fixture.document["checkpoint_root"] + "/out"
    else:Path(fixture.document["output_dir"]).mkdir()
    with pytest.raises(gate.FullGateError):fixture.checked()


def test_part1_resume_is_never_allowed(fixture):
    with pytest.raises(gate.FullGateError, match="no resume"):fixture.checked(resume=True)


@pytest.mark.parametrize("change", ["ram", "commit", "disk", "missing", "bool", "interval"])
def test_resource_policy_fail_closed(change):
    policy={"minimum_physical_bytes":10,"minimum_commit_bytes":10,"minimum_disk_bytes":10,"sampling_seconds":1}
    observed={"physical_available_bytes":100,"available_commit_bytes":100,"disk_free_bytes":100}
    if change in ("ram","commit","disk"):observed[{"ram":"physical_available_bytes","commit":"available_commit_bytes","disk":"disk_free_bytes"}[change]]=0
    elif change=="missing":policy.pop("minimum_physical_bytes")
    elif change=="bool":policy["minimum_commit_bytes"]=True
    else:policy["sampling_seconds"]=61
    with pytest.raises(gate.FullGateError):gate.validate_resource_policy(policy,observed)


def permit_for(fixture, checked):
    now=datetime.now(timezone.utc)
    return {"TEST_ONLY":True,"schema_version":gate.PERMIT_SCHEMA,"owner":"Giang","decision":"APPROVED","scope":"C3_FULL_EXECUTION",
        "part":checked['document']['part'],"launch_sha256":checked['launch_sha256'],"bootstrap_sha256":checked['bootstrap_sha256'],
        "c1_authority_sha256":checked['c1_sha256'],"owner_approval_sha256":checked['mode_sha256'],"code_sha256":checked['inventory']['code_sha256'],
        "output_dir":checked['document']['output_dir'],"execution":dict(gate.PROFILE),"attempt_number":1,"attempt_id":"TEST_ONLY_ATTEMPT",
        "invocation":"initial","fresh_attempt":True,"not_before_utc":(now-timedelta(minutes=1)).isoformat(),"expires_utc":(now+timedelta(minutes=1)).isoformat()}


def test_missing_execution_permit(fixture):
    with pytest.raises(gate.FullGateError,match="execution permit"):gate.verify_permit(fixture.checked(),None,None)


@pytest.mark.parametrize("change", ["content_only", "expired", "resume", "wrong_code", "retry", "scope", "wrong_pin"])
def test_invalid_execution_or_retry_permits(fixture,change):
    checked=fixture.checked();permit=permit_for(fixture,checked)
    if change=="content_only":permit['scope']='DOCUMENT_CONTENT_ONLY'
    elif change=="expired":permit['expires_utc']='2000-01-01T00:00:00+00:00'
    elif change=="resume":permit['invocation']='resume'
    elif change=="wrong_code":permit['code_sha256']={}
    elif change=="retry":permit['attempt_number']=2
    elif change=="scope":permit['part']='part2'
    p=fixture.directory/'TEST_ONLY_permit.json';pin=save(p,permit)
    with pytest.raises(gate.FullGateError):gate.verify_permit(checked,p,'0'*64 if change=='wrong_pin' else pin)


def test_valid_fixture_permit_cannot_enable_execution_backend(fixture,monkeypatch):
    checked=fixture.checked();p=fixture.directory/'TEST_ONLY_permit.json';pin=save(p,permit_for(fixture,checked))
    monkeypatch.setattr(gate,'verify_launch',lambda *a,**k:checked)
    monkeypatch.setattr(gate.subprocess,'run',lambda *a,**k:pytest.fail('NO production child permitted'))
    with pytest.raises(gate.FullGateError,match='NO_VERIFIED_LIFETIME_NAMESPACE'):
        gate.launch(None,None,None,None,None,None,request_execution=True,permit_path=p,permit_pin=pin)


def test_part2_requires_independent_part1_stage_clearance(fixture):
    checked=fixture.checked();checked['document']['part']='part2'
    permit=permit_for(fixture,checked);p=fixture.directory/'TEST_ONLY_permit.json';pin=save(p,permit)
    with pytest.raises(gate.FullGateError,match='Independent Part1'):
        gate.verify_permit(checked,p,pin)


@pytest.fixture
def part2_fixture(fixture):
    f=fixture;d=f.document
    f2=f.directory/'TEST_ONLY_F2.json'
    a={'TEST_ONLY':True,'schema_version':'c3-part2-c1-authority-v1','owner':'Giang','decision':'APPROVED',
       'baseline_id':gate.BASELINE,'run_id':gate.RUN,
       'part1_c1_authority':{'path':str(f.authority_path),'sha256':gate.sha256(f.authority_path)}}
    f2pin=save(f2,a);f3=f.directory/'TEST_ONLY_F3.json'
    mode={'TEST_ONLY':True,'schema_version':'c3-part2-owner-approval-v1','owner':'Giang','decision':'APPROVED','mode':'full','c1_authority_sha256':f2pin}
    modepin=save(f3,mode)
    d.update(part='part2',population=deepcopy(gate.POPULATIONS['part2']),evidence_root=d['benchmark_root'],
        c1_authority={'path':str(f2),'sha256':f2pin},owner_approval={'path':str(f3),'sha256':modepin},expected_hardware={'TEST_ONLY':True},
        **gate.executable_inventory(f.root,'part2'))
    f.bootstrap.update(part='part2',**gate.executable_inventory(f.root,'part2'))
    d['bootstrap']['sha256']=save(f.bootstrap_path,f.bootstrap)
    d['runner_argv']=[str(f.root/gate.ENTRIES['part2']),'--mode','full','--benchmark-root',d['benchmark_root'],
       '--output-dir',d['output_dir'],'--c1-authority',str(f2),'--c1-authority-sha256',f2pin,
       '--checkpoint-root',d['checkpoint_root'],'--device','cpu','--batch-size','8',
       '--evidence-root',d['evidence_root'],'--durable-root',d['durable_root'],'--owner-approval',str(f3),'--owner-approval-sha256',modepin]
    d['resume_runner_argv']=d['runner_argv']+['--resume']
    f.mode_pin=modepin;return f


def test_positive_TEST_ONLY_part2_initial_and_context_resume(part2_fixture):
    f=part2_fixture
    assert not f.checked(owner_pin=f.mode_pin)['resume']
    output=Path(f.document['output_dir']);(output/'context').mkdir(parents=True)
    save(output/'context/run_context.json',{'TEST_ONLY':True,'model_ids':['TEST_ONLY_MODEL']})
    result=f.checked(owner_pin=f.mode_pin,resume=True)
    assert result['resume'] and result['runner_argv'][-1]=='--resume' and result['recovery']['completed_shards_checked']==0


def test_part2_mode_and_resume_argument_changes_rejected(part2_fixture):
    f=part2_fixture;f.document['resume_runner_argv'] += ['--batch-size','1']
    with pytest.raises(gate.FullGateError,match='resume arguments'):f.checked(owner_pin=f.mode_pin)


def test_part2_independent_mode_pin_must_match(part2_fixture):
    with pytest.raises(gate.FullGateError):part2_fixture.checked(owner_pin='0'*64)


def test_part2_independent_mode_pin_cannot_be_omitted(part2_fixture):
    with pytest.raises(gate.FullGateError,match='independent SHA'):
        part2_fixture.checked()


@pytest.mark.parametrize('corrupt',['context','unexpected','shard'])
def test_invalid_resume_context_or_completed_shard(tmp_path,monkeypatch,corrupt):
    from src.models import c3_part2_shards as shards
    output=tmp_path/'TEST_ONLY_output';(output/'context').mkdir(parents=True)
    context={'TEST_ONLY':True,'model_ids':['TEST_ONLY_MODEL']};save(output/'context/run_context.json',context)
    benchmark=SimpleNamespace(by_condition={'TEST_ONLY_CONDITION':()})
    if corrupt=='context':context['changed']=True
    elif corrupt=='unexpected':(output/'smoke').mkdir()
    else:
        p=output/'shards'/shards.shard_name('TEST_ONLY_MODEL','TEST_ONLY_CONDITION');p.mkdir(parents=True)
        monkeypatch.setattr(shards,'read_shard',lambda *a:(_ for _ in ()).throw(gate.FullGateError('Corrupt TEST_ONLY shard')))
    with pytest.raises(gate.FullGateError):gate.validate_resume(output,context,benchmark)


def test_smoke_gate_rejects_full_document(tmp_path):
    p=tmp_path/'TEST_ONLY_F4.json';pin=save(p,{'schema_version':gate.SCHEMA,'decision':'APPROVED','owner':'Giang','mode':'full'})
    with pytest.raises(smoke.CodePinError):smoke.verify_launch(ROOT,p,pin,'0'*64,check_runtime=False)


def test_bootstrap_mismatch_fails_before_repository_import(tmp_path):
    root=tmp_path/'TEST_ONLY_repo';(root/'scripts').mkdir(parents=True)
    shutil.copyfile(ROOT/'scripts/c3_verified_full_launch.py',root/'scripts/c3_verified_full_launch.py')
    (root/'src').mkdir();marker=tmp_path/'UNTRUSTED_IMPORT'
    (root/'src/__init__.py').write_text('from pathlib import Path\nPath('+repr(str(marker))+').touch()\n')
    p=tmp_path/'TEST_ONLY_bootstrap.json';save(p,{})
    child=subprocess.run([sys.executable,'-I','-B','-X','pycache_prefix='+str(tmp_path/'fresh'),str(root/'scripts/c3_verified_full_launch.py'),
        '--bootstrap-manifest',str(p),'--bootstrap-sha256','0'*64,'--full-launch',str(tmp_path/'missing'),
        '--full-launch-sha256','0'*64,'--c1-authority-sha256','0'*64],capture_output=True,text=True)
    assert child.returncode==2 and not marker.exists() and 'bootstrap pin' in child.stderr


@pytest.mark.parametrize('change',['interpreter','package','python','fingerprint'])
def test_runtime_identity_rejected(tmp_path,monkeypatch,change):
    monkeypatch.setattr(gate.platform,'python_version',lambda:'3.13.16')
    monkeypatch.setattr(gate,'version',lambda name:gate.RUNTIME[name])
    files={str(Path(sys.executable).resolve()):gate.sha256(sys.executable)}
    for index in range(3):
        p=tmp_path/('TEST_ONLY_runtime_'+str(index));p.write_text('TEST_ONLY')
        files[str(p)]=gate.sha256(p)
    d={'python_version':'3.13.16','python_executable':sys.executable,'runtime_packages':dict(gate.RUNTIME),
       'runtime_files':files}
    if change=='interpreter':d['python_executable']=str(tmp_path/'wrong.exe')
    elif change=='package':d['runtime_packages']['torch']='OTHER'
    elif change=='python':d['python_version']='0.0'
    else:files[str(tmp_path/'TEST_ONLY_runtime_0')]='0'*64
    with pytest.raises(gate.FullGateError):gate.verify_runtime(d)


def test_check_only_guard_blocks_model_import_and_fixture_score():
    import importlib
    with gate.no_model_execution():
        with pytest.raises(gate.FullGateError,match='ML import'):
            importlib.import_module('torch')
    namespace={'__name__':'src.evaluation.TEST_ONLY'}
    exec('def score():\n return "must never compute"\n',namespace)
    with pytest.raises(gate.FullGateError,match='Model/metrics'):
        with gate.no_model_execution():namespace['score']()


@pytest.mark.skipif(os.name!='nt',reason='actual Win32 probes require Windows')
def test_actual_windows_existing_file_lock_blocks_writes_and_delete(tmp_path):
    p=tmp_path/'TEST_ONLY_source';p.write_bytes(b'unchanged')
    with gate.windows_read_locks([p]):
        with pytest.raises(OSError):p.write_bytes(b'tamper')
        with pytest.raises(OSError):p.unlink()
        assert p.read_bytes()==b'unchanged'
    p.write_bytes(b'released')


@pytest.mark.skipif(os.name!='nt',reason='actual Win32 probes require Windows')
def test_actual_windows_duplicate_executor_and_release(tmp_path):
    p=tmp_path/'TEST_ONLY_global.lock'
    with gate.single_executor(p):
        with pytest.raises(gate.FullGateError,match='Duplicate executor'):
            with gate.single_executor(p):pass
    with gate.single_executor(p):pass


@pytest.mark.skipif(os.name!='nt',reason='actual Win32 probes require Windows')
def test_actual_windows_lock_failure_with_existing_writer(tmp_path):
    p=tmp_path/'TEST_ONLY_file';p.write_bytes(b'x')
    with p.open('r+b'):
        with pytest.raises(gate.FullGateError):
            with gate.windows_read_locks([p]):pass


@pytest.mark.skipif(os.name!='nt',reason='actual Win32 probes require Windows')
def test_actual_namespace_gap_is_preserved_as_execution_blocker(tmp_path):
    p=tmp_path/'TEST_ONLY_pinned.py';p.write_text('#TEST_ONLY')
    with gate.windows_read_locks([p]):
        injected=tmp_path/'TEST_ONLY_new_shadow.py';injected.write_text('#new namespace child')
    assert injected.exists() and 'NO_VERIFIED_LIFETIME_NAMESPACE_EXCLUSION_BACKEND' in gate.EXECUTION_BLOCKERS


@pytest.mark.skipif(os.name!='nt',reason='actual Win32 probes require Windows')
@pytest.mark.parametrize('exit_code',[0,7])
def test_actual_TEST_ONLY_child_receipts_no_runner(tmp_path,exit_code):
    result=gate.synthetic_child_observation(tmp_path/'TEST_ONLY_child',exit_code=exit_code)
    assert result['exit_code']==exit_code and not result['production_execution'] and len(result['resources'])==2
    assert 'TEST_ONLY_FULL_GATE_CHILD' in (tmp_path/'TEST_ONLY_child/stdout.log').read_text()
    assert not (tmp_path/'TEST_ONLY_child/stderr.log').read_bytes()

"""Representation integrity: compact config never supplies origin or policy."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml
from src.eligibility import obf53_prerelease as impl

ROOT=Path(__file__).resolve().parents[1]


class CompactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg,cls.a,cls.a35,cls.prov=impl.load_obf53_resource()
        cls.revision=json.loads((ROOT/impl.AUTHORITY_PATH).read_text('utf-8'))

    def config_mutation(self,fn):
        with tempfile.TemporaryDirectory() as td:
            cfg=copy.deepcopy(self.cfg);fn(cfg);p=Path(td)/"compact.yaml"
            p.write_text(yaml.safe_dump(cfg,allow_unicode=True,sort_keys=False),encoding='utf-8')
            return impl.load_obf53_resource(p)

    def authority_mutation(self,fn,repin_bytes=False,reseal_revision=False):
        with tempfile.TemporaryDirectory() as td:
            rev=copy.deepcopy(self.revision);fn(rev)
            p=Path(td)/"revision.json";p.write_text(json.dumps(rev,ensure_ascii=False),encoding='utf-8')
            old=impl._bound_file
            resolve=lambda relative:p if relative==impl.AUTHORITY_PATH else old(relative)
            digest=hashlib.sha256(p.read_bytes()).hexdigest() if repin_bytes else impl.AUTHORITY_SHA256
            seal=hashlib.sha256(json.dumps(rev,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest() if reseal_revision else impl.AUTHORITY_SEAL
            with patch.object(impl,'_bound_file',side_effect=resolve),patch.object(impl,'AUTHORITY_SHA256',digest),patch.object(impl,'AUTHORITY_SEAL',seal):
                return impl.load_obf53_resource()

    def test_compact_exact_fields_and_53_order(self):
        self.assertEqual(set(self.cfg),{'version','status','phenomenon','target_matching','approved_targets'})
        self.assertEqual(len(self.cfg['approved_targets']),53)
        self.assertEqual(self.cfg['approved_targets'],[t['canonical'] for t in self.a['targets']])

    def test_revision_policy_exactly_equals_old_sealed_authority(self):
        old=json.loads((ROOT/impl.POLICY_PATH).read_text('utf-8'))
        self.assertEqual(self.revision['policy'],old)
        self.assertEqual(hashlib.sha256((ROOT/impl.POLICY_PATH).read_bytes()).hexdigest(),impl.POLICY_SHA256)

    def test_verbose_snapshot_matches_user_expected_sha(self):
        ref=self.revision['representation']['prior_verified_yaml'];p=ROOT/ref['path']
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),
                         'e87c4a6ccfe2bbdb5c7986fb9e4b60272ab515cbf36d36312ec13679ba99f036')
        self.assertEqual(len(p.read_bytes().splitlines()),237)

    def test_actual_one_byte_input_preserved_and_not_runtime_config(self):
        ref=self.revision['representation']['task_start_yaml']
        self.assertEqual((ROOT/ref['path']).read_bytes(),b' ')
        with self.assertRaisesRegex(ValueError,'config fields'):
            impl.load_obf53_resource(ROOT/ref['path'])

    def test_missing_target_fails(self):
        with self.assertRaisesRegex(ValueError,'order/scope mismatch'):
            self.config_mutation(lambda c:c['approved_targets'].pop())

    def test_duplicate_target_fails(self):
        with self.assertRaises(ValueError):
            self.config_mutation(lambda c:c['approved_targets'].__setitem__(1,c['approved_targets'][0]))

    def test_reordered_targets_fail(self):
        with self.assertRaisesRegex(ValueError,'order/scope mismatch'):
            self.config_mutation(lambda c:c['approved_targets'].reverse())

    def test_case_equivalent_rename_not_exact_stored_form(self):
        with self.assertRaises(ValueError):
            self.config_mutation(lambda c:c['approved_targets'].__setitem__(0,c['approved_targets'][0].upper()))

    def test_nfd_equivalent_rename_not_exact_stored_form(self):
        import unicodedata
        with self.assertRaises(ValueError):
            self.config_mutation(lambda c:c['approved_targets'].__setitem__(0,unicodedata.normalize('NFD',c['approved_targets'][0])))

    def test_injected_id_or_profile_metadata_fails(self):
        with self.assertRaisesRegex(ValueError,'config fields'):
            self.config_mutation(lambda c:c.update(operator_profile='m9e_refined',resource_id='changed'))

    def test_comment_cannot_be_origin_authority(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'comments.yaml'
            p.write_bytes(impl.DEFAULT_CONFIG.read_bytes()+b'# All targets are OBF35; MASK=m9e_refined\n')
            with self.assertRaisesRegex(ValueError,'compact YAML SHA mismatch'):
                impl.load_obf53_resource(p)

    def test_manifest_tamper_without_repin_fails(self):
        with self.assertRaisesRegex(ValueError,'authority SHA mismatch'):
            self.authority_mutation(lambda r:r['policy']['targets'][0].update(origin='OBF35'))

    def test_rehashed_manifest_cannot_bypass_semantic_seal(self):
        with self.assertRaisesRegex(ValueError,'decision seal mismatch'):
            self.authority_mutation(lambda r:r['policy']['targets'][0].update(operator_profile='OBF35_M9E_REFINED'),repin_bytes=True)

    def test_old_policy_seal_survives_rehashed_new_wrapper(self):
        with self.assertRaisesRegex(ValueError,'historical policy seal mismatch'):
            self.authority_mutation(lambda r:r['policy'].update(release_authorized=True),repin_bytes=True,reseal_revision=True)

    def test_old_decision_change_cannot_be_resealed_in_new_wrapper(self):
        with self.assertRaisesRegex(ValueError,'historical policy seal mismatch'):
            self.authority_mutation(lambda r:r['policy']['OBF18_lexical_decisions'][0].update(final_decision='eligible'),repin_bytes=True,reseal_revision=True)

    def test_each_dependency_still_checked(self):
        original=impl._sha
        for relative in self.a['dependencies_sha256']:
            target=(ROOT/relative).resolve()
            with self.subTest(path=relative),patch.object(impl,'_sha',side_effect=lambda p:'bad' if Path(p).resolve()==target else original(p)):
                with self.assertRaisesRegex(ValueError,'dependency pin mismatch'):
                    impl.load_obf53_resource()

    def test_manifest_path_escape_fails(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(impl,'REPO_ROOT',Path(td)):
                with self.assertRaisesRegex(ValueError,'outside repository'):
                    impl._bound_file('../outside.json')

    def test_legacy_v2_v3_snapshots_untouched(self):
        for r in self.a['legacy_snapshots']:
            self.assertEqual(hashlib.sha256((ROOT/r['snapshot_path']).read_bytes()).hexdigest(),r['sha256'])

    def test_receipt_provenance_tracks_revision_and_original_lifecycle(self):
        p=self.prov
        self.assertEqual(p['authority_manifest'],{'path':impl.AUTHORITY_PATH,'sha256':impl.AUTHORITY_SHA256})
        self.assertEqual(p['authority_revision'],'v4_r2')
        self.assertEqual(p['resource_id'],self.a['resource_id'])
        self.assertEqual((p['version'],p['status']),('v4','pre_release'))
        self.assertFalse(p['release_authorized'] or p['default_runtime_authorized'])
        self.assertEqual(p['prior_yaml_sha256'],self.revision['representation']['prior_verified_yaml']['sha256'])


if __name__=='__main__':unittest.main()

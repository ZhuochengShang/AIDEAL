"""Offline factorial evaluation with four real Git backends and a validated message patch."""

from copy import deepcopy
from pathlib import Path
import unittest

import test_condition_evaluation as conditions_fixture
import test_native_hints as native_fixture
from workflow.ablation import load
from workflow.evaluation_conditions import run_conditions
from workflow.evaluation_context import public_context
from workflow.evaluation_freeze import open_conditions, read_condition_config
from workflow.evaluation_inputs import EIGHT_ARMS, match_treatments


class EightArmTests(unittest.TestCase):
    def setUp(self):
        self.fixture = conditions_fixture.ConditionEvaluationTests('runTest')
        native = native_fixture.NativeHintTests('runTest')
        for fixture in (self.fixture, native):
            self.addCleanup(fixture.doCleanups)
            fixture.setUp()
        validation = native.validate()
        proposal = load(load(validation)['proposal']['path'])
        modified = Path(proposal['sources'][0]['candidate']['path']).read_text()
        fixture = self.fixture
        bank = load(fixture.root / 'bank.json')
        bank['api_names'] = ['resize']
        for case in bank['cases']:
            case.update(target_apis=['resize'], prompt='Resize to width 10 and height 5.')
        fixture.write_json(fixture.root / 'bank.json', bank)
        config = fixture.cfg['condition_evaluation']
        config.update(schema_version=3, design='eight_arm', api_function_ids={'resize': 'lib.py:1:resize'})
        config['conditions'] = {}
        for backend, original, generated in (
                ('original', 'original', 'readme_only'),
                ('alias_only', 'alias_only', 'readme_alias'),
                ('error_hints_only', 'error_hints_only', 'readme_error_hints'),
                ('combined', 'alias_error_hints', 'combined')):
            condition = deepcopy(fixture.conditions[backend])
            root = Path(condition['source']['worktree'])
            with_hint = 'error_hints' in condition
            if with_hint:
                Path(condition.pop('error_hints')).unlink()
                condition['native_hints_validation'] = validation
            (root / 'lib.py').write_text(modified if with_hint else native_fixture.SOURCE)
            if 'alias_interface' in condition:
                (root / 'aliases.py').write_text('from lib import resize as resize_image\n')
                Path(condition['alias_interface']).write_text('USE_ALIAS: resize_image(width, height)')
            fixture.git(root, 'add', '.')
            fixture.git(root, 'commit', '-qm', 'Version the synthetic library')
            condition['source']['revision'] = fixture.git(root, 'rev-parse', 'HEAD')
            for name, document in ((original, 'original'), (generated, 'readme_only')):
                config['conditions'][name] = {**deepcopy(condition),
                                               'documents': fixture.conditions[document]['documents']}
        fixture.write_config()

    def test_freeze_run_and_reopen(self):
        fixture = self.fixture
        study = fixture.freeze()
        frozen = open_conditions(study)
        self.assertEqual(48, len(frozen['validation']['controls']))
        self.assertEqual(tuple(frozen['config']['conditions']), EIGHT_ARMS)
        self.assertEqual(len({backend['sha256'] for backend in frozen['backends'].values()}), 4)
        for arm in EIGHT_ARMS:
            prompt, _ = public_context(frozen, arm, frozen['bank']['cases'][0])
            self.assertEqual('USE_ALIAS' in prompt, 'alias' in arm or arm == 'combined')
            self.assertEqual('BETTER_DOCS' in prompt, 'readme' in arm or arm == 'combined')
            self.assertNotIn('[AIDEAL fix:', prompt)
        output = fixture.root / 'evaluation'
        summary = run_conditions(study, output, condition='readme_alias', max_units=1)
        self.assertFalse(summary['all_complete'])
        self.assertEqual(set(summary['metrics']), set(EIGHT_ARMS))
        self.assertEqual(len(summary['paired_comparisons']), 56)
        self.assertEqual(1, sum(row['completed'] for row in summary['metrics']['readme_alias'].values()))
        resumed = run_conditions(study, output, condition='readme_alias', max_units=1)
        self.assertEqual(2, sum(row['completed'] for row in resumed['metrics']['readme_alias'].values()))

    def test_cannot_substitute_documents_source_or_validation(self):
        fixture = self.fixture
        frozen = read_condition_config(fixture.config)
        config, backends = frozen['config'], frozen['backends']
        for arm, key, replacement in (
                ('readme_alias', 'documents', config['conditions']['original']['documents']),
                ('alias_error_hints', 'alias_interface', str(fixture.model)),
                ('readme_error_hints', 'native_hints_validation', str(fixture.adapter))):
            changed = deepcopy(config)
            changed['conditions'][arm][key] = replacement
            with self.subTest(arm=arm), self.assertRaises(ValueError):
                match_treatments(changed, backends)
        changed = {**backends, 'readme_alias': backends['original']}
        with self.assertRaisesRegex(ValueError, 'exact alias_only backend'):
            match_treatments(config, changed)
        config = fixture.cfg['condition_evaluation']
        config['schema_version'] = 2
        fixture.write_config()
        with self.assertRaisesRegex(ValueError, 'schema_version 3'):
            read_condition_config(fixture.config)
        config['schema_version'] = 3
        del config['conditions']['alias_error_hints']
        fixture.write_config()
        with self.assertRaisesRegex(ValueError, 'declared design'):
            read_condition_config(fixture.config)

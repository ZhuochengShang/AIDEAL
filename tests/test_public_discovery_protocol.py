"""Synthetic receipts exercise the public discovery protocol without any provider."""
import unittest

from studies.discovery_protocol.bank import CATALOG, fingerprint, request, signatures
from studies.discovery_protocol.scoring import compare, grade


class PublicDiscoveryTests(unittest.TestCase):
    def test_prompt_shows_alias_signatures_without_target_routes(self):
        for library, config in CATALOG.items():
            with self.subTest(library=library):
                submitted = dict(library=library, goal='Transform the input',
                                 input_contract='One value', output_contract='One result',
                                 named_apis=[])
                msg, _ = request(submitted, alias_interface=signatures(library))
                self.assertIn(signatures(library), msg['prompt'])
                for operation in config['routes']:
                    self.assertNotIn(operation.split(':')[-1], msg['prompt'])
                with self.assertRaises(ValueError):
                    request(dict(submitted, expected='private field'))

    def test_repair_cannot_include_a_reference_answer(self):
        task = dict(library='test', goal='Transform the input', input_contract='One value',
                    output_contract='One result', named_apis=[])
        previous = dict(code='demo', diagnostic='invalid argument')
        msg, _ = request(task, previous=previous)
        self.assertIn('EXECUTION FEEDBACK\ninvalid argument', msg['prompt'])
        with self.assertRaises(ValueError):
            request(task, previous=dict(previous, reference='private field'))

    def test_paired_contrast_withholds_incomplete_groups(self):
        # Only invented placeholder fingerprints, no study inputs or answers.
        target, wrappers = next(iter(CATALOG['rdpro']['routes'].items()))
        case = dict(kind='puzzle', fixtures=['synthetic'], targets=[target])
        meta = dict(pair='toy', library='rdpro', difficulty='easy',
                    alias_eligible=True, oracle_sha256=fingerprint(case))
        index = [dict(meta, task=mode, mode=mode) for mode in ('discovery', 'guided')]
        rows = []
        for task in index:
            for enabled in (False, True):
                check = dict(fixture=fingerprint('synthetic'), checker='ok', trace='verified',
                             ran=True, matched=True, library_used=True,
                             calls=[wrappers[0] if enabled else target])
                rows.append(dict(task=task['task'], trial=1, document='doc', aliases=enabled,
                                 bank_sha256='toy', attempts=[dict(round=0, checks=[check])]))
        with self.assertRaises(ValueError):
            grade('rdpro', case, [check], False)

        def contrast(records):
            return list(compare(index, {'toy':case}, records, bank_digest='toy',
                                trials=[1], documents=['doc'], contrast=True))

        complete = contrast(rows)
        self.assertTrue(complete)
        self.assertTrue(all(r['extra_gain_in_discovery_pp'] == 0 for r in complete))
        self.assertTrue(all(r['extra_gain_in_discovery_pp'] is None for r in contrast(rows[:-1])))

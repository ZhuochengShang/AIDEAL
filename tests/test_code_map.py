"""Static navigation must resolve real links without executing project code."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


spec = importlib.util.spec_from_file_location(
    'build_code_map', Path(__file__).resolve().parents[1] / 'scripts/build_code_map.py')
code_map = importlib.util.module_from_spec(spec)
spec.loader.exec_module(code_map)


class CodeMapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)

    def records(self):
        data = code_map.build_map(self.root)
        return data, {row['id']: row for row in data['functions']}

    def test_local_credential_scratch_file_is_never_read(self):
        from unittest.mock import patch
        self.write('workflow/quickrun.py', 'private local scratch content')
        self.write('workflow/current.py', 'def current():\n    return 1\n')
        original_read = Path.read_text

        def guarded_read(path, *args, **kwargs):
            if path.name == 'quickrun.py':
                raise AssertionError('The navigator must not read local credential scratch files')
            return original_read(path, *args, **kwargs)

        with patch.object(Path, 'read_text', guarded_read):
            data, rows = self.records()
        self.assertIn('workflow.current:current', rows)
        self.assertNotIn('quickrun', json.dumps(data))

    def test_facade_imports_link_to_implementation_without_importing_code(self):
        self.write('workflow/implementation.py', '''raise AssertionError('Must not execute')
def helper():
    return 1
''')
        self.write('workflow/facade.py', 'from .implementation import helper as exported\n')
        self.write('workflow/entry.py', '''from .facade import exported
def main():
    return exported()
''')
        data, rows = self.records()
        self.assertEqual(['workflow.implementation:helper'], rows['workflow.entry:main']['calls'])
        self.assertEqual(['workflow.entry:main'], rows['workflow.implementation:helper']['called_by'])
        self.assertEqual('workflow.implementation:helper', data['aliases']['workflow.facade:exported'])

    def test_nested_functions_and_shadowed_names_are_not_false_parent_edges(self):
        self.write('workflow/logic.py', '''def helper():
    return 1
def outer():
    def inner():
        return helper()
    return inner()
def shadowed(helper):
    return helper()
class Worker:
    def run(self):
        return self.check()
    def check(self):
        return True
''')
        _, rows = self.records()
        self.assertEqual(['workflow.logic:outer.inner'], rows['workflow.logic:outer']['calls'])
        self.assertEqual(['workflow.logic:helper'], rows['workflow.logic:outer.inner']['calls'])
        self.assertEqual([], rows['workflow.logic:shadowed']['calls'])
        self.assertIn('helper', rows['workflow.logic:shadowed']['unresolved_calls'])
        self.assertEqual(['workflow.logic:Worker.check'], rows['workflow.logic:Worker.run']['calls'])

    def test_prompt_keys_and_decorators_are_visible(self):
        self.write('vendor/aideal_engine/src/aideal/prompts.py', 'def load(*args, **kwargs):\n    pass\n')
        self.write('vendor/aideal_engine/src/aideal/author.py', '''@locked
def author(cfg):
    from .prompts import load as prompt
    return prompt(cfg, 'aideal/readme_entry', api_name='f')
''')
        _, rows = self.records()
        author = rows['aideal.author:author']
        self.assertEqual(['aideal/readme_entry'], author['prompts'])
        self.assertEqual(['aideal.prompts:load'], author['calls'])
        self.assertEqual(1, author['line'])
        self.assertTrue(author['source'].startswith('@locked'))

    def test_generated_html_keeps_source_as_data_and_contains_complete_index(self):
        self.write('workflow/example.py', 'def example():\n    return "</script><script>bad()</script>"\n')
        self.write('templates/code_map.html', '<script type="application/json">__CODE_MAP_DATA__</script>')
        data = code_map.generate(self.root)
        html = (self.root / 'docs/CODE_MAP.html').read_text()
        self.assertNotIn('<script>bad()', html)
        self.assertIn('\\u003c/script', html)
        saved = json.loads((self.root / 'docs/function_map.json').read_text())
        self.assertEqual(data, saved)
        self.assertIn('workflow/example.py:1', (self.root / 'docs/FUNCTION_INDEX.md').read_text())

    def test_generated_files_can_be_written_outside_the_checkout(self):
        self.write('workflow/example.py', 'def example():\n    return 1\n')
        self.write('templates/code_map.html', '__CODE_MAP_DATA__')
        output = self.root / 'verification-output'
        data = code_map.generate(self.root, output_dir=output)
        self.assertEqual(data, json.loads((output / 'function_map.json').read_text()))
        self.assertTrue((output / 'CODE_MAP.html').is_file())
        self.assertTrue((output / 'FUNCTION_INDEX.md').is_file())
        self.assertFalse((self.root / 'docs/function_map.json').exists())

    def test_guided_path_resolves_aliases_and_keeps_unlinked_functions(self):
        self.write('workflow/engine.py', '''def main():
    return helper()
def helper():
    return True
def callback():
    return 'may be called dynamically'
''')
        self.write('workflow/facade.py', 'from .engine import main\n')
        self.write('docs/pipeline_reference.json', json.dumps({
            'stages': [{'id': 'current'}],
            'review_paths': [{'id': 'evaluation', 'extra_stage_ids': [], 'entries': [
                {'id': 'run', 'function': 'workflow.facade:main',
                 'stage_ids': ['current'], 'status': 'implemented'},
                {'id': 'future', 'function': None, 'stage_ids': [],
                 'status': 'not_implemented_end_to_end'}]}]}))
        data, rows = self.records()
        entries = data['review_paths'][0]['entries']
        self.assertEqual('workflow.engine:main', entries[0]['function'])
        self.assertEqual(['workflow.engine:helper'], entries[0]['helper_ids'])
        self.assertEqual([], entries[1]['helper_ids'])
        self.assertIn('workflow.engine:callback', rows)

    def test_contracts_distinguish_nested_exits_callbacks_and_mutations(self):
        self.write('workflow/sample.py', '''def run(row: dict, n=0) -> bool:
    def child():
        return 9
    row['n'] = n
    if not n:
        raise ValueError("missing")
    return child() == n

def stream():
    yield 1
    yield from range(2)

def update(row):
    row.update(status="pass")
''')
        _, rows = self.records()
        run = rows['workflow.sample:run']
        self.assertEqual(run['signature'], 'run(row: dict, n=0) -> bool')
        self.assertEqual(run['sites'], [[7, 'workflow.sample:run.child']])
        self.assertEqual(run['exits'], [[6, 'raise', "ValueError('missing')"], [7, 'return', 'child() == n']])
        self.assertEqual(run['effects'], [[4, "row['n'] = n"]])
        self.assertEqual(rows['workflow.sample:stream']['exits'],
                         [[10, 'yield', '1'], [11, 'yield from', 'range(2)']])
        self.assertFalse(rows['workflow.sample:update']['exits'])
        self.assertEqual(rows['workflow.sample:update']['effects'], [[14, "row.update(status='pass')"]])

    def test_complete_review_ignores_untracked_scripts_and_links(self):
        import subprocess
        self.write('scripts/example.py', 'def example():\n    return 1\n')
        self.write('scripts/local.py', 'invalid private scratch text')
        (self.root / 'scripts/redirect.py').symlink_to(self.root / 'scripts/local.py')
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        subprocess.run(['git', 'add', '--', 'scripts/example.py', 'scripts/redirect.py'],
                       cwd=self.root, check=True)
        data = code_map.build_map(self.root, all_tracked=True)
        self.assertEqual(['scripts.example:example'], [r['id'] for r in data['functions']])

    def test_dispatch_pointers_and_command_coverage(self):
        import re
        root = Path(__file__).resolve().parents[1]
        commands = json.loads((root / 'docs/review_routes.json').read_text())['commands']
        guide = (root / 'docs/COMMANDS.md').read_text().split('## Command index')[-1]
        help_lines = re.findall(r'^\| `python (.+?) --help` \|', guide, re.MULTILINE)
        names = {s.removeprefix('-m scripts.') + '.py' if s.startswith('-m scripts.')
                 else s.split()[-1].removeprefix('scripts/') for s in help_lines}
        self.assertEqual(names, set(commands))
        for command, item in commands.items():
            if 'dispatch' in item:
                path, n = item['dispatch'].rsplit(':', 1)
                lines = (root / path).read_text().splitlines()
                # A final else branch can dispatch directly without a command literal.
                entry = item['entry'].split(':')[1]
                context = '\n'.join(lines[max(0, int(n) - 6):int(n)])
                self.assertTrue(command in context or entry + '(' in lines[int(n)-1], command)


    def test_guided_path_rejects_broken_or_misleading_entry_points(self):
        data = {'functions': [{'id': 'workflow.engine:main', 'calls': []}],
                'aliases': {}, 'pipeline': {'stages': [{'id': 'current'}]}}
        for entry in [
            {'function': 'workflow.missing:main', 'stage_ids': ['current'], 'status': 'implemented'},
            {'function': 'workflow.engine:main', 'stage_ids': ['missing'], 'status': 'implemented'},
            {'function': None, 'stage_ids': ['current'], 'status': 'implemented'},
        ]:
            with self.subTest(entry=entry):
                data['pipeline']['review_paths'] = [{'id': 'evaluation', 'extra_stage_ids': [],
                    'entries': [{'id': 'run', **entry}]}]
                with self.assertRaises(ValueError):
                    code_map.review_paths(data)


if __name__ == '__main__':
    unittest.main()

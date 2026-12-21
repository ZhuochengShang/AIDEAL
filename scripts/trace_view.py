#!/usr/bin/env python3
"""Build a local evidence viewer. Reading this report never invokes a model."""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _text(path):
    return path.read_text(encoding='utf-8', errors='replace') if path.is_file() else None


def _json(path):
    text = _text(path)
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None  # A running writer can be between creating and filling a file.


def capture_sources(repo=ROOT):
    """Capture review excerpts and actual line numbers without importing runtime code."""
    engine = repo / 'vendor/aideal_engine/src/aideal'
    specs = {
        'setup': (repo / 'scripts/run_original_micro.py', 'prepare', None, None),
        'prompt': (engine / 'doc_check_execution.py', '_comprehension_execute',
                   'for attempt in range(', 'raw_response = invoke_text'),
        'model': (engine / 'llm.py', 'invoke_text', None, None),
        'observer': (repo / 'scripts/trace_original_micro.py', 'observe_provider_call', None, None),
        'scaffold': (engine / 'doc_check_inputs.py', '_fill_scaffold', None, None),
        'execution': (engine / 'doc_check_execution.py', '_comprehension_execute',
                      'scala = _fill_scaffold', 'if ran:'),
        'process': (engine / 'execution.py', 'run_command', None, None),
        'feedback': (engine / 'doc_check_execution.py', '_comprehension_execute',
                     'if ran:', 'metrics[entry.name] = {'),
        'history': (engine / 'error_log.py', 'failures_for', None, None),
        'summary': (engine / 'doc_check_execution.py', '_comprehension_execute',
                    'metrics[entry.name] = {', 'if (last.get('),
        'bank_candidate': (engine / 'task_generator.py', 'generate_tasks', None, None),
        'bank_validation': (repo / 'workflow/evaluation_setup.py', 'validate_bank', None, None),
        'alias_context': (repo / 'workflow/improvement_context.py', 'preview_improvements', None, None),
        'alias_proposal': (repo / 'workflow/improvement_suggestions.py', 'propose_improvements', None, None),
        'native_hint_proposal': (repo / 'workflow/native_hints.py', 'propose_native_hints', None, None),
        'native_hint_validation': (repo / 'workflow/native_hints.py', 'validate_native_hints', None, None),
    }
    result = {}
    for key, (path, name, begin, end) in specs.items():
        source = _text(path)
        if source is None:
            continue
        lines = source.splitlines()
        node = next((n for n in ast.walk(ast.parse(source))
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name), None)
        if node is None:
            continue
        start, stop = node.lineno, node.end_lineno
        if begin:
            # In this function an earlier resume branch also assigns metrics;
            # take the final assignment for the aggregation review excerpt.
            matches = [i + 1 for i in range(start - 1, stop) if begin in lines[i]]
            if matches:
                start = matches[-1] if key == 'summary' else matches[0]
        if end:
            matches = [i + 1 for i in range(start, stop) if end in lines[i]]
            stop = matches[0] if matches else min(stop, start + 75)
        result[key] = {
            'path': str(path), 'start': start, 'text': '\n'.join(lines[start - 1:stop]),
            'sha256': hashlib.sha256(source.encode()).hexdigest(),
            'highlights': [i + 1 for i in range(start - 1, stop)
                           if any(term in lines[i] for term in (
                               'for attempt in range(', 'known =', 'load_prompt(',
                               'invoke_text(', 'run_command(', '_classify_error(',
                               'log.append(', 'if ran:', 'break', 'metrics[entry.name] ='))],
        }
    return result


def development_workflows(repo=ROOT):
    """Describe adjacent workflows and their evidence boundary for the viewer."""
    task_prompt = repo / 'vendor/aideal_engine/src/aideal/default_prompts/aideal/tasks_generate.md'
    alias_prompt = repo / 'prompts/improvement_suggestions.md'
    hint_prompt = repo / 'prompts/native_hint_development.md'
    return {
        'notice': (
            'These are development-workflow references from the current checkout. '
            'They are not evidence that the selected audience trace executed them.'
        ),
        'test_bank': {
            'status': 'PLANNED two-agent author/reviewer; not implemented in the current code',
            'current_implementation': (
                'One author call creates puzzle candidates only. A developer must still supply '
                'fixtures, reference programs, private oracles, negative controls and held-out splits. '
                'AIDEAL then executes deterministic controls before hashing and freezing the bank.'
            ),
            'planned_steps': [
                'Agent 1 proposes a task from a canonical API row, project profile and fixture registry.',
                'Deterministic checks reject malformed or out-of-scope candidates.',
                'Agent 2 reviews ambiguity, leakage, feasibility, fixture needs and oracle risk.',
                'A trusted implementation supplies reference, oracle, wrong-output and no-target-call controls.',
                'AIDEAL executes every control; a human reviews holdout and overlap provenance.',
                'Only then does AIDEAL hash and freeze the evaluation bank.',
            ],
            'reviewer_prompt': 'Not present. No reviewer model role is implemented.',
            'current_author_prompt': {'path': str(task_prompt), 'text': _text(task_prompt)},
            'code': [
                'vendor/aideal_engine/src/aideal/task_generator.py::generate_tasks',
                'workflow/evaluation_setup.py::validate_bank',
            ],
        },
        'aliases': {
            'status': 'IMPLEMENTED development workflow; not run in this Original-document trace',
            'input': (
                'Pinned project profile, selected canonical API definitions, bounded source windows '
                'and explicitly selected development failures.'
            ),
            'model_output': 'Thin forwarding wrappers, interface descriptions and rationales; zero aliases is allowed.',
            'checks': (
                'Schema, target identity, name conflicts and syntax are checked first. Acceptance additionally '
                'requires canonical-versus-alias build and behavior controls before installation.'
            ),
            'prompt': {'path': str(alias_prompt), 'text': _text(alias_prompt)},
            'code': [
                'workflow/improvement_context.py::preview_improvements',
                'workflow/improvement_suggestions.py::propose_improvements',
                'workflow/evaluation_freeze.py::freeze_evaluation',
            ],
        },
        'embedded_native_hints': {
            'status': 'IMPLEMENTED schema 3 pipeline; no validated RDPro hint is attached to this trace',
            'input': (
                'An Original-development runtime failure, attributed function, exact diagnostic, signature '
                'and bounded source window.'
            ),
            'model_output': (
                'A structured proposal that appends concise [AIDEAL fix:...] guidance to an existing literal '
                'exception message inside the related function.'
            ),
            'checks': (
                'Baseline and candidate versions run trigger, corrected-use, valid-use and nearby-unrelated-error '
                'controls. The exception type and valid behavior must remain unchanged.'
            ),
            'evaluation_use': (
                'The modified library emits the guidance in its ordinary runtime diagnostic. That exact diagnostic '
                'enters the next repair prompt; the evaluator performs no separate hint lookup.'
            ),
            'prompt': {'path': str(hint_prompt), 'text': _text(hint_prompt)},
            'code': [
                'workflow/native_hints.py::propose_native_hints',
                'workflow/native_hints.py::validate_native_hints',
                'workflow/native_hints.py::install_native_hints',
            ],
            'legacy_note': (
                'Schema 2 source comments plus post-failure retrieval remain compatibility code. '
                'They are not the native-diagnostic mechanism selected by the current eight-arm design.'
            ),
        },
    }


def snapshot_sources(root, repo=ROOT):
    """Bind new trace views to the source that existed before their first request."""
    path = root / 'trace_sources.json'
    if not path.exists():
        path.write_text(json.dumps({'captured_at': datetime.now(timezone.utc).isoformat(),
                                   'sources': capture_sources(repo)}, indent=2) + '\n')


def _artifacts(directory, names):
    return [{'name': name, 'path': str(directory / name), 'uri': (directory / name).as_uri()}
            for name in names if (directory / name).is_file()]


def read_run(root):
    """Load observed records only; absent programs and attempts stay absent."""
    root = root.resolve()
    summary = _json(root / 'summary.json') or {}
    launch = _json(root / 'launch.json') or {}
    result = _json(root / 'result.json') or {}
    state = _json(root / 'trace_state.json') or {}
    manifest = _json(root / 'inputs/api_manifest.json')
    if manifest is None:
        manifest = _json(root / 'api_manifest.json')
    task_record = _json(root / 'inputs/task_record.json')
    api_record = _json(root / 'inputs/api_record.json')
    requests = sorted((root / 'execution').glob('run_*/attempt_*/request.json'))
    if not requests and not summary and not launch:
        # The tiny Python trace does not have launch.json; its manifest still
        # permits a useful input view before the first request exists.
        if not manifest:
            raise ValueError(f'No trace inputs or request evidence found: {root}')
    first = _json(requests[0]) if requests else {}
    api = summary.get('api') or launch.get('api') or (first or {}).get('api') or 'double'
    metric = result.get('metrics', {}).get(api, {})
    detail = result.get('details', {}).get(api, {})
    rounds = detail.get('rounds', []) if isinstance(detail, dict) else []
    mode = summary.get('mode') or state.get('mode') or ('scripted' if launch.get('mode') == 'trace-mock'
                                 or (first or {}).get('provider') == 'mock'
                                 or (not launch and _json(root / 'api_manifest.json') == ['double']) else 'live')
    attempts = []
    latest = {}
    for request_path in requests:
        request = _json(request_path) or {}
        if request.get('api') == api:
            latest[request.get('round', 0)] = request_path.parent
    bound = set(metric.get('attempt_evidence') or [])
    previous = ''
    for path in requests:
        req = _json(path)
        if not req or req.get('api') != api:
            continue
        directory = path.parent
        program = next(iter(sorted(directory.glob('*.scala')) + sorted(directory.glob('*.java'))
                            + sorted(directory.glob('*.py')) + sorted(directory.glob('*.sql'))), None)
        provider = _json(directory / 'provider.json')
        observation = _json(directory / 'trace_provider.json')
        process = _json(directory / 'execution.json')
        process_observation = _json(directory / 'trace_execution.json')
        response = _text(directory / 'response.txt')
        if response is None:
            response = _text(directory / 'trace_response.txt')
        number = req.get('round', 0)
        leaf = str(api).rsplit('.', 1)[-1]
        call_lines = [line.strip() for line in (response or '').splitlines()
                      if leaf in line and '(' in line]
        # A resumed R0 may have several attempt directories. Never apply a
        # later success to an earlier denied request with the same round number.
        eligible = str(directory) in bound if bound else latest.get(number) == directory
        verdict = next((r for r in rounds if r.get('round') == number), None) if eligible else None
        if provider and provider.get('status') == 'error':
            verdict = {'round': number, 'status': 'fail', 'category': 'llm-error',
                       'error': provider.get('error', 'Provider request failed')}
        # Exact prompt differences expose what really reached the model. They
        # do not infer a diagnosis, add hidden source context, or fabricate hints.
        changes = '\n'.join(line[2:] for line in difflib.ndiff(previous.splitlines(), req.get('user', '').splitlines())
                            if line.startswith('+ ')) if previous else ''
        previous = req.get('user', '')
        attempts.append({
            'id': directory.name, 'round': number, 'role': 'audience' if number == 0 else 'fixer',
            'request': req, 'response': response, 'snippet': response,
            'program': _text(program) if program else None, 'api_call_lines': call_lines,
            'stdout': _text(directory / 'stdout.txt'), 'stderr': _text(directory / 'stderr.txt'),
            'execution': process or (process_observation.get('process') if process_observation else None),
            'execution_contract': _json(directory / 'execution_contract.json'),
            'provider_result': provider, 'trace_provider': observation,
            'trace_execution': process_observation, 'verdict': verdict,
            'feedback_added': changes, 'pending': provider is None and process is None,
            'artifacts': _artifacts(directory, ['request.json', 'response.txt', 'trace_response.txt',
                'provider.json', 'ApiTest.scala', 'Generated.py', 'execution.json', 'execution_contract.json', 'command.txt',
                'stdout.txt', 'stderr.txt', 'trace_provider.json', 'trace_execution.json']),
        })
        if attempts[-1]['stdout'] is None and process_observation:
            attempts[-1]['stdout'] = process_observation.get('stdout')
            attempts[-1]['stderr'] = process_observation.get('stderr')
    complete = summary.get('complete', result.get('run', {}).get('complete', False))
    status = summary.get('status') or metric.get('status') or 'in progress'
    if not complete and (metric.get('error_category') == 'llm-error' or any(
            (a['provider_result'] or {}).get('status') == 'error' for a in attempts)):
        status = 'provider error'
    library = summary.get('library') or launch.get('library')
    runtime_label = 'Python demo' if library == 'demo' or (not launch and api == 'double') else (library or 'RDPro')
    label = ('Scripted replies + real ' + runtime_label if mode == 'scripted' else 'Live Gemini')
    if mode == 'live' and status == 'provider error':
        label += ' · provider error'
    elif mode == 'live' and complete:
        label += ' · completed'
    model = summary.get('model') or launch.get('model') or (first or {}).get('model', 'not requested')
    provider = (first or {}).get('provider', 'mock' if mode == 'scripted' else 'google')
    snapshot = _json(root / 'trace_sources.json')
    scaffold = next(iter(sorted((root / 'inputs').glob('*scaffold*'))), root / 'scaffold.py')
    return {
        'id': root.name, 'label': label, 'root': str(root), 'api': api, 'mode': mode,
        'model': model, 'provider': provider, 'complete': complete, 'status': status,
        'stop_reason': summary.get('stop_reason') or state.get('label') or 'No final result recorded yet.',
        'summary': summary, 'launch': launch, 'api_manifest': manifest,
        'task_record': task_record, 'api_record': api_record,
        'documentation': _text(root / 'inputs/selected_documentation.txt'),
        'scaffold': _text(scaffold), 'trace_log': _text(root / 'trace.log') or '',
        'attempts': attempts,
        'artifacts': _artifacts(root, ['SUMMARY.md', 'summary.json', 'result.json', 'REPORT.md',
            'trace.log', 'launch.json', 'configs/aideal.yaml', 'inputs/api_manifest.json',
            'inputs/selected_documentation.txt', 'inputs/task_record.json', 'inputs/api_record.json',
            'logs/error_log.jsonl', 'logs/errors.jsonl',
            'trace_sources.json', 'trace_state.json', 'review_notes.json']),
        'review_notes': _json(root / 'review_notes.json') or [],
        'sources': snapshot.get('sources') if snapshot else None,
        'source_note': (f'Source snapshot captured before requests at {snapshot["captured_at"]}. '
                        'Open-in-editor links point to the current working file.' if snapshot else
                        'Historical trace: source excerpts are from the checkout when this viewer was built. '
                        'They are review aids, not a recorded observer-source snapshot.'),
    }


def build_trace_view(roots, output, repo=ROOT):
    """Render a self-contained report; JSON escaping prevents evidence becoming HTML."""
    runs = [read_run(Path(root)) for root in roots]
    payload = {'built_at': datetime.now(timezone.utc).isoformat(), 'runs': runs,
               'development': development_workflows(repo),
               'sources': capture_sources(repo), 'source_note': 'Read each run’s source-snapshot note.'}
    template = (repo / 'docs/templates/trace_view.html').read_text()
    encoded = json.dumps(payload, ensure_ascii=False).replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
    encoded = encoded.replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    if template.count('__TRACE_DATA__') != 1:
        raise ValueError('Trace template must contain one data placeholder')
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.html.tmp')
    temporary.write_text(template.replace('__TRACE_DATA__', encoded), encoding='utf-8')
    temporary.replace(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, action='append', required=True, help='Saved trace folder; repeat to compare runs')
    parser.add_argument('--output', type=Path, help='Default is TRACE.html in the first run folder')
    args = parser.parse_args()
    print(build_trace_view(args.run, args.output or args.run[0] / 'TRACE.html'))


if __name__ == '__main__':
    main()

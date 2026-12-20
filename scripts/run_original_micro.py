#!/usr/bin/env python3
"""Inspect libraries, prepare inputs, or run native tests with the original documentation."""
from __future__ import annotations

import argparse
import glob
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'vendor/aideal_engine/src'))

import yaml
from aideal.config import load_config
from aideal.api_discovery import public_api_surface
from aideal.api_registry import relocated_inventory_binding, inventory_runtime_bindings
from aideal.doc_check_comprehension import comprehension_check
from aideal.doc_check_execution import prepare_environment
from aideal.readme_agent import ApiEntry
from aideal.doc_check_inputs import _execute_sample_data, fixture_input_paths
from aideal.doc_check_sources import _load_manifest
from aideal.original_documentation import original_document_paths
from aideal.doc_check_provenance import _sha256_files
from aideal.fixreport import write_report
from aideal.llm import reset_usage
from aideal.profile import load_profile, missing_fields
from scripts.analyze_results import save_original_report
from workflow.execution import atomic_json, ownership
from workflow.evaluation_setup import assert_review_released


def write_once(path, content):
    """A prepared run can resume only with the same settings and copied inputs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f'Prepared input changed. Choose a new output root: {path}')
    else:
        path.write_bytes(content)


def resolve_inputs(cfg):
    """Use the runner's own fixture rules before moving YAML to the run directory."""
    execution = cfg.comprehension['execute']
    # Keep plain paths plain until the prepared worker applies local_uris.
    data, _, warnings = _execute_sample_data(cfg, dict(execution, local_uris=False))
    if warnings:
        raise ValueError('Invalid fixture inputs: ' + ' | '.join(warnings))
    return data, fixture_input_paths(data, execution.get('output_bindings'))


def scan_library(spec, destination):
    """Inspect source and runner settings without importing user code or choosing tasks."""
    from aideal.doc_check_execution import inspect_launcher
    from workflow.scaffolding import scaffold_spec

    cfg = load_config(spec['base_config'])
    execution = cfg.comprehension.get('execute') or {}
    cfg.comprehension['execute'] = execution
    if spec.get('execute_command'):
        execution['command'] = spec['execute_command']
    # Discovery must never invoke an optional model-based API selection policy.
    apis = sorted(public_api_surface(cfg, override_filter='all'))
    report = inspect_launcher(cfg)
    report.update(apis=apis, discovered=len(apis), required_imports=execution.get('required_imports', []),
                  required_tools=execution.get('required_tools', []))
    issues = report['issues']
    if not apis:
        issues.append('No public APIs discovered. Check the source paths or inventory.')
    source = spec.get('source_link', {}).get('target')
    if source and not Path(source).is_dir():
        issues.append(f'Missing source checkout: {source}')
    for path in spec.get('runtime_artifacts', []):
        if not Path(path).is_file():
            issues.append(f'Missing runtime artifact: {path}')
    if not execution.get('scaffold'):
        # Keep a draft outside the library. A person must confirm imports and checks.
        _, draft = scaffold_spec(spec['base_config'])
        path = destination / 'draft' / draft['filename']
        write_once(path, draft['text'].encode())
        report['draft'] = str(path)
        issues.append(f'Review the draft, then configure execute.scaffold: {path}')
    report['status'] = 'blocked' if issues else 'checked'
    if issues:
        report['reason'] = ' | '.join(issues)
    return report


def planned_inputs(spec):
    """Validate the reviewed manifest without silently paying for API filtering."""
    cfg = load_config(spec['base_config'])
    if (cfg.surface_filter or '').lower() in ('intent_llm', 'intended_llm'):
        raise ValueError('Freeze API selection first and use surface_filter: all for this batch')
    names = _load_manifest(cfg, spec['manifest'])
    if not names:
        raise ValueError('The API manifest is empty')
    return cfg, names


def prepare(spec, destination, model, sample, *, max_fix_rounds=0, api=None, mode='baseline'):
    """Isolate run outputs; optionally scope a review trace to one exact API.

    The batch launcher uses the unchanged R0 defaults. Trace callers must name
    their mode so mock responses and live repairs cannot look like baseline data.
    """
    if mode not in ('baseline', 'repair-study', 'trace-mock', 'trace-live'):
        raise ValueError('Unknown Original launch mode')
    if not isinstance(max_fix_rounds, int) or max_fix_rounds < 0:
        raise ValueError('max_fix_rounds must be a non-negative integer')
    if mode == 'baseline' and max_fix_rounds != 0:
        raise ValueError('Baseline launches use zero repairs')
    if mode == 'repair-study' and max_fix_rounds not in (1, 2):
        raise ValueError('A repair study allows one or two repairs')
    if api is not None and sample is not None:
        raise ValueError('Use sample=None when selecting an exact API')
    if mode.startswith('trace-') and not api:
        raise ValueError('A trace mode requires one exact API name')
    original, names = planned_inputs(spec)
    if missing := missing_fields(load_profile(original)):
        raise ValueError(f'Project profile is missing {missing}')
    if api is not None and api not in names:
        raise ValueError(f'API {api!r} is not in the configured manifest: {names}')
    documentation_paths = original_document_paths(original)
    if not original.original_readme_files and not documentation_paths:
        raise ValueError('No original documentation resolved')
    link_name = spec['source_link']['name']
    if not link_name or Path(link_name).name != link_name or link_name in ('..', 'inputs', 'configs', 'execution', 'logs', 'docs'):
        raise ValueError('source_link.name must be an unused directory name in the batch')
    source = Path(spec['source_link']['target']).resolve()
    if not source.is_dir():
        raise ValueError(f'Missing source checkout: {source}')
    # Fail before any model request if a listed Java executable or dependency is absent.
    runtime_artifacts = [Path(p) for p in spec.get('runtime_artifacts', [])]
    missing = [str(p) for p in runtime_artifacts if not p.is_file()]
    if missing:
        raise ValueError('Missing runtime artifacts: ' + ', '.join(missing))
    destination.mkdir(parents=True, exist_ok=True)
    link = destination / link_name
    if link.is_symlink() and link.resolve() == source:
        pass
    elif link.exists() or link.is_symlink():
        raise ValueError(f'Source link has an unexpected target: {link}')
    else:
        link.symlink_to(source, target_is_directory=True)

    raw = deepcopy(original.raw)
    raw.pop('extends', None)
    runtime_bindings = inventory_runtime_bindings(original)
    for relative, source_file in runtime_bindings:
        if not relative.is_absolute():
            write_once(destination / relative, source_file.read_bytes())
    # Source ownership is fixed at preparation; relocation must not widen it.
    origin = raw.get('codebase', {}).get('api_origin') or {}
    if origin.get('source_roots'):
        origin['source_roots'] = [str((original.root / p).resolve()) for p in origin['source_roots']]
    inventory = (raw.get('codebase') or {}).get('api_inventory')
    inventory_path = (original.root / inventory).resolve() if inventory else None
    if inventory_path is not None:
        # Even an already absolute provenance binding must be copied into the
        # new run. Relocation returning None means the bytes need no edit.
        relocated = relocated_inventory_binding(original)
        content = relocated[0] if relocated is not None else inventory_path.read_bytes()
        write_once(destination / 'inputs/api_inventory.json', content)
        raw['codebase'].update(api_inventory='inputs/api_inventory.json',
                               api_inventory_sha256=hashlib.sha256(content).hexdigest())
    files = raw.setdefault('files', {})
    # Retain original documentation inputs. All output-bearing paths are new.
    files['original_readme'] = [str(p) for p in original.original_readme_files]
    if files.get('original_doc_manifest'):
        files['original_doc_manifest'] = str((original.root / files['original_doc_manifest']).resolve())
    for field in ('prompts_dir', 'integration_tasks', 'aliases'):
        if files.get(field):
            files[field] = str((original.root / files[field]).resolve())
    profile = original.root / files.get('project_profile', 'configs/project_profile.yaml')
    write_once(destination / 'configs/project_profile.yaml', profile.read_bytes())
    files.update(project_profile='configs/project_profile.yaml',
                 llm_readme='docs/catalog-unused-for-original.md',
                 notes_to_self='docs/notes_to_self.md', error_log='logs/error_log.jsonl')
    provider = 'mock' if mode == 'trace-mock' else 'google'
    if mode == 'trace-mock':
        model = 'offline-rdpro-trace'
    # Keep an explicitly reviewed cap for this model; otherwise allow up to
    # 8192 output tokens. Input distillation does not set this output allowance.
    selected_spec = original.registry.get(original.roles.get('audience', ''))
    cap = (selected_spec.max_output_tokens if selected_spec is not None and selected_spec.model == model
           and selected_spec.provider == provider else None) or 8192
    raw['models'] = {'registry': {'selected': {'provider': provider, 'model': model,
                                            'max_output_tokens': cap}},
                     'roles': {role: 'selected' for role in ('author', 'audience', 'fixer')}}
    execution = raw['comprehension']['execute']
    if not execution.get('scaffold'):
        raise ValueError('Run --scan and review the scaffold before preparing this library')
    scaffold = (original.root / execution['scaffold']).resolve()
    write_once(destination / 'inputs' / scaffold.name, scaffold.read_bytes())
    execution.update(scaffold=f'inputs/{scaffold.name}', work_dir='execution',
                     output_dir='execution/output', max_fix_rounds=max_fix_rounds,
                     stop_on_provider_error=True, auto_report=False)
    if spec.get('execute_command'):
        execution['command'] = spec['execute_command']
    for field in ('build_cwd', 'jars', 'spark_jars', 'runtime_profile'):
        if execution.get(field):
            if not isinstance(execution[field], str):
                raise ValueError(f'execute.{field} must be a path or glob string')
            execution[field] = str(original.root / execution[field])
    if execution.get('build'):
        raise ValueError('This launch needs a prebuilt runtime; inspect its build configuration first')
    if any(str(execution.get(k)).strip().lower() == 'auto' for k in ('preamble', 'io_hints')):
        raise ValueError('Use explicit execution setup for an Original run')
    # Resolve relative inputs against the source project once. Preserve explicit
    # URIs and package-resource records, and leave writable targets in the new run.
    data, fixtures = resolve_inputs(original)
    configured = execution.setdefault('sample_data', {})
    configured.pop('output_dir', None)  # Use execution/output, even on a relocated launch.
    for name in fixtures:
        value = configured.get(name)
        if not isinstance(value, dict):
            configured[name] = data[name]
        elif 'path' in value and not {'package', 'resource'}.intersection(value):
            value['path'] = data[name]
    raw['comprehension']['class_context'] = False
    # Preserve the reviewed context budget. Some versioned API reference
    # entries exceed the legacy 12,000-character default and must not be cut.
    raw['comprehension']['relevant_doc_chars'] = original.comprehension.get('relevant_doc_chars', 12000)
    # Refuse resume if code, documentation, fixtures, or runner contents changed.
    # Symlinks save disk space; these hashes bind their contents to this run.
    inputs = (list(original.original_readme_files) + list(documentation_paths)
              + [source_file for _, source_file in runtime_bindings])
    if inventory_path is not None:
        inputs.append(destination / 'inputs/api_inventory.json')
    for pattern in original.source_globs:
        inputs.extend(Path(p) for p in glob.glob(str(original.root / pattern), recursive=True))
    inputs.extend(path for path in fixtures.values() if path is not None)
    inputs.extend(runtime_artifacts)
    if execution.get('runtime_profile'):
        inputs.append(Path(execution['runtime_profile']))
    if files.get('prompts_dir') and Path(files['prompts_dir']).exists():
        inputs.extend(p for p in Path(files['prompts_dir']).rglob('*') if p.is_file())
    engine = ROOT / 'vendor/aideal_engine'
    engine_files = [p for p in engine.rglob('*')
                    if p.is_file() and p.suffix in ('.py', '.md', '.txt', '.j2', '.jinja2', '.yaml')]
    # Bind launch options so a pilot cannot silently become a different run.
    identity = {'model': model, 'sample': sample, 'repairs': max_fix_rounds, 'trials': 1,
                'documentation': 'original', 'doc_scope': 'relevant',
                'base_config': spec['base_config'], 'source': str(source),
                'input_files': _sha256_files(inputs), 'engine': _sha256_files(engine_files),
                'launcher_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if api is not None or mode != 'baseline':
        identity.update(api=api, mode=mode)
    remote = sorted(name for name, path in fixtures.items() if path is None)
    if remote:
        identity['unverified_remote_inputs'] = remote
    write_once(destination / 'launch.json', (json.dumps(identity, indent=2) + '\n').encode())
    manifest_bytes = ((json.dumps([api]) + '\n').encode() if api is not None
                      else (original.root / spec['manifest']).read_bytes())
    write_once(destination / 'inputs/api_manifest.json', manifest_bytes)
    config = destination / 'configs/aideal.yaml'
    write_once(config, yaml.safe_dump(raw, sort_keys=False).encode())
    cfg = load_config(config)
    selected = _load_manifest(cfg, str(destination / 'inputs/api_manifest.json'))
    return cfg, selected


def record_setup_block(destination, result):
    """Keep setup diagnostics separate from the last measured result on resume."""
    if result.get('status') not in ('blocked_setup', 'blocked_inputs', 'blocked_dependencies'):
        return None
    atomic_json(destination / 'setup_blocked.json', result)
    return {'status': 'blocked', 'stage': result['status'],
            'reason': result['details']['error'], 'recorded': 0, 'output': str(destination)}


def run_library(cfg, destination, sample):
    """The engine rechecks the worker and retries only failed programs within the limit."""
    assert_review_released(destination)
    log = destination / 'console.log'
    print(f'  Progress log: {log}', flush=True)
    os.environ['MPLCONFIGDIR'] = str(destination / 'cache/matplotlib')
    reset_usage()
    with log.open('a', buffering=1) as stream, redirect_stdout(stream), redirect_stderr(stream):
        result = comprehension_check(
            cfg, doc_source='original', execute=True, show_code=True,
            class_context=False, max_fix_rounds=cfg.comprehension['execute']['max_fix_rounds'], resume=True,
            doc_scope='relevant', sample=sample,
            manifest=str(destination / 'inputs/api_manifest.json'))
        if blocked := record_setup_block(destination, result):
            return blocked
        atomic_json(destination / 'result.json', result)
        if result.get('metrics'):
            write_report(cfg, destination / 'result.json', out_path=destination / 'REPORT.md')
    metrics = result.get('metrics', {})
    expected = result.get('run', {}).get('api_count', 0)
    errors = [row.get('error_category') or '' for row in metrics.values()]
    provider_errors = sum(code == 'llm-error' or code.startswith('provider-') for code in errors)
    complete = (bool(expected) and len(metrics) == expected and not provider_errors and 'infra' not in errors
                and result.get('run', {}).get('complete', True))
    return {'status': 'completed' if complete else 'incomplete', 'selected': expected,
            'recorded': len(metrics), 'provider_errors': provider_errors,
            'passes': sum(row.get('status') == 'pass' for row in metrics.values()),
            'score_with_infra': result.get('score_with_infra'), 'output': str(destination)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=ROOT / 'configs/original_micro_libraries.yaml')
    parser.add_argument('--output', type=Path, required=True, help='New batch directory; reuse to resume')
    parser.add_argument('--model', default='gemini-3.1-flash-lite')
    parser.add_argument('--libraries', nargs='+', help='Default includes all catalog libraries')
    parser.add_argument('--sample', type=int, help='Optional small pilot API count per library')
    parser.add_argument('--repairs', type=int, choices=(0, 1, 2), default=0,
                        help='Maximum repairs after a failed initial program. Default 0.')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--scan', action='store_true', help='Inspect public APIs, launcher and scaffold without running them')
    modes.add_argument('--prepare', action='store_true', help='Prepare isolated inputs and check dependencies without model calls')
    modes.add_argument('--run', action='store_true', help='Run Original examples with the chosen repair limit. Uses API credits.')
    args = parser.parse_args()
    if args.sample is not None and args.sample < 1:
        parser.error('--sample must be positive')
    if not args.catalog.is_file():
        parser.error('Supply --catalog with the library paths on this machine')
    catalog = yaml.safe_load(args.catalog.read_text())
    if not isinstance(catalog, dict) or not catalog:
        parser.error('Expected a nonempty mapping of library names to settings')
    libraries = args.libraries or list(catalog)
    for name in libraries:
        if (not isinstance(name, str) or not name or Path(name).name != name
                or name in ('..', 'analysis', 'summary.json', 'scan.json', 'preparation.json', '.lock')):
            parser.error(f'Invalid library directory: {name!r}')
    unknown = set(libraries) - set(catalog)
    if unknown or len(libraries) != len(set(libraries)):
        parser.error('Select unique known libraries: ' + ', '.join(map(str, catalog)))
    if args.run and not (os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY')):
        parser.error('Set GOOGLE_API_KEY or GEMINI_API_KEY in this terminal before --run')
    if args.run and not os.getenv('GOOGLE_API_KEY'):
        os.environ['GOOGLE_API_KEY'] = os.environ['GEMINI_API_KEY']
    output = args.output.resolve()
    stage = 'scan' if args.scan else 'prepare' if args.prepare else 'run' if args.run else 'plan'
    print(f'{stage.upper()} | {len(libraries)} libraries | {output}', flush=True)
    if not args.scan:
        print(f'Original documentation | R0 + up to {args.repairs} repairs | one trial | {args.model}')
    with ownership(output) if stage != 'plan' else nullcontext():
        return process_catalog(args, catalog, libraries, output)


def process_catalog(args, catalog, libraries, output):
    """A setup refresh must never erase the last execution summary or scores."""
    summary = output / 'summary.json'
    results = {name: {'status': 'not_started', 'repairs': args.repairs} for name in libraries}
    if args.run and summary.exists():
        previous = json.loads(summary.read_text())
        if any(row.get('repairs', 0) != args.repairs for row in previous.values()):
            raise ValueError('Repair limit changed. Choose a new batch directory.')
        # A resume restricted to one library retains all other libraries in the report.
        results.update(previous)
    for name in libraries:
        spec = catalog[name]
        destination = output / name
        try:
            if not isinstance(spec, dict):
                raise ValueError('Expected library settings')
            if spec.get('blocked'):
                raise ValueError(spec['blocked'])
            if args.scan:
                row = scan_library(spec, destination)
            elif args.prepare or args.run:
                cfg, names = prepare(spec, destination, args.model, args.sample,
                                     max_fix_rounds=args.repairs,
                                     mode='repair-study' if args.repairs else 'baseline')
                if args.prepare:
                    # Run trusted setup checks only. Never ask for a candidate at this stage.
                    entries = [ApiEntry(api, '', '', '') for api in names]
                    setup = prepare_environment(cfg, entries, args.sample, 42, 'original')
                    row = record_setup_block(destination, setup)
                    if not row:
                        row = {'status': 'prepared', 'environment': 'ready', 'manifest_names': len(names),
                               'worker_check': setup.get('python_probe') or 'launcher_and_artifacts',
                               'selected': len(setup['selected']), 'output': str(destination)}
                else:
                    results[name] = {'status': 'running', 'repairs': args.repairs}
                    atomic_json(summary, results)
                    row = run_library(cfg, destination, args.sample)
            else:
                _, names = planned_inputs(spec)
                row = {'status': 'planned', 'selected': min(args.sample or len(names), len(names))}
        except (OSError, ValueError, RuntimeError, KeyError, yaml.YAMLError) as exc:
            row = {'status': 'blocked', 'reason': str(exc)}
        results[name] = row
        detail = row.get('reason') or f"{row.get('discovered', row.get('selected', 0))} APIs"
        print(f"{name}: {row['status']} — {detail}", flush=True)
        if spec and isinstance(spec, dict) and spec.get('scope_note'):
            print('  ' + spec['scope_note'], flush=True)
        if args.scan:
            atomic_json(output / 'scan.json', results)
        elif args.prepare:
            row.update(repairs=args.repairs, model=args.model)
            atomic_json(output / 'preparation.json', results)
        elif args.run:
            row.update(repairs=args.repairs, model=args.model)
            atomic_json(summary, results)
            # Stage 4 reads completed evidence. It never launches another trial.
            save_original_report(output, results, args.repairs)
            if row.get('provider_errors'):
                print('Provider access failed. Fix access and repeat the same command to resume.', flush=True)
                break
    if args.prepare:
        # Keep compatibility with setup clients until the first actual run.
        if not summary.exists() or all(item.get('status') in ('prepared', 'blocked')
                                       for item in json.loads(summary.read_text()).values()):
            atomic_json(summary, results)
    if args.run:
        print('Native results:', output / 'analysis/index.html')
    return 2 if any(results[name]['status'] in ('blocked', 'incomplete') for name in libraries) else 0


if __name__ == '__main__':
    raise SystemExit(main())

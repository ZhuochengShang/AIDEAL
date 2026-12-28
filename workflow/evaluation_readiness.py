"""One local, offline launch check for README and multi-condition evaluations."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .ablation import bind, digest
from .execution import checker_environment

# Run in the selected interpreter. The controller's imports prove nothing
# about a checker or provider installed in another virtual environment.
_PROBE = """
import hashlib, importlib, json, sys
from pathlib import Path
modules = {}
for name in json.loads(sys.argv[1]):
    module = importlib.import_module(name)
    modules[name] = [str(getattr(module, '__version__', 'unknown')), getattr(module, '__file__', None)]
if 'google.genai' in modules:
    from google.genai import Client, types
    from google.genai.types import GenerateContentConfig, HttpOptions, HttpRetryOptions, ThinkingConfig
    HttpOptions(retry_options=HttpRetryOptions(attempts=1))
if 'openai' in modules:
    from openai import OpenAI
# Only return a digest of the environment. Local paths, wheel URLs or the
# complete inventory of unrelated packages do not belong in shared reports.
# Read the active import paths in order, including any overlay installations.
inventory = hashlib.sha256()
for root in dict.fromkeys(sys.path):
    directory = Path(root)
    if not directory.is_dir():
        continue
    for info in sorted(directory.glob("*.dist-info")):
        inventory.update(info.name.encode() + bytes(1))
        for name in ("METADATA", "RECORD"):
            path = info / name
            if path.is_file():
                inventory.update(hashlib.sha256(path.read_bytes()).digest())
# A package may have been edited in place without updating its version or
# installation record. Include the actual code loaded by the declared imports.
loaded = hashlib.sha256()
if modules:
    for name, module in sorted(sys.modules.copy().items()):
        origin = getattr(module, "__file__", None)
        if origin and Path(origin).is_file():
            loaded.update(name.encode() + bytes(1))
            with open(origin, "rb") as src:
                for block in iter(lambda: src.read(1024 * 1024), b""):
                    loaded.update(block)
print(json.dumps(dict(prefix=sys.prefix, python=sys.version, imports=modules,
                      inventory_sha256=inventory.hexdigest(), loaded_sha256=loaded.hexdigest())))
"""


def _runtime(item, role, launching):
    """Record the actual executable and dependencies. Never run the provider here."""
    command = item['command']
    launcher = Path(command[0])
    if not os.access(launcher, os.X_OK):
        raise ValueError(f'{role}: launcher is no longer executable: {launcher}')
    receipt = {'launcher': str(launcher), 'binary': bind(launcher), 'tools': {}}
    imports = item.get('required_imports', [])
    tools = item.get('required_tools', [])
    for names in (imports, tools):
        if not isinstance(names, list) or any(not isinstance(s, str) or not s.strip() for s in names):
            raise ValueError(f'{role}: required_imports and required_tools must be lists of names')
    for name in tools:
        program = shutil.which(name)
        if not program:
            raise ValueError(f'{role}: required tool is unavailable: {name}')
        receipt['tools'][name] = bind(program)
    required = set(imports)
    keys = ()
    if role == 'model':
        scripts = {Path(arg).name for arg in command}
        if scripts & {'model_adapter.py', 'gemini_flash_adapter.py',
                      'workflow.model_adapter', 'workflow.gemini_flash_adapter'}:
            if scripts & {'gemini_flash_adapter.py', 'workflow.gemini_flash_adapter'} and item.get('name') != 'gemini-3-flash-preview':
                raise ValueError('Use the general model adapter for models other than gemini-3-flash-preview')
            required.add('google.genai')
            keys = ('GOOGLE_API_KEY', 'GEMINI_API_KEY')
        elif scripts & {'openai_codex_adapter.py', 'workflow.openai_codex_adapter'}:
            required.add('openai')
            keys = ('OPENAI_API_KEY',)
    if not re.fullmatch(r'python(?:[0-9.]+)?', launcher.resolve().name, re.I):
        if required:
            raise ValueError(f'{role}: supply the Python interpreter explicitly for SDK/import checks')
        return receipt
    # Match Python startup options that affect package visibility.
    flags = []
    for arg in command[1:]:
        if arg not in {'-B', '-E', '-I', '-O', '-OO', '-s', '-S', '-u', '-P'}:
            break
        flags.append(arg)
    try:
        result = subprocess.run([str(launcher), *flags, '-B', '-c', _PROBE, json.dumps(sorted(required))],
                                capture_output=True, text=True, timeout=60, check=True,
                                env=checker_environment())
        receipt['interpreter'] = json.loads(result.stdout.splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as error:
        raise ValueError(f'{role}: Python probe failed for {launcher}, required {sorted(required)}') from error
    if launching and keys and not any(os.environ.get(key, '').strip() for key in keys):
        raise ValueError('Missing provider credentials. Set ' + ' or '.join(keys))
    return receipt


def _checker_contract(condition):
    """Allow the treatment checkout to vary while keeping checker code and flags fixed."""
    adapter = condition['adapter']
    root = condition['source']['worktree']

    def normalize(value):
        if value == root:
            return '<library>'
        if value.endswith('.runtime.json') and Path(value).is_file():
            settings = json.loads(Path(value).read_text())
            if isinstance(settings, dict) and settings.get('root') == root:
                return {**settings, 'root': '<library>'}
        return value

    return {**adapter, 'command': [normalize(arg) for arg in adapter['command']],
            'artifacts': [normalize(arg) for arg in adapter['artifacts']]}


def runtime_snapshot(study, *, launching=False):
    """Bind one model, context policy and checker to the bank before spending tokens."""
    cfg = study['config']
    if 'conditions' in cfg:
        contracts = set()
        for arm, condition in cfg['conditions'].items():
            if set(condition) & ({'model', 'common', 'bank', 'system_prompt', 'prompt'} | set(cfg['common'])):
                raise ValueError(f'{arm}: move per-condition execution overrides into shared settings')
            contracts.add(digest(_checker_contract(condition)))
        if len(contracts) != 1:
            raise ValueError('Conditions must share one checker, flags and runtime settings')
        checker = next(iter(cfg['conditions'].values()))['adapter']
    else:
        checker = cfg['adapter']
    settings = ('KERAS_BACKEND', 'JAVA_HOME', 'JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS',
                'CLASSPATH', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONNOUSERSITE', 'LD_LIBRARY_PATH')
    return {'worker_settings_sha256': digest({k: os.environ.get(k) for k in settings}),
            'model': _runtime(cfg['model'], 'model', launching),
            'checker': _runtime(checker, 'checker', launching),
            'shared_settings_sha256': digest([study['system_prompt'], cfg['common'], cfg['model'],
                                              study['bank'], study['controller_sha256']])}

"""Validate and freeze a new study, or resume a trusted freeze and regenerate analysis."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import yaml
from workflow import evaluation_readme as readme, evaluation_conditions as conditions
from workflow.ablation import load
from workflow.execution import ownership
from workflow.evaluation_setup import assert_review_released
from analyze_results import independent, save_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument('--config', type=Path, help='Trusted study YAML or JSON. Runs control programs.')
    route.add_argument('--resume', action='store_true', help='Verify an existing study and continue.')
    parser.add_argument('--output', required=True, type=Path, help='Root with freeze/, results/ and analysis/')
    parser.add_argument('--execute', action='store_true', help='Allow the configured model and checker to run.')
    parser.add_argument('--max-units', type=int, help='Maximum task, condition and trial combinations this invocation.')
    parser.add_argument('--retry-provider', action='store_true', help='Grant one additional provider attempt budget on resume.')
    args = parser.parse_args()
    if args.retry_provider and not (args.resume and args.execute):
        parser.error('--retry-provider requires --resume --execute')
    if args.max_units is not None and (args.max_units<1 or not args.execute):
        parser.error('--max-units requires --execute and a positive number')
    root = args.output.expanduser().resolve()
    study = root/'freeze/frozen.json'
    assert_review_released(root)
    if args.resume and not study.is_file():
        parser.error('No freeze in that directory. Use --config to finish validation.')
    if args.config and (study.exists() or (root/'results').exists()):
        parser.error('This directory already contains a study. Use --resume or a new output.')
    with ownership(root):
        if args.config:
            config = yaml.safe_load(args.config.read_text())
            kinds = set(config).intersection(('readme_evaluation','condition_evaluation'))
            if len(kinds)!=1:
                parser.error('Expected exactly one supported evaluation section')
            freeze = readme.freeze_evaluation if 'readme_evaluation' in kinds else conditions.freeze_conditions
            freeze(args.config,study.parent)
        matched = 'backends' in load(study)
        opener, run = ((conditions.open_conditions,conditions.run_conditions) if matched
                       else (readme.open_frozen,readme.run_evaluation))
        frozen = opener(study)
        print('Verified study', frozen['study_sha256'], flush=True)
        print('Model',frozen['config']['model']['name'],flush=True)
        if not args.execute:
            print('Stopped before audience generation. Use --resume --execute with the same output.')
            return 0
        result = run(study,root/'results',max_units=args.max_units,retry_provider=args.retry_provider)
        save_report(independent(root/'results',study),root/'analysis')
        print(root/'analysis/index.html')
        counts = [m['status_counts'] for arm in result['metrics'].values() for m in arm.values()]
        if result['all_complete']:
            print('All selected trials have checked outcomes.')
            return 0
        if any(r.get('provider_pending') or r.get('unverified') for r in counts):
            print('Run paused. Inspect transport and checker records before retrying.',file=sys.stderr)
            return 2
        if any(r.get('not_run') for r in counts):
            print('Partial schedule. Resume with the same output.')
            return 3
        print('Schedule exhausted with unresolved generations. Keep these outcomes separate.',file=sys.stderr)
        return 4


if __name__ == '__main__':
    sys.exit(main())

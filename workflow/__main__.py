"""Attach libraries, version treatments, and evaluate matched study conditions."""
import argparse
import json
from pathlib import Path

from .ablation import ARMS
from .evaluation_inputs import EIGHT_ARMS
from .evaluation_report import verify
from .evaluation_setup import CONDITIONS

ROOT = Path(__file__).resolve().parents[1]


def main():
    # Entry point for scripts/aideal: read the command and its arguments.
    # Dispatch to preparation, development, evaluation or inspection, then
    # print that operation's result. Only the selected command is run.
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog='Earlier treatment commands remain callable by name. See docs/TREATMENT_WORKFLOW.md for migration.')
    sub = parser.add_subparsers(dest='command', required=True, metavar='COMMAND')
    from .development_cli import add_development_commands
    add_development_commands(sub)
    p = sub.add_parser('attach', help='Create an isolated clone and five real Git branches')
    p.add_argument('--repo', required=True)
    p.add_argument('--config', required=True, help='AIDEAL YAML configuration')
    p.add_argument('--output', required=True)
    p = sub.add_parser('prepare-study', help='Prepare YAML-bound condition records without cloning')
    p.add_argument('--config', required=True)
    p.add_argument('--output', required=True)
    p = sub.add_parser('status', help='Inspect a supplied study or show toolkit scope')
    p.add_argument('--study')
    sub.add_parser('serve', help='Expose the portable controller as an MCP tool server')
    p = sub.add_parser('verify', help='Verify a study archive against its recorded file hashes')
    p.add_argument('--archive', type=Path, default=ROOT,
                   help='Directory with evidence/manifest.json and configs/active_arm.json')
    p = sub.add_parser('freeze-conditions', help='Validate and freeze a five, six, eight condition or refactor comparison')
    p.add_argument('--config', required=True)
    p.add_argument('--output', required=True)
    p = sub.add_parser('run-conditions', help='Execute/resume a frozen treatment comparison')
    p.add_argument('--study', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--condition', choices=[*EIGHT_ARMS, 'refactor_only'])
    p.add_argument('--max-units', type=int)
    p.add_argument('--retry-provider', action='store_true')
    p = sub.add_parser('freeze-evaluation', help='Validate real oracle controls and freeze three README conditions')
    p.add_argument('--config', required=True)
    p.add_argument('--output', required=True)
    p = sub.add_parser('run-evaluation', help='Execute/resume a frozen three-README experiment')
    p.add_argument('--study', required=True, help='Path to frozen.json')
    p.add_argument('--output', required=True, help='Separate run directory; reuse it to resume')
    p.add_argument('--condition', choices=CONDITIONS)
    p.add_argument('--max-units', type=int, help='Bound work this invocation without changing the denominator')
    p.add_argument('--retry-provider', action='store_true', help='Explicitly allow another bounded batch of transport attempts; preserve all prior calls')
    p = sub.add_parser('freeze-d2', help='Validate a development/held-out split and freeze revised D2 documents without model calls')
    p.add_argument('--contract', required=True, help='Completed hash-bound D2 split contract JSON')
    p.add_argument('--output', required=True, help='New versioned freeze directory; it must not already exist')
    p = sub.add_parser('verify-d2', help='Verify a frozen D2 receipt and every bound input')
    p.add_argument('--frozen', required=True, help='Path to the D2 frozen.json receipt')
    p = sub.add_parser('validate-independent-bank', help='Run reference, wrong-output, and no-target controls without a model call')
    p.add_argument('--manifest', required=True, help='Candidate manifest with separate public and private banks')
    p.add_argument('--output', required=True, help='New evidence directory; it must not already exist')
    p = sub.add_parser('freeze-independent-bank', help='Freeze a twice-validated independent bank after human review')
    p.add_argument('--manifest', required=True)
    p.add_argument('--validation', required=True, action='append',
                   help='Passed VALIDATION.json; supply at least two in reviewed order')
    p.add_argument('--review', required=True, help='Human review receipt bound to the validations')
    p.add_argument('--output', required=True, help='New freeze directory; it must not already exist')
    p = sub.add_parser('verify-independent-bank', help='Verify a frozen independent-bank receipt and its bound inputs')
    p.add_argument('--frozen', required=True)
    args = parser.parse_args()

    # Development subcommands register a handler with the parser.
    # The study commands below dispatch by their command name.
    if getattr(args, 'development_handler', False):
        from .development_cli import run_development_command
        print(json.dumps(run_development_command(args), indent=2, ensure_ascii=False))
        return

    if args.command == 'serve':
        from .mcp_server import main as serve
        serve()
        return
    if args.command == 'freeze-conditions':
        from .evaluation_freeze import freeze_conditions
        result = freeze_conditions(args.config, args.output)
    elif args.command == 'run-conditions':
        from .evaluation_conditions import run_conditions
        result = run_conditions(args.study, args.output, args.condition, args.max_units, args.retry_provider)
    elif args.command == 'freeze-evaluation':
        from .evaluation_readme import freeze_evaluation
        result = freeze_evaluation(args.config, args.output)
    elif args.command == 'run-evaluation':
        from .evaluation_readme import run_evaluation
        result = run_evaluation(args.study, args.output, args.condition, args.max_units, args.retry_provider)
    elif args.command == 'freeze-d2':
        from .d2_freeze import freeze_d2
        result = freeze_d2(args.contract, args.output)
    elif args.command == 'verify-d2':
        from .d2_freeze import open_d2_freeze
        frozen = open_d2_freeze(args.frozen)
        result = {'verified': True, 'freeze_sha256': frozen['freeze_sha256'],
                  'library': frozen['library'], 'd2_documents': frozen['d2_documents'],
                  'development_cases': len(frozen['development']['case_ids']),
                  'held_out_cases': len(frozen['held_out']['case_ids'])}
    elif args.command == 'validate-independent-bank':
        from .independent_bank import validate_independent_bank
        result = validate_independent_bank(args.manifest, args.output)
    elif args.command == 'freeze-independent-bank':
        from .independent_bank import freeze_independent_bank
        result = freeze_independent_bank(args.manifest, args.validation, args.review, args.output)
    elif args.command == 'verify-independent-bank':
        from .independent_bank import open_independent_freeze
        frozen = open_independent_freeze(args.frozen)
        result = {'verified': True, 'freeze_sha256': frozen['freeze_sha256'],
                  'library': frozen['library'], 'source_revision': frozen['source_revision'],
                  'provider_calls': frozen['provider_calls']}
    elif args.command == 'attach':
        from .worktrees import attach
        result = attach(args.repo, args.config, args.output)
    elif args.command == 'prepare-study':
        from .preparation import prepare_study
        result = prepare_study(args.config, args.output)
    elif args.command == 'status':
        if args.study:
            from .preparation import prepared_study_status
            result = prepared_study_status(args.study)
        else:
            result = {
                'tool': 'AIDEAL', 'default_repository': None, 'conditions': list(ARMS),
                'entrypoint': 'attach --repo PATH --config YAML --output PATH',
                'evaluation_tasks': ['microtests', 'puzzles'],
                'readme_evaluation': 'freeze-evaluation then run-evaluation; requires configured oracle/model adapters',
                'd2_development': 'freeze-d2 then verify-d2; fresh evaluation uses design=d2_followup and the frozen receipt',
                'independent_banks': 'validate-independent-bank twice, review, freeze-independent-bank, then verify-independent-bank',
                'treatment_development': 'preview-library, propose-library, bundle-proposals, install-treatments',
                'native_hint_development': 'preview-native-hints, propose-native-hints, validate-native-hints, install-native-hints',
                'compatibility_commands': 'Earlier treatment commands remain callable; see docs/TREATMENT_WORKFLOW.md',
                'source_refactors': 'scan-duplicates, install-refactor, compare-duplicates; independent validation required',
                'condition_evaluation': 'freeze-conditions and run-conditions; explicit adapters, bank and source versions',
                'version_navigation': 'versions --study PATH',
                'automatic_library_validation': 'Library adapters, build artifacts and regression checks remain explicit',
            }
    elif args.command == 'verify':
        # A source checkout alone has no archived study or active treatment.
        try:
            result = verify(args.archive)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f'Cannot verify archive: {exc}. Use --archive PATH for a study '
                         'or run python3 scripts/check_project.py --output .local/checks for source checks.')
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.command == 'verify' and not result['verified']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()

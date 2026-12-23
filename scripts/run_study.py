"""Validate and freeze one study, then resume from verified trial records.

Validation runs trusted checker controls. The model is called only with --execute.
See docs/REPRODUCE.md for configuration, exit codes and output examples.
"""
import argparse
from pathlib import Path
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from workflow import evaluation_conditions, evaluation_readme
from workflow.ablation import load
from workflow.evaluation_setup import assert_review_released
from workflow.execution import ownership
from analyze_results import independent, save_report


def freeze_study(config_path, directory):
    """Route by the single evaluation section, then let its owner validate the schema."""
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    routes = {
        "readme_evaluation": evaluation_readme.freeze_evaluation,
        "condition_evaluation": evaluation_conditions.freeze_conditions,
    }
    sections = routes.keys() & config.keys() if isinstance(config, dict) else set()
    if len(sections) != 1:
        raise ValueError("Specify exactly one of readme_evaluation or condition_evaluation.")
    freeze = routes[sections.pop()]
    freeze(config_path, directory)


def completion_status(report):
    """Separate a completed comparison from transport problems and planned pauses."""
    if report["all_complete"]:
        print("All selected trials have checked outcomes.")
        return 0

    # Check every condition before reporting a partial schedule. A single blocked
    # checker or model request takes priority over other trials still in the queue.
    counts = [
        metrics["status_counts"]
        for condition in report["metrics"].values()
        for metrics in condition.values()
    ]
    if any(row.get("provider_pending") or row.get("unverified") for row in counts):
        print("Run paused. Inspect transport and checker records before retrying.", file=sys.stderr)
        return 2
    if any(row.get("not_run") for row in counts):
        print("Partial schedule. Resume with the same output.")
        return 3
    print("Schedule exhausted with unresolved generations. Keep these outcomes separate.",
          file=sys.stderr)
    return 4


def run(args):
    """Keep input checks, execution and report updates under one writer lock."""
    root = args.output.expanduser().resolve()
    study = root / "freeze" / "frozen.json"
    assert_review_released(root)
    if args.resume and not study.is_file():
        raise ValueError("No freeze in that directory. Use --config to finish validation.")

    with ownership(root):
        if args.config:
            if study.exists() or (root / "results").exists():
                raise ValueError("This directory already contains a study. Use --resume or a new output.")
            freeze_study(args.config.expanduser(), study.parent)

        # A treatment comparison pins one library build per backend. Both routes
        # share the same scheduler, repair loop and attempt record format.
        if "backends" in load(study):
            frozen = evaluation_conditions.open_conditions(study)
            execute = evaluation_conditions.run_conditions
        else:
            frozen = evaluation_readme.open_frozen(study)
            execute = evaluation_readme.run_evaluation
        print("Verified study", frozen["study_sha256"], flush=True)
        print("Model", frozen["config"]["model"]["name"], flush=True)
        if not args.execute:
            print("Stopped before audience generation. Use --resume --execute with the same output.")
            return 0

        results = root / "results"
        report = execute(study, results, max_units=args.max_units, retry_provider=args.retry_provider)
        save_report(independent(results, study), root / "analysis")
        print(root / "analysis" / "index.html")
        return completion_status(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--config", type=Path, help="Trusted study YAML or JSON. Runs control programs.")
    route.add_argument("--resume", action="store_true", help="Verify an existing study and continue.")
    parser.add_argument("--output", required=True, type=Path, help="Root with freeze/, results/ and analysis/")
    parser.add_argument("--execute", action="store_true", help="Allow the configured model and checker to run.")
    parser.add_argument("--max-units", type=int, help="Maximum trials this invocation, including their repairs.")
    parser.add_argument("--retry-provider", action="store_true", help="Grant an additional provider attempt budget on resume.")
    args = parser.parse_args()
    if args.retry_provider and not (args.resume and args.execute):
        parser.error("--retry-provider requires --resume --execute")
    if args.max_units is not None and (args.max_units < 1 or not args.execute):
        parser.error("--max-units requires --execute and a positive number")
    try:
        return run(args)
    except yaml.YAMLError as exc:
        # A parser error can echo sensitive configuration lines. Show only the location.
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        parser.error(f"Invalid YAML or JSON{where}. Check the study inputs.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())

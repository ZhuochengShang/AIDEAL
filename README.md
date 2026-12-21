# AIDEAL

**[Open the public dashboard](https://zhuochengshang.github.io/AIDEAL/)** · [Scala raster example](https://github.com/ZhuochengShang/AIDEAL/tree/main/evidence/rdpro-scala) · [tslearn validation](https://github.com/ZhuochengShang/AIDEAL/tree/main/evidence/tslearn)

AIDEAL measures how well a coding agent uses a library and which changes help it succeed. It compares documentation, executable aliases and guidance embedded in error messages under a common evaluation protocol.

[Start with the execution design](docs/EXECUTION_DESIGN.md) · [Experiment design](docs/AIDEAL_EXPERIMENT_DESIGN_EXPLAINED.md) · [Independent test banks](docs/INDEPENDENT_BANKS.md) · [Error review](docs/ERROR_REVIEW.md)

## Reproduce the paper counts

Run either command from the repository root with Python 3.10 or later. Both read public outcome summaries offline.

```sh
python3 scripts/native_metrics.py
python3 scripts/discovery_metrics.py
```

The [native comparison](evidence/native-2026-12-21/README.md) covers 47 completed configurations. The [discovery pilot](evidence/discovery-31/README.md) checks 31 puzzles under four settings. The summaries support the reported counts. Replaying private test cases requires the study files and runtimes.

## Try a repair and resume it offline

From the repository root, use Python 3.10 or later. This example uses scripted responses, a local checker and synthetic tasks. It makes no model requests.

```sh
python3 -m pip install -r requirements.txt
python3 scripts/reproduce_demo.py --output .local/demo --pause-after-first
python3 scripts/reproduce_demo.py --output .local/demo
python3 scripts/analyze_results.py --results .local/demo/results --output .local/demo/analysis
```

Open `.local/demo/analysis/index.html`. Compare the initial program, the checker feedback and the revised program under `.local/demo/results`. The [reproduction guide](docs/REPRODUCE.md) also describes the separate results package. Its measured trials are not part of this demo.

For a guided review, open [AIDEAL step by step](notebooks/AIDEAL_step_by_step.ipynb) or the [RDPro walkthrough](notebooks/RDPro_stage_a_walkthrough_2026-11-25.ipynb). The published notebooks start offline. Optional study-specific cells require local evidence or runtimes.

## Run AIDEAL in four stages

| Stage | What to check | Output |
|---|---|---|
| 1. Inspect the library | Scan the public APIs, locate the runner and inspect the program template (scaffold). | `scan.json` and any scaffold drafts |
| 2. Prepare the study | Select APIs, data, model, documentation and repair limit. Check the actual worker and validate test controls. | `preparation.json` for native runs or a frozen independent bank |
| 3. Execute | Start with Original. For each trial, stop on success or after the allowed repairs. Keep library resources fixed. | Requests, programs, diagnostics and outcomes |
| 4. Compare | Track first passes at R0 and new recoveries at R1 and R2. Compare library changes on matched tasks. | `analysis/index.html` and `analysis/rounds.csv` |

[Commands and workflow diagram](docs/EXECUTION_DESIGN.md) · [Original launcher](scripts/run_original_micro.py) · [Independent studies](scripts/run_study.py)

The [Original launcher](scripts/run_original_micro.py) defaults to one initial program. Use `--repairs 2` in a new batch to allow two repairs. A different README, alias or embedded hint starts a new condition. The [independent checker](workflow/evaluation_runner.py) evaluates fixed tasks separately from programs that supply their own checks.

## Compare resources

Use `python3 scripts/aideal --help` to inspect commands. Every real study needs its own library, runtime, inputs, model settings and writable evidence directory.

* **Documentation.** Supply Original, generated (D1) and optionally revised (D2) documentation to `freeze-evaluation` and `run-evaluation`. [D2 development](docs/D2_DEVELOPMENT.md) uses development evidence. Start new trials after changing documentation.
* **Aliases and hints.** Use `preview-library`, `propose-library` and `bundle-proposals` to review proposed resources. Install the README and alias bundle first. For embedded guidance, follow `preview-native-hints`, `propose-native-hints`, `validate-native-hints` and `install-native-hints`. Review, commit and rebuild the changed library before comparison. A proposal alone provides no performance evidence.
* **Matched tests.** `freeze-conditions` checks reference, wrong-output and missing-target programs against each backend. `run-conditions` runs the frozen workload. The eight configurations cross original or generated documentation with aliases on or off and hints on or off. Report incomplete configurations separately.
* **Version control.** `attach` prepares isolated library worktrees. `versions` shows their paths and revisions. A library version can serve multiple configurations when its executable resources agree. Preserve old results when a prompt, fixture, evaluator or library changes.
* **Optional refactoring.** `scan-duplicates` and `compare-duplicates` review related functions. `install-refactor` applies an explicit source manifest to a separate branch. Check API compatibility before reporting outcomes.

## Review recorded results

The December 20, 2026 audit covers 46 completed configurations from a study with 2,814 selected targets across six libraries. RDPro has separate Java and Scala banks. The [November study guide](experiments/2026-11-17-latest-stable-canonical/EXPERIMENT_GUIDE.md) and `CURRENT_STUDY.json` retain earlier inventory and launch details. Use the dated [failure review](docs/ERROR_REVIEW.md) for the later audit.

If you have a reviewed catalogue, build the offline dashboard locally. Supply the directory containing `Audit.json`, the CSV files and `passes/verified.csv`. Keep the adjacent analysis and tracker files for the optional views. Omit `--open` on a headless worker.

```sh
python3 scripts/dashboard.py --catalogue /path/to/reviewed-catalogue --open
```

Use `--status-json PATH` for a saved progress snapshot or `--lab` for the configured lab SSH environment. The generated `DASHBOARD.html` can contain individual trial records. Keep it private.

## Check the code

```sh
python3 -m pip install -r requirements-tests.txt
PYTHONPATH=vendor/aideal_engine/src:. python3 -m pytest -q tests
python3 scripts/build_code_map.py
node --test tests/test_code_map_ui.cjs
```

To save an offline check report with Python and interface test results, run `python3 scripts/check_project.py --tests --output .local/checks-01`. Use a new output directory for each report.

The generated `docs/CODE_MAP.html` and `docs/FUNCTION_INDEX.md` link functions to source. Keep model credentials outside source files. Preserve request, response and execution records in the study directory, including failures and unresolved attempts. Review any custom checker or generated code in an isolated runtime with limited access.

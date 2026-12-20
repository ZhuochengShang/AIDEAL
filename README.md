# AIDEAL

AIDEAL measures how well a coding agent uses a library and which changes help it succeed. It compares documentation, executable aliases and guidance embedded in error messages under a common evaluation protocol.

[Start with the execution design](docs/EXECUTION_DESIGN.md) · [Experiment design](docs/AIDEAL_EXPERIMENT_DESIGN_EXPLAINED.md) · [Independent test banks](docs/INDEPENDENT_BANKS.md) · [Error review](docs/ERROR_REVIEW.md)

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

## Follow a real experiment

| Stage | What to inspect | Where to start |
|---|---|---|
| Select the workload | Source API identities, documentation coverage, inputs and runtime | [Inventory](docs/QUALIFIED_API_INVENTORY.md) · [Launcher](scripts/run_original_micro.py) |
| Check the environment | Supplied data, dependencies and reference controls | [Input checks](vendor/aideal_engine/src/aideal/doc_check_inputs.py) · [Cluster controls](scripts/preflight_cluster_libraries.py) |
| Measure native use | The model writes an example and its own checks | [Prompt](prompts/comprehension_write_exec.md) · [Native loop](vendor/aideal_engine/src/aideal/doc_check_execution.py) |
| Develop resources | Author a README, propose aliases, validate hints against source | [README authoring](docs/README_GENERATION_RUN.md) · [Treatment workflow](docs/TREATMENT_WORKFLOW.md) |
| Freeze an independent bank | Validate the checker and pin task, version and model settings | [Inputs](workflow/evaluation_inputs.py) · [Freeze](workflow/evaluation_freeze.py) |
| Run matched conditions | Follow one trial in `run_unit`, then see how `run_study` schedules and resumes it | [Runner](workflow/evaluation_runner.py) · [Condition policy](workflow/evaluation_conditions.py) · [README policy](workflow/evaluation_readme.py) |
| Analyze | Inspect per-round outcomes, requests, time and token costs | [Report](workflow/evaluation_report.py) · [Analysis](scripts/analyze_results.py) |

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

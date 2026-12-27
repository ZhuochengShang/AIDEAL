# AIDEAL experiment guide

[Setup, debugging and hashed folders](docs/START_TO_FINISH.md) · [Full experiment diagram](docs/experiment-workflow.svg)

**[Results dashboard](https://zhuochengshang.github.io/AIDEAL/)** · [Design diagram](docs/AIDEAL_EXPERIMENT_DESIGN_EXPLAINED.md) · [Current results](evidence/audit-2026-12-27/) · [Fixed tasks](docs/INDEPENDENT_BANKS.md)

This guide starts with two tiny tasks. The same controller can later freeze and run your own comparisons. For a complete map of the repository, open the [code walkthrough](docs/CODE_REVIEW.md). For paper results, go straight to [the completed six-library study](evidence/audit-2026-12-27/).

![Three experiments and the shared program repair loop](docs/experiment-workflow.svg)

[Detailed resource development diagram](docs/workflow.svg)

Open the [interactive tutorial](docs/tutorial.html) from a local checkout. Choose **Inspect repairs** to see the exact requests and checker results, or **Source map** to follow the function calls. The offline exercise starts with prepared documents and covers steps 3–6. Chapter 6 explains how a developer prepares resources for a real study.

For complete terminal examples, open the [command guide](docs/COMMANDS.md) or use the [interactive command finder](docs/tutorial.html#cli) locally. Sections 1–4 cover the offline exercises. Sections 5–10 show how to configure a library, validate changes, run comparisons and resume on a worker.

## 1. Trace one task offline

Use Python 3.10 or later on macOS or Linux. Start at the repository root. These commands need no Gemini key. The demo uses scripted programs and a real checker. It illustrates the evaluation loop. Its results are excluded from the paper.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B scripts/reproduce_demo.py --output .local/demo --pause-after-first
```

**Task.** How many square tiles of side 4 cover a 9 by 5 image? Count partial tiles at the edges. The correct calculation uses 3 columns and 2 rows.

| Attempt | What the program tries | Checker |
|---|---|---|
| Initial (R0) | Treat 45 pixels as a length and round up 45 ÷ 4 | 12 tiles, fails |
| First repair (R1) | Add 3 columns and 2 rows | 5 tiles, fails |
| Second repair (R2) | Multiply 3 columns by 2 rows | 6 tiles, passes |

At freeze time, the demo checker must accept a correct example and reject both an incorrect answer and a program that bypasses the API. At launch and resume, the [preflight](workflow/evaluation_runner.py#L85) reruns the references for the selected pending trials. If any reference fails, the launch stops before model calls. These probes check the dependencies the references exercise.

The pause occurs after the whole first task. To inspect each prompt, set a breakpoint at [the request builder](workflow/evaluation_runner.py#L126). Stop at [the provider call](workflow/evaluation_runner.py#L138) to inspect `request` before sending it. The [debugger walkthrough](docs/CODE_REVIEW.md#pause-inside-the-real-loop) follows all three rounds.

```sh
PREFLIGHT=".local/demo/results/preflight/Original README/synthetic_grid/attempt_001"
cat "$PREFLIGHT/process.json"
T=".local/demo/results/Original README/synthetic_grid--synthetic_01"
cat "$T/round_00/provider_001/request.json"
cat "$T/round_00/provider_001/process.json"
cat "$T/round_00/execution_001/process.json"
cat "$T/round_01/provider_001/request.json"
cat "$T/round_02/execution_001/process.json"
```

First check the successful reference run. Then read the audience prompt, model response and execution result. The next prompt contains the failed program and its public diagnostic.

**Keep raw outputs private.** The preflight request contains reference code and a path to the private answer. Keep these records, the raw attempts and the task bank out of public reports. The audience receives only the public task, permitted resources and permitted feedback.

## 2. Resume and inspect the output

```sh
python -B scripts/reproduce_demo.py --output .local/demo
python -B scripts/analyze_results.py --results .local/demo/results --output .local/demo/analysis
cat .local/demo/results/results.csv
find .local/demo/results -path '*/provider_*/process.json' | wc -l
```

Open `.local/demo/analysis/index.html`. The two tasks and two documents produce four trials and seven model responses. Repeating the demo command with the same output directory should leave seven responses. A changed task, prompt, model, evaluator or resource needs a separate run directory. Never reuse a previous success after changing its inputs.

### Optional interactive trace of a native example

The grid exercise uses an independent checker. To see the other evaluation path, run a tiny native Python example with scripted answers and real execution.

```sh
python scripts/trace_original_micro.py --library demo --output .local/native-demo
```

Open `.local/native-demo/TRACE.html`. Read the selected API, exact prompt, generated program, diagnostic and following repair. This example tests `double(3)`. The first two programs expect the wrong value. The second repair correctly expects 6. Add `--pause` with a fresh output directory to stop before each stage. Keep the HTML local because it includes full prompts, code and paths.

## 3. Follow the code

| Step | Inspect | What to check |
|---|---|---|
| Choose APIs | [Inventory](docs/QUALIFIED_API_INVENTORY.md) · [Access paths](docs/API_ORIGIN.md) | Defining owner, overload, public name and original document coverage |
| Prepare inputs | [Original run](docs/ORIGINAL_MICRO_RUN.md) · [Execution setup](docs/EXECUTION_DESIGN.md) | Correct source, runtime, data, imports and failing controls |
| Author resources | [README entry](prompts/readme_entry.md) · [Aliases](prompts/improvement_suggestions.md) · [Hints](docs/automatic-hint-validation.md) | Build from development evidence and validate before evaluation |
| Freeze tasks | [Setup](workflow/evaluation_setup.py) · [Task context](workflow/evaluation_context.py) | Bind task, documentation, inputs and checker. Separate public text from private checks |
| Ask the audience | [Prompt](workflow/evaluation_readme.py) · [Program request](workflow/evaluation_program_generation.py) | The audience writes a program. The author creates the README in a separate step |
| Execute | [Process runner](workflow/execution.py) · [Language templates](templates/harness/) · [SedonaDB](scripts/sedonadb/run_snippet.py) | Compile where required, run, collect the process result and check the output |
| Repair | [Round loop](workflow/evaluation_runner.py) · [Feedback](workflow/repair_context.py) | Stop on pass or at the repair limit. Library resources stay fixed |
| Revise documentation | [Diagnosis](prompts/docfix_diagnose.md) · [Rewrite](prompts/docfix_rewrite.md) · [D2](docs/D2_DEVELOPMENT.md) | Use separate development failures, validate the revision and start new programs |
| Score and inspect | [Reports](workflow/evaluation_report.py) · [December 22 calculations](scripts/native_metrics.py) | Distinguish first passes, cumulative passes, costs and exposure to hints |

For the library-specific native workflow, see the [native engine](vendor/aideal_engine/src/aideal/) and [README generation](docs/README_GENERATION_RUN.md). Native trials let the agent choose an example and write checks. The demo uses the fixed-task route. Neither protocol measures all possible uses of a library.

## 4. Read the results

- **Original and generated README (D1).** We have 2,745 selected API targets. Screening excludes 34 targets with eligibility or setup issues and checks whether accepted programs ran a verifiable check. Compare the same 2,711 APIs under each document.
- **Eight configurations.** Combine original or generated documentation with aliases off or on and hints off or on. The [reviewed comparison](evidence/audit-2026-12-27/conditions.csv) contains 2,711 eligible APIs under all eight conditions. Its 21,688 trials cover all six libraries. A validated hint is only useful if execution reaches it and the diagnostic is delivered.
- **Fixed tasks.** The [discovery protocol](studies/discovery_protocol/) shows how prompts and checkers are separated. The [31 discovery puzzles](evidence/discovery-31/) separately test whether naming an operation changes the effect of aliases. The [20 Scala tasks](evidence/rdpro-scala/) compare the original, generated and revised (D2) documentation. D2 is a new document. R2 is a repair of a program.
- **Revision.** The [expanded revision reference](scripts/revision_followup/README.md) separates development repairs from fresh evaluation. Compare the two documents at R0. Distinguish changed entries from unchanged text that may produce different programs on a second call.
- **Failures before screening.** [Group by the first diagnostic](evidence/native-2026-12-21/failures_by_initial_error.csv). A program can change errors across attempts. The third repair was a separate follow-up. Do not divide these historical counts by the screened denominator.
- **Round arithmetic.** Count a trial once, at its first pass. The cumulative numerator adds initial passes and new passes at each repair. Divide by all eligible trials. For the repair success rate, divide new passes by attempts in that round.

```sh
python3 scripts/native_metrics.py
python3 scripts/discovery_metrics.py
python3 scripts/public_dashboard.py --output .local/results.html
```

The dashboard reads the December 27 review. The native metrics command reproduces the December 22 snapshot before the worker corrections. The discovery command covers a separate pilot. Open `.local/results.html`. The individual prompts, private inputs and execution receipts required for full replay stay with the study owner.

## 5. Prepare your own study

Read [the runner and study schema](docs/REPRODUCE.md#4-use-the-general-runner) before replacing the demo's configuration, public task bank, checker and model command. Only launch trusted code in an isolated runtime. A real model command may send data to a provider and incur charges. Inspect the prepared prompts first. Keep keys out of config files and transcripts.

If the checker reports `setup_error` or `infrastructure_error` during a trial, the runner records `unverified` and pauses. Inspect the saved checker result. Restore the same runtime before resuming. If a frozen input changes, use a new study directory.

The following commands exercise the general controller using the **scripted demo** from Step 1. The first command freezes the inputs. The second stops after one unit. Exit code 3 means the run is incomplete. The last command resumes it.

```sh
python -B scripts/run_study.py --config .local/demo/inputs/study.json --output .local/study
python -B scripts/run_study.py --resume --output .local/study --execute --max-units 1 || test "$?" = 3
python -B scripts/run_study.py --resume --output .local/study --execute
```

[Cluster workflow](docs/CLUSTER_RUN.md) · [Failure review](docs/ERROR_REVIEW.md) · [Current scope](CURRENT_STUDY.json)

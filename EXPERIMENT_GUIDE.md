# AIDEAL experiment guide

**[Results dashboard](https://zhuochengshang.github.io/AIDEAL/)** · [Design diagram](docs/AIDEAL_EXPERIMENT_DESIGN_EXPLAINED.md) · [Screening and scoring](evidence/native-2026-12-21/) · [Fixed tasks](docs/INDEPENDENT_BANKS.md)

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
| Initial (R0) | Divide image area by tile area | Fails on partial tiles |
| First repair (R1) | Add the row and column counts | Fails |
| Second repair (R2) | Multiply the two counts | Passes |

The checker first runs a correct example, an incorrect example and a program that bypasses the required API. If these controls disagree with their expected outcomes, stop and check the setup. The pause occurs after the whole first task. To stop before each model request, set a breakpoint at `run_unit` in [the evaluation loop](workflow/evaluation_runner.py).

```sh
T=".local/demo/results/Original README/synthetic_grid--synthetic_01"
cat "$T/round_00/provider_001/request.json"
cat "$T/round_00/provider_001/process.json"
cat "$T/round_00/execution_001/process.json"
cat "$T/round_01/provider_001/request.json"
cat "$T/round_02/execution_001/process.json"
```

Read the original prompt, model response and execution result in that order. In the next request, find the failed program and the diagnostic. The checker retains private expected outputs. The provider receives the permitted feedback.

## 2. Resume and inspect the output

```sh
python -B scripts/reproduce_demo.py --output .local/demo
python -B scripts/analyze_results.py --results .local/demo/results --output .local/demo/analysis
cat .local/demo/results/results.csv
find .local/demo/results -path '*/provider_*/process.json' | wc -l
```

Open `.local/demo/analysis/index.html`. The two tasks and two documents produce four trials and seven model responses. Repeating the demo command with the same output directory should leave seven responses. A changed task, prompt, model, evaluator or resource needs a separate run directory. Never reuse a previous success after changing its inputs.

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
| Score and inspect | [Reports](workflow/evaluation_report.py) · [Published calculations](scripts/native_metrics.py) | Distinguish first passes, cumulative passes, costs and exposure to hints |

For the library-specific native workflow, see the [native engine](vendor/aideal_engine/src/aideal/) and [README generation](docs/README_GENERATION_RUN.md). Native trials let the agent choose an example and write checks. The demo uses the fixed-task route. Neither protocol measures all possible uses of a library.

## 4. Read the results

- **Original and generated README (D1).** We have 2,745 selected API targets. Screening excludes 34 targets with eligibility or setup issues and checks whether accepted programs ran a verifiable check. Compare the same 2,711 APIs under each document.
- **Eight configurations.** Combine original or generated documentation with aliases off or on and hints off or on. Compare all eight only on the four complete libraries, covering 2,098 eligible APIs. Pending cells have no score. A validated hint is only useful if execution reaches it and the diagnostic is delivered.
- **Fixed tasks.** The [discovery protocol](studies/discovery_protocol/) shows how prompts and checkers are separated. The [31 discovery puzzles](evidence/discovery-31/) separately test whether naming an operation changes the effect of aliases. The [20 Scala tasks](evidence/rdpro-scala/) compare the original, generated and revised (D2) documentation. D2 is a new document. R2 is a repair of a program.
- **Failures.** [Group by the first diagnostic](evidence/native-2026-12-21/failures_by_initial_error.csv). A program can change errors across attempts. The third repair was a separate follow-up.
- **Round arithmetic.** Count a trial once, at its first pass. The cumulative numerator adds initial passes and new passes at each repair. Divide by all eligible trials. For the repair success rate, divide new passes by attempts in that round.

```sh
python3 scripts/native_metrics.py
python3 scripts/discovery_metrics.py
python3 scripts/public_dashboard.py --output .local/results.html
```

These commands read the reviewed public summaries. Open `.local/results.html`. The individual prompts, private inputs and execution receipts required for full replay stay with the study owner.

## 5. Prepare your own study

Read [the runner and study schema](docs/REPRODUCE.md#4-use-the-general-runner) before replacing the demo's configuration, public task bank, checker and model command. Only launch trusted code in an isolated runtime. A real model command may send data to a provider and incur charges. Inspect the prepared prompts first. Keep keys out of config files and transcripts.

The following commands exercise the general controller using the **scripted demo** from Step 1. The first command freezes the inputs. The second stops after one unit. Exit code 3 means the run is incomplete. The last command resumes it.

```sh
python -B scripts/run_study.py --config .local/demo/inputs/study.json --output .local/study
python -B scripts/run_study.py --resume --output .local/study --execute --max-units 1 || test "$?" = 3
python -B scripts/run_study.py --resume --output .local/study --execute
```

[Cluster workflow](docs/CLUSTER_RUN.md) · [Failure review](docs/ERROR_REVIEW.md) · [Current scope](CURRENT_STUDY.json)

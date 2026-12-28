# Follow one trial through AIDEAL

[Setup, debugging and hashed folders](START_TO_FINISH.md) · [Full experiment diagram](experiment-workflow.svg)

## Start with a command

**Goal for the first sitting** · Explain why the checker rejects two programs that both execute successfully. Read the six stops in session 1 and follow a single round in session 2. Leave the other commands for later.

From the repository root, activate a Python 3.10+ environment with the [base dependencies](../requirements.txt). Generate the local map once, then reopen it at any time.

```sh
python scripts/build_code_map.py --output-dir .local/code-map
open .local/code-map/CODE_MAP.html
```

On Linux, open the same HTML file in a browser. Select **Review by command**. The left menu leads through the sessions. The right menu jumps to any command in the [CLI guide](COMMANDS.md). The displayed `--help` command only describes the options. The input and output cards describe what happens when you actually run the command.

1. **Read the command boundary.** Which arguments, files and settings does the command need? Which directory will it change?
2. **Read one function.** The signature lists parameters and defaults. Use the first line to find where the caller supplied each argument. Select a return, yield, exception or possible write to highlight its source line. Select the line number to open VS Code. If the browser blocks that link, use Quick Open in VS Code and paste `workflow/evaluation_runner.py:126`.
3. **Check one example.** Expand **Offline example** in sessions 1–2. Compare the three recorded requests, scripted responses and checker outputs. These are snapshots of the grid task. The generic function view shows possible expressions from the source. Other inputs can follow different paths.
4. **Visit a helper only when needed.** Look under **Direct calls**. A policy chooses some functions at runtime. For example, `policy.request` uses `_ReadmePolicy.request` in the grid demo and `_ConditionPolicy.request` for a comparison of builds. Use the debugger to confirm which one ran.
5. **Mark reviewed** once you can predict the next result and name one failure mode. Return via **Review by command** after following a helper. Checks are local to this browser when storage is available. Editing a module resets its check marks on the next rebuild.

### Eight short sessions

Allow about 20–30 minutes per session for the guided reading. These are study estimates. Reading every branch and test takes longer. Sessions 1–3 can use the same local demo. Sessions 4–8 are source reviews. They require no model calls.

| Session | Start here | What you should be able to explain |
|---|---|---|
| 1. Prepare and freeze | `reproduce_demo.py` | How a task, two documents, answers and controls become an immutable trial plan |
| 2. Follow a program | `run_unit` | How the prompt changes at R1 and R2, what the checker sees and why the loop stops |
| 3. Resume and score | `run_study.py`, `analyze_results.py` | How the runner verifies past work, skips completed trials and counts the first pass once |
| 4. Test one API | `trace_original_micro.py`, `comprehension` | Who chooses the example and writes the assertions on the native path |
| 5. Read and write documentation | `api-surface`, `readme`, `notes-distill` | Which evidence the author receives and which text reaches the audience |
| 6. Modify the library | `attach`, `preview-library`, `preview-native-hints` | What a proposal contains, which checks it needs and which files installation changes |
| 7. Compare conditions | `freeze-independent-bank`, `run-conditions` | How fixed tasks and checks can be shared across multiple library builds |
| 8. Revise the README | `deep-dive`, `fix-docs`, `freeze-d2` | Why revising the document requires separate development evidence and a fresh evaluation |

### Read `run_unit` line by line

[Start at the definition](../workflow/evaluation_runner.py#L108). A trial is **one condition × one task × one repetition**. Its rounds share that identity. For this example, the condition is `Original README`, the task is `synthetic_grid` and the repetition is `synthetic_01`.

| Lines | Input or expression | What changes or comes back |
|---|---|---|
| 108–112 | `policy`, `arm`, `case`, `trial`, `directory`, `context`, `retry_provider` | The policy supplies frozen settings and checker functions. The selected README text is `context`. The repair allowance is 2. |
| 115–121 | `row` starts with the trial identifiers. `previous` starts as `None`. | `range(repairs + 1)` allows round numbers 0, 1 and 2. A pass can end the loop early. |
| 123–135 | `case`, `context` and `previous` | `request` contains the model input. `receipts` records extra context when enabled. A mismatched saved receipt stops the trial. |
| 138–149 | `config`, `request` and this round’s folder | `response` contains the program. A provider retry stays within the round. Unusable output stops here. |
| 152–158 | `code` | `process` contains execution evidence. `passed` is true, false or unresolved. Only a checked failure can lead to program repair. |
| 161–167 | The checker flags and exact record paths | `_checked_result` changes `row`. A remaining repair gets only the last program and permitted feedback. |
| 170–175 | Saved attempt evidence | Return one row with status, first passing round when applicable, resources and evidence. |
| 66–73 in the **caller** | The returned row | `run_study` verifies it, saves `result.json`, then refreshes the summary. |

For a short variable exercise, stop at line 163 and compare `row["first_attempt_pass"]` with `row.get("first_pass_round")`. They end as `False` and `2`. The trial eventually passed, although its first program failed.

### Pause inside the real loop

Open the project folder in VS Code. In its terminal run the following block. This uses the built-in Python debugger, so you can step through source without a launch configuration. The directory must be fresh to see the first trial again.

```sh
mkdir -p .local
DEMO=$(mktemp -d "$PWD/.local/review.XXXXXX")
echo "$DEMO"
TARGET="$PWD/workflow/evaluation_runner.py"
python -m pdb -c "break $TARGET:126" -c "break $TARGET:163" \
  -c "break $TARGET:175" -c continue \
  scripts/reproduce_demo.py --output "$DEMO" --pause-after-first
```

The debugger stops **before** the highlighted statement executes. Type each instruction at the `(Pdb)` prompt. In the graphical debugger you can set the same breakpoints, then use Step Over, Step Into and Continue.

| Stop | What to type | What to look for |
|---|---|---|
| Line 126, before the prompt | `p (arm, case["id"], number, previous)` | At R0 expect `('Original README', 'synthetic_grid', 0, None)`. On repairs inspect the last program and feedback. |
| Still on line 126 | `n` then `p request["prompt"]` | `n` executes the request builder. The public prompt now exists. Use `s` instead of `n` on another round to enter the builder. |
| Continue to line 163 | `c` then `p (number, code, passed, row["status"])` | The checker has returned. Inspect `p process["payload"]` to distinguish successful execution, API use and a correct result. The private answer stays with the checker. |
| R0 and R1 | `c` | Return to line 126. Which part of the input changed? |
| After R2 at line 163 | `c` then `p (row["status"], row["first_pass_round"])` | At line 175 expect `('pass', 2)`. The caller still needs to verify and save the row. |
| Finish | `c` then `q` after the program finishes | Exit the debugger when it offers to restart. The script has now paused after one complete trial. |

Use `l` for nearby lines, `w` for callers and `r` to return from a helper. The provider and checker run in separate processes. Step over those launches and read their request and result files. The demo flag `--pause-after-first` pauses between trials. The debugger provides the pauses inside the trial.

```sh
T="$DEMO/results/Original README/synthetic_grid--synthetic_01"
cat "$T/round_01/provider_001/request.json"
cat "$T/round_01/provider_001/process.json"
cat "$T/round_01/execution_001/process.json"
cat "$T/result.json"
python scripts/reproduce_demo.py --output "$DEMO"
python scripts/analyze_results.py --results "$DEMO/results" --output "$DEMO/analysis"
```

Open `$DEMO/analysis/index.html` and compare the final report with the first trial. The full demo produces four trials and seven scripted responses.

### How to review every function

After the guided sessions, rebuild the map with the extra Python modules from a Git checkout. Keep the same browser and file path to retain checks on unchanged modules.

```sh
python scripts/build_code_map.py --all-tracked --output-dir .local/code-map
```

Reload the HTML file. In **Full function reference**, select **Unreviewed only** and filter by module. Start with `workflow.evaluation_runner`. Read its remaining helpers and the corresponding tests, then follow the next session. The expanded map includes tracked Python support scripts, studies, notebook helpers and tests. It excludes the local scratch file. It indexes named Python definitions. Inspect top-level statements, prompts, YAML, shell scripts, notebook cells and browser code directly in their files.

For each function, write down **caller → arguments → branch taken → return value or changed state → downstream consumer**. For example, `_checked_result` returns `None` and updates `row` in place. The next statement in `run_unit` decides whether to stop. A return expression alone would miss that change.

Keep generated maps local. They include source excerpts and local paths. Only build them from a checkout you trust. The static map cannot prove an input was used at runtime or that an apparently unused function is safe to remove.


![How the two fixed-task policies connect to the scheduler, repair loop and report](calls.svg)

The top route is the [offline tutorial](tutorial.html). Both fixed-task routes use `run_study` and `run_unit`. The native API evaluation uses a separate engine where the audience writes its own checks.

## One example to keep open

The image is 9 pixels wide and 5 pixels tall. A square tile covers up to 4 pixels along either dimension. A partial tile still counts. The image needs 3 columns and 2 rows, for 6 tiles.

| Attempt | Program on this input | Observation |
|---|---|---|
| Initial (R0) | Round up 45 divided by 4 | 12. The program passes the area as a length. |
| Repair 1 (R1) | Add 3 columns and 2 rows | 5. A sum misses the combinations. |
| Repair 2 (R2) | Multiply 3 columns by 2 rows | 6. The program also passes the other two inputs. |

The demo checker evaluates a restricted arithmetic expression. It checks the result and requires a real call to `tile_count` on each input. It rejects wrong output and a solution that bypasses the API. The model gets a short public diagnostic. It never sees the private answer file.

## Reading order

Line numbers refer to this release. Search by function name if you are reading a later revision. Click a filename to open the source, or set a breakpoint there in VS Code.

| Step | File and starting function | What to inspect |
|---|---|---|
| 1. Prepare | [reproduce_demo.py, line 90](../scripts/reproduce_demo.py#L90) · `prepare` | Public prompts, test inputs, answer files, reference solutions and documents |
| 2. Validate | [evaluation_setup.py, line 370](../workflow/evaluation_setup.py#L370) · `freeze_evaluation` | Known good, wrong-output and missing-API controls for both tasks |
| 3. Schedule | [evaluation_runner.py, line 19](../workflow/evaluation_runner.py#L19) · `run_study` | Verify saved rows. Run the [worker checks](../workflow/evaluation_runner.py#L85) for the pending tasks before generating any program. |
| 4. Start a trial | [evaluation_runner.py, line 108](../workflow/evaluation_runner.py#L108) · `run_unit` | `arm` selects the condition, `case` holds the task, `config` holds frozen settings and `row` accumulates one result. The provider helper calls the same settings `cfg`. |
| 5. Construct the prompt | [evaluation_readme.py, line 25](../workflow/evaluation_readme.py#L25) · `audience_prompt` | Selected README excerpt, public task and feedback from this trial only |
| 6. Get the program | [evaluation_program_generation.py, line 54](../workflow/evaluation_program_generation.py#L54) · `_request_solution` | Reuse a matching response or invoke the provider. The offline adapter is [scripted](../scripts/reproduce_demo.py#L27). |
| 7. Check | [reproduce_demo.py, line 74](../scripts/reproduce_demo.py#L74) · `check` | Program execution, expected output, required API call and permitted diagnostic |
| 8. Repair | [repair_context.py, line 24](../workflow/repair_context.py#L24) · `compact_previous` | The demo passes the previous program and public feedback directly. Configurations with `repair_context: distilled` also remove duplicate diagnostic paragraphs. |
| 9. Verify | [evaluation_runner.py, line 190](../workflow/evaluation_runner.py#L190) · `verify_row` | Compare requests, responses and checker records before trusting a saved outcome. [Replay](../workflow/evaluation_runner.py#L237) checks these records without another provider request. |
| 10. Score | [ablation.py, line 272](../workflow/ablation.py#L272) · `score` | Count the earliest pass once. The [report](../workflow/evaluation_report.py#L87) separates incomplete trials, paired changes and resource use. |

The general [study launcher](../scripts/run_study.py#L58) selects a documentation comparison or a comparison of library builds. Both use the scheduler above. The [native engine](../vendor/aideal_engine/src/aideal/doc_check_execution.py#L532) has a different execution path because the audience chooses its example and writes its own assertions.

## Inspect the records

```text
.local/demo/
├── inputs/                    task bank, documents, study configuration and controls
├── freeze/                    input identities and checker validation
├── results/
│   ├── preflight/             private control requests and results for this launch
│   ├── Original README/synthetic_grid--synthetic_01/
│   │   ├── round_00/          initial program
│   │   │   ├── provider_001/  request.json, process.json and captured output
│   │   │   ├── generation.json
│   │   │   └── execution_001/ checker request, result and captured output
│   │   ├── round_01/          first repair
│   │   ├── round_02/          second repair
│   │   └── result.json        one trial, including first passing round
│   ├── results.csv
│   └── report.json
└── analysis/index.html        created by scripts/analyze_results.py
```

**Before model calls.** At freeze time, the checker must accept each reference and reject the negative controls. At launch or resume, `_preflight` reruns the reference and all declared negative controls for pending cases. It also repeats the wrapper checks for alias studies. A check can be shared within this launch only when the role, command and request match. A changed environment or unexpected verdict stops the launch before any model request. A completed run needs no new probes.

In the synthetic demo, compare `results/preflight/Original README/synthetic_grid/attempt_001/request.json` with `round_00/provider_001/request.json` in the trial folder. The former contains reference code and a private answer path. The latter contains the audience prompt. Keep real task banks, preflight records and raw attempts private.

A provider retry repeats a request within a round. A repair begins another round after a checked failure. If the provider is unavailable or the checker cannot verify the result, preserve the records and investigate the cause before resuming.

## Where the other resources come from

| Resource | Code and input | Boundary |
|---|---|---|
| Generated README (D1) | [Author entry point](../vendor/aideal_engine/src/aideal/readme_generation.py#L133) and [entry prompt](../prompts/readme_entry.md) | Authoring creates a document. Audience generation reads a frozen document and writes a program. |
| Alias | [Proposal logic](../workflow/improvement_suggestions.py) and [prompt](../prompts/improvement_suggestions.md) | A forwarding function needs build and behavior checks before evaluation. |
| Embedded hint | [Development failures](../workflow/source_hint_development.py#L105), [author prompt](../prompts/native_hint_development.md), [propose](../workflow/native_hints.py#L223), [validate](../workflow/native_hints.py#L350) and [install](../workflow/native_hints.py#L413) | The library must reach the modified exception to emit the hint. |
| Development history | [Error records](../vendor/aideal_engine/src/aideal/error_log.py) | Preserve diagnoses and attempts separately from the current audience trial. |
| Revised README (D2) | [Development and validation](../scripts/revision_followup/README.md) | A fresh comparison starts at R0. A repair of the same program at R2 cannot establish an effect of D2. |

The [treatment guide](TREATMENT_WORKFLOW.md) describes the current command-line path. A separate [research authoring path](../workflow/source_hint_authoring.py#L1229) uses its own [prompt](../prompts/source_hint_authoring.md) and [controls](../workflow/source_hint_controls.py).

## Find callers

```sh
python scripts/build_code_map.py --output-dir .local/code-map
```

Open `.local/code-map/CODE_MAP.html` and search for `run_unit`. The map resolves static imports and calls. Inspect the policy object at a breakpoint to see which dynamic implementation a particular trial uses. The map can contain source previews. Keep it local.

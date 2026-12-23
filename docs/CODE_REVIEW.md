# Follow one trial through AIDEAL

Use the [offline tutorial](../EXPERIMENT_GUIDE.md) before reading individual modules. Start with the grid task. It uses a scripted model so that you can follow two failed programs and a passing repair on any supported machine.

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
| 2. Validate | [evaluation_setup.py, line 336](../workflow/evaluation_setup.py#L336) · `freeze_evaluation` | Known good, wrong-output and missing-API controls for both tasks |
| 3. Schedule | [evaluation_runner.py, line 18](../workflow/evaluation_runner.py#L18) · `run_study` | One trial per condition, task and repetition. Verify existing rows before scheduling new work. |
| 4. Start a trial | [evaluation_runner.py, line 88](../workflow/evaluation_runner.py#L88) · `run_unit` | `arm` selects the condition, `case` holds the task, `config` holds frozen settings and `row` accumulates one result. The provider helper calls the same settings `cfg`. |
| 5. Construct the prompt | [evaluation_readme.py, line 25](../workflow/evaluation_readme.py#L25) · `audience_prompt` | Selected README excerpt, public task and feedback from this trial only |
| 6. Get the program | [evaluation_program_generation.py, line 54](../workflow/evaluation_program_generation.py#L54) · `_request_solution` | Reuse a matching response or invoke the provider. The offline adapter is [scripted](../scripts/reproduce_demo.py#L27). |
| 7. Check | [reproduce_demo.py, line 74](../scripts/reproduce_demo.py#L74) · `check` | Program execution, expected output, required API call and permitted diagnostic |
| 8. Repair | [repair_context.py, line 24](../workflow/repair_context.py#L24) · `compact_previous` | The demo passes the previous program and public feedback directly. Configurations with `repair_context: distilled` also remove duplicate diagnostic paragraphs. |
| 9. Verify | [evaluation_runner.py, line 170](../workflow/evaluation_runner.py#L170) · `verify_row` | Compare requests, responses and checker records before trusting a saved outcome. [Replay](../workflow/evaluation_runner.py#L217) checks these records without another provider request. |
| 10. Score | [ablation.py, line 272](../workflow/ablation.py#L272) · `score` | Count the earliest pass once. The [report](../workflow/evaluation_report.py#L87) separates incomplete trials, paired changes and resource use. |

The general [study launcher](../scripts/run_study.py#L58) selects a documentation comparison or a comparison of library builds. Both use the scheduler above. The [native engine](../vendor/aideal_engine/src/aideal/doc_check_execution.py#L479) has a different execution path because the audience chooses its example and writes its own assertions.

## Inspect the records

```text
.local/demo/
├── inputs/                    task bank, documents, study configuration and controls
├── freeze/                    input identities and checker validation
├── results/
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

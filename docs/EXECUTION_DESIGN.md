# How AIDEAL checks a library

AIDEAL asks a comparative question. With the same workload and repair budget, does changing the library documentation, callable aliases or error messages help the agent produce working programs?

| Layer | Responsibility | Evidence |
|---|---|---|
| Evaluation protocol | Defines who writes the checks, which resources vary, what stays fixed and when to stop | Frozen targets, versions, controls, attempts and denominators |
| Execution harness | Supplies inputs, builds and runs the candidate, checks results and records diagnostics | Input bindings, generated source, exit status, stdout, stderr and verdict |
| Prompt | Tells the model which API, documents, variables and feedback it may use | Exact system and user messages and the returned program |

The protocol determines what conclusions the results support. The harness makes the measurement repeatable. The prompt influences the candidate. A prompt instruction alone cannot enforce file access or establish correctness.

## 1. Follow the two evaluation paths

```mermaid
flowchart TD
    A["Pin source, docs, API IDs, fixtures and runtime"] --> B["Check declared inputs and dependencies"]
    B -->|Missing| X["Block setup and record the issue"]
    B -->|Ready| C["Run reference and failure controls for the chosen workload"]
    C -->|Invalid control| X
    C -->|Valid| D{"Who supplies the expected behavior?"}
    D -->|Native example| N["Agent writes example and self-check"]
    D -->|Independent task| I["Agent writes solution. Separate checker owns expected output"]
    N --> E["Check candidate, execute if admissible, save evidence"]
    I --> E
    E -->|Failed and repairs left| F["Send allowed feedback and failed program"]
    F --> G["Agent revises its program"]
    G --> E
    E -->|Passed or limit reached| H["Record outcome, time and tokens"]
```

This is the recommended study sequence. Run the [native preflight](../scripts/preflight_cluster_libraries.py) separately on the worker. Its representative controls check a known program, a deliberate assertion failure and a missing correctness witness. A direct native launch does not automatically run one reference program per API. For independent tasks, the [freeze step](../workflow/evaluation_freeze.py) validates the task controls.

In native evaluation, a program can pass its own weak check or fail a wrong expectation. Report **native acceptance**. In [independent evaluation](INDEPENDENT_BANKS.md), the checker verifies behavior and required API use. Report **task accuracy** separately.

## 2. Check the configuration before generation

The [launcher](../scripts/run_original_micro.py) resolves the project and records input identities. The [input checks](../vendor/aideal_engine/src/aideal/doc_check_inputs.py) resolve local paths, file URIs and package resources. Explicit YAML bindings override matching discovered fixtures. A repository may contain other useful files that the selected workload does not bind. A valid file may also lack a required property, such as a periodic simulation box.

The following fragment illustrates a Python workload. Replace the example paths and exact target IDs with the reviewed entries from your project. Preserve the command, scaffold and other library settings.

```yaml
comprehension:
  execute:
    local_uris: false
    sample_data:
      gro_path: fixtures/adk_oplsaa.gro
      xtc_path: fixtures/adk_oplsaa.xtc
    required_imports: [MDAnalysis]
    required_tools_by_api:
      "python:MDAnalysis.analysis.legacy.x3dna.X3DNA": [xdna_ensemble]
```

Use `required_tools` for executables needed by the whole workload. Use `required_tools_by_api` for a reviewed set of exact target IDs. Include any other tasks whose reference programs construct X3DNA, even if their target is a different method. A method in the same module may work without the executable. Confirm dependency use with a real reference program. An executable lookup alone does not prove that the tool works.

The Python probe uses the configured worker command with `{test_file}`. A missing requirement blocks the selected batch before model generation. Record blocked targets separately and preserve the full denominator. Select unrelated targets in a separate batch to continue. Local validation cannot certify remote URIs. The offline preflight refuses to verify them.

## 3. Follow a real failure

The [prompt](../prompts/comprehension_write_exec.md) lists provided variables and asks the model to keep them. When a preamble loads objects, the model can see names such as `gro_path` without seeing the filename. The [native runner](../vendor/aideal_engine/src/aideal/doc_check_execution.py) inserts the returned statements into the scaffold. Python statements can replace values assigned earlier.

| MDAnalysis, generated README plus aliases | Observed behavior |
|---|---|
| Setup | The worker bound `gro_path` to the existing `adk_oplsaa.gro` file. |
| Initial program (R0) | `transform_RtoS` received no valid box and raised `ValueError: Box is None`. |
| First repair (R1) | The program assigned `os.path.join(mdanalysis_fixture_dir, 'conf.gro')` to `gro_path`. The file was absent. |
| Second repair (R2) | The program substituted `stmv.gro`. That file was absent too. |

Under [native execution v5](../vendor/aideal_engine/src/aideal/native_execution_contract.py), a direct Python substitution with a different literal or supported `os.path.join` expression fails the input check. The attempt is recorded as `input-contract` with `launched=false` and a null exit code. The feedback names the binding to keep. A remaining repair can use it. The evaluator neither rewrites the candidate nor awards a pass. Dynamic expressions, nested assignments and separate variables can escape this limited check. It does not confine arbitrary code.

A setup block consumes no native generation attempt. A rejected generated program consumes its attempt. A compiler success only establishes that the generated code compiled. Runtime paths, external processes and assertions can still fail. Output directories are isolated per attempt. JVM assertions are enabled for local child runtimes. Remote executors need their own settings.

## 4. Read the December 20 audit

The [aggregate receipt](input-audit-2026-12-20.json) covers 553 primary file errors across 31 launches from the 46 completed configurations. Each attempt had matching YAML and runtime bindings. The supplied paths existed when audited. Every saved prompt listed all supplied names and included the keep-input and no-redeclaration rules.

| Library | Attempts | What the diagnostic established |
|---|---:|---|
| MDAnalysis | 395 | A path under the fixture folder was requested. |
| MDAnalysis | 61 | The external executable `xdna_ensemble` was unavailable. |
| MDAnalysis | 21 | Another path was missing. |
| mir_eval | 43 | A requested annotation file was absent. The bindings had no named pattern or interval role. |
| Thumbnailator | 14 | The program used an output filename as a directory. |
| Thumbnailator | 8 | The program used an image filename without the bound path. |
| RDPro Scala | 11 | A file URI appeared in an output filesystem path. |

In 228 of the 477 MDAnalysis attempts, the replacement expression matched the missing filename exactly. These cases are already included in the table. The audit does not establish that using the correct file would resolve every other error. Across the wider diagnostic catalogue, 14 assertions and four runtime errors also mentioned `xdna_ensemble`. Count them in their primary categories. The 79 mentions include the 61 primary file errors.

To repeat the read-only audit on the machine holding the evidence, run the following command. Add `--lab` when the index is local and the study is on the configured SSH host. Use the absolute study path on that host.

```sh
python3 scripts/check_audit.py /path/to/Missing-files.csv /path/to/study
```

## 5. Keep comparisons fair

Run the same controls, input roles, model, prompt policy, checker and repair limit for each condition. R0 is the first program. R1 and R2 revise that program while resources remain fixed. D1 and D2 refer to two versions of the documentation. A [D2 revision](D2_DEVELOPMENT.md) starts new trials after development and validation. Keep held-out task answers and failures out of development.

The December results precede v5. Use a fresh, versioned study directory for a new comparison. Preserve the recorded failures even when a later replay succeeds. [Review and export failures](ERROR_REVIEW.md) for a breakdown by library, configuration and round.

## 6. Prepare once and replay only the affected programs

| Stage | What happens | What counts |
|---|---|---|
| Environment preparation | Resolve the selected inputs, build files, runner and declared tools. Use a representative working and deliberately failing control on the worker. | A setup block carries no score. Check the latest batch summary and `setup_blocked.json`. |
| Program execution | Run the agent's program in a private output directory. Save diagnostics, inputs, result and round. | The generated program owns invented paths, wrong argument types and its own assertions. |
| Library usability review | Compare matched conditions. Inspect what the documentation says, what the program tried and what the library requires. | An exception alone does not establish which component caused it. |

From the repository root, substitute your catalog, library ID and a new study folder. The first command makes no model requests. It checks the declared environment. It does not run a control for every API. The second rechecks the environment, then starts or resumes Original R0 and can use model credits.

```sh
python3 scripts/run_original_micro.py --catalog "$CATALOG" --libraries "$LIBRARY" --output "$BATCH" --prepare
python3 scripts/run_original_micro.py --catalog "$CATALOG" --libraries "$LIBRARY" --output "$BATCH" --run
```

For Spark inputs that use file URIs and a local file writer, set `comprehension.execute.output_dir_format: path` in a **new** configuration. This keeps each input binding intact and passes the private output directory as a local path. The optional values are `path` and `uri`. Omitting this key preserves the existing representation.

To repeat only the failed saved programs from one **complete, zero-repair** run, use the following command on the machine with the recorded files. Choose a separate review directory outside the measured library directory. The replay runs saved code with no generation or repair calls. Run only trusted programs on an appropriate worker.

```sh
python3 scripts/rescore_native_programs.py \
  --source-result "$BATCH/$LIBRARY/result.json" \
  --output "$REVIEW" --failed-only
```

Add `--apis "$API_ID"` to restrict this to one exact target. A passed target is skipped. An empty match does no work. Repeat the same command to verify and reuse completed replay receipts. Use a different review directory when changing the selection. A diagnostic result contains per-API outcomes and no bank score.

**When can a result change?** Keep an original row and a reviewed row for the same trial. Apply a verified environment correction only in a separate, versioned comparison that treats every affected condition alike, including earlier successes. Check the original program, task, fixture contents, model request, library version and scorer. Editing an assertion, substituting a fixture, or generating a new test creates a different experiment.

For a recorded **R0 → R1 → R2** chain, start with the first affected round. An earlier pass ends the corrected chain. Keep later attempts in the original archive only. When a failure produces different feedback, the next repair must use that new feedback. The zero-repair command above refuses multi-round records. It cannot award credit from a later response generated against obsolete feedback.

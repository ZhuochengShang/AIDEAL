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

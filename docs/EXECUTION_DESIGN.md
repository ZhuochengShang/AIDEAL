# How AIDEAL checks a library

AIDEAL asks a comparative question. With the same workload and repair budget, does changing the library documentation, callable aliases or error messages help the agent produce working programs?

## 1. Inspect each library

```mermaid
flowchart TD
    L["1 · Inspect each library<br/>Public APIs, launcher and scaffold"] --> S["2 · Prepare the study<br/>Data, model, resources, tasks and controls"]
    L -->|Missing setup| B["Repair setup and repeat the check<br/>No trial and no score"]
    S -->|Failed readiness check| B
    B --> L
    S -->|Ready| E["3 · Run one fixed condition<br/>R0 initial program"]
    E -->|Eligible failure| F["R1 first program repair"]
    F -->|Eligible failure| G["R2 second program repair"]
    E -->|Pass or stop| R["4 · Report native acceptance and independent accuracy separately"]
    F -->|Pass or stop| R
    G --> R
    R -.->|Development failures only| V["Validate a revised README, aliases or embedded hints"]
    V -->|Freeze new resources| S
```

Start with a library checkout and a small project YAML in its `configs/` directory. The YAML specifies the language, source paths or a verified inventory, and the runner. A scaffold is the file that loads the library and hosts a generated program. The [scan](../scripts/run_original_micro.py) reads these settings without executing the scaffold, requesting a model or installing packages. A catalogue maps each bank name to its paths. For example,

```yaml
example_python:
  base_config: /project/configs/aideal.yaml
  manifest: /project/selected_apis.json
  source_link: {name: library, target: /project/library}
```

Only `base_config` is needed for an initial scan. Use absolute paths on the worker. Confirm the source link matches the paths in the project YAML. A missing scaffold setting produces a draft for supported languages. Review imports, paths, test markers and checks before using it. A missing configured file or executable blocks that bank. Resolve dependencies in the library's own environment. AIDEAL does not install guessed packages into an existing runtime.

```sh
CATALOG=/path/to/reviewed-libraries.yaml
BATCH=.local/original-two-repairs
python3 scripts/run_original_micro.py --catalog "$CATALOG" --output "$BATCH" --scan
```

Read `scan.json` for each bank's discovered API IDs, launcher, scaffold and issues. Discovery can exceed the reviewed selection. A checked scan only confirms static checks. The worker executes trusted setup code in the next stage.

### Decide which APIs can enter a trial

Select the task before looking at any audience result. Use one ordered list per bank for every condition. Keep a record of the full inventory and each decision.

| Decision | Example | Action |
|---|---|---|
| Exclude | Empty fallback, private target, or instance operation with no public way to obtain a receiver | Record source evidence and omit it before freezing the bank. |
| Hold | The input needs private data, a missing tool, a service or a compatible dependency | Admit only after an authorized fixture and the required controls work. |
| Retain | A public factory returns a usable instance even though its constructor is private | Check the public route on the worker. |
| Score the attempt | The agent chooses a private method or invents a path despite a working public route and supplied data | Keep the trial and its diagnostic in the denominator. |

Use the existing source review for unreachable owners, including qualified identities and source hashes. For an input that cannot be redistributed, an authorized public substitute must preserve the task and pass its controls. Define the substitute before freezing. If a previously unknown setup problem appears after freezing, preserve the run and report that comparison as affected. Any narrower retrospective calculation must use the same exclusions across conditions, including successes.

The native worker checks the public surface for every selected target, even when it came from generated documentation. Empty manifests and unmatched owner filters stop execution. A source scan alone cannot establish that a usable public path or appropriate input exists. Bind a complete review in the project's execution settings when selecting a reviewed bank. For example, this review permits one API and keeps another on hold.

```yaml
comprehension:
  execute:
    api_eligibility:
      "python:example.Reader.read":
        status: eligible
        route: public_factory
        inputs: [input_file]
        evidence: "Control 04 opened the supplied file via Reader.open and verified the returned rows."
      "python:example.Reader.fetch":
        status: blocked
        evidence: "Only the private service has a copy of the input."
```

Put only eligible IDs in the launch manifest. With this mapping, any selected ID without an eligible review blocks the batch before generation. The worker checks that each required role is a verified local input. Output destinations and unresolved remote locations do not count. Use `inputs: []` for operations that need no files. Supported routes are `public_call`, `public_constructor`, `public_factory`, `concrete_subtype`, `enum_constant` and `public_fixture`. These declarations describe the review. Keep the actual positive and negative controls with the study. Older configurations without this mapping still check visibility and configured inputs but do not certify per-API access. The independent task runner separately checks reference programs and deliberate failures.

## 2. Prepare the experiment and verify the worker

Choose the library revision, original documents, API manifest, data, worker command, model and repair limit. The project YAML defines the worker and fixtures. The catalogue selects projects. The Original launcher binds the requested Google model for generation and repair. Credentials stay outside YAML. Configure separate development and evaluation workloads before authoring resources.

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

Run preparation on the machine that will execute the programs. These commands assume the project's dependencies are installed. `--prepare` uses no model credits.

```sh
MODEL=gemini-3.1-flash-lite
python3 scripts/run_original_micro.py --catalog "$CATALOG" --output "$BATCH" --model "$MODEL" --repairs 2 --prepare
```

Check `preparation.json` and the copied inputs under each library. Python workers run the scaffold with a fixed marker, including explicit data bindings and preamble. A Python adapter requiring a task receipt checks scaffold imports only. For Java and Scala the launcher checks the command, scaffold and archives. It requires a prebuilt runtime. Check compilation and execution separately. A successful probe cannot guarantee availability of every optional dependency, remote file or data property.

Before a measured run, use a reference program that must pass and negative controls that must fail. The [cluster controls](../scripts/preflight_cluster_libraries.py) cover specific registered adapters. [SedonaDB](../scripts/sedonadb/preflight.py) has its own SQL checks. The [independent freeze](../workflow/evaluation_freeze.py) checks task controls. An ordinary native launch does not validate a reference answer for every API.

## 3. Execute a fixed condition

**Original documentation.** The next command uses model credits. It rechecks setup before generation. Omit `--libraries` to include every catalogue entry, or add the same selection to preparation and execution. The launcher can continue with other ready banks if one is blocked.

```sh
python3 scripts/run_original_micro.py --catalog "$CATALOG" --output "$BATCH" --model "$MODEL" --repairs 2 --run
```

The agent writes both an example and its checks. **R0** is its first program. **R1** and **R2** are new programs after failures in that trial. A pass ends the trial. Setup blocks consume no attempt. Provider interruptions pause the batch. Repeating the same command reuses finished API trials. An interrupted API can restart at R0. Earlier requests remain available for cost accounting. Use a fresh folder for a changed model, fixture, evaluator, document or repair budget. The default is zero repairs.

**Independent test bank.** Prepare fixed microbenchmarks and puzzles with separate checkers. Pin the same task inputs, outputs and API requirements across conditions. The first command verifies controls and freezes the study. The second uses the configured provider and executes one unit. Omit `--max-units 1` to finish or resume the rest.

```sh
BANK=.local/independent
python3 scripts/run_study.py --config /path/to/study.yaml --output "$BANK"
python3 scripts/run_study.py --resume --output "$BANK" --execute --max-units 1
```

**Changing library resources.** Use development evidence to prepare a generated README (D1), verified alias wrappers and validated edits to existing exception messages. Rebuild affected versions. Cross the two documents with aliases on or off and hints on or off for eight conditions. Each starts again at R0. If development repairs leave documentation defects, diagnose those entries and freeze a revised README (D2) for a separate comparison. Keep held-out failures and expected answers out of those changes. See the [treatment workflow](TREATMENT_WORKFLOW.md).

### A real failure

The [prompt](../prompts/comprehension_write_exec.md) lists provided variables and asks the model to keep them. When a preamble loads objects, the model can see names such as `gro_path` without seeing the filename. The [native runner](../vendor/aideal_engine/src/aideal/doc_check_execution.py) inserts the returned statements into the scaffold. Python statements can replace values assigned earlier.

| MDAnalysis, generated README plus aliases | Observed behavior |
|---|---|
| Setup | The worker bound `gro_path` to the existing `adk_oplsaa.gro` file. |
| Initial program (R0) | `transform_RtoS` received no valid box and raised `ValueError: Box is None`. |
| First repair (R1) | The program assigned `os.path.join(mdanalysis_fixture_dir, 'conf.gro')` to `gro_path`. The file was absent. |
| Second repair (R2) | The program substituted `stmv.gro`. That file was absent too. |

Under [native execution v5](../vendor/aideal_engine/src/aideal/native_execution_contract.py), a direct Python substitution with a different literal or supported `os.path.join` expression fails the input check. The attempt is recorded as `input-contract` with `launched=false` and a null exit code. The feedback names the binding to keep. A remaining repair can use it. The evaluator neither rewrites the candidate nor awards a pass. Dynamic expressions, nested assignments and separate variables can escape this limited check. It does not confine arbitrary code.

A setup block consumes no native generation attempt. A rejected generated program consumes its attempt. A compiler success only establishes that the generated code compiled. Runtime paths, external processes and assertions can still fail. Output directories are isolated per attempt. JVM assertions are enabled for local child runtimes. Remote executors need their own settings.

## 4. Read the dashboard and compare results

Each native library refreshes the batch report when it finishes or pauses. The independent runner refreshes its own report after execution. Open `analysis/index.html` inside the corresponding output folder, or use `analysis/rounds.csv`. Rebuild an Original report without a model call using

```sh
python3 scripts/analyze_results.py --original "$BATCH"
```

| Question | Evidence |
|---|---|
| Was the environment ready? | `scan.json`, `preparation.json`, setup errors and worker control logs |
| What did the agent do? | Per-library `execution/run_*/attempt_*/` records for the native prompt, code, output and diagnostic |
| How much did repair help? | Count each program once at its first pass. With 4 initial passes, 2 new R1 passes and 1 new R2 pass among 10 trials, cumulative acceptance is 7/10. Repairs recovered 3 of 6 initial failures. |
| Did the library change help? | Compare gains and regressions on matched API or task IDs at the same repair limit. Check whether a program actually used an alias or received a hint. |

A native self-check measures **acceptance**. A separate checker measures **task accuracy**. Report microbenchmarks and puzzles separately. A blank rate indicates insufficient completed evidence. A zero means the completed trials produced no passes. The reviewed project dashboard is a separate export. A new batch never overwrites it.

### Earlier input audit, December 20, 2026

The [archived receipt](input-audit-2026-12-20.json) covers 553 primary file errors across 31 launches from 46 completed configurations under the earlier scope. The [current comparison](../evidence/native-2026-12-22/) uses one interface per library. Its counts have a different denominator.

Each attempt had matching YAML and runtime bindings. The supplied paths existed when audited. Every saved prompt listed all supplied names and included the keep-input and no-redeclaration rules.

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

### Keep comparisons fair

Run the same controls, input roles, model, prompt policy, checker and repair limit for each condition. R0 is the first program. R1 and R2 revise that program while resources remain fixed. D1 and D2 refer to two versions of the documentation. A [D2 revision](D2_DEVELOPMENT.md) starts new trials after development and validation. Keep held-out task answers and failures out of development.

The December results precede v5. Use a fresh, versioned study directory for a new comparison. Preserve the recorded failures even when a later replay succeeds. [Review and export failures](ERROR_REVIEW.md) for a breakdown by library, configuration and round.

### Replay affected programs

| Stage | What happens | What counts |
|---|---|---|
| Environment preparation | Resolve the selected inputs, build files, runner and declared tools. Use a representative working and deliberately failing control on the worker. | A setup block carries no score. Check the latest batch summary and `setup_blocked.json`. |
| Program execution | Run the agent's program in a private output directory. Save diagnostics, inputs, result and round. | The generated program owns invented paths, wrong argument types and its own assertions. |
| Library usability review | Compare matched conditions. Inspect what the documentation says, what the program tried and what the library requires. | An exception alone does not establish which component caused it. |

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

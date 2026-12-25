# How to review failures and prepare the next run

[Execution design and input audit](EXECUTION_DESIGN.md) · [Reproduce the public results](../EXPERIMENT_GUIDE.md#4-read-the-results)

## Choose a view

The [published dashboard](https://zhuochengshang.github.io/AIDEAL/) uses reviewed summaries. The detailed viewer below requires a separately collected, private failure catalogue. Its default December study view retains 42 detailed configurations across six libraries and 27,609 nonpassing attempts. The [completed public comparison](../evidence/native-2026-12-22/) covers all 48 configurations. The [earlier public snapshot](../evidence/native-2026-12-21/) covered 43. To see the previous scope, use `--include-archive` and open `DASHBOARD-ARCHIVE.html` locally.

```sh
python3 scripts/dashboard.py --catalogue "$CAT" --status-json "$STATUS"
```

## First, read one failure

Open **Repairs & errors**, select a category, then select the library, configuration and round. Search the method name to compare attempts. **Export matching errors** includes every match across all pages. **Export summary** saves the aggregate recovery table. Clear filters and choose All banks to export every reviewed attempt.

Read **Check expression** and **Diagnostic line** together. **Program location** refers to the generated test. **Target definition** locates the library code. **Lab attempt directory** is relative to the study root. R0 is the initial program. R1 and R2 are program repairs with fixed resources. R3 is a separate follow-up. **Recorded by R2** retains the original verdict. **After skip audit** withholds credit when the accepted program reported only skipped or unverifiable checks. A later pass says the evaluator accepted a revision. The program may also have changed what it asserted.

The earlier December 20, 2026 audit, including the archived interface, contains 28,194 nonpassing native attempts in 46 completed configurations. The 13 incomplete generations have no execution. The error export excludes partial configurations, later trials and independent task scores. It includes 6,082 assertion failures in 3,624 distinct library, API and condition combinations. Of 2,310 trials that started with an assertion failure, 938 passed at R1 and 327 at R2 after the skip audit. Seven later passes were withheld and 1,038 still failed. This is a recovery count, not evidence that all original checks were correct.

| Example | Observation | What it establishes |
|---|---|---|
| 4876 · SedonaDB · ST_Force2D | The generated assertion compared `POINT (1 2)` with `POINT(1 2)`. | A space broke the string comparison. The two displayed coordinates agree. R1 passed. |
| 6689 · MDAnalysis · AlignTraj | The test expected shape `(98, 3)` and observed `(98,)`. | The shape assumption failed. R1 passed. The message alone cannot establish the API contract. |
| 810 · RDPro Scala · ExplodedTile.isEmpty | The check used `assert(false, ...)` because the program reported insufficient documentation. | The program deliberately failed without verifying the behavior. The trial still failed at R2. |
| 621, 1290–1292 · RDPro Scala · ITile.pixels | The generated README used `tile.pixels()`. Scala treats `tile.pixels` as an iterator. Adding `()` tried to call the iterator as a function. | The first repair removed `()` but called a missing method. The second brought `()` back. With the original documentation the program passed after one repair. |

A bare `AssertionError` gives no actual value. Of 2,144 such messages, 2,134 have a check expression. Ten lack both. A total of 25 assertion attempts lack a recovered check expression. The sheet records one diagnostic line when available, its source, and any shortening. For 368 nonpasses it uses the saved catalogue excerpt. Full stack traces and programs stay on the lab host. Keep these exports private. Diagnostic text can contain research material.

## Current fixes and open setup work

| Priority | Action | State and remaining check |
|---|---|---|
| Now | Check local input bindings before the native evaluation calls a model. | The updated runner blocks missing or unreadable inputs and obvious file, directory or extension mismatches. Declare outputs separately. Remote URIs need their own runtime checks. |
| Now | Check explicitly required Python imports and command line tools in the worker environment. | A blocked check records no score or model attempt. Declare requirements only for the affected workload. X3DNA and the Biopython compatibility issue still require a suitable separate runtime. |
| Now | Distinguish a bad generated filename from a missing input. | Native v5 records supported Python path replacements as failed attempts before launching the program. The next repair receives the binding name. JVM repairs can identify an existing bound input filename, a predeclared output file used as a folder, or a file URI used for local output. These are evaluator diagnostics, separate from hints embedded in a library. |
| Now | Supply verified data for uncovered tasks. | Six input roles staged in an isolated lab directory. Use the appropriate additions in a fresh configuration for **every** arm. Keep the active inputs and scores unchanged. |
| Now | Preserve individual failures. | Export the diagnostic, check, location, next attempt and final outcome. Investigate ambiguous records before excluding any target. |

The lab input directory is `$HOME/apps/aideal/inputs/2026-12-20-reviewed-additions`. The two keys in `sample_data.json` group the new bindings by library. Merge only the relevant key's contents into the new configuration's `comprehension.execute.sample_data`. Keep the previously supplied files, including `gro_path`. The reference readers verified 47,681 atoms across 10 frames, 17 pattern metrics and eight segment intervals. A read-only trajectory may require the reader to recalculate offsets. Treat setup time consistently in every condition. Never copy a file under a guessed name.

An example requirement for a separate Python workload that uses the legacy alignment interface follows. The probe checks only names actually listed in the configuration. Use `required_tools` for the exact executable a selected API calls. Avoid requiring an optional tool for the whole library.

```yaml
comprehension:
  execute:
    required_imports: [Bio.Align.Applications]
```

Use the scientific Python environment to check fixture compatibility on the lab. The optional staging switch refuses to overwrite a directory. No measured job is submitted.

```sh
python3 -B scripts/check_extra_fixtures.py "$STUDY"
python3 -B scripts/check_extra_fixtures.py "$STUDY" --stage "$NEW_FIXTURE_ROOT"
```

## Rebuild a reviewed export

Run in AIDEAL_workflow with Python 3.10 or newer. Use the matching study and catalogue for the same snapshot. The collector reads only the indexed attempt files. The diagnostic archive contains masked, bounded excerpts and hashes. It omits full programs, prompts and input data.

```sh
STUDY=$(ssh lab 'printf "%s" "$HOME/apps/aideal/studies/2026-11-17-latest-stable-canonical"')
CAT=../AIDEAL_WORKSPACE/03_Experiments/2026-11-17-latest-stable-canonical/review/vldb-2027-january/failure-catalogue-2026-12-20
mkdir -p "$CAT/error-examples"
python3 -B scripts/collect_attempt_logs.py "$CAT/Failures.csv" --study-root "$STUDY" --lab > "$CAT/error-examples/new.jsonl.gz" &&
python3 -B scripts/export_error_examples.py "$CAT" "$CAT/error-examples/new.jsonl.gz" &&
python3 -B scripts/dashboard.py --catalogue "$CAT" --open
```

The collector makes no model calls. Reuse the saved `diagnostics.jsonl.gz` with the second command for an offline rebuild. A changed catalogue requires a new export. The dashboard checks the catalogue and CSV hashes.

## Backlog for a separate experiment

1. Run generated README examples before publishing them. Record compiler failures and rejected checks.
2. Test shorter repair context against the current policy. Keep the exact signature, failing code, diagnostic and permitted guidance.
3. Use recurring unresolved names from development attempts to propose aliases. Verify delegation and compare matched outcomes.
4. Measure how often validated source hints actually reach a repair. Compare outcomes on the same targets with and without hints.
5. Freeze new independent tasks with external checks before looking at evaluation failures. Compare the original, generated and revised documents on identical inputs. Keep historical replays and the earlier RDPro replication separate.

Changing evidence, dependencies or repair guidance changes the experiment. Record the version, manifest, inputs, runtime, model settings and prompts before new trials. Never award credit for an unmeasured improvement.

## Review of credited passes

The December 25 output audit reproduced all 48 library and condition summaries from the frozen study. We then reviewed the text following the target-specific check marker. Of 13,608 credited passes, 7 reported a missing dependency, 26 reported insufficient inputs or an unclear contract, and 52 explicitly reported a failure. The 85 flags span MDAnalysis (77), RDPro Scala (5) and tslearn (3). A zero exit status and a printed marker can mask an operation that never ran.

These flags identify programs for inspection. An expected exception can itself be a valid result. Inspect the assertion and the call before assigning blame. The historical export retains its original grades. Withholding every flagged pass as a sensitivity check would leave 1,692 passes with Original and 1,695 with the generated README, each out of 2,711. The original counts were 1,705 each.

Future native runs reject common placeholders such as `dependency_missing`, `insufficient_fixtures` and `failed: UnboundLocalError`. The filter cannot detect arbitrary false claims. Tasks with trusted inputs, expected outputs and evidence of API use provide stronger evidence.

Before a new launch or resume, run the references with the same interpreter, compiler, library and fixtures as the candidate programs. An environment failure belongs in the setup report. If the reference works and the generated program invents a filename, calls an unavailable method or passes the wrong type, preserve that program and diagnostic as a separate failure. A diagnostic alone may leave the cause unresolved.

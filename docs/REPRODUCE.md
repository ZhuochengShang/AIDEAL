# Reproducing AIDEAL experiments

Start at the root of a Git checkout with Python 3.10 or later on macOS or Linux. Follow the [first-run instructions](../EXPERIMENT_GUIDE.md) to create a virtual environment. Keep the project and interpreter in the same locations until the study finishes.

| Goal | Start with | Required inputs |
|---|---|---|
| Inspect the public results | Open `docs/public-dashboard.html` locally | Browser |
| Recompute the paired results | Step 1 | Public evidence in this checkout |
| Trace the API study controller | [Recorded protocol and offline trace](../studies/matched_repairs/) | Python and PyYAML |
| Recount deliberate failures and Scala diagnostics | [Diagnostic audit](../evidence/protocol-audit/) | Public evidence in this checkout |
| Watch a program fail, repair and resume | Steps 2 and 3 | Python and PyYAML |
| Run your own library study | Steps 4 and 5 | Trusted configuration, build, checker and model adapter |

## 1. Verify results offline

```sh
python3 scripts/native_metrics.py
python3 scripts/discovery_metrics.py
python3 scripts/public_dashboard.py --output .local/results.html
```

These commands use the reviewed exports. They do not regenerate programs. [Review the trial outcomes](../evidence/native-2026-12-22/) to check the denominator and first passing round for each API. Full execution replay requires the private inputs, runtime and original model records.

<details>
<summary>Optional separate package with recorded attempts</summary>

Only follow this section inside an exported package containing `SCOPE.json`, `data/` and `reports/`. Check `SCOPE.json` for trial coverage. A source checkout uses the commands above.

```sh
python3 -B scripts/verify_bundle.py
python3 -B scripts/followup_results.py --data data --output .local/rebuilt
```

Open `.local/rebuilt/native/index.html` in a browser. Select a library, then expand **Gains and losses on the same tasks** or **Time and token use**. The page works offline. To compare the recomputed numbers to the packaged tables, run

```sh
diff -u reports/native/rounds.csv .local/rebuilt/native/rounds.csv
diff -u reports/native/pairs.csv .local/rebuilt/native/pairs.csv
```

No output means the two files agree. The checksum command detects changes against the supplied file list. It cannot authenticate who supplied the archive. Files generated under `.local/` remain outside that list.

| File | What to check |
|---|---|
| `data/CURRENT_RESULT_SOURCES.csv` | One complete condition per bank, with the recorded launch and completion fingerprints |
| `data/library-results/attempts/*.csv` | Target, documentation, enabled features, attempt, outcome, failure category, model calls, tokens and time |
| `rounds.csv` | Newly accepted programs at each step and the cumulative count in `accepted` |
| `pairs.csv` | Matched targets that gained or lost a pass, and the net change in percentage points |
| `failures.csv` | Nonpassing attempts grouped by step and recorded symptom |
| `analysis.json` | Machine-readable results underlying each page |

The same command also rebuilds `third/index.html` and `rdpro/index.html` when their data files are included. An absent follow-up has no reported score. To rebuild only the main comparison, use `python3 -B scripts/analyze_results.py --native data --output .local/main`.

</details>

## 2. Run an offline experiment

Create an isolated environment once. On later visits activate it again.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B scripts/reproduce_demo.py --output .local/demo --pause-after-first
```

The demo supplies scripted answers to the shared evaluation loop. It makes no model calls. The checker evaluates a restricted arithmetic expression on three inputs and verifies the requested API invocation. Before generation, each of two tasks must accept correct code and reject both an incorrect answer and a correct answer that bypasses the API.

The first task asks how many tiles cover an image. A 9 by 5 image with 4 by 4 tiles needs three columns and two rows, or six tiles. The first program passes the area to a function that expects a length, so it rounds up 45 divided by 4 and returns 12. The first repair adds the two counts and returns 5. The second repair multiplies them and returns 6. The expected trace is `R0 fail -> R1 fail -> R2 pass`. The pause occurs after this entire task.

```sh
T=".local/demo/results/Original README/synthetic_grid--synthetic_01"
cat "$T/round_00/provider_001/request.json"
cat "$T/round_00/provider_001/process.json"
cat "$T/round_00/execution_001/process.json"
cat "$T/round_01/provider_001/request.json"
cat "$T/round_02/execution_001/process.json"
python -B scripts/analyze_results.py --results .local/demo/results --output .local/demo/analysis
```

The first request contains the task, shared contract and selected document. The next adds the failed program and public diagnostic. Private expected answers stay with the checker. Open `.local/demo/analysis/index.html` before resuming. The remaining trials have no final percentage.

## 3. Resume and verify

```sh
python -B scripts/reproduce_demo.py --output .local/demo
python -B scripts/analyze_results.py --results .local/demo/results --output .local/demo/analysis
cat .local/demo/results/results.csv
python -B -m unittest discover -s tests -p 'test_reproduce_demo.py'
python -B -m unittest discover -s tests -p 'test_analyze_results.py'
```

Expect four checked trials and seven scripted responses. Original passes the single API task on the first repair and the grid task on the second. Generated passes both on the initial attempt. Both end with two passes, so the final difference is zero. This is a synthetic illustration. Missing token usage should never be interpreted as a measured saving.

Repeat the first command. No new responses should appear. On macOS and Linux the following count stays at seven.

```sh
find .local/demo/results -path '*/provider_*/process.json' | wc -l
```

## 4. Use the general runner

Try the same generated demo configuration in a second directory. The general runner validates controls and freezes hashes before it can make a model call. The first command stops at the freeze. The second executes a single unit and intentionally exits with code 3 because the schedule is partial. A unit includes the allowed repairs.

```sh
python -B scripts/run_study.py --config .local/demo/inputs/study.json --output .local/study
python -B scripts/run_study.py --resume --output .local/study --execute --max-units 1 || test "$?" = 3
python -B scripts/run_study.py --resume --output .local/study --execute
```

For an actual library, supply your own trusted study file in the first command and a **new output directory**. Use the same output directory for its resume commands. The runner refreshes `analysis/index.html` after each returned batch. A configured checker or model is an executable command. Inspect it before running a supplied configuration. Run generated programs in an isolated worker without credentials or network access. Supply credentials only to the provider process.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | Validation succeeded, or all trials have checked outcomes | Read the final console message |
| 2 | An input or execution problem, including a pending provider response | Check the error and latest attempt files |
| 3 | Partial schedule | Resume with the same root |
| 4 | All scheduled units visited, with unresolved generations | Inspect completion reasons and preserve the original run |
| Other nonzero | The controller stopped unexpectedly | Inspect logs and ownership before restarting |

A provider outage and a failed program require different actions. A checked failure advances to the next repair under the original policy. A provider failure can leave a pending request at the same round. Confirm that the account and service work, check that no other worker owns the output directory, then explicitly allow an additional provider attempt budget if appropriate. This can incur charges.

```sh
python -B scripts/run_study.py --resume --output .local/study --execute --retry-provider --max-units 1
```

A terminal incomplete, refused or empty answer remains recorded. A changed document, study, backend, data file, controller or repair policy requires a new freeze in a new directory. Do not delete evidence or change the old file hashes to force a resume.

### Batch execution on a server

Choose one host for a run. Copy or provision the trusted inputs there **before** freezing. Its paths and dependencies must remain available on that host. After validating the study in the server terminal, use an approved batch scheduler or a persistent terminal session. For example, on a server that supports `tmux`, from the extracted directory with the virtual environment active, run

```sh
tmux new-session -d -s aideal-study ' .venv/bin/python -B scripts/run_study.py --resume --output .local/study --execute > .local/study/run.log 2>&1'
tail -f .local/study/run.log
```

Press Ctrl+C to leave the log viewer. Check `tmux list-sessions`, the newest attempt files and the run log before restarting. A session may exit normally after the schedule finishes. Run independent studies only in distinct output directories under your provider and cluster concurrency limits. The measured lab controllers have their own launch records. This portable command applies to shared-runner studies.

## 5. Supply a real study

Use `.local/demo/inputs/study.json` and `bank.json` as a schema example. Generate the demo first, then prepare a separate study directory. Replace all synthetic resources and commands. Never put a key inside YAML, a command argument, a prompt or the package.

| Input | Required decision |
|---|---|
| Source | Pin the revision, build and runtime files. Retain distinct API owners and document the scope. |
| Documents | List original and generated files. Use identical selection rules and limits across arms. |
| Bank | For each microbenchmark or puzzle specify its public task, API targets, private inputs, expected results and three control programs. |
| Checker | Read a private request on standard input. Return Boolean `execution_pass`, `oracle_pass` and `target_reached` plus `public_feedback` as JSON. |
| Provider | Read `system`, `prompt`, `model`, `temperature` and `max_output_tokens`. Return JSON with program text in `code`, completion metadata and token usage. |
| Policy | Pin trials, ordering seed, document budget, repair cap, transport limits and timeouts. Verify a small sample before a large launch. |

For a Google model, the optional provider adapter is `workflow/model_adapter.py`. Install `requirements-evaluation.txt` in the provider environment. Use an absolute script path and a configured provider process that receives the key privately. Check model access and charges before executing. A new provider call can yield different code even with the same settings.

For a README comparison use `readme_evaluation.design` equal to `original_vs_generated`. For a treatment comparison use `condition_evaluation.schema_version` equal to 3 and `design` equal to `eight_arm`. Provide four checked backends and the same task bank for each version. The shared runner chooses the workflow from the configuration. These are the eight condition keys.

| Library implementation | Original documentation | Generated documentation |
|---|---|---|
| Unchanged | `original` | `readme_only` |
| Aliases | `alias_only` | `readme_alias` |
| Embedded hints | `error_hints_only` | `readme_error_hints` |
| Aliases and hints | `alias_error_hints` | `combined` |

An embedded hint must reach the audience through the library exception. Reject guidance that changes the test input, conflicts with the corrected caller, or lacks a source exception. A missing intervention leaves four configurations unavailable. Never relabel an unchanged backend as a hint condition.

### Documentation revision and task scoring

D0 is original documentation. D1 is the generated README. D2 is a separately revised README. R0 is the initial program, R1 and R2 are program repairs. The resources stay fixed through each attempt sequence. Only separate development cases can inform D2. Validate the revised examples, freeze the development evidence and evaluate fresh programs. Use these commands with a populated, checked development contract.

```sh
python -B -m workflow freeze-d2 --contract study/d2-contract.json --output .local/d2
python -B -m workflow verify-d2 --frozen .local/d2/frozen.json
```

In a fresh `d2_followup` configuration, add the D2 freeze path, exact original, generated and revised documents, matched source and development case IDs. The audience must never receive development failures, source windows, private oracles or solutions. The RDPro replication uses ten individual tasks and ten guided compositions. Six APIs also occur in development, with different inputs. It measures transfer across tasks on shared APIs.

## Reading the results

- **Native acceptance** counts API programs accepted by their own checks. Each target has one trial per configuration. Invalid terminal output remains a nonpass.
- **Independent success** requires execution, correct output and a required API call. The selected denominator includes unresolved cases. Final rates remain blank until every pair or trial has a verdict.
- **Repairs** count each program once, at the earliest pass. Add `new_r0`, `new_r1` and `new_r2` for the cumulative count. Divide by scheduled trials for the rate.
- **Paired change** is 100 times the number gained minus the number lost, divided by the number of scheduled pairs. A pass gain and a regression can cancel.
- **Third repair** covers only failures that still had an executable, checked failure after two repairs. The recovery rate divides by eligible failures. The improvement in percentage points divides by all scheduled baseline trials.
- **Resource use** sums recorded model calls, input and output tokens, and seconds attributed to attempts. Concurrent jobs overlap. These sums cannot be read as elapsed project time or an invoice. Missing usage is flagged separately.

## Source versions and study scope

After screening 2,745 scheduled targets, the main comparison uses 2,711 eligible APIs under every condition. The links identify the project repositories. A branch tip can move. To repeat a measured run, use its recorded source revision, runtime, API manifest, documents and treatment artifacts. The launch fingerprints in this package identify the evidence used for analysis. They are not Git commit IDs.

| Source | Version | Interface | Scheduled | Eligible |
|---|---|---|---:|---:|
| [RDPro](https://github.com/ZhuochengShang/AIDEAL-RDPro) | 0.10.1 | Scala | 261 | 261 |
| [SedonaDB](https://github.com/ZhuochengShang/AIDEAL-SedonaDB) | 0.5.0 | SQL | 217 | 217 |
| [MDAnalysis](https://github.com/ZhuochengShang/AIDEAL-MDAnalysis) | 2.11.0 | Python | 1,514 | 1,482 |
| [tslearn](https://github.com/ZhuochengShang/AIDEAL-tslearn) | 0.10.0 | Python | 354 | 352 |
| [mir_eval](https://github.com/ZhuochengShang/AIDEAL-mir_eval) | 0.8.2 | Python | 178 | 178 |
| [Thumbnailator](https://github.com/ZhuochengShang/AIDEAL-Thumbnailator) | 0.4.21 | Java | 221 | 221 |

The active RDPro study uses Scala. Thumbnailator uses Java. Keep native acceptance, independent microbenchmarks, puzzles, third repairs and documentation revisions in distinct tables. Different bank sizes mean that pooled and equally weighted results answer different questions.

## Where to inspect the code

| Step | File |
|---|---|
| Example data and controlled responses | `scripts/reproduce_demo.py` |
| Validate, freeze and resume | `scripts/run_study.py` |
| Build public prompts and select documentation | `workflow/evaluation_readme.py` |
| Run and replay every attempt | `workflow/evaluation_runner.py` |
| Check treatment backends and policies | `workflow/evaluation_freeze.py` and `workflow/evaluation_conditions.py` |
| Validate development separation | `workflow/d2_freeze.py` |
| Recompute metrics and draw figures | `scripts/analyze_results.py`, `scripts/followup_results.py` and `scripts/results_chart.py` |

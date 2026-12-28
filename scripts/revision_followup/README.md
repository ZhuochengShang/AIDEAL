# README revision study

This directory provides an **offline research reference** for the six-library revision study. You can test its decision rules, resume behavior, worker scheduling and scoring without a model or private data. For a complete runnable example from prompt to report, start with the [public walkthrough](../../EXPERIMENT_GUIDE.md).

The candidate scheduler can start a library’s API comparison as soon as its revised document passes validation. The earlier measured release waits for all six libraries. Both keep independent evaluation behind a separate review of all six documents. Keep each release with its own inputs, execution records and budget ledger.

## Try the offline checks

From the repository root on macOS or Linux, use Python 3.10 or later with the [base requirements](../../requirements.txt).

```sh
python3 -B -m unittest discover -s scripts/revision_followup -p 'test_*.py'
```

The public suite uses temporary files, simulated responses and synthetic checker receipts. Two tests require the study owner's task bank and review artifacts. A fresh public checkout skips those two tests. No test needs an API key.

To watch just the decision tests, use the following command. The verbose output names the rule each test checks.

```sh
python3 -B -m unittest discover -s scripts/revision_followup -p 'test_revision.py' -v
```

## How one API moves through the study

```mermaid
flowchart TD
  D1[Generated README entry] --> A[Development program]
  A --> B{Passes checks?}
  B -->|Yes| K[Keep entry]
  B -->|No| C{Repairs remaining?}
  C -->|Yes| R[Repair the program with public feedback]
  R --> B
  C -->|No| F{Source supports a revision?}
  F -->|No| K
  F -->|Yes| V[Propose guidance and test three examples]
  V -->|Rejected| K
  V -->|Validated| U[Update the entry]
  K --> D2[Assemble revised README in original API order]
  U --> D2
  D2 --> P[Compare D1 and D2 on fresh API examples]
  D2 --> G[Verify all six documents and independent checks]
  G --> T[Compare D1 and D2 on fixed tasks]
```

**Development.** The model writes one program (R0) and may repair that same program twice (R1 and R2). Each repair receives only its own preceding code and diagnostic alongside the original instructions. An unusable response stops the loop. Infrastructure failures require review. If three checked attempts fail and source evidence supports an edit, the author can propose new guidance and three examples. All three must run and pass, with at least two distinct observed values. The revised entry includes the first validated example.

**Evaluation.** D1 is the generated document. D2 includes accepted edits. The study schedules two fresh first attempts per API and per independent task, one per document. Neither receives development code, prior answers or repairs. On the 2,711 APIs, the model chooses its example and check. On the 78 independent tasks, the worker supplies fixed inputs and expected outputs. Report these scores separately. Changes in outcomes on identical entries measure variation between runs.

## Follow the implementation

| Start here | What to inspect |
|---|---|
| [native.py](native.py) · [controls.py](controls.py) | Load the API list and README. Run one correct example and one deliberately wrong example per library. |
| [revise.py](revise.py) · [grounding.py](grounding.py) | Read the development and author prompts, then follow `develop`, `author` and `revised_entry`. |
| [worker_cache.py](worker_cache.py) · [isolated.py](isolated.py) | Recheck source and document identities for each attempt. Isolate the execution directory, allowed fixtures and output. |
| [evaluate.py](evaluate.py) · [paired_preflight.py](paired_preflight.py) | Verify every edit and confirm that the selected README excerpt is the only change in a paired request. |
| [holdout.py](holdout.py) · [independent.py](independent.py) | Screen for overlap. Verify the reference, wrong-output and missing-target controls. Grade trusted execution receipts. |
| [continue_study.py](continue_study.py) · [meter.py](meter.py) | Coordinate up to three partitions of API pairs. Check exclusive ownership and shared spending reservations. |
| [status.py](status.py) | Read completed development cases, frozen documents, API pairs, independent attempts and charges from a staged release. |

## Reproduction boundary

The public files omit the original inputs, hidden answers, model responses, pinned provider adapter, worker leases and executable runtimes. A Gemini key alone cannot run this study. The public [discovery protocol](../../studies/discovery_protocol/) supplies scoring for synthetic receipts. The measured task bank also requires the private discovery package. Fifteen JVM tasks reuse inputs from earlier puzzles with different goals. A compiled JVM call site alone cannot establish execution on every branch.

The [runtime layout](runtime_layout.py) reads explicit absolute directories from a private `runtime.local.json`. The development manifest binds this file. Keep credentials outside it. A staged Linux copy needs the following dependencies.

| Directory keys | Contents |
|---|---|
| `release`, `baseline`, `grounding` | Isolated study directory, pinned scheduler and renderer, source evidence by library |
| `checker_source`, `review`, `jvm_kit` | Private checker package, reviewed tasks and compiled library kit |
| `fixtures.<bank>` | One directory of declared inputs per library |
| `jdk17`, `scala`, `classpath`, `jars` | Java and Scala toolchain, launcher, classpath manifest and Thumbnailator JAR |
| `conda`, `launcher`, `sql`, `sql_venv`, `python_venv` | Interpreter and launcher environments, SQL runtime, SQL and Python library environments |
| `mdanalysis_venv`, `mdanalysis_extra` | Read-only Python 3.12 package environments used only for MDAnalysis. The first includes the base packages through `aideal_readonly_base.pth`. The second lists the first and base package directories in that order in `aideal_readonly_layers.pth`. |

### Before a new study

The study owner runs `python controls.py BANK` in a prepared, private study directory for each library. Keep all six control folders private. The release step verifies the selected targets, package requirements, positive results, failed assertions and log hashes. An interrupted recheck invalidates an earlier success. Once frozen, the native worker repeats the checks in a new directory on launch and resume. The independent worker runs each pending task's reference on its fixtures before requesting any candidate programs.

The native Python control loads the listed dependencies and looks up every selected symbol in the isolated interpreter. A successful lookup cannot establish that an optional external service, specialized input or per-method package works. Require a separate fixture and reference for operations that depend on such resources. SQL resolves each selected name against the worker’s scalar and aggregate registries. The Java, Scala and SQL controls exercise a representative operation per library. They do not execute every target. An unresolved prerequisite blocks the affected workload until a trusted program can run.

The Linux executor also checks the pinned Bubblewrap binary and runtime dependencies. Missing controls, changed inputs and unresolved provider charges must be reconciled before continuing. To resume a prepared study, use its own controller and unchanged manifests. A saved program can be rechecked only when the request, response and settled ticket agree. Never substitute this candidate into an existing run.

[Offline timing samples](offline_timings.csv) measure prompt preparation and isolated controls with zero provider calls. They do not measure paid end-to-end throughput.

### Known legacy profile issue

A new MDAnalysis freeze exercises the selected BaseX3DNA profile methods on two in-memory frames in the isolated worker. The methods can import successfully while failing at runtime on Python 3. The gate lists failures and rejects receipts from an older version of the control code. A fresh study needs a verified implementation or a reviewed, revised scope before launch. Never silently drop the failing targets from a measured study. Tests requiring extraction of new profiles from structures still need their own executable and data checks.

### What a successful import can miss

| Operation | Check before launch |
|---|---|
| RDPro file output | Both Scala controls change permissions and remove a temporary file inside the isolated worker. This catches missing Hadoop and Spark utilities before any model request. |
| tslearn archive access | This worker has no verified offline UCR/UEA snapshot. It holds six archive operations. Inspecting an existing cache remains available. |
| MDAnalysis legacy analysis | The worker holds trajectory extraction and the legacy pickle reader. It still exercises the selected profile methods on two frames. |

A hold stops preparation and identifies the affected operations. It never rewrites a manifest, removes a trial or assigns a score. To admit those operations, bind their tools and fixtures, demonstrate the expected output and a failing check in a new worker version, and freeze the revised scope before generating programs. Record which setup produced each result.

## Compare environments before a new run

Keep the dated study and its original runtime records together. The current controls use the same ordered scientific Python layers for MDAnalysis, mir_eval and tslearn. SQL uses the SedonaDB environment. The two JVM workers use JDK 17 with their respective library artifacts. A change to Python wheel records, path ordering, Java binaries or the library classpath invalidates the recorded worker check. Each independent task must still pass the reference and reject wrong outputs and missing API calls on the current worker.

The archived five-file MDAnalysis fixture set lacks EDR, TPR and Amber topology files. Six affected targets remain blocked with that set. Separate checks with upstream examples cannot retroactively supply them to an earlier model request. Existing X3DNA and external archive checks also apply. A new scope requires a new input manifest and reviewed controls for the same inputs across all conditions. The archived controller pins its old inventory and will reject a smaller list. Never edit the historical inventory or mix saved attempts across releases.

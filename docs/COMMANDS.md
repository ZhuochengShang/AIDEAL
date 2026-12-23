# AIDEAL command line

Run commands in order within a section, from the repository root in a macOS or Linux terminal. VS Code uses the same commands. Open [the interactive guide](tutorial.html#cli) in a local browser to search commands and copy individual steps.

Sections 1–4 use synthetic data and local execution. Sections 5–10 are templates for your own configured studies. Read the prerequisites before copying a template. Keep model credentials outside scripts, prompts, Git and shell history.

## Which command do I need?

Choose a row to find a complete example. The source links open the implementation. The [eight-session review plan](CODE_REVIEW.md) walks from any command into its functions. It includes a debugger exercise, prompts and evidence files.

| Goal | Command or flag | Where to look in the code |
|---|---|---|
| [1. Run a single offline trial](#1-start-offline-and-run-one-puzzle) | `reproduce_demo.py --pause-after-first` | [Demo and checker](../scripts/reproduce_demo.py) |
| [2. Inspect R0, R1, R2 and resume](#2-read-every-round-and-resume) | `run_study.py --resume` | [Round loop](../workflow/evaluation_runner.py) |
| [3. Trace a native API and inspect branches](#3-inspect-an-api-and-its-branches) | `trace_original_micro.py`, `attach`, `versions` | [Trace](../scripts/trace_original_micro.py) · [Git worktrees](../workflow/worktrees.py) |
| [4. Preview the alias prompt and check results](#4-preview-an-alias-and-read-the-results) | `preview-library`, `native_metrics.py` | [Author input](../workflow/improvement_context.py) · [Scores](../scripts/native_metrics.py) |
| [5. Generate a README and evaluate it](#5-prepare-a-real-library-and-compare-documents) | `readme --generate`, `comprehension` | [Author](../vendor/aideal_engine/src/aideal/readme_generation.py) · [Audience](../vendor/aideal_engine/src/aideal/doc_check_execution.py) |
| [6. Create an alias](#6-create-and-check-an-alias) | `propose-library`, `install-treatments` | [Validation](../workflow/alias_validation_runner.py) · [Bundles](../workflow/treatment_bundles.py) |
| [7. Validate embedded hints and tasks](#7-embed-a-hint-and-validate-the-task-bank) | `validate-native-hints`, `validate-independent-bank` | [Exceptions](../workflow/native_hints.py) · [Bank](../workflow/independent_bank.py) |
| [8. Compare conditions and freeze a revised README](#8-freeze-conditions-and-evaluate-d2-separately) | `run-conditions`, `freeze-d2`, `run-evaluation` | [Conditions](../workflow/condition_evaluation.py) · [D2 checks](../workflow/d2_freeze.py) |
| [9. Diagnose a failure or run a puzzle](#9-review-development-failures-and-run-puzzles) | `fix-docs`, `puzzle-plan`, `puzzle` | [Revision](../vendor/aideal_engine/src/aideal/docfix.py) · [Puzzles](../vendor/aideal_engine/src/aideal/doc_check_puzzles.py) |
| [10. Continue on a worker](#10-run-on-a-worker-and-handle-interruptions) | `run_study.py --resume --execute` | [Study launcher](../scripts/run_study.py) |

[Jump to the command index](#command-index) for the exact help commands. The [controller](../workflow/__main__.py) uses `python scripts/aideal`. The [native engine](../vendor/aideal_engine/src/aideal/cli.py) uses `python -m aideal.cli` after the path export in section 1.

## 1. Start offline and run one puzzle
### Set up the terminal
In VS Code open Terminal → New Terminal in the folder containing `scripts/` and `workflow/`. Check `python3 --version`. If it is older than 3.10, use a newer interpreter in the first line or activate a suitable Conda environment. Install once. In later terminals, repeat only the activation line.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

### See both interfaces
The controller manages a study. The native engine discovers and evaluates APIs. The export makes the bundled engine importable in this terminal. Repeat the export in new terminals.

```sh
export PYTHONPATH="$PWD/vendor/aideal_engine/src"
python scripts/aideal status
python scripts/aideal --help
python -m aideal.cli --help
```

### Pause after one trial
The demo prepares two tasks and two documents. It runs valid, wrong-answer and missing-API controls before requesting any scripted program.

```sh
python scripts/reproduce_demo.py --output .local/demo \
  --pause-after-first
```

Expect `R0 fail -> R1 fail -> R2 pass`. The first complete trial ends after two repairs. A fresh run creates `inputs/study.json`, `freeze/frozen.json`, `partial.json` and `results/` under `.local/demo`.

### Find the exact inputs
The synthetic answer file stays with the checker. The audience request contains the public task and its permitted document.

```sh
cat .local/demo/inputs/bank.json
cat .local/demo/inputs/synthetic_grid.json
cat .local/demo/inputs/original.md
cat .local/demo/inputs/generated.md
```

## 2. Read every round and resume
### Inspect the prompt, code and verdict
Use the same terminal after section 1. Each round stores the request, the model process record and the checker process record in separate files.

```sh
T=".local/demo/results/Original README/synthetic_grid--synthetic_01"
for R in round_00 round_01 round_02
do
  echo "$R"
  cat "$T/$R/provider_001/request.json"
  cat "$T/$R/provider_001/process.json"
  cat "$T/$R/execution_001/process.json"
done
cat "$T/result.json"
```

`execution_pass` indicates execution succeeded. `target_reached` records a required API call. `oracle_pass` checks the answer. In R0 and R1 the first two are true and the answer is wrong. R2 satisfies all three.

### Resume the demo and open its report
Keep the same output folder. Repeating the demo after completion reuses saved responses.

```sh
python scripts/reproduce_demo.py --output .local/demo
python scripts/analyze_results.py \
  --results .local/demo/results \
  --output .local/demo/analysis
cat .local/demo/analysis/rounds.csv
find .local/demo/results -path '*/provider_*/process.json' | wc -l
```

Expect four trials and seven responses. Open `.local/demo/analysis/index.html` in a browser. On macOS use the command below.

```sh
open .local/demo/analysis/index.html
```

### Try the general launcher
Use a second root. The first command validates and freezes. The next runs one trial and returns exit 3 for the planned pause. The last resumes the schedule.

```sh
python scripts/run_study.py --config .local/demo/inputs/study.json --output .local/study
python scripts/run_study.py --resume --output .local/study \
  --execute --max-units 1 || test "$?" = 3
python scripts/run_study.py --resume --output .local/study --execute
```

## 3. Inspect an API and its branches
### Trace a native program
Run once in a fresh directory. If you already used chapter 7, keep its completed native demo and skip this command. Add `--pause` on a fresh run to stop before requests and checks.

```sh
python scripts/trace_original_micro.py --library demo \
  --output .local/native-demo
```

Open `.local/native-demo/TRACE.html`. The assertion changes from 5 to 7 to 6. The real function `double(3)` always returns 6.

### Discover the API and read its errors
These commands read the demo’s configuration. Expect one public name, `double`.

```sh
export PYTHONPATH="$PWD/vendor/aideal_engine/src"
CFG="$PWD/.local/native-demo/configs/aideal.yaml"
python -m aideal.cli --config "$CFG" profile
python -m aideal.cli --config "$CFG" api-surface --json
python -m aideal.cli --config "$CFG" log-prompt
cat .local/native-demo/summary.json
```

### Create isolated local branches
Requires Git. This creates a temporary repository containing only the example inside `.local`. Use an ordinary terminal without Git overrides. Keep the printed lab directory. The copied scaffold still refers to the original demo files. These branches illustrate setup only.

```sh
LAB=$(mktemp -d "$PWD/.local/branches.XXXXXX") &&
echo "$LAB" &&
LIB="$LAB/library" && STUDY="$LAB/study" &&
mkdir "$LIB" &&
cp -R .local/native-demo/library .local/native-demo/configs "$LIB/" &&
cp .local/native-demo/scaffold.py "$LIB/" &&
git init -q "$LIB" &&
git -C "$LIB" add library configs scaffold.py &&
git -C "$LIB" -c user.name="AIDEAL Demo" \
  -c user.email=demo@example.invalid commit -qm "Synthetic baseline" &&
python scripts/aideal attach --repo "$LIB" \
  --config "$LIB/configs/aideal.yaml" --output "$STUDY"
```

### Inspect the five branches
All start at the same commit. Each has its own folder. They contain draft scaffolds. No treatment has been evaluated.

```sh
python scripts/aideal versions --study "$STUDY"
git --git-dir="$STUDY/repository.git" worktree list
```

## 4. Preview an alias and read the results
### Inspect what the author would receive
Continue in the terminal from section 3. The template names a new file. The preview writes context and calls no model. Expect `llm_calls` to equal zero.

```sh
python scripts/aideal preview-library \
  --study "$STUDY" --api double \
  --alias-path-template 'library/aliases_{batch}.py' \
  --output "$LAB/preview"
cat "$LAB/preview/batch-0001/preview.json"
```

`manifest.json` identifies the complete preview. A preview contains no newly generated alias. Section 6 explains how to create one in a real development study.

### Recalculate published comparisons
The scripts use the bundled exports. They consume no tokens. Compare native acceptance and independently checked tasks separately.

```sh
python scripts/native_metrics.py
python scripts/discovery_metrics.py
python scripts/public_dashboard.py --output .local/results.html
cmp docs/public-dashboard.html .local/results.html
```

A successful `cmp` prints nothing. Open `.local/results.html`. Look for 2,711 eligible APIs and 48 configurations. This dashboard is separate from the four-trial demo report.

### Find the callers and run quick tests
Open `.local/code-map/CODE_MAP.html` and choose **Review by command**. Select session 2 for the repair loop. Add `--all-tracked` when building from Git to include supporting Python scripts and tests.

```sh
python scripts/build_code_map.py --output-dir .local/code-map
python -m unittest discover -s tests -p 'test_reproduce_demo.py'
```

### Check the full release
Use a clean checkout, a fresh output directory, Git, Node.js and a JDK. Review skips in the logs. Private checks require separate material.

```sh
python -m pip install -r requirements-tests.txt
python scripts/check_project.py --tests --output .local/verification
```

The report is `.local/verification/checks.json`. The [contributor guide](../CONTRIBUTING.md) covers optional provider tests.

## 5. Prepare a real library and compare documents
### Set paths and check the runtime
From here on, replace the example paths with reviewed inputs on the execution host. Use separate project roots for the two trials, each with matching source, data, model and execution settings. Bind both to the same reviewed API list. Check external tools and positive and negative controls first.

```sh
export PYTHONPATH="$PWD/vendor/aideal_engine/src"
D0CFG=/path/to/original/configs/aideal.yaml
D1CFG=/path/to/generated/configs/aideal.yaml
MANIFEST=/path/to/selected-apis.json
API=exact_selected_api
python -m aideal.cli --config "$D0CFG" profile
python -m aideal.cli --config "$D0CFG" api-surface --json
python -m aideal.cli --config "$D0CFG" api-tests --api "$API"
```

Use a static inventory to avoid model-assisted selection. Verify that the scaffold matches the target language. The engine can default to a Scala frame. Native model runs need the provider packages in `requirements-native.txt` and a compatible library environment. See [setup and controls](EXECUTION_DESIGN.md).

### Author D1 · model call
Use a dedicated authoring configuration for the selected API set. Zero means all configured entries. Use `--limit 1` only in a separate pilot. Check that D1 includes the API before continuing.

```sh
python -m aideal.cli --config "$D1CFG" readme --generate --limit 0
```

Default output is `docs/LLM_readme.md` in the configured project. For an interrupted generation, repeat with `--resume` and unchanged inputs. A plain `readme` command can create a skeleton.

### Evaluate the same API · model calls
The audience writes its own program and assertions. Choose a unique API identifier. Use `--max-fix-rounds 0` for R0 alone, or 2 for up to two repairs. Choose the setting before starting either arm.

```sh
python -m aideal.cli --config "$D0CFG" comprehension \
  --execute --doc original --doc-scope relevant \
  --manifest "$MANIFEST" --api "$API" \
  --max-fix-rounds 2 --show-code
```

```sh
python -m aideal.cli --config "$D1CFG" comprehension \
  --execute --doc aideal --doc-scope relevant \
  --manifest "$MANIFEST" --api "$API" \
  --max-fix-rounds 2 --show-code
```

Inspect `.aideal_exec/comprehension_progress.jsonl` and `run_<api-key>/attempt_0001/` under the configured work directory. Resume the same command with `--resume`. Omitting `--execute` can still call a model.

### Prepare multiple libraries
A host-specific catalog supplies absolute paths. Review the [Original](ORIGINAL_MICRO_RUN.md) and [D1](README_GENERATION_RUN.md) requirements first. These two prepare commands need real inputs. Replacing `--prepare` with `--run` permits spending.

```sh
CATALOG=/path/to/reviewed-libraries.yaml
python scripts/run_original_micro.py --catalog "$CATALOG" \
  --repairs 2 --output .local/original --prepare
python scripts/run_readme_generation.py --catalog "$CATALOG" \
  --scope manifest --output .local/author --prepare
```

## 6. Create and check an alias
### Attach a clean checkout
This example uses Python. Change the module path and extension for your library. The YAML source paths must resolve inside the clean Git repository. Use a fresh output outside it. Keep the original checkout unchanged.

```sh
REPO=/path/to/clean-library
OUT="$PWD/.local/library-development"
STUDY="$OUT/study"
API=exact_selected_api
MODEL=/path/to/alias-author.yaml
D1=/path/to/validated/LLM_readme.md
ALIAS_PLAN=/path/to/alias-control-plan.json
mkdir -p "$OUT"
python scripts/aideal attach --repo "$REPO" \
  --config "$REPO/configs/aideal.yaml" --output "$STUDY"
```

### Review the author input
The output contains source evidence. Check the exact API and remove private material before allowing model use. Each batch needs a distinct new source file.

```sh
python scripts/aideal preview-library --study "$STUDY" \
  --api "$API" --alias-path-template 'src/aliases_{batch}.py' \
  --output "$OUT/preview"
cat "$OUT/preview/batch-0001/preview.json"
```

### Request a proposal · model call
Use an author adapter configured for aliases. The batch limit bounds work per invocation. It is not a spending limit. Stop if no alias is proposed.

```sh
python scripts/aideal propose-library \
  --preview "$OUT/preview/manifest.json" \
  --model-config "$MODEL" --max-batches 1 \
  --output "$OUT/proposals"
```

### Validate before installation
Prepare a [library-specific plan](../tests/test_alias_validation_runner.py) for the batch artifact. Check `RECEIPT.json` for acceptance. A successful proposal alone cannot establish that the wrapper forwards correctly.

```sh
python -m scripts.run_alias_validation_plan \
  --plan "$ALIAS_PLAN" --output "$OUT/alias-checks"
cat "$OUT/alias-checks/RECEIPT.json"
```

### Bundle and install · local commits
For several batches repeat `--proposal` for every accepted batch. Review the complete bundle before installation. Installation writes local commits on treatment branches. Rebuild and retest those branches.

```sh
python scripts/aideal bundle-proposals \
  --proposal "$OUT/proposals/batch-0001/proposal.json" \
  --readme "$D1" --output "$OUT/bundle"
```

```sh
python scripts/aideal install-treatments --study "$STUDY" \
  --proposal "$OUT/bundle/proposal.json"
python scripts/aideal versions --study "$STUDY"
```

## 7. Embed a hint and validate the task bank
### Review failures from development only
Continue with `OUT` and `STUDY` from section 6. The development manifest must bind the source and failures observed with Original at R0. Held-out evaluation failures are excluded.

```sh
DEV_R0=/path/to/development-failures.json
H_MODEL=/path/to/hint-author.yaml
H_PLAN=/path/to/hint-control-plan.json
python scripts/aideal preview-native-hints \
  --manifest "$DEV_R0" --output "$OUT/h-preview"
cat "$OUT/h-preview/preview.json"
```

### Propose guidance · model call
Stop if the output says `no_supported_runtime_hints`. Keep the existing failure condition and exception type.

```sh
python scripts/aideal propose-native-hints \
  --preview "$OUT/h-preview/preview.json" \
  --model-config "$H_MODEL" --output "$OUT/h-proposal"
```

### Validate and review
Compare triggering, corrected, valid and unrelated cases on both builds. Read the JSON verdict even if the command exits successfully.

```sh
python scripts/aideal validate-native-hints \
  --proposal "$OUT/h-proposal/prepared/proposal.json" \
  --validation-plan "$H_PLAN" --output "$OUT/h-checks"
cat "$OUT/h-checks/validation.json"
```

### Install · writes uncommitted source
Only after `validated`, apply to clean matching copies. Inspect both diffs, review the receipt and commit and rebuild on each branch before freezing. The library emits guidance only when the corresponding exception fires.

```sh
for ARM in "Error hints only" "Combined"
do
  python scripts/aideal install-native-hints \
    --validation "$OUT/h-checks/validation.json" \
    --target "$STUDY/$ARM/source" || break
  git -C "$STUDY/$ARM/source" diff
done
```

### Validate an independent bank
Supply a trusted checker and [separate public and private inputs](INDEPENDENT_BANKS.md). Run controls twice. A reviewer must approve the exact two receipts in order before the freeze.

```sh
BANK=/path/to/bank-manifest.json
REVIEW=/path/to/review.json
for N in 1 2
do
  python scripts/aideal validate-independent-bank \
    --manifest "$BANK" --output "$OUT/check-$N" || break
done
```

```sh
python scripts/aideal freeze-independent-bank --manifest "$BANK" \
  --validation "$OUT/check-1/VALIDATION.json" \
  --validation "$OUT/check-2/VALIDATION.json" \
  --review "$REVIEW" --output "$OUT/bank"
python scripts/aideal verify-independent-bank \
  --frozen "$OUT/bank/frozen.json"
```

## 8. Freeze conditions and evaluate D2 separately
### Configure the eight conditions
Use the same `OUT` as section 6. Supply a full [condition configuration](../tests/test_eight_arm_conditions.py) with `schema_version: 3`, `design: eight_arm`, matched tasks, four pinned library builds, two documents and validated adapters. The five branch folders alone do not define these eight conditions.

```sh
CONDITIONS=/path/to/condition-study.yaml
python scripts/aideal freeze-conditions \
  --config "$CONDITIONS" --output "$OUT/freeze"
```

### Run one trial · model calls
This launches one Original trial and its permitted repairs. Check `report.json`, `REPORT.md` and the attempt files before continuing.

```sh
python scripts/aideal run-conditions \
  --study "$OUT/freeze/frozen.json" --output "$OUT/results" \
  --condition original --max-units 1
```

### Resume all conditions · model calls
Use the same freeze and output. Removing the limits permits all remaining trials. A provider retry stays within a round. A checked program failure can advance to the next repair.

```sh
python scripts/aideal run-conditions \
  --study "$OUT/freeze/frozen.json" --output "$OUT/results"
```

### Review memory and diagnose a failure
Use a separate development copy. Distillation updates its notes. Context-only mode previews the evidence. Full diagnosis can call the model. See [revision rules](../scripts/revision_followup/README.md) before editing entries.

```sh
DEV_CFG=/path/to/development/configs/aideal.yaml
python -m aideal.cli --config "$DEV_CFG" notes-distill
python -m aideal.cli --config "$DEV_CFG" notes-prompt
python -m aideal.cli --config "$DEV_CFG" deep-dive \
  --api "$API" --context-only
```

### Freeze existing D2 evidence
The [D2 contract](D2_DEVELOPMENT.md) requires validated revisions and disjoint tasks. These commands verify existing work. They do not generate the revised document.

```sh
D2_CONTRACT=/path/to/validated-contract.json
python scripts/aideal freeze-d2 --contract "$D2_CONTRACT" \
  --output "$OUT/d2"
python scripts/aideal verify-d2 --frozen "$OUT/d2/frozen.json"
```

### Test fresh programs · model calls
Use a new `readme_evaluation` configuration with `design: d2_followup`, the frozen D2 receipt and held-out bank. Set `common.max_snippet_fixes` to 0 for first attempts only.

```sh
D2_CFG=/path/to/d2-evaluation.yaml
python scripts/aideal freeze-evaluation --config "$D2_CFG" \
  --output "$OUT/d2-study"
```

```sh
python scripts/aideal run-evaluation \
  --study "$OUT/d2-study/frozen.json" --output "$OUT/d2-results"
```

## 9. Review development failures and run puzzles
### Read the failure history
Point `DEV_CFG` at an isolated development project. Check the report against the exact failed program before revising any guidance. The native tools use configured log paths. Avoid pasting private log contents into shared files.

```sh
python -m aideal.cli --config "$DEV_CFG" log-prompt
python -m aideal.cli --config "$DEV_CFG" notes-prompt
python -m aideal.cli --config "$DEV_CFG" fix-docs --help
```

### Preview a README edit
Supply the native development results JSON and the matching API manifest. The target preview is separate from any revision of the measurement inputs.

```sh
DEV_JSON=/path/to/development-results.json
python -m aideal.cli --config "$DEV_CFG" fix-docs \
  --from-results "$DEV_JSON" --manifest "$MANIFEST" \
  --doc aideal --doc-scope relevant --max-apis 1 --dry-run
```

### Diagnose and repair · model calls and edits
Run only on a disposable development copy. This native editing command can rewrite entries and execute code. The six-library revision study adds separate validation and evidence requirements. A successful local edit alone does not qualify as a frozen D2.

```sh
python -m aideal.cli --config "$DEV_CFG" fix-docs \
  --from-results "$DEV_JSON" --manifest "$MANIFEST" \
  --doc aideal --doc-scope relevant --deep-dive-first \
  --max-apis 1 --retry-rounds 0 --report "$OUT/docfix.json"
```

### Plan native puzzles
Use a bank compatible with the configured native app runner. This integration plan differs from the independent-bank receipt in section 7. Review the resulting plan before execution.

```sh
PUZZLES=/path/to/puzzle-bank.json
DATA=/path/to/sample-data
python -m aideal.cli --config "$D0CFG" puzzle-plan \
  --bank "$PUZZLES" --sample-data "$DATA" \
  --mode discovery --out "$OUT/puzzle-plan.json"
```

### Execute the plan · possible model calls
The app runner must already be installed and configured. Keep memory off for isolated comparisons. Even a puzzle dry run starts the configured runner.

```sh
python -m aideal.cli --config "$D0CFG" puzzle \
  --plan "$OUT/puzzle-plan.json" --doc original --memory off
```

## 10. Run on a worker and handle interruptions
### Choose one execution host
Local execution is enough for the tutorials. For a long study, sign in to your worker, enter its checkout and activate its environment. Supply paths for that host. Use a compute allocation if the cluster requires it. Do not move a frozen local trial to a different host.

```sh
ssh your-worker
```

In the worker terminal, use its own path.

```sh
cd /path/to/AIDEAL_workflow
. .venv/bin/activate
python --version
git rev-parse HEAD
python scripts/aideal status
```

### Freeze and inspect a new study
Use a trusted shared-runner configuration. This example runs the configured controls. Check the frozen inputs before allowing model access. Each output needs a single writer.

```sh
python scripts/run_study.py --config /path/to/study.yaml \
  --output .local/worker-study
```

### Start one unit · possible model calls
This command permits one complete trial including repairs. Exit 3 means the schedule is partial. Inspect the trial and `analysis/index.html` before continuing.

```sh
python scripts/run_study.py --resume --output .local/worker-study \
  --execute --max-units 1
```

### Continue in a persistent terminal
Use this option only where `tmux` is available and allowed. This can run all remaining model calls. Verify the approved scope and budget first. A limit on trials is not a monetary cap.

```sh
tmux new-session -d -s aideal-study \
  '.venv/bin/python scripts/run_study.py --resume --output .local/worker-study --execute >> .local/worker-study/run.log 2>&1'
tmux list-sessions
tail -f .local/worker-study/run.log
```

Ctrl+C leaves the log viewer. Check the session and latest report before restarting. The research cluster controllers have their own pinned launch records. These examples target only `run_study.py`.

### Diagnose a stopped study
Exit 0 means success for the requested action, including a freeze alone. For 2, inspect the inputs, provider or checker. For 3, resume unchanged. For 4, inspect unresolved generations. A failed program is a measured outcome.

### Retry a provider · possible charges
Only for a confirmed pending request after fixing the service and confirming the previous process has stopped. The option increases the transport retry allowance. It does not fix incorrect programs or add a repair round.

```sh
python scripts/run_study.py --resume --output .local/worker-study \
  --execute --retry-provider --max-units 1
```

## Command index

Expand a group and copy a complete help command. The examples below show options without starting a trial. Activate your Python environment first and export the engine path in section 1. The optional `serve` command requires `requirements-mcp.txt`. For older studies, check the historical names before interpreting an existing command.

<details>
<summary>Controller (27)</summary>

| Help command | Purpose |
|---|---|
| `python scripts/aideal attach --help` | Clone a clean local library into five isolated Git branches. |
| `python scripts/aideal bundle-proposals --help` | Assemble reviewed proposal files into a complete treatment bundle. |
| `python scripts/aideal compare-duplicates --help` | Compare compatible before and after reports. |
| `python scripts/aideal freeze-conditions --help` | Run controls and freeze a comparison of library builds. |
| `python scripts/aideal freeze-d2 --help` | Bind an existing revised README to its validation evidence and test split. |
| `python scripts/aideal freeze-evaluation --help` | Validate controls and freeze a comparison of README versions. |
| `python scripts/aideal freeze-independent-bank --help` | Bind two independent control receipts and human review to the bank. |
| `python scripts/aideal install-native-hints --help` | Write validated exception messages to a separate clean checkout. Review the uncommitted changes. |
| `python scripts/aideal install-refactor --help` | Commit reviewed source replacements in a separate worktree. |
| `python scripts/aideal install-treatments --help` | Write local commits on the isolated treatment branches. |
| `python scripts/aideal prepare-native-hints --help` | Prepare edits from an existing specification without installation. |
| `python scripts/aideal prepare-study --help` | Generate draft study records from a trusted YAML file without cloning. |
| `python scripts/aideal preview-library --help` | Inspect API batches and source context for alias proposals. |
| `python scripts/aideal preview-native-hints --help` | Collect original R0 development failures before asking an author for a hint. |
| `python scripts/aideal propose-library --help` | Ask the author model for a batch of proposals. Can incur charges. |
| `python scripts/aideal propose-native-hints --help` | Ask the author model for exception guidance. Can incur charges. |
| `python scripts/aideal run-conditions --help` | Run or resume fixed tasks on selected builds. Can incur model charges. |
| `python scripts/aideal run-evaluation --help` | Run or resume fixed tasks with frozen documents. Can incur model charges. |
| `python scripts/aideal scan-duplicates --help` | Find duplicate candidates in the attached library. |
| `python scripts/aideal serve --help` | Start the optional MCP server. Requires requirements-mcp.txt. |
| `python scripts/aideal status --help` | Inspect the controller or an existing study. |
| `python scripts/aideal validate-independent-bank --help` | Check the reference, wrong output and API bypass. |
| `python scripts/aideal validate-native-hints --help` | Run four paired controls with and without the proposed hint. |
| `python scripts/aideal verify --help` | Check a supplied study archive against its file manifest. |
| `python scripts/aideal verify-d2 --help` | Recheck all artifacts behind a D2 receipt. |
| `python scripts/aideal verify-independent-bank --help` | Recheck a frozen test bank and its inputs. |
| `python scripts/aideal versions --help` | List the study’s Git branches, revisions and paths. |

</details>

<details>
<summary>Native engine (36)</summary>

| Help command | Purpose |
|---|---|
| `python -m aideal.cli alias-add --help` | Mark an alias as added in the registry. Source installation is separate. |
| `python -m aideal.cli alias-overlap --help` | Compare the alias suggestions for two models. |
| `python -m aideal.cli alias-report --help` | Summarize the native alias registry. |
| `python -m aideal.cli alias-suggest --help` | Find possible aliases in the error log. Use propose-library for executable proposals. |
| `python -m aideal.cli all --help` | Run the configured native checks. May include model calls. |
| `python -m aideal.cli api-surface --help` | Inventory callable API definitions, ownership and visibility. |
| `python -m aideal.cli api-tests --help` | Locate examples in the library’s tests. |
| `python -m aideal.cli augment --help` | Incorporate recorded failures and guidance into the documentation. |
| `python -m aideal.cli catalogue --help` | Write a class index and per-class documents. |
| `python -m aideal.cli completeness --help` | Compare document coverage with the selected API set. |
| `python -m aideal.cli comprehension --help` | Evaluate native API examples at R0 with optional R1 and R2 repairs. Can incur charges. |
| `python -m aideal.cli dedup --help` | Inspect overloads, forwarding wrappers and duplicate candidates. |
| `python -m aideal.cli deep-dive --help` | Inspect source and failure history. Full diagnosis can incur charges. |
| `python -m aideal.cli fix-docs --help` | Revise development examples and run checks. Can edit documentation and incur charges. |
| `python -m aideal.cli fix-report --help` | Summarize failures and recoveries from a saved run. |
| `python -m aideal.cli form --help` | Check the generated document’s structure. |
| `python -m aideal.cli grounding --help` | Check evidence behind README entries. Annotation can change the document. |
| `python -m aideal.cli init --help` | Prepare a starter configuration or initialize a project profile. |
| `python -m aideal.cli intended --help` | Select likely intended APIs, potentially using a model for ambiguous cases. |
| `python -m aideal.cli intent --help` | Review evidence for selecting user-facing APIs. |
| `python -m aideal.cli intent-compare --help` | Compare selection with and without a model signal. May call a model. |
| `python -m aideal.cli log-add --help` | Append a failure or repair record. |
| `python -m aideal.cli log-prompt --help` | View the failure history as prompt text. |
| `python -m aideal.cli manifest --help` | Write original and generated API coverage and a selected name list. |
| `python -m aideal.cli notes-add --help` | Save a development note. |
| `python -m aideal.cli notes-distill --help` | Group repeated failures into development memory. |
| `python -m aideal.cli notes-prompt --help` | Display distilled notes as prompt text. |
| `python -m aideal.cli organize --help` | Group entries by class and optionally write an index. |
| `python -m aideal.cli prepare-docs --help` | Capture the configured original documentation. |
| `python -m aideal.cli profile --help` | Check required project information and missing fields. |
| `python -m aideal.cli puzzle --help` | Execute the configured integration runner. Can incur charges. |
| `python -m aideal.cli puzzle-plan --help` | Record a fixed composition or discovery puzzle plan. |
| `python -m aideal.cli readme --help` | Create a README skeleton or request D1 entries with --generate. Generation can incur charges. |
| `python -m aideal.cli scaffold --help` | Preview a program template. Check the language and frame before writing it. |
| `python -m aideal.cli surface-audit --help` | Cross-check catalog entries against current source visibility. |
| `python -m aideal.cli tasks --help` | Load tasks or request new tasks from the author model. |

</details>

<details>
<summary>Study utilities (29)</summary>

| Help command | Purpose |
|---|---|
| `python -m scripts.analyze_results --help` | Recompute results from saved evidence. |
| `python -m scripts.build_code_map --help` | Build a local, searchable function map without importing or running AIDEAL. |
| `python -m scripts.build_reviewed_qualified_bank --help` | Build a qualified API bank from audited source and review evidence. |
| `python -m scripts.check_extra_fixtures --help` | Validate additional inputs before freezing a new study. |
| `python -m scripts.check_project --help` | Check this checkout offline. |
| `python -m scripts.collect_attempt_logs --help` | Export a diagnostic excerpt and the failing check per saved native failure. |
| `python -m scripts.discovery_metrics --help` | Recompute the 31-puzzle comparison from public flags without running models. |
| `python -m scripts.export_error_examples --help` | Join a reviewed native failure catalogue to the matching read-only lab logs. |
| `python -m scripts.inspect_workflow --help` | Read-only native-run audit. |
| `python -m scripts.install_generated_readme --help` | Update eligible Git branch references with an authored README. |
| `python -m scripts.make_cluster_queue --help` | Write an explicit all-library queue. |
| `python -m scripts.native_metrics --help` | Check the public Study 1 results offline. |
| `python -m scripts.preflight_cluster_libraries --help` | Offline native runtime controls: real scaffolds/execution, scripted responses. |
| `python -m scripts.prepare_cluster_inputs --help` | Inventory and export pinned native R0 inputs. |
| `python -m scripts.prepare_source_hint_authoring --help` | Prepare or verify a source-hint authoring request. |
| `python -m scripts.preview_repair_feedback --help` | Preview concise JVM repair messages on a frozen discovery pilot. |
| `python -m scripts.public_dashboard --help` | Generate the standalone AIDEAL dashboard from public counts, never from trial logs. |
| `python -m scripts.report_experiment_costs --help` | Summarize saved Gemini receipts and label projections without reading secrets. |
| `python -m scripts.reproduce_demo --help` | Pause and resume a scripted R0, R1 and R2 puzzle with real checks. |
| `python -m scripts.run_alias_validation_plan --help` | Run one hash-bound alias validation plan in a fresh isolated workspace. |
| `python -m scripts.run_cluster_experiment --help` | Launch a prepared cluster queue with a key file. Can incur model charges. |
| `python -m scripts.run_original_micro --help` | Scan, prepare or run the Original native API batch. --run can incur charges. |
| `python -m scripts.run_readme_generation --help` | Prepare or author D1 across a library catalog. --run can incur charges. |
| `python -m scripts.run_source_hint_authoring --help` | Prepare one candidate or send a reviewed request. Sending can incur model charges. |
| `python -m scripts.run_source_hint_controls --help` | Run or verify four paired controls for a source-hint candidate. |
| `python scripts/run_study.py --help` | Freeze, pause and resume a portable study. --execute permits model use. |
| `python -m scripts.trace_original_micro --help` | Inspect native prompts and assertions. Only --live can use Gemini. |
| `python -m scripts.trace_view --help` | Build a local evidence viewer. |
| `python -m scripts.verify_source_snapshots --help` | Audit exact upstream snapshot trees. |

</details>

<details>
<summary>Historical names (7)</summary>

| Help command | Purpose |
|---|---|
| `python scripts/aideal install-source-hints --help` | Compatibility command. Install validated source comments for schema 2 studies. New native-message validations use install-native-hints. |
| `python scripts/aideal preview-improvements --help` | Compatibility command for a single preview. Use preview-library for new proposals. Select a small API scope with --api to produce one batch. |
| `python scripts/aideal preview-source-hints --help` | Compatibility command. Collect Original R0 failures. Use preview-native-hints for new native-message studies. |
| `python scripts/aideal propose-improvements --help` | Compatibility command for saved single-preview artifacts. Use propose-library for new library preview manifests, then bundle-proposals. |
| `python scripts/aideal propose-source-hints --help` | Compatibility command. Propose source-comment guidance for schema 2 studies. Use propose-native-hints for new native-message studies. |
| `python scripts/aideal show-fix-hints --help` | Compatibility diagnostic for legacy JSON hints. Native exception guidance reaches repair through execution feedback and is not retrieved with this command. |
| `python scripts/aideal validate-source-hints --help` | Compatibility command. Validate source-comment guidance. New native-message proposals require validate-native-hints instead. |

</details>

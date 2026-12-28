# Follow an experiment from setup to verdict

[Commands for each stage](COMMANDS.md) · [Step through the code](CODE_REVIEW.md) · [Understand an error](ERROR_REVIEW.md) · [Published results](../evidence/native-2026-12-22/)

![Study design, repair loop and evidence folders](experiment-workflow.svg)

## 1. Reproduce a trial without a key

Use a trusted checkout on macOS or Linux with Python 3.10 or later. Start in the repository root. A fresh output directory protects previous attempts. Run this block in one terminal.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-tests.txt
python -m pip check
mkdir -p .local
OUT=$(mktemp -d "$PWD/.local/review.XXXXXX")
echo "$OUT"
git rev-parse HEAD
python scripts/check_project.py --output "$OUT/health"
python scripts/reproduce_demo.py --output "$OUT/demo" --pause-after-first
TRIAL="$OUT/demo/results/Original README/synthetic_grid--synthetic_01"
for R in "$TRIAL"/round_*; do
    echo "$R"
    python -m json.tool "$R/provider_001/request.json"
    cat "$R/provider_001/stdout.txt"
    cat "$R/execution_001/stdout.txt"
done
python scripts/reproduce_demo.py --output "$OUT/demo"
python scripts/analyze_results.py --results "$OUT/demo/results" --output "$OUT/demo/analysis"
```

Open `demo/analysis/index.html` inside the printed folder. The scripted grid program returns 12, then 5, then 6. The real checker accepts only the last one. Four trials use seven scripted replies. Each trial records its first passing round once. A transport retry is another attempt at the same request. A repair asks for a new program after a checked failure.

## 2. Learn the same launcher you will use on a worker

The commands below reuse the scripted model in the demo configuration. With a real provider, `--execute` can spend money. First inspect the frozen model and checker, the allowed documents and the scope of the trial. Never place keys in YAML, logs or shared output.

```sh
CFG="$OUT/demo/inputs/study.json"
RUN="$OUT/controlled"
python scripts/run_study.py --config "$CFG" --output "$RUN"
python - "$RUN/freeze/frozen.json" <<'PY'
import json, sys
f = json.load(open(sys.argv[1]))
print(f['study_sha256'], f['config']['model']['name'])
print(json.dumps(f['readiness'], indent=2))
print('Verified controls', f['validation']['validated'])
PY
python scripts/run_study.py --resume --output "$RUN" --execute --max-units 1 || test "$?" = 3
python scripts/run_study.py --resume --output "$RUN" --execute
```

Exit 3 means work remains. Exit 2 requires checking provider or checker evidence. Exit 4 means generation stopped without a usable program for at least one scheduled trial. A changed bank, model policy, controller, interpreter or checker requires another freeze and output directory. Do not move a partially completed run to a different machine and assume absolute paths still work.

## 3. Prepare real inputs before generation

Follow [sections 3–10 of the command guide](COMMANDS.md#3-inspect-an-api-and-its-branches) for the complete flags and [the configuration contract](REPRODUCE.md). The real libraries, compiled artifacts, adapters, private checks and staged runtime directories must be provisioned separately. A public checkout reproduces the demo and public summaries. It cannot start all six private studies.

| Step | What goes in | What to check before moving on |
|---|---|---|
| Inventory | Source revision, language, public owner and API signature | Record imports, overload selection and original reference matches separately. Exclude inaccessible targets before comparing conditions. |
| Prepare the worker | Actual paths, fixture files, writable output, pinned interpreter, toolchain and packages | Load the fixture, run the real API, verify a known value and deliberately trigger a failed check. Repeat for every relevant build. |
| Prepare treatments | Original references, source-grounded README entries, development cases | Validate aliases and exception messages. Preserve failed proposals. Freeze the selected versions and the independent bank. |
| Freeze | One trusted YAML, one model, shared settings and checks | Read the runtime snapshot and reference results. Reject differences outside the intended treatments. |
| Execute | Frozen study plus an empty results directory | Verify the reference and negative controls for pending cases before a provider request. Review the first unit and then resume. |
| Evaluate revisions | Development histories, proposed edits and three executable examples per accepted edit in the six-library study | Freeze D2, then start fresh D1 and D2 programs. Keep entries without edits as repeatability checks. |
| Analyze | First success, verified failures, unresolved attempts, usage and trial IDs | Pair the same targets. Separate self-checks from fixed tasks and development from evaluation. |

Place `required_imports` and `required_tools` beside `command` and `artifacts` on the relevant checker or model. For example, a Python checker that invokes Java can declare the following additional fields.

```yaml
required_imports: [numpy]
required_tools: [java, javac]
```

Only declare actual dependencies. Use an explicit Python launcher for import checks. Install the optional provider dependencies in that interpreter. The built-in Gemini route checks the SDK locally and requires a key at launch. The guard does not contact the provider, test billing or install missing packages. For a shell, container or remote checker, make the trusted reference run inside its actual runtime. An import in the parent process cannot verify a package inside a container.

The shared runner compares the model and checker environments to the study freeze on every launch with pending work. Python receipts include installation records, code loaded by declared imports, and a digest of relevant runtime settings. Keep different language environments separate and match them across conditions within each library. If a package changes, restore the original worker or freeze a new study in a fresh directory. Earlier releases must use their own frozen runner. Changes to a package file that the probe never imports can escape these checks. Keep the actual controls and immutable dependency files with the study.

For Java and Scala, compile and run a fixture using the study classpath and selected JDK. Enable Java assertions. Reject a negative control that fails during compilation instead of reaching its intended check. For Python, test optional backends on the specific targets that require them. For SQL, verify function availability and materialize the answer. An agent-generated syntax error after successful controls remains a program failure. A missing required file in a trusted control blocks the run.

## 4. Review just the path that matters

| Stop | Entry | Input → output |
|---|---|---|
| One command | [run](../scripts/run_study.py#L58) | Configuration or resume folder → verified study and report |
| Two supported freezes | [README](../workflow/evaluation_setup.py#L370) or [conditions](../workflow/evaluation_freeze.py#L393) | Bank, controls and settings → frozen.json |
| Runtime | [runtime_snapshot](../workflow/evaluation_readiness.py#L127) and [preflight](../workflow/evaluation_runner.py#L85) | Declared runtime and pending cases → receipt and checked control verdicts, or stop |
| Shared context | [study_documentation](../workflow/evaluation_readme.py#L73) and [audience_prompt](../workflow/evaluation_readme.py#L25) | Public task, documents and preceding failure → audience text |
| Trial | [run_unit](../workflow/evaluation_runner.py#L108) | Condition, case, trial, settings → one row over R0–R2 |
| Request | [_request_solution](../workflow/evaluation_program_generation.py#L54) | Exact request → existing response or one adapter process per provider attempt |
| Gemini | [main](../workflow/model_adapter.py#L48) | JSON on standard input → SDK call at line 79 → response JSON. The preview CLI shares this implementation. The offline demo calls its own scripted adapter. |
| Verdict | [execution](../workflow/execution.py#L86) and [verify_row](../workflow/evaluation_runner.py#L190) | Checker response and stored files → verified result or unresolved trial |

Set breakpoints at lines 126, 138, 154, 163 and 167 of `workflow/evaluation_runner.py`. Inspect `request` after stepping over line 126. Read `response`, `code`, `process`, `passed` and `previous` as they appear. The adapter runs in a child process. Its request file gives the exact input even when your debugger follows only the parent. [Debugger commands and every round](CODE_REVIEW.md#pause-inside-the-real-loop).

The historical research scripts have their own frozen execution paths. In the [revision study](../scripts/revision_followup/README.md), follow [development](../scripts/revision_followup/revise.py#L265), [the measured request](../scripts/revision_followup/meter.py#L269), [the native program](../scripts/revision_followup/native.py#L129), [fresh paired evaluation](../scripts/revision_followup/evaluate.py#L233) and [independent tasks](../scripts/revision_followup/independent.py#L424). The public controller does not rewrite those experiments.

## 5. Find one trial, even with hashed directories

In the public runner use `results/<condition>/<case>--<trial>/round_00/`. The provider request contains the exact system and user text. The execution request includes program code and may include private checks. Keep it private. Read `result.json` one level up for the first pass and evidence links.

In a staged revision study use the command below from its root. It prints paths without transmitting data. Replace the bank and index to inspect another API. The key is the first 20 hexadecimal characters of the SHA-256 digest of the exact UTF-8 API identifier. The study digest instead binds the frozen plan. The Git commit identifies the code version.

```sh
python3 - rdpro_scala 0 <<'PY'
import hashlib, json, sys
from pathlib import Path
bank = Path(sys.argv[1])
api = json.loads((bank / 'eligible.json').read_text())[int(sys.argv[2])]
key = hashlib.sha256(api.encode('utf-8')).hexdigest()[:20]
print(api, key)
for group, record in [('development', 'summary.json'), ('native', 'pair.json')]:
    folder = bank / group / key
    file = folder / record
    if file.exists() and json.loads(file.read_text())['api'] != api:
        raise SystemExit('Wrong API in saved record')
    print(file, 'recorded' if file.is_file() else 'pending')
    for attempt in sorted(folder.glob('*/request.json')):
        print(attempt.parent, sorted(f.name for f in attempt.parent.glob('*.json')))
PY
```

Development uses `R0`, `R1`, `R2` and sometimes `author`. Fresh API comparisons use `eval_d1` and `eval_d2`. Fixed tasks use `<bank>/independent/<task_id>/eval_d1/result.json` and the equivalent D2 path. A directory alone provides no evidence of a completed pair.

## 6. Decide when to trust the comparison

Hold model, settings, task, input data, checker policy, context limits and feedback formatter constant within a paired study. The document, alias interface or exception text can differ by design. The task prompt changes for guided versus discovery puzzles. Independent tasks hide the reference answers. Self-checking API programs ask the model to choose its own example and assertion.

The [historical comparison](../evidence/native-2026-12-22/README.md) spans multiple controller versions. Treat a result from an environment replay as a separate observation. Preserve the original request, response, script, checks and runtime. Change only the verified environment defect, rerun the identical program and repeat the checks. A different first failure also changes later repair inputs. An old repair sequence cannot stand in for that new sequence.

Recalculate and check the public tables offline from the repository root.

```sh
python scripts/native_metrics.py
python scripts/discovery_metrics.py
python scripts/public_dashboard.py --output "$OUT/public-dashboard.html"
python scripts/check_project.py --tests --output "$OUT/full-check"
```

Use the trial counts and separate totals for each study. Count only the earliest pass per trial. Keep infrastructure incidents, unverified evidence, incomplete model output and checked program failures in separate categories. Keep raw files and receipts whenever a later round refers to them.

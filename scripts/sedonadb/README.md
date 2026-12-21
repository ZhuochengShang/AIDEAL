# SedonaDB SQL evaluation

The [published comparison](../../evidence/native-2026-12-21/) covers **217
SQL targets across eight configurations**. Python runs the generated checks
against SedonaDB's SQL interface. Rust implements the engine. The registry,
documentation inventory and selected targets count different things.

## Check the execution environment

Use SedonaDB 0.5.0 and install PyArrow, Rasterio, pyproj and PyYAML in the
measured Python environment. Set `SEDONA_PYTHON` to the interpreter's absolute
path and `SEDONA_SOURCE` to a pinned checkout of release
`apache-sedona-db-0.5.0`. The [registry reader](../../vendor/aideal_engine/src/aideal/api_registry.py)
is included. No additional patch is required.

From the workflow root, choose a new directory for the runtime receipt and setup.

```sh
OUT=.local/sedona-setup
mkdir -p "$OUT"
"$SEDONA_PYTHON" scripts/sedonadb/preflight.py --output "$OUT/runtime.json" \
  --expected-registry studies/sedonadb/evidence/configured_registry.json \
  --fixtures studies/sedonadb/evidence
"$SEDONA_PYTHON" scripts/sedonadb/build_setup.py --workflow "$PWD" \
  --source "$SEDONA_SOURCE" --output "$OUT/setup" --python "$SEDONA_PYTHON" \
  --preflight "$OUT/runtime.json" \
  --source-revision 751453f04cd6e09842adf3073b2b3dac7d1777bc
```

The setup builder produces a catalog entry suitable for
`scripts/run_original_micro.py`, a native configuration, frozen manifest, source
evidence inventory, project profile, local fixtures, and runtime helpers.
Without a successful preflight the catalog stays explicitly blocked. The runtime
registry supersedes the historical registry when it differs; newly observed
names retain source/documentation evidence or explicitly labeled measured
registry evidence when no literal source registration is found. No model calls occur
during preflight or preparation.

Before importing SedonaDB, the helper replaces inherited PROJ/GDAL path settings
with the measured wheels' data paths. Rasterio/GDAL use Rasterio's bundled PROJ
database; Sedona's standalone PROJ engine explicitly uses pyproj's database and
library. Both database checksums and schema-layout versions are recorded.

Compare the newly built inventory with the reviewed manifest before running
any trials. A fresh registry scan alone cannot reproduce the study selection.
The initial program must materialize the target SQL operation, pass a Python
assertion and emit a `__CHECK__ <target> <witness>` line. This is native
acceptance. An independent task needs a separate checker.

The unchanged source and documentation are bound by checksums. Reuse prepared
outputs only with identical inputs. On Linux, use new Linux interpreter and
extension paths; archived macOS binaries and dylib paths are not reusable.

## Treatment admission after Original and D1 R0

SedonaDB aliases and embedded hints use the exact saved Original and D1 R0
results for the same reviewed 217-API bank. This is adaptive same-bank
development, not a task-held-out causal estimate. Every admitted condition must
still start fresh audience programs; saved R0 answers are not evaluation results.

Code map:

1. `record_development_split.py` binds the API bank and exact R0 result hashes.
2. `build_development_ledger.py` binds executed programs, requested targets,
   diagnostics, and one passing command-smoke program.
3. `run_treatment_admission.py` prepares available candidates, derives controls,
   builds isolated wheels, validates them, and writes `admission/RUNTIMES.json`.
4. `freeze_treatment_conditions.py` replays receipts and prepares fresh condition
   namespaces twice. It does not start evaluation.

Alias controls compare canonical behavior before and after treatment, valid and
invalid alias calls, and a bound unrelated query that contains neither name.
Hint controls bind the exact trigger program and native diagnostic, then compare
trigger, corrected, valid, and same-API/different-diagnostic programs on baseline
and candidate runtimes. Combined admission replays both sets. If only one factor
is usable, only its two conditions (`A`/`D1+A` or `H`/`D1+H`) are admitted.

Each source version builds under its own `cargo-target/<variant>` directory, including Cargo intermediates. This prevents a packaged wheel from changing dependencies used by the next build. Admission checks this layout and verifies each installed tree against its recorded hashes.
Admission always compiles the baseline from its clean pinned worktree. An
external wheel or smoke build is never reused as the admitted baseline.

```sh
python -m scripts.sedonadb.record_development_split \
  --result ORIGINAL_RESULT.json --result D1_RESULT.json \
  --selected-manifest SELECTED_API_BANK.json \
  --human-decision-reference REVIEW_RECORD --output DEVELOPMENT_SPLIT.json

python -m scripts.sedonadb.run_treatment_admission \
  --alias-readiness ALIAS_READINESS.json --alias-authoring ALIAS_RESULT.json \
  --hint-readiness HINT_READINESS.json --hint-authoring HINT_RESULT.json \
  --development-split DEVELOPMENT_SPLIT.json \
  --original-result ORIGINAL_RESULT.json --generated-result D1_RESULT.json \
  --baseline-source CLEAN_SEDONADB_SOURCE \
  --source-revision 751453f04cd6e09842adf3073b2b3dac7d1777bc \
  --selected-manifest SELECTED_API_BANK.json --maturin MATURIN \
  --python MEASURED_PYTHON --expected-registry EXPECTED_REGISTRY.json \
  --output NEW_ADMISSION_DIRECTORY
```

This driver makes no model calls and launches no evaluation trials. Review
`FACTOR_STATUS.json`, `BUILD.json`, validation receipts, the command smoke, and
`admission/RUNTIMES.json` before freezing conditions.

`MEASURED_PYTHON` must be the virtual-environment entrypoint itself, such as
`.../envs/sedonadb/bin/python`, not its resolved base-interpreter target. The
build input records the exact invocation path, every symlink hop, the resolved
executable hash, and the adjacent `pyvenv.cfg`. Pip installation, preflight,
controls, and frozen evaluation commands retain the invocation path; only
`PYO3_PYTHON` uses the resolved executable. Any later change to the path,
symlink chain, executable bytes, or environment configuration stops admission.
This is build-input schema `aideal.sedonadb_treatment_build_inputs.v2`; an
unfinished waiter created with the earlier schema must be relaunched into a new
admission directory before native build begins. Earlier evidence remains intact.

## Matched treatment evaluation

The completed Original and D1 repair specs differ in their documentation,
condition namespace, and condition-specific references to earlier completion
records. `derive_treatment_base_specs.py` verifies all of those references and
replaces only the two `reference_bindings` lists with their exact union. It
writes `DERIVATION.json` and a matched Original/D1 pair. It rejects any model,
runtime, API-bank, fixture, prompt, or other unexpected difference.
The freezer binds this receipt in its artifact ledger and removes the earlier
result references from every live evaluation spec, so they cannot enter an
audience request.

```sh
python -m scripts.sedonadb.derive_treatment_base_specs \
  --original-spec ORIGINAL_MATCHED_SPEC.json \
  --generated-spec D1_MATCHED_SPEC.json \
  --development-split DEVELOPMENT_SPLIT.json \
  --output NEW_MATCHED_BASE_DIRECTORY
```

`freeze_treatment_conditions.py` consumes that pair and the admitted runtime
manifest. It prepares every available factor twice without a provider call. An
alias-only admission creates `A` and `D1+A`; a hint-only admission creates `H`
and `D1+H`; admission of both factors also creates `A+H` and `D1+A+H`.

For unattended cluster operation, use
`run_treatment_evaluation_controller.py`. Its JSON plan binds the exact
controller, Python-entrypoint verifier, deriver, freezer, treatment adapter,
runtime-validation dependency closure, and controller Python
entrypoint (including its venv symlink chain and `pyvenv.cfg`), source specs, development split, selected
manifest, shared repair runner, repair-context helper, credential-file path,
and four fresh roots: controller state, derived bases, frozen package, and
evaluation output. It also records the host-wide provider capacity and explicit
process-marker groups and terminal receipts for already running evaluation
lanes. A lane remains reserved even during the gap between its sequential jobs;
it becomes available only after its owning controller writes a terminal receipt
that binds the configured admission. Multi-lane controllers declare how many
provider slots they reserve. Duplicate terminal-receipt paths are rejected.
The controller Python is deliberately separate from each admitted native
runtime Python; the runtime manifest binds and reconstructs those native
commands.

```sh
python scripts/sedonadb/run_treatment_evaluation_controller.py \
  --plan /ABSOLUTE/PATH/SEDONADB_TREATMENT_EVALUATION_PLAN.json --check-only

# Persistent launch is performed by the cluster operator after check-only passes.
python -u scripts/sedonadb/run_treatment_evaluation_controller.py \
  --plan /ABSOLUTE/PATH/SEDONADB_TREATMENT_EVALUATION_PLAN.json
```

The controller waits for the stable `COMPLETE.json` from native admission,
derives and freezes the conditions, and then runs one SedonaDB condition at a
time. Before each condition it requires a stable free slot under the configured
global provider cap. Every condition starts with 217 fresh R0 programs and may
repair only its own previous failed program through R1 and R2. The controller
does not import prior outcomes: the freezer rejects predecessor/import fields,
and accepted partial and final results must report zero imported rounds. A
provider-pending exit may resume the same
hash-bound round only up to the plan's explicit retry limit; the retry counter
is sealed and survives controller restarts. Provider calls acquire an atomic
lease under the shared `provider_slots_root`, so two controllers cannot claim
the same observed free slot. Stable earlier
rounds are not regenerated. `STATE.json` reports admission, freeze, active
condition, external worker count, and per-condition completion; final success
requires 217 terminal targets with zero infrastructure or provider-pending
outcomes in every admitted condition.

After `COMPLETION.json` exists, build the verified accuracy, timing, token, and
cost report from all saved audience attempts. Pass each alias/hint authoring
receipt separately; the report never folds development cost into evaluation.

```sh
python scripts/sedonadb/summarize_treatment_results.py \
  --controller-completion CONTROLLER_ROOT/COMPLETION.json \
  --authoring ALIAS_RESULT/AUTHORING.json \
  --authoring HINT_BATCH_1/AUTHORING.json \
  --output NEW_REPORT_DIRECTORY
```

The reporter scans every provider receipt in the fresh condition namespaces,
including returned attempts abandoned by a later resume and proven zero-call
transport failures. It fails closed on missing usage, duplicate evidence,
imported rounds, incomplete conditions, or a completion that does not bind the
exact frozen launch. `REPORT.md` is the readable table and `REPORT.json` is the
machine-verifiable source.

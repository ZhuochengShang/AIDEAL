# Automatic hint validation

A hint changes the message of one existing library exception. A compilation
failure, a caller assertion and an implicit null dereference do not provide
such a site. Keep the development denominator and report the reason for
abstention. Never substitute the baseline result in an unrun condition.

## From a failure to a candidate

Use an unchanged development checkout. Run the commands from the release root.
The normal path takes an Original development failure manifest, resolves each
frame to tracked source, and saves an unsent request with the supported sites.

```sh
export PYTHONPATH=.:vendor/aideal_engine/src
python3 -B -m scripts.prepare_source_hint_authoring --manifest "$MANIFEST" --output "$NEW/preview"
```

For JVM frames, match a unique package and filename in the Git index. The
method and the message must still match the location. A successful lookup
does not turn compiler diagnostics into exceptions.

## Optional array query study

Use a **separate output directory** and record the authoring change. This
mode supports a single Python fit and query with a supplied array for each.
It requires a reviewed control plan with its independently recorded SHA-256,
a trusted scaffold, and the original development manifest. The command runs
fixture setup locally. It sends no model requests.

```sh
python3 -B -m scripts.prepare_array_hint --manifest "$MANIFEST" --plan "$PLAN" \
  --plan-sha256 "$REVIEWED_PLAN_SHA256" --output "$NEW"
python3 -B -m scripts.prepare_source_hint_authoring --verify "$NEW/preview/READINESS.json"
```

Inspect the unsent request under `preview/requests/`. The author sees measured
array dimensions and element counts before internal library transformations.
It receives no data paths from the probe, test outputs, control programs, or
model solution. It may decline, or propose one argument expression and a
message. The editor validates dimensions without evaluating the expression.
It cannot replace the fitted array, remove samples, or edit assertions. The
restricted operations are NumPy reshape and padding. Padding can change
distances. A running demonstration never establishes scientific validity.

After reviewing the request use the existing single-request authoring runner
with the registered provider. Retain its original response and receipt. Do
not retry a rejected response inside the same experiment. For a supported
proposal run the following commands.

```sh
python3 -B -m scripts.run_source_hint_authoring --prepare-candidate \
  --readiness "$NEW/preview/READINESS.json" --authoring-result "$NEW/authoring/AUTHORING.json" \
  --output "$NEW/candidate"
python3 -B -m scripts.run_source_hint_controls --run --proposal "$NEW/candidate/proposal.json" \
  --plan "$NEW/plan.json" --output "$NEW/validation"
```

The generated plan binds the exact innermost exception path, function and line
in the isolated runtime. Both original and patched triggers must reach that
site. A caller raising the same text fails this control. A legacy Python plan
without a trigger site cannot prove a trigger. Rebuild it in a separate
directory before launching new controls. The corrected caller and an
independent valid program must agree across both runtimes. An unrelated
failure must retain its original message. Verify the installed runtimes
with and without aliases separately before any measured audience trial.
Report changes in authoring policy separately from the original comparison.

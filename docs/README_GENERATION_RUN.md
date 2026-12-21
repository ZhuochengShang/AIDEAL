# Generate the first README

This is the authoring stage. The audience reads a frozen copy later. Supply a catalog with the target library checkout, its project configuration, the original documents and the selected API manifest. Use `--scope manifest` to keep the same targets as the evaluation. Check defining owners, signatures and access paths in the preview before spending tokens. The default `surface` mode is for exploring a different inventory.

From the toolkit checkout, with its native Python environment:

```sh
python scripts/run_readme_generation.py --catalog /absolute/linux-catalog.yaml --scope manifest \
  --output /absolute/readme-full-run --prepare

python scripts/run_readme_generation.py --catalog /absolute/linux-catalog.yaml --scope manifest \
  --output /absolute/readme-pilot-run --sample 1 --run

python scripts/run_readme_generation.py --catalog /absolute/linux-catalog.yaml --scope manifest \
  --output /absolute/readme-full-run --run
```

Omit both `--prepare` and `--run` to print a read-only schedule. `--libraries`
selects explicit catalog libraries. The model defaults to
`gemini-3.1-flash-lite`. The key comes from the process environment and is never
written by this launcher. Paths must be correct for the machine running the
experiment; the Mac catalog is not a Linux runtime catalog.

The pilot uses the first sorted API name. Original R0 `--sample 1` uses its own
seeded sampling, so those two pilots need not select the same API. The full
command processes every selected API. Changing the scope, sample count, model,
source, effective prompts, profile, configuration, engine, provider timeout/retry
settings or installed provider versions requires a new output path.

Each library owns its own `configs/`, `inputs/api_manifest.json`, `launch.json`,
`author_calls/`, `.aideal_exec/readme_generation_state.json`, `console.log`,
`docs/LLM_readme.md`, `result.json` and `completion.json`. The batch owns one lock
and `summary.json`. Original source trees and documentation are reused by their
bound paths; measured Original R0 results are never edited or consumed as author
failure hints. API probes and automatic preamble/I/O-hint calls are disabled.

Every distillation and entry request stores its exact system/user text, model,
response, elapsed time, and native provider-reported usage. A failed or
interrupted call has a separate retained attempt, with unknown usage recorded as
null when no usage was received. SDK retries may still happen inside one logical
call and are distinct from README entry retries. Native provider defaults have
no explicit output-token cap; this launcher does not claim a hard cost bound.

A provider failure, empty response or malformed entry stops the current run.
Repeat the identical command to resume: verified successful requests replay from
receipts without another provider call; failed/interrupted requests get a new
numbered attempt. A previously uncertain request may have consumed provider
credits, so its missing usage is never represented as a known zero charge.

The prior README remains intact until a complete replacement is ready. Partial
work lives in receipts and a `.pending` preview. The final completion gate checks
all selected names, no duplicate/placeholder entries, the native completion
state and output hashes. Resume also verifies completed call evidence. A
completion receipt means `authored_not_execution_validated`; authoring alone
does not establish that generated examples compile, execute or pass independent
correctness checks. Evaluation is a separate frozen step.

Author requests may contain source facts, source documentation and mined test
examples. Audience R0 requests remain restricted to their configured Original
documents, public fixture descriptions and receiver/execution guidance; never
add `author_calls`, generated entries, source windows, private checker output or
source-informed review to those prompts.

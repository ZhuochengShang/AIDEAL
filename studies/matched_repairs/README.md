# What the agent received during API repairs

The main API comparison ran one initial attempt and up to two repairs.
An outer controller ran the native executor once per attempt. Reading only
the executor's own retry loop misses how the study sent the failed program
back to the agent.

## Inspect one trial offline

Run these commands from the release root with Python 3.10+ and the packages
in `requirements.txt`. Each command uses its own process.

```sh
python3 -B studies/matched_repairs/trace.py
python3 -B studies/matched_repairs/trace.py --show-prompts
python3 -B -m unittest discover -s tests -p 'test_matched_native_repairs.py'
```

The first command prints the previous snippet and feedback delivered at each
round. The second prints both prompt messages and the scripted replies.
A type error and its hint reach R1. R2 sees only the R1 program and its
failed assertion. The trace uses the study controller, formatter and prompt
template with an invented API, scripted replies and simulated execution.
It makes no model calls and runs no candidate code. It writes temporary
files only. The project's general demo exercises a different evaluation path.

## Match the source to a particular run

Start with [the version map](versions/README.md) to check all 48 launches.
The paths below show the version 3 controller directly. Earlier launches
differ in diagnostic selection, allowed conditions and library adapters.

## Read the measured code

1. [The shared controller](../../scripts/sedonadb/matched_alias_repairs_v3.py#L244)
   uses `run_chain` to record the logical round in `ROUND.json`. Each call to
   [the native executor](../../scripts/sedonadb/matched_alias_repairs_v3.py#L303)
   sets `max_fix_rounds=0`. A pass stops the chain. A provider interruption
   leaves the attempt pending.
2. [The formatter](../../scripts/sedonadb/repair_context.py#L387) checks the
   previous API identifier, reads the previous answer and extracts its snippet.
   This version rejects empty snippets and snippets above 60,000 characters.
   It selects up to 8,000 characters of execution feedback. An embedded hint
   can reach the agent through the diagnostic that the library emitted.
3. [The prompt hook](../../scripts/sedonadb/matched_alias_repairs_v3.py#L188)
   places the preceding snippet, exit code and selected feedback in the
   `known_failures` field of [the measured template](prompts/aideal/comprehension_write_exec.md).
   The template also instructs the agent to fail an assertion if it cannot
   support a meaningful check. This field contains no shared development memory.
   The hook temporarily changes the process's prompt loader. Use separate
   processes for concurrent trials.
4. [The SedonaDB adapter](../../scripts/sedonadb/matched_treatment_repairs.py#L39)
   loads the sibling controller and adds two conditions. The controller's
   location preserves this import. Other libraries also used this controller.
   [The engine loader](../../scripts/sedonadb/generated_readme_r0.py#L56)
   resolves the engine specified by the study configuration.

## Scope of the evidence

[The audit](audit.csv) gives one row per library and condition. O means
Original, R selects the generated README, A enables aliases and H enables
hints. A missing R means that the trial used the original documentation.

| Repair requests on 2,711 eligible APIs | Count |
| --- | ---: |
| Archive before the MDAnalysis correction | 21,813 |
| Superseded by the correction | 103 |
| New requests after the correction | 96 |
| Final repair requests | 21,806 |
| Final requests with the complete preceding snippet | 21,806 |
| Final requests in conditions with hints enabled | 10,901 |

For each final R1 or R2 request we compared the API, logical round and
`previous_complete_snippet` in the saved user message with the preceding
response in that trial. The snippet matched the full saved response as text.
The surrounding execution scaffold is separate. We checked that feedback was
nonempty. The 96 replacement requests used sanitized diagnostics. Counts
refer to logical requests and exclude provider retries. Enabling hints does
not imply that the program triggered a hint.

The last two columns give the first 12 hexadecimal digits of the SHA-256
hashes in the original launch records. A plus sign separates a controller
and an adapter. The included controller matches 22 of 48 launches, including
six through the SedonaDB adapter. The included formatter matches 39 launches.
The prompt template matches all 48. Other controller and formatter versions
are identified separately. Five launches used a controller that differs
only in the opening description and condition map. Reconstruct it in a
temporary directory with the following commands.

```sh
scratch=$(mktemp -d)
patch -s -o "$scratch/matched_repairs.py" scripts/sedonadb/matched_alias_repairs_v3.py < studies/matched_repairs/original_generated.patch
python3 -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$scratch/matched_repairs.py"
```

Expected hash: `a8b71486bd1ad63af256cf40ae072a7d831f5f64265b92f4086fa2cab919f45a`.

The public tests verify source hashes, prompt routing, safe resume and
the arithmetic in the aggregate export. Repeating the request audit needs
the private messages and saved responses. Replaying the full experiment
also requires each pinned runtime, launch configuration, fixture and model.
The audit establishes what the agent received. It cannot establish whether
a candidate's own assertion was adequate.

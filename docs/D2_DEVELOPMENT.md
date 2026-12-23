# Versioned D2 README development

D2 is a revised README produced from **development** failures after D1. It is
not an audience repair round. AIDEAL must freeze D2 before starting fresh
held-out audience attempts, and the held-out task that will measure D2 must not
be used to author or validate its own revision.

For the six-library follow-up, see the [revision study reference](../scripts/revision_followup/README.md).
It includes tests for selecting a revision and evaluating fresh programs.
The instructions below describe the separate reusable freeze command.

The offline D2 driver does not call a model or execute a library. It verifies
already-recorded development and validation evidence, copies candidate D2
documents into a new versioned directory, and binds every input by SHA-256.

## Required split contract

Use the [synthetic contract in the freeze tests](../tests/test_d2_freeze.py)
as a schema example. Create your own contract using the real development and
validation receipts after completing the two repair rounds, D2 authoring and
example checks. Set `status` to `ready_to_freeze` and leave `freeze.status`
as `pending`.

Every artifact entry has exactly three fields:

```json
{"path": "/absolute/resolved/path", "sha256": "...", "bytes": 123}
```

The contract records:

- the pinned source revision and source artifacts;
- the D1 document bytes;
- a development bank, its IDs, and failure evidence;
- a separate held-out bank and its IDs;
- authoring prompt, request, response, usage, and model receipts;
- candidate D2 documents;
- passed example and build checks.

Both banks use `cases`. Development cases have `split: "development"`; held-out
cases have `split: "held_out"`. Each case supplies private `oracle`,
`reference`, `negative_controls`, and `target_negative_controls` files. Optional
`fixtures` are also treated as private evidence.

## Freeze and verify

```bash
python -m workflow freeze-d2 \
  --contract /path/to/D2_SPLIT_CONTRACT.json \
  --output /new/versioned/d2-freeze

python -m workflow verify-d2 \
  --frozen /new/versioned/d2-freeze/frozen.json
```

The output directory must not exist. The command copies D2 documents into its
`documents/` folder and writes `frozen.json` last. It never edits D1 or the
candidate files. An interrupted or failed output is not resumed; use another
versioned directory.

The driver fails before freezing when:

- development and held-out IDs overlap;
- the bank IDs differ from the declared IDs;
- a case has the wrong split or lacks private controls;
- any development and held-out private path or SHA-256 overlaps;
- an authoring artifact contains a held-out ID or private path;
- a bound source, D1, bank, failure, prompt, response, usage, D2, or validation
  artifact changed or disappeared;
- D2 reuses a D1 path or no candidate document differs from D1;
- validation is not recorded as passed;
- the output already exists.

The verifier recomputes the receipt hash and controller identity, revalidates
the original contract, checks every bound artifact, and confirms the frozen D2
copies still match the validated candidates.

## Link D2 to fresh evaluation

Use the dedicated D2 follow-up design and add `d2_freeze` to the
`readme_evaluation` configuration:

```yaml
readme_evaluation:
  design: d2_followup
  d2_freeze: /new/versioned/d2-freeze/frozen.json
  development_case_ids: [dev_case_01, dev_case_02]
  bank: /path/to/held-out-bank.json
  documents:
    Original README: [/path/to/original.md]
    Generated README: [/path/to/D1.md]
    Repaired README: [/new/versioned/d2-freeze/documents/000-D2.md]
```

`freeze-evaluation` then requires the configured D1, frozen D2, source
revision/artifacts, development IDs, held-out bank, and held-out IDs to match
the D2 receipt before it executes oracle controls. The audience run must use a
new output namespace; programs produced under D1 are not reused.

## Scope and limitations

The driver proves artifact identity, explicit ID/path/hash separation, and the
absence of exact held-out IDs or private paths in recorded authoring files. It
cannot prove that two differently encoded tasks are semantically unrelated or
that a human copied an answer outside the recorded artifacts. Independent bank
review and controlled access remain necessary. A D2 freeze validates neither
the scientific quality of a rewrite nor a performance improvement; those
claims require fresh held-out execution.

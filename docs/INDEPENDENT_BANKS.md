# Independent puzzle and microbenchmark banks

An independent bank separates what the audience may read from what determines
correctness.

```text
public_bank.json                         private_bank.json
task goal + input/output contract        exact fixture bindings
fixture roles, not private paths         independent oracle
difficulty and task kind                 reference program
required/forbidden API names             wrong-output program(s)
             |                           no-target program(s)
             +---------------+-------------------+
                             |
                    no-provider controls
                             |
                 two matching validations
                             |
                    explicit human review
                             |
                   immutable bank freeze
```

## Control meanings

| Control | Execution | Oracle | Required API | Forbidden API |
|---|---:|---:|---:|---:|
| Reference | pass | pass | pass | pass |
| Wrong output | pass | fail | pass | pass |
| No target | pass | pass | fail | pass |

A compiler exit code or a model-written assertion is not an independent oracle.
The checker returns separate execution, oracle, required-API, and forbidden-API
flags. A validation receipt is written only when every flag has the expected
value and every source, fixture, program, oracle, bank, and adapter binding
remains byte-identical.

## Commands

Run controls twice in two new directories:

```bash
python -m workflow validate-independent-bank \
  --manifest candidate/manifest.json --output evidence/validation-1
python -m workflow validate-independent-bank \
  --manifest candidate/manifest.json --output evidence/validation-2
```

After a reviewer approves the exact candidate and both validation receipts:

```bash
python -m workflow freeze-independent-bank \
  --manifest candidate/manifest.json \
  --validation evidence/validation-1/VALIDATION.json \
  --validation evidence/validation-2/VALIDATION.json \
  --review REVIEW.json --output freeze-v1
python -m workflow verify-independent-bank --frozen freeze-v1/frozen.json
```

The review receipt must bind the candidate fingerprint and both validation
receipt fingerprints. It must explicitly confirm task clarity, oracle
independence, fixture roles, required/forbidden APIs, and absence of private
answers from the public contract. Validation is offline and makes zero provider
calls. Audience evaluation is a separate later operation with its own frozen
documents, model, prompts, trials, and namespace.

## D2 separation

Do not use a held-out task failure to revise the README later evaluated on that
same task. D2 authoring consumes only a separately frozen development split.
After D2 is frozen, held-out evaluation starts with fresh programs. The private
oracle, reference program, wrong-output controls, and no-target controls never
enter the audience or D2-author prompts.

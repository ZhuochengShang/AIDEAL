# Checking what the agent saw and why a program failed

Run these checks from the repository root. Both use the Python standard library and read the [paired API outcomes](../review-2026-12-27/paired-apis.csv) in their original order.

```sh
python3 -B evidence/protocol-audit/verify_contract.py
python3 -B evidence/protocol-audit/verify_rdpro.py
```

| Question | Finding | Evidence |
|---|---|---|
| Did the agent explicitly decline to verify a result after the call succeeded? | Five Original trials and two Generated trials. Four and one, respectively, lacked a matching reference. | [Rule and sensitivity check](contract-failures.md) · [Flagged rounds](contract-failures.csv) |
| Could those decisions explain the difference by reference coverage? | Excluding every API pair with a broader diagnostic match leaves a 24.4 percentage point gap under each document. The groups also differ in composition. | [Paired exclusions](verify_contract.py) |
| Did the Scala programs recover from requesting metadata on the collection? | Two of 109 programs across 71 APIs passed by the second repair. Both used Original. | [Counts by round](RDPRO.md) · [RDPro labels](rdpro-r0.csv) |
| Did the agent see its preceding program? | All 21,806 final repair requests contained the preceding snippet and nonempty feedback. Only 23 of 10,901 requests in hint conditions carried a hint. | [Measured controller and offline trace](../../studies/matched_repairs/) · [Aggregate request audit](../../studies/matched_repairs/audit.csv) |

We left the original scores and denominators unchanged. These checks recount deidentified annotations and compare them with the public outcomes. Independent review of the annotations requires the private execution records. The offline trace uses scripted replies and contains no study prompts with user data.

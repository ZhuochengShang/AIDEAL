# Do revised examples help with another use of the API?

In Study 2, 85 entries changed after development. Our original 78 fixed tasks accessed none of these edits. We therefore wrote new tasks for edited APIs. We kept the generated and revised documentation frozen. A pass required the named operation and a correct result on one visible input and two hidden variants. Before the calls we verified a reference program, rejected a wrong answer from a real call and rejected a correct answer without the operation. Hidden inputs and answers stayed with the evaluator.

We could construct discriminating checks for 72 edits. We excluded four tasks with input overlap and one with an expected list already in the documentation. The 67 remaining edits entered two disjoint comparisons. These are selected cases, with no validated edits for Thumbnailator. They cannot estimate the effect on every API or library.

## 62 tasks with one attempt per document

We shuffled the tasks, alternated which document came first and used Gemini 3.1 Flash-Lite at temperature zero, with up to 4,096 output tokens. No repair or provider retry occurred. Each row of [transfer.csv](transfer.csv) pairs two runs. The prior_change column records the earlier self-check difference, Revised minus Generated. Input and output columns count tokens. The program may satisfy the output test and still miss the API requirement.

| Library | Tasks | Generated | Revised | Both pass | Gain | Loss | Neither |
|---|---:|---:|---:|---:|---:|---:|---:|
| MDAnalysis | 35 | 16 | 23 | 14 | 9 | 2 | 10 |
| mir_eval | 9 | 3 | 8 | 3 | 5 | 0 | 1 |
| RDPro Scala | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| SedonaDB | 6 | 2 | 3 | 2 | 1 | 0 | 3 |
| tslearn | 11 | 5 | 10 | 5 | 5 | 0 | 1 |
| **All** | **62** | **26** | **44** | **24** | **20** | **2** | **16** |

Only 17 of 40 earlier self-check gains also gained on the fixed task. Fifteen passed with either document, seven failed with both and one passed with Generated alone. On 18 of all 20 gains the Generated program failed to execute. The other two returned incorrect results.

**Sensitivity to API use.** One Generated pass constructed the required clustering object but computed its answer with another library. The Revised program used that other library directly. Both returned correct outputs. Disabling the target in the Generated program left its results unchanged. Keeping the assigned call-and-output rule gives 26 versus 44. Withholding this pass gives 25 versus 44. Scoring just the outputs gives 26 versus 45. The original rows remain intact.

## Five other tasks with repeated trials

These five APIs had no earlier self-check gains. We chose one per library with an edit. Each model received three first attempts per task and document with balanced document order. The [ReadMe.LLM adaptation](https://arxiv.org/html/2504.09798v3) used the XML format in Appendix B, the named API and a verified example. We could see the public tasks when preparing these examples. The comparison does not evaluate the full published system or isolate formatting. The 90 calls cover five distinct tasks. Many responses repeat.

| Model | Generated | Revised | Adaptation | After enforcing training input, in the same order |
|---|---:|---:|---:|---|
| Gemini 3.1 Flash-Lite | 6/15 | 9/15 | 9/15 | 6, 6, 6 |
| Gemini 3.8 Flash | 11/15 | 11/15 | 15/15 | 11, 11, 15 |

On the scaling task, six programs fit the scaler to a different series. Per-series scaling hid this error from the output checks. The [procedural audit](pilot/fit-audit.csv) reports the effect separately. The five incomplete responses remain failures. The models used temperature zero and the provider default, respectively. Compare documents within each model.

## Verification

Run `python3 verify.py` here. The standard-library script checks file digests, paired counts, failure categories and recorded token estimates. These data allow independent arithmetic checks. They omit raw programs, private cases, provider records and credentials. The script does not rerun the experiments.

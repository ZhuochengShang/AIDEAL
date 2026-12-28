# Study 2. Generated and revised documentation

Run `python3 verify_study2.py` from this folder. The script reads only the adjacent CSV and requires no third-party packages or network access.

Each row represents one API with paired first attempts. Rows are sorted by the public columns. Many rows therefore have identical values. Keep every row. The export omits API names, internal keys, source paths, trial text and programs.

| Field | Meaning of 1 |
|---|---|
| edited | A validated example changed the documentation entry. |
| generated_pass, revised_pass | The corresponding program passed after the original study's execution and evidence checks. |
| gain, loss | Only Revised passed, or only Generated passed, respectively. |
| setup_flag | This pair belongs to a separate, targeted audit of two Scala and five Python setup failures. The flag does not cover all possible environment effects. |
| same_prompt, same_program | The two evaluation requests, or the two generated program bodies, respectively, were identical. |

The main comparison includes 2,711 pairs. Generated passed 1,117 and Revised passed 1,156. There were 51 gains and 12 losses. The net difference is 39 passes or 1.44 percentage points. Of the 85 edited pairs, 50 gained and seven lost. Of the 2,626 unchanged pairs, one gained and five lost.

The seven flagged pairs failed with both documents. In a separate offline replay, the same programs completed after we supplied a missing system utility or local copies of dataset resources. Their checks and inputs limit what this demonstrates. We retain the original screened outcomes. Omitting all seven pairs leaves 1,117 and 1,156 passes among 2,704 pairs, again a difference of 39. This targeted check does not estimate how often environment failures occur.

The verifier checks the export digest, paired outcomes, library totals and sensitivity arithmetic. The anonymous rows cannot verify API identity, the programs or their correctness. These are agent-written examples and checks. Independent task results belong to a different experiment.

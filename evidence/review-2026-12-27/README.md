# Recalculate the AIDEAL comparisons

Run these commands from this folder. The default check uses Python 3.10 or later, works offline and sends no prompts. The second command also reproduces the intervals with NumPy.

    python3 -B verify.py
    python3 -B verify.py --intervals

The verifier checks the file manifest, matches each aggregate to its paired rows and checks the 48 condition totals before and after the additional review. It also checks the 16 error groups, the number of exposed trials, all 10 paired contrasts, the screened Study 2 comparison and the sensitivity to the seven setup cases. It cannot establish that the programs implement the intended behavior. No prompts, API keys, private answers, user paths or generated programs are required.

## Start with the outcome records

Each row in [paired-apis.csv](paired-apis.csv) represents one API. Keep repeated rows. Every row holds the same target across all eight Study 1 conditions and both Study 2 documents.

| Column | Interpretation |
|---|---|
| library | A library and its selected interface. RDPro uses Scala and SedonaDB uses SQL. |
| O, R, A, H, RAH, RA, RH, AH | R enables the generated README, A enables aliases and H enables hints. O uses the original resources. A missing R retains the original documentation. |
| R0, R1, R2, - in outcome cells | The first credited pass was the initial attempt, first repair or second repair. A dash means no credited pass. |
| reference, alias | A matching original reference or a dedicated alias description exists. Neither says whether the agent used it. |
| raster, loader | SedonaDB raster function, or member of the 38 functions where only Generated names RS_FromPath. |
| O_failure, R_failure | First recorded diagnostic when a trial entered repair. A withheld initial pass did not receive that opportunity. |
| withheld_* | The additional review removed an earlier credit. The e prefix marks an identical program rejected in Study 2. The m prefix marks another unsupported output. The suffix gives the earlier round. |
| *_seen | Number of repair requests containing the embedded hint for that condition. |
| edited | The Study 2 revision changed the API entry. |
| S2_generated, S2_revised | 1 for a screened first pass in this separate study. |
| cross_study_change | Observed context for changes across Generated first attempts. This field does not assign a cause. |

## Which files support which claims?

| Question | Evidence |
|---|---|
| How many pass in each round or library? | [Corrected condition totals](corrected-conditions.csv) and [prior screen](before-conditions.csv) |
| How large are the gains and losses? | [Contrasts](corrected-effects.csv) with paired intervals and equal library averages |
| How often did the model see a hint? | [Hint counts](hint-counts.csv) and the paired rows |
| What was the token cost? | [Estimated costs](cost-estimates.csv) at the study rates on recorded requests |
| Which failures persisted? | [Initial diagnostic groups](initial-symptoms.csv). Recovery uses actual repair opportunities. |
| Which trial inputs matched? | [Prompt comparison](prompts.json) for the Original, Generated and Aliases only comparisons |
| How often did the checks verify a specific result? | [Edited entries](edited-checks.csv), with both assessments for each of 85 edited APIs |
| Did excluding the seven setup cases affect revision gains? | [Study 2 details](Study2/README.md) |

An API can contribute four pairs to each resource contrast. The bootstrap samples entire API rows within each library and preserves all eight outcomes. The seed is 20261221. We use the 2.5th and 97.5th percentiles of 2,000 replicates. These intervals describe the mix of APIs. They cannot estimate variation across repeated generations, adjust for related operations or establish equivalence.

A stronger result check is still a check the model chose. The specific category covers values, states or relationships, limited covers partial properties, inconclusive concerns cleanup and off_contract indicates incompatible input. The sensitivity analysis did not change the pass rule.

The Study 2 export is sorted independently. Do not join it to the first file by row number. All within-API results needed for the cross-study comparison are already on one row of paired-apis.csv.

## Separate path display check

[path-display.csv](path-display.csv) holds the 217 fresh masked and synthetic absolute first-attempt outcomes. A one means pass. The fields s1_g and s2_g record the two historical Generated results. The same_code field compares the two fresh program bodies, while same_masked_program_as_S2 compares the program returned for the fresh masked request with the program returned for the earlier masked request. This file is independently sorted. Use its own row pairings only. Its outcomes never enter the original study totals.

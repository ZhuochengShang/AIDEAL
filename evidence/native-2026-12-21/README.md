# Native comparison on December 21, 2026

To check the published counts offline, run `python3 scripts/native_metrics.py` from the repository root using Python 3.10 or later. This checks the six main data files. It requires no provider account. Replaying the individual programs requires the frozen runtime, test inputs and private execution logs.

The lab verified 43 of 48 library and configuration pairs, covering 20,283 API trials. Each trial gives the agent an API and lets it propose a program and a check. These scores measure acceptance under that protocol. [Discovery puzzles](../discovery-31/) use independent output checks.

| API set | Reviewed | Remaining |
|---|---:|---|
| RDPro Scala | 7/8 | Generated README with aliases and hints in progress |
| SedonaDB, MDAnalysis, mir_eval, Thumbnailator | 8/8 each | Complete |
| tslearn | 4/8 | New automatic hint passed development checks. The four hint evaluations remain unscored. |

[Recorded rounds](rounds.csv) gives first passes at each step. Adding the three counts gives the number accepted within two repairs. Time sums measured operations and differs from wall time. [Matched outcomes](pairs.csv) pairs each trial with a reference condition for the same API. A gain changes a failure to a pass. A loss changes a pass to a failure.

[Screened comparison](screened.csv) excludes APIs with unverified prerequisites and withholds credit for skipped or unverifiable checks. The four complete libraries contribute 2,098 eligible APIs per condition. The subtotal rows repeat their counts. Exclude those rows when summing trials. The last columns compare each result with Original.

## Original and generated documentation

[Coverage by API set](coverage.csv) groups the same 2,780 eligible APIs by whether the reviewed original corpus maps a reference excerpt to that API. A missing match still allows the project README. A match establishes neither correct instructions nor use of the excerpt. Each API contributes to one of four outcomes by the second repair. The two withheld columns record previously accepted skips or unverifiable checks within these same groups. They overlap the outcomes and must never be added to the API count.

On that fixed set the initial verdicts through two repairs favor the generated README by eight passes. Withholding 17 Original and 37 generated verdicts puts Original ahead by 12. Both documents pass on 1,460 APIs, only Original on 282, only the generated README on 270, and neither on 768. In RDPro the entire difference comes from 314 APIs without a matching reference excerpt. MDAnalysis moves in the other direction on its 445 APIs without a match. The comparison groups results after execution. It cannot establish the cause of a failure.

### RDPro sensitivity check

RDPro's raster workflow uses Scala. The recorded comparison also includes 69 Java APIs. With only the Scala interface for RDPro, each documentation condition passes on 1,705 of 2,711 screened APIs across six libraries. Of those APIs, 1,437 pass under both conditions, 268 pass under each condition alone, and 738 fail under both. The Java supplement contributes 37 original and 25 generated passes. This retrospective check keeps both scopes visible.

## Combined resources and hint exposure

RDPro Scala with aliases and hints passed 21 initially, 18 more after one repair and 11 more after two. Its 50 passes tie Original, with ten gains and ten losses. One of its 462 repairs received the embedded guidance. That program still failed. A single exposure cannot establish the effect of receiving guidance. Across 19 reviewed hint configurations, 16 of 9,722 repairs received a hint. The separate matched comparison used the first 15 deliveries.

The four complete libraries have 1,363 screened passes under Original and 1,401 under all three resources. The difference of 38 includes 245 gains and 207 losses. These paired counts describe observed outcomes under a single trial per condition. They do not isolate a causal effect of each resource.

## Why the 90% calculation has two answers

Of the 2,098 screened APIs in four libraries, 1,889 must pass to reach 90%. The combined condition passes 1,401 and therefore needs 488 more passes. If we could select a successful configuration separately for each API after seeing all outcomes, 1,746 would pass. This leaves a gap of 143. The latter calculation assumes hindsight and cannot serve as a deployable strategy or a limit for other agents.

[Overlap counts](overlap.csv) group APIs that have the same outcomes across all eight configurations. Each column records acceptance by the second repair, with 1 for a pass and 0 otherwise. The last column gives the number of APIs in the group. O denotes Original. R, A and H enable the generated README, aliases and hints, respectively. Concatenated letters enable multiple resources. Of these APIs, 986 passed under every configuration, 760 passed under some, and 352 passed under none.

[Hint delivery](hints.csv) covers the 19 completed runs with hints across five API sets, before retrospective screening. A delivery means a repair request actually contained the embedded diagnostic. The four immediate successes do not by themselves establish that the hint caused the repair. The matched follow-up used 15 deliveries spanning 14 trials and seven APIs. In that comparison both versions solved two cases, each solved two further cases alone, and neither solved the remaining nine.


## What went wrong?

[Initial failures and repairs](failures_by_initial_error.csv) groups the 3,180 initial nonpasses in the two documentation conditions before screening. Each row tracks the first diagnostic, even if the error changes. Of 186 missing Scala member errors, 176 (94.6%) remained unresolved after two repairs. Of 616 assertion errors, 276 (44.8%) remained unresolved. The latter group created more unfinished trials despite a lower persistence rate. R3 was a separate follow-up. The last column includes missing or incomplete attempts.

## Scope and prior results

The main study uses 2,745 targets, one interface per library. We chose the Scala raster interface for RDPro after execution. None of the 56 development failures for its other interface reached an eligible exception site. We preserve the [earlier results](https://github.com/ZhuochengShang/AIDEAL/tree/3c84f41df82f365e8741c3a5d7e955046b07d6d5/evidence/native-2026-12-21) for sensitivity analysis. Including that interface gives the original documentation 12 more screened passes overall. Excluding it yields a tie. We do not impute missing hint results.

# Native comparison on December 21, 2026

> **Historical snapshot.** See the [completed six-library comparison](../native-2026-12-22/) for all 48 configurations. This page preserves the earlier 43-configuration analysis and its denominators.

To check the earlier counts offline, run `python3 scripts/native_metrics.py --archive` from the repository root using Python 3.10 or later. This checks the seven data files. It requires no provider account. Replaying the individual programs requires the frozen runtime, test inputs and private execution logs.

The lab verified 43 of 48 library and configuration pairs, covering 20,283 API trials. Each trial gives the agent an API and lets it propose a program and a check. These scores measure acceptance under that protocol. [Discovery puzzles](../discovery-31/) use independent output checks.

| API set | Reviewed | Remaining |
|---|---:|---|
| RDPro Scala | 7/8 | Generated README with aliases and hints awaits a verified result |
| SedonaDB, MDAnalysis, mir_eval, Thumbnailator | 8/8 each | Complete |
| tslearn | 4/8 | New automatic hint passed development checks. The four hint evaluations remain unscored. |

[Recorded rounds](rounds.csv) gives first passes at each step. Adding the three counts gives the number accepted within two repairs. Time sums measured operations and differs from wall time. [Matched outcomes](pairs.csv) pairs each trial with a reference condition for the same API. A gain changes a failure to a pass. A loss changes a pass to a failure.

[Screened comparison](screened.csv) excludes APIs with unverified prerequisites and withholds credit for skipped or unverifiable checks. The four complete libraries contribute 2,098 eligible APIs per condition. The subtotal rows repeat their counts. Exclude those rows when summing trials. The last columns compare each result with Original.

## Original and generated documentation

[Coverage by API set](coverage.csv) compares the same 2,711 eligible APIs. A match means the original documentation includes an excerpt mapped to the API. An API without a match can still receive the project README.

| Verdict by the second repair | Original | Generated README |
|---|---:|---:|
| Accepted before reviewing checks | 1,722 | 1,742 |
| Credit withheld for skipped or unverifiable checks | 17 | 37 |
| Accepted after review | **1,705** | **1,705** |

The review removed the initial 20-pass advantage. Both conditions passed on 1,437 APIs, each passed alone on 268, and neither passed on 738. The withheld counts are part of those groups. Do not add them to the denominator.

For the 245 RDPro Scala APIs without a matching excerpt, 24 passed only with the original documentation and 12 only with the generated README. Among the 16 APIs with a match, each document gained two passes over the other. MDAnalysis showed the opposite pattern for its 445 APIs without a match, with 45 passes unique to the original and 59 unique to the generated README. These comparisons describe where outcomes changed. They cannot establish which instructions caused a change.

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

The main comparison uses 2,745 targets, one interface per library. We chose RDPro Scala after execution. None of the 56 development failures on its Java interface reached an eligible exception site. The [earlier release](https://github.com/ZhuochengShang/AIDEAL/tree/3c84f41df82f365e8741c3a5d7e955046b07d6d5/evidence/native-2026-12-21) retains that interface for sensitivity analysis. Including it gives the original documentation 12 more screened passes overall. We assign no score to missing hint configurations.

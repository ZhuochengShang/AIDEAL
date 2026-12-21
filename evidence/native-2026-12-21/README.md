# Native comparison on December 21, 2026

The lab verified 47 of 56 library and configuration pairs, covering 20,559 API trials. Each trial gives the agent an API and lets it propose a program and a check. These scores measure acceptance under that protocol. [Discovery puzzles](../discovery-31/) use independent output checks.

| API set | Reviewed | Remaining |
|---|---:|---|
| RDPro Java | 4/8 | Four conditions require a qualifying library exception |
| RDPro Scala | 7/8 | Generated README with aliases and hints in progress |
| SedonaDB, MDAnalysis, mir_eval, Thumbnailator | 8/8 each | Complete |
| tslearn | 4/8 | Four conditions require a validated exception edit |

[Recorded rounds](rounds.csv) gives first passes at each step. Adding the three counts gives the number accepted within two repairs. Time sums measured operations and differs from wall time. [Matched outcomes](pairs.csv) pairs each trial with a reference condition for the same API. A gain changes a failure to a pass. A loss changes a pass to a failure.

[Screened comparison](screened.csv) excludes APIs with unverified prerequisites and withholds credit for skipped or unverifiable checks. The four complete libraries contribute 2,098 eligible APIs per condition. The subtotal rows repeat their counts. Exclude those rows when summing trials. The last columns compare each result with Original.

RDPro Scala with aliases and hints passed 21 initially, 18 more after one repair and 11 more after two. Its 50 passes tie Original, with ten gains and ten losses. One of its 462 repairs received the embedded guidance. That program still failed. A single exposure cannot establish the effect of receiving guidance. Across 19 reviewed hint configurations, 16 of 9,722 repairs received a hint. The separate matched comparison used the first 15 deliveries.

The four complete libraries have 1,363 screened passes under Original and 1,401 under all three resources. The difference of 38 includes 245 gains and 207 losses. These paired counts describe observed outcomes under a single trial per condition. They do not isolate a causal effect of each resource.

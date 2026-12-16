# Parallel preparation of the independent AIDEAL microbenchmarks

The lab ran one newly drafted case per library concurrently. The first six cases took 73.4 seconds from dispatch through two control runs. A seventh case covers an additional MDAnalysis API. The six first cases overlapped in time. This timing covers materialization and validation of already drafted tasks. It excludes drafting and reviewer turnaround.

| Library | Frozen API targets | Batches (up to 40) | Targets with possible upstream test references | New API covered |
|---|---:|---:|---:|---|
| [rdpro](rdpro/API_ASSIGNMENTS.csv) | 330 | 9 | 159 | isPixelInRange |
| [sedonadb](sedonadb/API_ASSIGNMENTS.csv) | 217 | 6 | 200 | ST_Length, ST_Contains, ST_IsClosed, ST_NumInteriorRings, ST_XMin |
| [mdanalysis](mdanalysis/API_ASSIGNMENTS.csv) | 1,514 | 38 | 893 | calc_angles |
| [tslearn](tslearn/API_ASSIGNMENTS.csv) | 354 | 9 | 232 | lcss |
| [mir_eval](mir_eval/API_ASSIGNMENTS.csv) | 178 | 5 | 117 | hz_to_midi |
| [thumbnailator](thumbnailator/API_ASSIGNMENTS.csv) | 221 | 6 | 181 | forceSize |


The six assignments cover all 2,814 unique API identifiers in the seven native banks. Sort or filter each CSV by batch. The RDPro file preserves the Java and Scala bank labels. Each assignment carries a candidate status. A possible upstream reference matches the short name of a function in test source. Before reuse, check its defining owner, runtime fixture, and asserted behavior. The pinned revisions and cohort file hashes appear in [COHORT_BINDINGS.json](COHORT_BINDINGS.json).

Across this batch, seven new cases passed 42 controls in total, with no model requests. Each case ran twice. On each run the reference program produced the expected output, an implementation calling the target with an incorrect output failed the output check, and a program computing the correct answer without calling the target failed the source-pattern check. A source-pattern check cannot prove that a matched call ran. The MDAnalysis bond length case provides a second fixture for an already covered target. Bond angle is the new MDAnalysis API.

Four additional SedonaDB cases check whether a point lies inside a rectangle, whether a line is closed, how many holes a polygon contains, and the minimum x coordinate of a polyline. Two workers completed 24 control executions in 11.79 seconds, with zero model requests. Each case used the same fixture for two repetitions of the three controls. [Four public task contracts and validation records](sedonadb/FOUR_GEOMETRY_CASES.json)

The checked candidate bank now has 17 microbenchmark cases covering 16 distinct targets, plus six puzzle candidates. This leaves 2,798 targets without a checked independent microbenchmark candidate. The assignment lists retain all 2,814 targets. New candidates need independent review before they enter a frozen evaluation. The earlier two-task Thumbnailator pilot is a separate evaluation.

For the next batches, take disjoint batch IDs, prioritizing MDAnalysis in multiple concurrent batches. Check small groups as soon as their reference programs and expected outputs are ready. Record drafting start, checked cases, reviewer decisions and elapsed time. The current wave provides validation timing. A schedule for the full bank requires sustained reviewer throughput.

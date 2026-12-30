# AIDEAL corrected comparison · December 29, 2026

This snapshot supports the four-library comparison in RQ1, RQ2 and RQ4. It covers **877 APIs**, **7,016 trials** and **14,999 retained requests**. MDAnalysis and tslearn do not enter those counts. RQ3 uses a separate revision experiment on all six libraries. The earlier six-library comparison in [the December 27 snapshot](../review-2026-12-27/) uses different histories. Do not pool the two snapshots.

## Reproduce the results

Use Python 3.10 or later with NumPy. From the repository root, run

    python3 evidence/review-2026-12-29/verify.py

The script checks the file digests and recomputes the table values from the recorded outcomes. It runs offline, requires no model credentials and executes no generated programs. It verifies arithmetic and internal consistency. It cannot establish whether each program called the intended API, checked the right property or ran in the intended environment.

## Main comparison

| Condition | RDPro Scala | Thumbnailator | SedonaDB | mir_eval | Passes | Gains | Losses |
|---|---:|---:|---:|---:|---:|---:|---:|
| O · Original | 51 | 147 | 151 | 153 | 502 | — | — |
| R · Generated README | 36 | 143 | 168 | 154 | 501 | 87 | 88 |
| A · Aliases | 51 | 144 | 147 | 153 | 495 | 10 | 17 |
| H · Error hints | 49 | 145 | 151 | 153 | 498 | 1 | 5 |
| RAH · Combined | 36 | 147 | 164 | 155 | 502 | 91 | 91 |
| RA | 36 | 144 | 164 | 154 | 498 | 85 | 89 |
| RH | 34 | 143 | 165 | 155 | 497 | 85 | 90 |
| AH | 49 | 145 | 145 | 153 | 492 | 9 | 19 |

A gain means only the alternative passes. A loss means only Original passes. Each trial stops at the first pass or after two repairs. When R is absent, the agent receives Original. When A or H is absent, the corresponding intervention is off. Each resource comparison holds the other two factors fixed. Its four settings yield 3,508 pairs on the same 877 APIs. The paired percentile intervals resample whole API rows within each library, preserving all eight outcomes, with 2,000 draws and seed 20261221. The intervals reflect the mix of APIs. They cannot measure repeated model variation or account for every dependency between related operations.

| Paper result | Source and unit |
|---|---|
| Tables 4–5, Figure 5 | [API pairs](api-pairs.csv) has one anonymous row per API. R0, R1 and R2 denote the first credited pass. “no pass” includes screened outcomes. The last five indicators record reference coverage, alias mapping, raster group and first errors involving collection metadata. |
| RQ2 raster analysis | [First programs](raster-calls.csv) links 68 raster functions to all eight conditions. The row identifier joins to API pairs. The fields indicate whether the excerpt names RS_FromPath, the initial code mentions a call to RS_FromPath or RS_FromGeoTiff, and the diagnostic rejects the latter as unknown. These indicators cannot verify that a file opened. |
| RQ2 with predefined answers | [38 tasks](fixed-tasks.csv) compares Original and Generated. The separate pilot column covers 20 RDPro tasks. [31 puzzles](puzzles.csv) contains guided and discovery trials with and without aliases. It supports Table 6 and excludes the later expanded study. |
| Table 7 | [Revision](revision.csv) holds paired first attempts on 2,711 APIs, including 85 edited entries. [Transfer](transfer.csv) holds results on new inputs for 62 selected edits. The prior change indicator records the direction of the earlier paired change. [Proposals](proposals.csv) gives the development counts. [Repeated trials](replications.csv) gives aggregate counts on five other tasks. |
| Tables 8–9 | [Requests](requests.csv) identifies each API row, condition, round, token counts, seconds, record source, outcome, stage and hint receipt. [Costs](costs.csv) gives the library and total amounts. [Authoring](authoring.csv) counts entry generation separately. |

Only the main comparison, requests and raster records use the same row identifiers. Keep repeated-looking rows in the other workloads. These files omit task text, program text, private checks, prompts, paths and raw logs.

## How to interpret the diagnostics

With aliases and hints off, only Generated names RS_FromPath for 38 raster targets. First attempts pass on one with Original and 19 with Generated. By R2 the totals are 10 and 36. Neither document names that operation for 26 other targets. First attempts pass on four and one, respectively. By R2 the totals are eight and six. Both name the loader for the remaining four targets. These groups arose from inspecting the earlier outcomes. Other content also changed, and these comparisons do not isolate the loader line.

A retained request comes from a compatible prior record. A replacement supersedes an earlier request. Withdrawn passes receive no credit. An unusable answer can end a trial before R2. Four initially credited passes lost credit after review without entering repair. Table 9 measures unresolved trials among the 4,515 that entered the first repair. Its denominator excludes those four. A hint indicator counts delivery in the corresponding repair prompt.

The estimate uses USD 0.25 per million input tokens and USD 1.50 per million output tokens. The script sums unrounded costs over retained records, excludes superseded calls, and reports authoring separately. Time is the sum of recorded model and execution seconds across rounds, not elapsed cluster time. The recorded trials do not establish a speed advantage.

# AIDEAL · Library readiness for coding agents

**[Open the results dashboard ↗](https://zhuochengshang.github.io/AIDEAL/)**  ·  [Eight configurations](https://zhuochengshang.github.io/AIDEAL/#resources)  ·  [Scala walkthrough](https://zhuochengshang.github.io/AIDEAL/#scala)  ·  [Discovery puzzles](https://zhuochengshang.github.io/AIDEAL/#pilot)

AIDEAL measures how well a coding agent can use a software library. It tests changes to documentation, callable aliases and guidance in exception messages. Use the dashboard to switch between the initial attempt and each of two repairs.

## Results at a glance

**21 December 2026** · Six libraries · Gemini 3.1 Flash-Lite · One trial per configuration

| Screened API set | APIs | Original | Generated README | Passes gained or lost |
|:---|---:|---:|---:|---:|
| RDPro · Scala | 261 | **50** | 38 | −12 |
| SedonaDB · SQL | 217 | 159 | **177** | +18 |
| MDAnalysis | 1,482 | 895 | **900** | +5 |
| tslearn | 352 | **292** | 288 | −4 |
| mir_eval | 178 | **157** | 156 | −1 |
| Thumbnailator | 221 | **152** | 146 | −6 |
| **Six libraries with Scala for RDPro** | **2,711** | **1,705** | **1,705** | **0** |
| RDPro · Java supplement | 69 | **37** | 25 | −12 |
| **All recorded interfaces after screening** | **2,780** | **1,742** | **1,730** | **−12** |

Each count includes programs accepted by the second repair. The agent writes its own check in this experiment. Equal totals conceal differences. With Scala as the RDPro interface, 268 APIs passed only with the original documentation and another 268 only with the generated README. The last row retains the full study scope.

[Screening and paired counts](evidence/native-2026-12-21/) · [Original and generated outcomes by API coverage](evidence/native-2026-12-21/coverage.csv) · [When did each program first pass?](evidence/native-2026-12-21/screened.csv)

### Which tile contains this pixel?

In a separate **RDPro Scala** task, the agent locates the tile containing a pixel and calculates the range of storage slots for that tile. The original documentation led to a pass on the first attempt. The generated README led to three unsuccessful attempts. A revised README that showed how to build the raster metadata and look up a pixel led to a first-attempt pass in a new trial.

Across the [20 tasks with independent checks](evidence/rdpro-scala/), the agent solved **9** with the original documentation, **9** with the generated README and **13** with the revision. Only one of the four additional passes directly targeted a revised entry.

### What helped the agent?

- **Program repair.** With the original documentation, 1,133 of 2,780 API programs passed immediately. The first repair added 417 passes and the second added 192.
- **API discovery.** On [31 puzzles](evidence/discovery-31/) that left the API choice open, the agent solved 6 without aliases and 20 with them. When prompts named the operations, it solved 25 without aliases and 22 with them.
- **Embedded hints.** In 19 reviewed configurations, only 16 of 9,722 repair requests received a hint. The [tslearn development check](evidence/tslearn/) explains what validation establishes and why that alone earns no evaluation credit.

## Reproduce the dashboard offline

Run these commands from a clean checkout of `main` using Python 3.10 or later. They read the public summaries and make no model requests.

```sh
python3 scripts/native_metrics.py
python3 scripts/discovery_metrics.py
python3 scripts/public_dashboard.py --output public-dashboard.html
```

Open `public-dashboard.html` in a browser. The [published HTML](docs/public-dashboard.html) is self-contained. For an update, rebuild it from reviewed exports in a clean checkout and publish those same bytes as `index.html` on `gh-pages`. Keep the local dashboard with prompts and execution logs private.

## Study code and protocols

- [Evaluation workflow and runnable offline example](https://github.com/ZhuochengShang/AIDEAL/tree/evaluation/2026-12-20-input-validation) · [Failure review guide](https://github.com/ZhuochengShang/AIDEAL/blob/evaluation/2026-12-20-input-validation/docs/ERROR_REVIEW.md)
- [API inventory](docs/QUALIFIED_API_INVENTORY.md) · [README generation](docs/README_GENERATION_RUN.md) · [Treatment workflow](docs/TREATMENT_WORKFLOW.md)
- [Earlier launch instructions and original scope](https://github.com/ZhuochengShang/AIDEAL/blob/0331b8fd22714378e1e18b728d78a7885bc29fbc/README.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

The dashboard is a reviewed snapshot. It excludes live partial scores, private inputs, source prompts and raw logs. The public checks verify reported counts. Executing the original programs also requires the study runtimes and data.

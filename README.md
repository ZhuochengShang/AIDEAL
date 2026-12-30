# AIDEAL · Library readiness for coding agents

[Setup, debugging and hashed folders](docs/START_TO_FINISH.md) · [Full experiment diagram](docs/experiment-workflow.svg)

**[Results dashboard](https://zhuochengshang.github.io/AIDEAL/)** · [Corrected results and verification](evidence/review-2026-12-29/) · [Earlier comparison](evidence/review-2026-12-27/) · [Experiment guide](EXPERIMENT_GUIDE.md) · [Code walkthrough](docs/CODE_REVIEW.md)

AIDEAL tests how well a coding agent can use a software library. It records the generated program, the diagnostic and each repair. Developers can compare the original library with generated documentation, executable aliases and guidance embedded in exception messages.

[Measured API repairs](studies/matched_repairs/) · [Diagnostic audit](evidence/protocol-audit/)

[Workflow diagram](docs/workflow.svg) · [Function calls](docs/calls.svg) · [Interactive tutorial](docs/tutorial.html) · [Command line](docs/COMMANDS.md)

Open `docs/tutorial.html` in a browser from a local checkout. Choose a numbered box to trace the program, its prompts and its results. In **8 · CLI**, choose a step or search for a command by name or flag. The [command guide](docs/COMMANDS.md) also works directly on GitHub.

## Run a first experiment

Use Python 3.10 or later on macOS or Linux. Start in the repository root. This example uses scripted responses, a real checker and no API key.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/reproduce_demo.py --output .local/demo
python scripts/analyze_results.py --results .local/demo/results --output .local/demo/analysis
```

Open `.local/demo/analysis/index.html`. For a 9 by 5 image, the first program treats the area (45) as a length and divides by the tile width (4), rounding up to 12. The first repair adds 3 columns and 2 rows. The second repair multiplies them to get the correct 6 tiles. In the console, look for `R0 fail -> R1 fail -> R2 pass`.

| Goal | Start here |
|---|---|
| Step through the interactive native example | [Prompts, checks and repairs](EXPERIMENT_GUIDE.md#optional-interactive-trace-of-a-native-example) |
| Follow a command into its functions | [Eight-session plan](docs/CODE_REVIEW.md) · [Pause inside the repair loop](docs/CODE_REVIEW.md#pause-inside-the-real-loop) |
| Pause a run, resume it and inspect the files | [Offline tutorial](EXPERIMENT_GUIDE.md) |
| Prepare your own library and checker | [Setup and controls](docs/EXECUTION_DESIGN.md) · [Study configuration](docs/REPRODUCE.md#5-supply-a-real-study) |
| Compare the tested changes | [Experiment design](docs/AIDEAL_EXPERIMENT_DESIGN_EXPLAINED.md) · [Recorded API outcomes before correction](evidence/native-2026-12-22/six-trials.csv) |
| Review changes before release | [Test and release checklist](CONTRIBUTING.md) |

## Results across six libraries

Start with the **[results dashboard](docs/public-dashboard.html)** or [recalculate the paired comparisons](evidence/review-2026-12-27/). The four studies answer different questions. Each compares programs under matched conditions within its own workload. They do not form a single accuracy score.

| Study | What changes? | What counts as a pass? |
|---|---|---|
| 1. API use | Eight combinations of documentation, aliases and hints on 2,711 named APIs | A program passes its own checks by the second repair and retains credit after review |
| 2. README revision | Separate development failures lead to 85 edits. Both documents get fresh trials on all 2,711 APIs | The first program passes its own checks and retains credit after review |
| 3. Fixed tasks | Original or generated documentation for 38 tasks | The evaluator checks the output against a fixed answer by the second repair |
| 4. API discovery | Aliases and API recommendations vary on 31 selected puzzles | The evaluator checks the output by the second repair |

### Study 1 · What helped an agent use a named API?

Here are three of the [eight conditions](evidence/review-2026-12-27/corrected-conditions.csv). Bold marks the largest count among these three. Combined adds aliases and embedded hints to the generated README.

| Interface | APIs | Original | Generated | Combined |
|---|---:|---:|---:|---:|
| RDPro · Scala | 261 | **49** | 38 | 40 |
| SedonaDB · SQL | 217 | 159 | 177 | **181** |
| MDAnalysis · Python | 1,482 | 878 | 884 | **895** |
| tslearn · Python | 352 | **290** | 288 | 281 |
| mir_eval · Python | 178 | 157 | 156 | **159** |
| Thumbnailator · Java | 221 | **152** | 146 | 148 |
| **All six** | **2,711** | 1,685 | 1,689 | **1,704** |

With Original, 1,113 programs passed immediately. Two repairs added 390 and 182 passes. Generated gained 263 passes and lost 259 relative to Original. The four-pass net change hides 522 changes in outcome. The 95% paired interval for the difference spans −1.40 to +1.77 percentage points. Only 23 of 10,901 repair requests in hint conditions received a hint.

### Study 2 · What changed after revising examples?

Using Gemini 3.1 Flash-Lite, the fresh first attempts passed on 1,117 APIs with Generated and 1,156 with Revised. The 85 edited entries gained 50 and lost seven. The 2,626 unchanged entries gained one and lost five. [Check the pairs](evidence/review-2026-12-27/Study2/). Both documents solved the same 66 of 78 additional fixed tasks. None retrieved an edit, so this bank cannot test whether the edits transfer.

On [62 new tasks targeting edited APIs](evidence/transfer-2026-12-27/), **26 passed with Generated and 44 with Revised**. The agent had one attempt per document. Twenty tasks gained a pass and two lost one. Five other tasks tested repeated generations with two models and three documents. Checking the requested training data removed the apparent three-pass revision gain for Flash-Lite in that small comparison.

### Studies 3 and 4 · What happens when the evaluator specifies the answer?

Both documents solved 27 of [38 fixed tasks](evidence/fixed-38/). In a separate pilot on the [20 RDPro tasks](evidence/rdpro-scala/) in that set, an earlier three-entry revision solved 13, compared with nine for each baseline. Only one additional pass directly targeted an edit. On [31 discovery puzzles](evidence/discovery-31/), adding aliases increased passes from 6 to 20 when the agent had to find the operation. With recommendations, passes fell from 25 to 22.

### How the audit changed the figures

| Scoring view | Study 1 · All 21,688 trials | Study 2 · Generated | Study 2 · Revised |
|---|---:|---:|---:|
| As recorded | 13,608 | 1,124 | 1,163 |
| Worker corrected | 13,613 | 1,126 | 1,165 |
| First screen | 13,535 | 1,117 | 1,156 |
| Final screen | **13,474** | **1,117** | **1,156** |

The [first audit](evidence/audit-2026-12-27/) corrected missing dependencies and withheld questionable passes. The [second review](evidence/review-2026-12-27/) withheld 61 additional Study 1 passes. Sixteen had conflicting decisions on identical programs. The remaining 45 lacked supporting evidence. The original records remain available. The separate [path comparison](evidence/review-2026-12-27/path-display.csv) does not enter these counts.

## Rebuild the dashboard for this checkout

```sh
python scripts/public_dashboard.py --output .local/results.html
```

Open `.local/results.html` to see this snapshot. The hosted dashboard can reflect a different release. The public summaries support offline analysis. Repeating the measured runs requires separate environments, private checks and provider access.

The historical commands `python scripts/native_metrics.py` and `python scripts/discovery_metrics.py` reproduce the earlier native comparison and discovery pilot. Use the dashboard for the correction and screening results. Keep credentials, raw prompts and private fixtures out of Git.

[Study scope](CURRENT_STUDY.json) · [Earlier interface selection](https://github.com/ZhuochengShang/AIDEAL/tree/3c84f41df82f365e8741c3a5d7e955046b07d6d5) · [Sources and licensing](THIRD_PARTY_NOTICES.md)

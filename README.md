# AIDEAL · Library readiness for coding agents

[Setup, debugging and hashed folders](docs/START_TO_FINISH.md) · [Full experiment diagram](docs/experiment-workflow.svg)

**[Results dashboard](https://zhuochengshang.github.io/AIDEAL/)** · [Audited results](evidence/audit-2026-12-27/) · [Experiment guide](EXPERIMENT_GUIDE.md) · [Code walkthrough](docs/CODE_REVIEW.md)

AIDEAL tests how well a coding agent can use a software library. It records the generated program, the diagnostic and each repair. Developers can compare the original library with generated documentation, executable aliases and guidance embedded in exception messages.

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

Open the **[dashboard](https://zhuochengshang.github.io/AIDEAL/)** or rebuild the [27 December snapshot](#rebuild-the-dashboard-for-this-checkout) below. Both studies used Gemini 3.1 Flash-Lite. The agent wrote each program and its own checks. **Native acceptance** means the program met the evaluator's requirements. A weak check can still pass.

### Study 1 · What helped after up to two repairs?

We tested 2,711 APIs under [eight conditions](evidence/audit-2026-12-27/conditions.csv). Each API had one trial per condition. The table shows screened passes. Each row compares the same APIs across documents and interfaces.

| Interface | APIs | Original | Generated README | Generated + aliases + hints |
|---|---:|---:|---:|---:|
| RDPro · Scala | 261 | **49** | 38 | 40 |
| SedonaDB · SQL | 217 | 159 | 177 | **181** |
| MDAnalysis · Python | 1,482 | 887 | 889 | **902** |
| tslearn · Python | 352 | **291** | 288 | 281 |
| mir_eval · Python | 178 | 157 | 156 | **159** |
| Thumbnailator · Java | 221 | **152** | 146 | 148 |
| **All six** | **2,711** | 1,695 | 1,694 | **1,711** |

Bold marks the highest count among the three conditions shown.

- **Program repair.** With Original, 1,120 programs passed immediately. The first repair added 391 passes and the second added 184. These gains reflect both feedback and extra attempts.
- **Library changes.** Combining all three resources gained 278 passes and lost 262 compared with Original. The net gain was 0.59 percentage points. The 95% paired bootstrap interval ranged from −1.03 to +2.29 points.
- **Hint exposure.** Only [23 of 10,901 repair requests](evidence/audit-2026-12-27/outcomes.csv) in the hint conditions received guidance. Compilation errors can prevent programs from reaching an annotated exception.

### Study 2 · Did revising the README help on the first attempt?

Separate development tests produced 85 validated edits. We then [tested all 2,711 APIs](evidence/audit-2026-12-27/revision.csv) with fresh programs and no repairs. The generated README passed 1,117 trials (41.2%) and the revision passed 1,156 (42.6%). On entries that changed, passes rose from 10 to 53. The other 2,626 entries lost four passes on balance despite identical documentation.

### How the audit changed the figures

| Scoring view | Study 1 · All 21,688 trials | Study 2 · Generated | Study 2 · Revised |
|---|---:|---:|---:|
| As recorded | 13,608 | 1,124 | 1,163 |
| Worker corrected | 13,613 | 1,126 | 1,165 |
| Screened | **13,535** | **1,117** | **1,156** |

Correcting missing dependencies changed 85 Study 1 histories and affected 17 Study 2 pairs. The screened view additionally withholds disputed passes while keeping all denominators fixed. [Read the audit and request accounting](evidence/audit-2026-12-27/).

### Tasks with independent checks

Independent tasks supply fixed inputs and expected answers. None of the 78 fixed tasks in the expanded Study 2 retrieved an edited entry, so they cannot establish whether the edits improved task correctness.

Two earlier experiments used different protocols. On [31 discovery puzzles](evidence/discovery-31/), aliases increased passes from 6 to 20 when the agent had to find the operation. When prompts named operations, passes fell from 25 to 22. On [20 RDPro Scala tasks](evidence/rdpro-scala/), the agent solved 9 with Original, 9 with generated documentation and 13 with a revision. Only one additional pass directly targeted a revised entry.

## Rebuild the dashboard for this checkout

```sh
python scripts/public_dashboard.py --output .local/results.html
```

Open `.local/results.html` to see this snapshot. The hosted dashboard can reflect a different release. The public summaries support offline analysis. Repeating the measured runs requires separate environments, private checks and provider access.

The historical commands `python scripts/native_metrics.py` and `python scripts/discovery_metrics.py` reproduce the earlier native comparison and discovery pilot. Use the dashboard for the correction and screening results. Keep credentials, raw prompts and private fixtures out of Git.

[Study scope](CURRENT_STUDY.json) · [Earlier interface selection](https://github.com/ZhuochengShang/AIDEAL/tree/3c84f41df82f365e8741c3a5d7e955046b07d6d5) · [Sources and licensing](THIRD_PARTY_NOTICES.md)

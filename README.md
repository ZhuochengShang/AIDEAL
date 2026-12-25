# AIDEAL · Library readiness for coding agents

[Setup, debugging and hashed folders](docs/START_TO_FINISH.md) · [Full experiment diagram](docs/experiment-workflow.svg)

**[Results dashboard](https://zhuochengshang.github.io/AIDEAL/)** · [Eight conditions](evidence/native-2026-12-22/Table-4-all-conditions.csv) · [Experiment guide](EXPERIMENT_GUIDE.md) · [Code walkthrough](docs/CODE_REVIEW.md)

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
| Compare the tested changes | [Experiment design](docs/AIDEAL_EXPERIMENT_DESIGN_EXPLAINED.md) · [Results by API](evidence/native-2026-12-22/six-trials.csv) |
| Review changes before release | [Test and release checklist](CONTRIBUTING.md) |

## Results across six libraries

The [completed comparison](evidence/native-2026-12-22/) covers 2,711 eligible APIs under eight conditions, for **21,688 trials**. Gemini 3.1 Flash-Lite wrote an example and its own checks for each trial. A trial stops at the first accepted program or after two repairs. The table reports **native acceptance**, which can include programs with weak checks.

**Scoring caveat.** A [review of program output](docs/ERROR_REVIEW.md#review-of-credited-passes) flagged 85 of 13,608 credited passes across all eight conditions. The table preserves the original grades. Use independent checks to measure task correctness.

| Interface | Eligible APIs | Original | Generated README | Generated + aliases + hints |
|---|---:|---:|---:|---:|
| RDPro · Scala | 261 | **50** | 38 | 40 |
| SedonaDB · SQL | 217 | 159 | 177 | **181** |
| MDAnalysis · Python | 1,482 | 895 | 900 | **913** |
| tslearn · Python | 352 | **292** | 288 | 281 |
| mir_eval · Python | 178 | 157 | 156 | **159** |
| Thumbnailator · Java | 221 | **152** | 146 | 148 |
| **All six** | **2,711** | 1,705 | 1,705 | **1,722** |

Bold marks the highest count among the three conditions shown. [View all eight conditions](evidence/native-2026-12-22/Table-4-all-conditions.csv).

- **Repair.** Original passed 1,122 trials immediately. The first repair added 400 passes and the second added 183.
- **Documentation.** Original and Generated both reached 62.9%. Switching documents gained 268 passes and lost 268 others. The combined condition reached 63.5%. One trial per API and condition limits what we can attribute to each change.
- **Exposure to hints.** Only [22 of 10,902 eligible repair requests](evidence/native-2026-12-22/hint-delivery.csv) received an embedded hint. A program can fail before it reaches the modified exception.

### Tasks with independent checks

A separate checker supplies inputs and expected answers. On [31 discovery puzzles](evidence/discovery-31/), enabling aliases increased passes from 6 to 20 when the agent had to find the operation. When prompts named the operations, passes fell from 25 to 22. These puzzles cover selected alias targets.

On [20 RDPro Scala tasks](evidence/rdpro-scala/), the agent solved 9 with Original, 9 with the generated README and 13 with a revision. Only one of the four additional passes directly targeted a revised entry. The [expanded revision workflow](scripts/revision_followup/README.md) evaluates fresh programs separately.

## Rebuild the dashboard for this checkout

```sh
python scripts/native_metrics.py
python scripts/discovery_metrics.py
python scripts/public_dashboard.py --output .local/results.html
```

Open `.local/results.html` to see the results bundled with this revision. The hosted dashboard can reflect a different release. The public summaries support offline analysis. Repeating the measured runs requires separate execution environments, private checks and provider access. Keep credentials, raw prompts and private fixtures out of Git.

[Study scope](CURRENT_STUDY.json) · [Earlier interface selection](https://github.com/ZhuochengShang/AIDEAL/tree/3c84f41df82f365e8741c3a5d7e955046b07d6d5) · [Sources and licensing](THIRD_PARTY_NOTICES.md)

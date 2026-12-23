# AIDEAL experiment design explained

This guide separates the experiment into four nested layers. Keeping these
layers separate removes most of the apparent complexity.

![AIDEAL experiment design](aideal_experiment_design_clear.svg)

## 1. The four layers

| Layer | Meaning | Example |
|---|---|---|
| Library bank | One language or interface surface from a pinned library | RDPro Scala |
| Resource configuration | The documentation, aliases, and hints available to the audience | D1 plus Alias |
| API chain | One selected API evaluated under one configuration | `RasterMetadata.rescale` under D1 plus Alias |
| Program attempt | The initial program or one of two repairs | Initial, Repair 1, Repair 2 |

We evaluate one interface per library. RDPro uses the Scala raster API. The public results retain the earlier scope in the [prior release](https://github.com/ZhuochengShang/AIDEAL/tree/3c84f41df82f365e8741c3a5d7e955046b07d6d5).

| Interface | Scheduled | Eligible in every condition |
|---|---:|---:|
| RDPro Scala | 261 | 261 |
| Thumbnailator Java | 221 | 221 |
| SedonaDB SQL | 217 | 217 |
| mir_eval Python | 178 | 178 |
| MDAnalysis Python | 1,514 | 1,482 |
| tslearn Python | 354 | 352 |
| **Total** | **2,745** | **2,711** |

We applied the same eligibility screen to every condition. The 34 exclusions
remove 272 scheduled trials. An eligible program that fails to verify its result
stays in the denominator and earns no credit.

## 2. Use unambiguous names

The old notation used `R` for generated README and `R0`, `R1`, and `R2` for
program repair rounds. These are different concepts. Use the following names
in reader-facing text and tables.

### Documentation versions

- D0 means original documentation.
- D1 means the first generated README.
- D2 means a later README revision developed from designated failures and
  evaluated separately.

### Resource configurations

| Documentation | Alias | Hint | Reader-facing label |
|---|---|---|---|
| D0 | No | No | Original |
| D1 | No | No | D1 |
| D0 | Yes | No | Alias |
| D0 | No | Yes | Hint |
| D1 | Yes | No | D1 plus Alias |
| D1 | No | Yes | D1 plus Hint |
| D0 | Yes | Yes | Alias plus Hint |
| D1 | Yes | Yes | D1 plus Alias plus Hint |

This is a two by two by two factorial design over three independent factors.

1. Documentation is D0 or D1.
2. Aliases are absent or present.
3. Embedded hints are absent or present.

The [completed study](../evidence/native-2026-12-22/) covers six libraries and
eight configurations. We scheduled 21,960 trials and report the same 2,711
eligible APIs under all eight conditions, for 21,688 trials. Each trial can
contain up to three programs. The earlier [partial snapshot](../evidence/native-2026-12-21/)
remains available for comparison.

## 3. What one experiment cell means

One cell fixes both a library bank and one resource configuration.

For example, the cell `MDAnalysis, D1 plus Alias` contains all 1,514 selected
MDAnalysis APIs. Its reported score uses the 1,482 eligible APIs. A cell becomes complete only after every selected API reaches
a terminal outcome and the completion receipt contains no unresolved provider
or infrastructure outcome.

## 4. What one API chain means

For each API in a cell, the audience receives the target API, the selected
documentation, any aliases permitted by the configuration, and fixed model
settings.

```text
Initial program
      |
Build, run and check
   |          |
 Pass       Failure
   |          |
 Record   Previous program plus compact diagnostic
              |
          Repair 1
              |
       Build, run and check
          |          |
        Pass       Failure
          |          |
        Record    Repair 2
                       |
                Build, run and check
                       |
                    Record
```

The documentation, aliases, and hints do not change during Initial, Repair 1,
or Repair 2. Only the generated audience program changes.

Use these reader-facing attempt labels.

- Initial
- After repair 1
- After repair 2

## 5. Development and evaluation remain separate

```text
DEVELOPMENT SIDE                         EVALUATION SIDE

Source and designated failures           Frozen API bank and tasks
          |                                         |
Generate D1, aliases and hints            Fresh audience programs
          |                                         |
Compatibility and safety checks           Initial -> repair 1 -> repair 2
          |                                         |
Freeze accepted resources                 Measure outcomes and costs
```

Development can use source code and designated development failures to build
resources. The controlled audience evaluation does not receive source-informed
diagnosis, private expected answers, or global error memory.

After a checked failure, the repair request receives the previous program and
a compact execution diagnostic. It receives an embedded hint only when the
modified library actually emits that hint in its native error message.

### Why SedonaDB needs a treatment-construction step

`Original` and `D1` do not change the SedonaDB library. They run the same
compiled SQL/Rust backend and change only the documentation in the audience
prompt. The existing SQL evaluator can therefore run both configurations.

Aliases and embedded hints are different interventions because they change the
library resource itself.

| Resource | Required SedonaDB change |
|---|---|
| Alias | Register a new executable SQL name for an existing Rust UDF, rebuild the wheel, and verify that the canonical and alias calls behave identically. |
| Embedded hint | Bind a development failure to an exact Rust diagnostic, append guidance without changing control flow, rebuild the wheel, and pass trigger, corrected, valid-input, and unrelated-error controls. |
| Evaluation check | Record that an alias SQL token invokes the requested canonical function, or that the modified library actually emits the frozen hint. |

SedonaDB uses a [dedicated SQL adapter](../scripts/sedonadb/README.md).
All eight configurations have verified results for 217 SQL targets. Each
configuration starts fresh programs. SedonaDB treatment development used
earlier failures from this same API set, so the comparison measures adaptation
to these APIs. It does not establish performance on unseen tasks.

The SQL adapter follows this order.

```text
SQL API -> exact Rust registration/error site -> propose treatment
       -> bounded source edit -> rebuild SedonaDB wheel
       -> paired controls -> freeze treatment -> audience evaluation
```

## 6. What each comparison answers

| Comparison | Research question |
|---|---|
| D1 versus Original | Does generated documentation change API use? |
| Alias versus Original | Do aliases change API use with original documentation? |
| D1 plus Alias versus D1 | Do aliases help while D1 remains fixed? |
| Hint versus Original | Do embedded diagnostics change recovery? |
| D1 plus Hint versus D1 | Do hints help while D1 remains fixed? |
| Alias plus Hint versus Alias or Hint | Do aliases and hints interact? |
| D1 plus Alias plus Hint versus other D1 configurations | Does the complete resource bundle help? |
| Initial versus repairs | How much does execution feedback repair the audience program? |

An installed treatment may never reach the audience. The report must therefore
record whether the audience invoked an alias or the library emitted an
embedded hint. Aggregate score differences alone do not prove treatment use.

## 7. Metrics

For every completed cell, AIDEAL reports the following measures.

- Initial acceptance
- Cumulative acceptance after repair 1
- Cumulative acceptance after repair 2
- Newly recovered programs at each repair
- Failure categories
- Input and output tokens
- Model request time
- Native compile, run, and check time
- Listed model cost
- Alias invocation and hint emission evidence

## 8. D2 is a separate follow-up

D2 is not a repair round and not a ninth configuration in the current matrix.

```text
Designated development failures
             |
Source-informed README diagnosis
             |
Freeze revised README D2
             |
Fresh audience programs on disjoint held-out tasks
             |
Compare D1 with D2
```

The [RDPro Scala replication](../evidence/rdpro-scala/) evaluated 20 tasks
with independent checks. The agent passed 9 using the original documentation,
9 using D1 and 13 using D2. These 20 tasks do not measure the entire 261-API
inventory.

The [expanded revision workflow](../scripts/revision_followup/README.md)
develops examples across all 2,711 eligible APIs. It evaluates D1 and D2 with
fresh first attempts and reports the 78 fixed tasks separately. The source
release includes offline tests of this workflow. The 20-task result above
belongs to the earlier RDPro study.

## 9. Native acceptance and independent tasks are different studies

The native comparison measures acceptance. The audience writes the program
and its assertions. The [independent task protocol](INDEPENDENT_BANKS.md)
uses fixed inputs and a separate checker. The [31 discovery puzzles](../evidence/discovery-31/)
score correct outputs with evidence of library use. They also report a stricter
score for use of every designated API. Report these results separately.

## 10. Recommended one-paragraph paper description

We organize the experiment around three independent resource factors.
Documentation uses either the original version D0 or generated version D1.
Executable aliases and embedded hints are independently absent or present.
These factors define eight resource configurations for each library bank. For
every selected API and configuration, a fresh audience model writes an initial
program. AIDEAL executes the program and permits as many as two repairs after
checked failures. Resource files remain fixed throughout these attempts. We
report initial acceptance, cumulative acceptance after each repair, resource
use, failure categories, and evidence that the audience invoked or received
the installed treatment.

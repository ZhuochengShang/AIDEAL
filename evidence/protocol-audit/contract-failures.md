# When did a program explicitly decline to verify a result?

The API prompt instructs the agent to call the API and deliberately fail the
assertion if the documentation cannot support a meaningful check. An exception
or an assertion by itself does not identify that behavior.

The audit covers the two documentation conditions with aliases and hints off.
We linked 10,874 archived round records (5,463 Original and 5,411 Generated)
to the 2,711 final API pairs. The histories incorporate 20 saved program
replays and 24 fresh repair attempts from the environment correction for these
conditions. The records cover all six libraries. Four records are incomplete
generations. We retained the original pass decisions and denominators.

## Coding and checks

1. We screened the primary diagnostic of every failed attempt for the regular
   expression `contract.*(?:insufficient|undocumented|unverifiable)|undocumented.*contract`,
   ignoring case. The broad screen flags 40 attempts. A message may describe
   a missing input or wrap a failed call. We did not treat a positive screen
   as proof of an error in the documentation.
2. We inspected the matching programs, prompts and execution evidence.
   We coded a direct refusal to verify only when the target returned or
   completed, the program then explicitly forced an assertion failure citing
   insufficient guidance, and neither a prior error nor an explicit missing
   input explained the failure. For example, one program obtained the SQL
   result 4326, checked its type and then executed an unconditional false
   assertion because it lacked an expected value. In contrast, a program
   that caught a SQL argument error before raising a similar assertion did
   not qualify. A parser constructed on a dummy path that explicitly cited
   the missing fixture did not qualify either.
3. A separate scan of archived response text identified five earlier stops in
   programs containing direct false assertions of this kind. Three Scala
   compilations failed and two SQL calls failed before execution could reach
   those assertions. They contribute no events to either diagnostic count.
   The same trial can stop earlier in one round and reach a forced assertion
   on a later round.
4. We count affected trials once per API and condition, regardless of repeated
   messages across rounds. To assess sensitivity, we remove both sides of
   every pair flagged by the broad screen in either condition. This excludes
   25 APIs because one API was flagged under both conditions.

| Outcome | Original | Generated |
|---|---:|---:|
| Forced failures after a completed call, attempts | 10 | 3 |
| R0 / R1 / R2 attempts with those failures | 1 / 4 / 5 | 0 / 1 / 2 |
| Distinct trials with those failures | 5 | 2 |
| Among 827 APIs without a reference match | 4 | 1 |
| Among 1,884 APIs with a match | 1 | 1 |
| Broad screen, distinct trials | 20 | 6 |
| Pass rate with a match after paired exclusion | 1,309/1,867 | 1,310/1,867 |
| Pass rate without a match after paired exclusion | 374/819 | 375/819 |

The difference between the two reference groups remains 24.4 percentage
points for each document after exclusion. This analysis measures explicit
statements in the recorded diagnostics. It can miss other wording or silent
decisions. It cannot isolate the effect of reference coverage from differences
in the APIs themselves.

## Reproduce the arithmetic

From this directory in the release checkout, run `python3 verify_contract.py`. Alternatively pass
the path to that exact file as the sole argument. The program uses the
standard library. The column `paired_row` counts data rows from one, excluding
the header. O means Original and R means Generated. The first two message
codes describe the wording of the diagnostic. The code `not_reached` marks
an earlier compilation or SQL error. The review code distinguishes a forced
failure after return from an earlier error or input limitation.

This file supports a recount of the annotations and a sensitivity check.
It does not include private programs, model requests or raw tracebacks.
Reclassifying the raw material requires the private archive.

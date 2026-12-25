# Three comparisons with a fixed audience model

These follow-ups use Gemini 3.1 Flash Lite at temperature zero. Each comparison changes a different input. Keep them separate from the six-library native acceptance table. No command below submits requests unless it includes `--run` with a reviewed manifest.

| Question | Unit | Primary comparison | What a pass establishes |
|---|---|---|---|
| Does the document affect SQL correctness? | 16 tasks, each with both documents | Original reference bundle and generated entry at R0 | The query uses the required operations and returns a correctly typed answer on one visible and three withheld rows |
| Does an embedded message help with a known failure? | 15 recorded deliveries on seven APIs | Fresh next repair with the exact suffix removed or retained | The program passes its own execution checks and reports a target value |
| Is execution feedback preferable to another generation? | All 13 Original R0 failures in the RDPro replication | Up to two verified historical repairs and up to two new generations | The program reaches the required API and passes the independent output checks for all three inputs |

## Offline checks

Run these from the repository root. The SQL fixture bank (`studies/followups/sql_tasks.json`) contains the withheld rows and reference solutions. Keep it in the private study package. The public code omits it, and fixture-dependent tests skip if the file is absent. The frozen fixture SHA-256 is `258685665120e4ff67648368d26875171db0c7a558115e97d35ef7570504ce39`. The portable checks need only Python.

### Check SQL execution before running a study

Use a separate Python 3.12 environment for SQL. SedonaDB uses GeoArrow to return results through PyArrow, even for a query that returns just one integer. Run this check before interpreting an execution error as a failed model answer.

```sh
python3.12 -m venv .venv-sql
SQL_PYTHON="$PWD/.venv-sql/bin/python"
"$SQL_PYTHON" -m pip install sedonadb==0.5.0 pyarrow==25.0.1 geoarrow-pyarrow==0.3.0
"$SQL_PYTHON" -IB -c 'import sedonadb; print(sedonadb.connect().sql("SELECT 1 AS value").to_arrow_table().to_pylist())'
```

Expect one row with `value` equal to 1. With the separate SQL bank available, the SQL test and control commands below exercise the reference queries and rejection controls across 64 inputs. A skipped fixture test leaves those controls unverified.


```sh
"$SQL_PYTHON" -B -m unittest studies.followups.test_sql_bank
python3 -B -m unittest studies.followups.test_paired studies.followups.test_hint_pairs studies.followups.test_rdpro studies.followups.test_report
python3 -B -m studies.followups.sql_bank --python "$SQL_PYTHON"
```

The SQL controls accept reference queries and reject wrong results that call the specified function, per-row literal answers that bypass it, and multiple statements. Only the public row and requested SQL syntax belong in the prompt. Each primary function has one entry. The Original retrieval includes the shared README and a reference page. D1 uses the generated entry. The experiment changes both selection and content. The syntax is intentionally restricted. These tasks do not measure general SQL synthesis or API discovery.

## Reproduce with the private study inputs

The study-specific controllers read the frozen release and its data from the lab. A source checkout alone does not contain the study records, provider settings or credentials. Use a new private directory with umask 077. Set `STUDY` to the dated study root, `OUT` to the new directory, `PLAN` to its verified lab capacity plan, and `CAT` to the frozen failure catalogue. Use the lab controller Python. Earlier results remain immutable.

```sh
umask 077
mkdir -p "$OUT"
python3 -B -m studies.followups.sql_docs --plan "$PLAN" --output "$OUT/docs.json"
python3 -B -m studies.followups.paired sql "$OUT/docs.json" "$OUT/sql-study" --sql-python "$SQL_PYTHON"
python3 -B -m studies.followups.hint_pairs --study-root "$STUDY" --deliveries "$CAT/Hint-deliveries.csv" --attempts "$CAT/reproduce/attempts.csv.gz" --output "$OUT/pairs.jsonl"
python3 -B -m studies.followups.paired hints "$OUT/pairs.jsonl" "$OUT/hint-study"
python3 -B -m studies.followups.rdpro --study-root "$STUDY" --output "$OUT/replay"
python3 -B -m studies.followups.regenerate "$STUDY" "$OUT/replay/verified.json" "$OUT/rdpro-study"
```

The preparation steps check the bank, document hashes, public feedback or archived results. The RDPro replay verifies 13 initial attempts and 25 repairs without a provider call. Inspect each output directory's `plan.json` and `preview.json` before using its printed manifest. With a reviewed billing limit, repeat the corresponding preparation command for `paired` or `regenerate` and append `--slots "$PLAN" --run "$MANIFEST"`. Use the manifest for that study only. Maximum fresh requests are 160 for SQL including possible repair branches, 30 for hints, and 26 for RDPro. Provider access belongs only to the SDK subprocess. Never give that environment to generated programs.

## Resume, audit and inspect

Repeat the identical live command in the same directory. It recognizes completed calls and can recheck a saved response after a checker interruption. A dispatched request with no saved response requires reconciliation. Do not delete its marker to force a retry. If a bank, runtime, or controller changes, prepare a new directory. Never mix an incomplete comparison into the closed results.

```sh
python3 -B -m studies.followups.audit "$OUT/sql-study" "$OUT/reports" --sql-python "$SQL_PYTHON"
python3 -B -m studies.followups.audit "$OUT/hint-study" "$OUT/reports"
python3 -B -m studies.followups.audit "$OUT/rdpro-study" "$OUT/reports"
python3 -B -m studies.followups.report "$OUT"
```

The audit verifies the December cohort sizes, model version, response receipts, and all recorded verdicts. The SQL audit expects the recorded first-pass ceiling. A future bank with repair branches needs a new analysis of those branches. Open `RESULTS.html` for paired examples, model outputs and links to the original prompts. CSV files report one row per task or exposure. The JSON files include totals by task type or library. Keep previews, prompts, code, logs, oracles and the interactive report in private study storage.

The hint pair controls all earlier texts, including README advice when present. Its treatment changes only the exception suffix. Multiple observations can involve the same failure. The RDPro study measures extra calls after the first failure. Both strategies stop at the first success. The repairs and fresh generations were collected at different times. Repeated requests at temperature zero can produce identical programs.

# Which source ran each API comparison?

[The audit](../audit.csv) identifies the controller, optional adapter and
feedback formatter for each of 48 library and resource combinations.
These were nine distinct file sets. The final columns contain the first
12 digits of each source digest. [The manifest](manifest.csv) expands
these to full SHA-256 values. The hashes identify individual Python files.

Run from the project root with Python 3.10+ and the `patch` command.

```sh
python3 -B studies/matched_repairs/versions/verify.py
python3 -B -m unittest discover -s tests -p 'test_measured_repair_versions.py'
```

The verifier rebuilds the variants in temporary directories, verifies the
bytes, compiles each source and prints the library and condition mapping.
To read reconstructed files, give it a new directory.

```sh
scratch=$(mktemp -d)
python3 -B studies/matched_repairs/versions/verify.py --output "$scratch/read-only-review"
```

Each directory groups the files used together. The patch files apply to
either `scripts/sedonadb/matched_alias_repairs_v3.py` or its sibling
`repair_context.py`. The more distinct sources are preserved as text.
The RDPro Scala and tslearn hint controllers had identical bytes and different
file names. The export uses the RDPro file name for both.

| Launches | Formatter | What differed |
| ---: | --- | --- |
| 39 | `a98270220327` | Version 3. Controllers varied the allowed conditions, receiver handling and adapter. |
| 7 | `2ed2cf27b518` | Earlier selection of diagnostic blocks for RDPro Scala, mir_eval and Thumbnailator. |
| 2 | `5069998d8ad6` | SedonaDB Original and Generated. The SQL wrapper installed the version 2 policy over the earlier controller. |

All 48 launches have the exact underlying controller and formatter source.
The SedonaDB wrapper on two launches contained an absolute interpreter path.
The public text replaces only that literal with `<REDACTED_INTERPRETER_PATH>`.
Its original digest and public digest appear in separate columns. This
wrapper cannot perform its runtime path check on another machine as written.
The other 46 launches have byte-exact controller, adapter and formatter files.

The source archive describes the original launch configuration. The subsequent
MDAnalysis corrections enter [the request counts](../README.md) separately.
The offline check exercises the previous-snippet field and an emitted hint
with invented inputs. It does not recreate the runtime, trial history,
provider or correction jobs.

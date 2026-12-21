# Original documentation · initial attempt

Use this launcher for the native initial attempt. Setting `--repairs 2` also enables two repairs in a new run. For the fixed task checker, repair rounds and a complete local example, see the [experiment guide](../EXPERIMENT_GUIDE.md).

Prepare your library's pinned runtime and a YAML catalog mapping each library identifier to its settings, including the path to its base configuration. Resolve each path on the machine that will actually run the test. Verify the target manifests, original document mappings and read-only sample inputs. Use a new output directory.

```sh
python3 scripts/run_original_micro.py --help
python3 scripts/run_original_micro.py --catalog "$CATALOG" --output .local/original --prepare
```

Review the prepared launch. Check that a known correct example passes and wrong code fails. The optional `--run` flag starts model requests. Verify the model, data access and spend limit first. Keep source diagnostics and private expected outputs out of audience requests. A provider interruption has its own status. Do not count it as a failed library call.

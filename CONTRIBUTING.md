# Reviewing and releasing AIDEAL

Start with the [one-trial walkthrough](docs/CODE_REVIEW.md). This project has two entry points. The portable evaluator checks fixed tasks against supplied answers. The native engine builds README entries and checks examples the agent designs. Keep their evidence separate.

## Choose a place to change

| Area | Start in | Tests to read |
|---|---|---|
| Study validation and resumption | [Study launcher](scripts/run_study.py) and [shared loop](workflow/evaluation_runner.py) | [Demo](tests/test_reproduce_demo.py) and [recovery](tests/test_evaluation_recovery.py) |
| Public inputs and feedback | [Prompt construction](workflow/evaluation_context.py) and [feedback](workflow/repair_context.py) | [Isolation and routing](tests/test_shared_evaluation.py) |
| Data requirements and native execution | [Engine](vendor/aideal_engine/src/aideal/) and [templates](templates/harness/) | [Execution contracts](tests/test_native_execution_contract.py) |
| Alias and hint changes | [Treatment workflow](docs/TREATMENT_WORKFLOW.md) | [Alias validation](tests/test_alias_validation_runner.py) and [hint controls](tests/test_native_hints.py) |
| README revision | [Study reference](scripts/revision_followup/README.md) | [Decision tests](scripts/revision_followup/test_revision.py) |
| Published scores and display | [Paired counts](scripts/native_results.py) and [HTML export](scripts/public_dashboard.py) | [Metrics](tests/test_native_metrics.py) and [dashboard](tests/test_public_dashboard.py) |

The small compatibility modules preserve existing import paths. Follow the imports to the owning module before editing a function. Historical protocols remain available for reading older evidence.

## Run the offline checks

Use a terminal in the repository root on macOS or Linux. Install Python 3.10 or later, Git and Node.js. Java tests need a JDK. No provider credentials are required.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-tests.txt
python -m pip check
python scripts/check_project.py --tests --output .local/verification
```

Choose a fresh output folder on each rerun. The checker writes `checks.json`, logs and XML test receipts. It tests the command line, public Python suite, follow-up studies, revision reference and JavaScript code map. It also compares source hashes at the start and end. Avoid editing the code during a run.

Inspect skips explicitly. Private historical releases, independent SQL fixtures, the owner's holdout audit and some local runtimes can be absent from a public checkout. Verify each required integration in the environment that will run it. The [offline workflow](.github/workflows/offline.yml) also tries the first-run tutorial and compares the regenerated dashboard with the bundled HTML.

The base install skips optional SDK tests. To exercise the two provider adapters with mocked responses, use a separate test environment with the same base and test dependencies. The calls below need no API key.

```sh
python -m pip install -r requirements-evaluation.txt -r requirements-openai.txt
python -m pytest -q tests/test_gemini_flash_adapter.py tests/test_openai_*_adapter.py
```

## Before a measured run

1. Pin the library revision and interpreter. Check dependencies, public access paths, data bindings and the working directory on the execution machine.
2. Run known correct and deliberately incorrect controls. For fixed tasks, reject correct answers that bypass the required API. Review the public prompt without copying private answers into it.
3. Keep provider credentials in the trusted adapter. Run untrusted generated programs in a separate, restricted worker with no access to keys, private tests or unrelated data. Filtering environment variables alone cannot isolate arbitrary code.
4. Freeze the inputs and start with one trial. A provider error, an unverified result and a failed program require different actions. Follow the [resume instructions](docs/REPRODUCE.md#4-use-the-general-runner).
5. Preserve previous outputs. After changing a prompt, program checker, runtime, data or scoring rule, use a new study directory and document the difference.

## Before publishing

- Run the checks from a fresh checkout. Confirm the example ends with four completed trials and seven scripted provider responses, even after a second resume.
- Verify [all eight conditions](evidence/native-2026-12-22/README.md). Report exclusions, eligible denominators and the distinction between native acceptance and independently checked accuracy.
- Inspect the staged files. Exclude local credentials, prompts with private inputs, model transcripts, answer banks, working directories and raw logs. Use the public dashboard exporter for shared results.
- Review [sources and licensing](THIRD_PARTY_NOTICES.md). The repository owner must decide the distribution license before advertising reuse rights.

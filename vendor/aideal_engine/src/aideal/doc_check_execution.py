"""Native comprehension execution, bounded snippet repair, and checkpoint evidence.

Each new attempt carries a versioned execution contract. The native example
and its checks come from the audience model. Independent tasks use workflow/.
"""
from __future__ import annotations

import random
import re
from .readme_format import api_storage_key
from .config import AidealConfig
from .api_registry import target_key
from .error_log import ErrorLog, new_run_id
# A trace can observe audience program executions separately from setup probes.
from .execution import exclusive_work_dir, run_command as _run_setup_command
from .native_execution_contract import (
    execution_contract, assertion_environment, isolate_output_bindings, rebind_output_text,
    native_check_passed, native_witness_issue, input_path_issue,
)
from .readme_agent import public_api_details, public_api_surface
from .doc_check_sources import _build_catalogue_context
from .doc_check_inputs import (
    _bind_scaffold, _check_python_requirements, fixture_input_paths, preloaded_path_roles,
    _execute_sample_data, _fill_scaffold, _owner_map, _receiver_hint,
    _resolve_io_hints, _resolve_preamble, _strip_fences,
)
from .doc_check_errors import _classify_error, _codebase_frames
from .doc_check_provenance import (
    _checkpoint_row_reusable, _comprehension_fingerprint_components,
)


def _canonical_prompt_targets(cfg) -> dict[str, dict] | None:
    """Expose only frozen public declaration identities, never source bodies.

    Canonical selection in the API manifest is the sole opt-in. The registry
    validates its complete hash-bound receipt before any target is returned.
    This requests a declaration; it does not establish which overload ran.
    """
    import hashlib
    import json
    from .api_registry import configured_api_details
    from .experiment_identity import digest_native

    codebase = cfg.raw.get("codebase", {})
    locator = codebase.get("api_inventory")
    if not locator:
        if codebase.get("identity_mode") == "qualified":
            raise ValueError("Qualified execution requires a frozen source API inventory")
        return None
    content = (cfg.root / locator).read_bytes()
    manifest = json.loads(content)
    qualified_inventory = manifest.get("kind") == "qualified_source_api_inventory"
    if not qualified_inventory and not any(field.startswith("canonical_") for field in manifest):
        if codebase.get("identity_mode") == "qualified":
            raise ValueError("Qualified execution requires a selected target binding")
        return None
    if hashlib.sha256(content).hexdigest() != codebase.get("api_inventory_sha256"):
        raise ValueError("Canonical prompt target requires the frozen API inventory checksum")
    details = configured_api_details(cfg)
    if not manifest.get("canonical_selection"):
        raise ValueError("Canonical prompt target requires a complete selection binding")
    targets = {}
    for row in details:
        if target_key(row) in targets:
            raise ValueError("Canonical prompt target must have exactly one definition per identity")
        # Explicit allowlist: descriptions, bodies, audit evidence, examples,
        # and implementations are not audience task metadata.
        target = {
            "schema_version": 1,
            "selection_policy_version": manifest.get("canonical_selection_policy_version"),
            "selection_receipt_sha256": manifest.get("canonical_selection_sha256"),
            "selected_site_id": row["site_id"],
            "qualified_name": row["qualified_name"],
            "owner": row["owner"],
            "signature": row["signature"],
            "parameters": [{"name": param["name"], "type": param["type"]}
                           for param in row["params"]],
            "parameter_count": len(row["params"]),
        }
        if row.get("target_kind") == "registered_sql":
            target.update(target_kind="registered_sql", parameters=[], parameter_count=None,
                          parameter_count_status=row["parameter_count_status"])
        if row.get("api_id"):
            target.update(api_id=row["api_id"], identity_version=row.get("identity_version"),
                          display_name=row["name"], parameter_count=row.get("parameter_count"),
                          parameter_count_status=row.get("parameter_count_status", "known"))
            for field in ("exposure_ids", "preferred_public_path", "public_access_paths"):
                if row.get(field):
                    target[field] = row[field]
            if row.get("consumer_receiver_route"):
                # Receiver reachability is a reviewed callability fact.  Keep
                # it in the frozen requested-target receipt and prompt rather
                # than asking the audience to invent a constructor for the
                # defining owner (which may be abstract).
                target["consumer_receiver_route"] = row["consumer_receiver_route"]
        if qualified_inventory:
            if not row.get("api_id"):
                raise ValueError("Qualified inventory returned a target without api_id")
            target.update(schema_version=2, inventory_kind=manifest["kind"],
                          api_inventory_sha256=codebase["api_inventory_sha256"],
                          source_inventory_sha256=manifest["source_inventory_sha256"],
                          source_commit=manifest["source_commit"], source_tree=manifest["source_tree"],
                          source_version=manifest["source_version"])
        target["target_fingerprint"] = digest_native(target)
        targets[target_key(row)] = target
    return targets


def _requested_target_context(execution_context: str, target: dict | None) -> str:
    if target is None:
        return execution_context
    if target.get("target_kind") == "registered_sql":
        block = ("Requested registered SQL operation:\n"
                 f"SQL name: {target['qualified_name']}\n"
                 f"Documented call patterns: {target['signature']}\n"
                 f"Arity status: {target['parameter_count_status']}\n"
                 "Call this registered SQL operation using a documented call pattern; no finite maximum arity is asserted.")
        return execution_context + ("\n\n" if execution_context else "") + block
    parameters = "; ".join(f"{param['name']}: {param['type']}" for param in target["parameters"])
    parameter_text = (f"Parameters in declaration order ({target['parameter_count']}): {parameters or '(none)'}"
                      if target['parameter_count'] is not None else
                      "Parameter arity unresolved; the empty extracted list does not assert a zero-argument call.")
    block = (
        "Requested target declaration (frozen canonical selection):\n"
        f"Qualified name: {target['qualified_name']}\n"
        f"Owner: {target['owner']}\n"
        f"Declaration: {target['signature']}\n"
        f"{parameter_text}\n"
        "Write the requested call against this owner and declaration, with its indicated parameter list."
    )
    public_paths = target.get("public_access_paths") or ([target["preferred_public_path"]]
                   if target.get("preferred_public_path") else [])
    if public_paths:
        block += ("\nVerified public access paths for the same defining API: " +
                  ", ".join(public_paths) +
                  ". Use a public access path when the defining namespace is internal.")
    route = target.get("consumer_receiver_route")
    if route:
        block += (
            "\nVerified concrete receiver route: " + route["invocation"] +
            ". The operation is defined by the owner above but is callable "
            "through receiver type " + route["receiver_type"] + "."
        )
    return execution_context + ("\n\n" if execution_context else "") + block


def _execution_targets(cfg, ex, inventory, sample, seed):
    """Apply the same owner, explicit ID and sampling rules for preflight and execution."""
    from pathlib import Path

    # Intersect the two filters. A misspelled owner must select zero targets.
    include = set(ex.get("include") or ())
    exclude = set(ex.get("exclude") or ())
    entry_classes = set(ex.get("entrypoint_classes") or ())
    if "include" in ex:
        inventory = [e for e in inventory if e.name in include]
    if entry_classes:
        owner_ids = {target_key(d) for d in public_api_details(cfg)
                     if (d["visibility"] == "public" or d.get("public_exposure_established"))
                     and Path(d["file"]).stem in entry_classes}
        inventory = [e for e in inventory if e.name in owner_ids]
    if exclude:
        inventory = [e for e in inventory if e.name not in exclude]
    if sample and sample < len(inventory):
        inventory = random.Random(seed).sample(inventory, sample)
    return inventory


def _launcher_path(command, root):
    """Inspect launchers in the configured compile/run chain without running it."""
    import os
    import shlex
    import shutil
    from pathlib import Path

    launcher = None
    pending = True
    in_env = False
    search = default = os.environ.get("PATH", os.defpath)
    tokens = iter(shlex.split(command))
    for token in tokens:
        if token in {"&&", "||", ";", "|", "("}:
            pending, in_env, search = True, False, default
            continue
        if not pending:
            continue
        # Cluster launchers clear inherited Python settings before selecting
        # the library interpreter, e.g. env -u PYTHONPATH /venv/bin/python.
        if in_env and token in ("-u", "--unset"):
            if not re.fullmatch(r"[A-Za-z_]\w*", next(tokens, "")):
                raise ValueError("Missing variable name after env -u")
            continue
        if in_env and (token in ("--", "-i", "--ignore-environment") or token.startswith("--unset=")):
            continue
        token = token.replace("{root}", str(root))
        if re.match(r"^[A-Za-z_]\w*=", token):
            key, value = token.split("=", 1)
            if key == "PATH":
                search = value.replace("${PATH}", search).replace("$PATH", search)
            continue
        pending = False
        if token == "cd":
            continue
        path = shutil.which(token, path=search)
        if not path:
            raise ValueError(f"Cannot execute configured launcher: {token}")
        if Path(token).name == "env":
            pending = in_env = True
            continue
        launcher = path
    if pending or launcher is None:
        raise ValueError("The execution command is missing a launcher")
    return launcher


def _scaffold_region(cfg, ex, scaffold):
    """Do not silently append a test outside its function if a marker is missing."""
    prefix = "#" if cfg.language.lower() == "python" else "//"
    region = ex.get("region", [f"{prefix} TODO API_TEST_START", f"{prefix} TODO API_TEST_END"])
    if (not isinstance(region, (list, tuple)) or len(region) != 2
            or not all(isinstance(mark, str) and mark.strip() and scaffold.count(mark) == 1
                       for mark in region) or scaffold.index(region[0]) >= scaffold.index(region[1])):
        raise ValueError("Scaffold requires one start and one end marker in order (execute.region)")
    return list(region)


def _launcher_inputs(cfg, ex):
    """Shared static checks for the read-only scan and trusted preparation."""
    from pathlib import Path

    command = ex.get("command", "")
    if not command or not ex.get("scaffold"):
        raise ValueError("Configure comprehension.execute.command and scaffold")
    if not isinstance(command, str) or not any(p in command for p in ("{test_file}", "{scala_file}")):
        raise ValueError("The execution command must use {test_file} or {scala_file}")
    filename = ex.get("test_filename", "ApiTest.scala")
    if not isinstance(filename, str) or Path(filename).name != filename or filename in ("", ".", ".."):
        raise ValueError("execute.test_filename must be a filename")
    scaffold_file = (cfg.root / ex["scaffold"]).resolve()
    if not scaffold_file.is_file():
        raise ValueError(f"Scaffold not found: {scaffold_file}")
    scaffold = scaffold_file.read_text(encoding="utf-8")
    region = _scaffold_region(cfg, ex, scaffold)
    launcher = _launcher_path(command, cfg.root)
    return scaffold_file, scaffold, launcher, region


def inspect_launcher(cfg):
    """Inspect files and PATH only. Never build, run a scaffold, or call a model."""
    ex = (cfg.comprehension or {}).get("execute") or {}
    report = dict(language=cfg.language, scaffold_file=None, launcher=None, region=[], issues=[])
    try:
        path, _, launcher, region = _launcher_inputs(cfg, ex)
    except (OSError, TypeError, ValueError) as exc:
        return dict(report, status="blocked_setup", issues=[str(exc)])
    return dict(report, status="checked", scaffold_file=str(path), launcher=launcher, region=region)


def _prepare_command(cfg, ex):
    """Validate the launcher and build once, before requesting programs."""
    import glob
    import shlex
    import subprocess
    from pathlib import Path

    scaffold_file, scaffold, _, _ = _launcher_inputs(cfg, ex)
    command = ex["command"]

    build_dir = (cfg.root / ex.get("build_cwd", ".")).resolve()
    if ex.get("build"):
        build_tokens = shlex.split(ex["build"])
        if not build_tokens:
            raise ValueError("The build command is empty")
        build = subprocess.run(build_tokens, cwd=build_dir, capture_output=True,
                               text=True, timeout=int(ex.get("build_timeout_seconds") or 1800))
        if build.returncode:
            raise ValueError(f"Project build failed (exit {build.returncode}): {build.stderr[-400:]}")

    def archives(key, directory):
        pattern = ex.get(key)
        if not pattern:
            return []
        paths = sorted(p for p in glob.glob(str(directory / pattern)) if Path(p).is_file())
        if not paths:
            raise ValueError(f"No files matched comprehension.execute.{key}: {pattern}")
        return paths

    # Java and Scala use different separators for Spark JARs and the classpath.
    uber = archives("uberjar", build_dir)
    jars = archives("jars", cfg.root)
    spark = archives("spark_jars", cfg.root)
    if "{uberjar}" in command and not uber:
        raise ValueError("The command requires an uberjar")
    if "{classpath}" in command and not spark:
        try:
            import pyspark
        except ImportError:
            pass
        else:
            spark = sorted(glob.glob(str(Path(pyspark.__file__).parent / "jars/*.jar")))
    command = (command.replace("{uberjar}", uber[-1] if uber else "")
               .replace("{jars}", ",".join(jars))
               .replace("{classpath}", ":".join(jars + spark + uber)))
    return scaffold_file, scaffold, command


def _blocked_execution(doc_source, count, status, problem):
    """A blocked environment has no attempted programs and no measured score."""
    return {
        "check": "comprehension", "mode": "execute", "doc_source": doc_source,
        "status": status, "passed": False, "score": None, "score_with_infra": None,
        "run": {"complete": False, "attempted_api_count": 0, "manifest_api_count": count},
        "metrics": {}, "sample_data_warnings": [problem] if status == "blocked_inputs" else [],
        "details": {"error": problem},
    }


def _placeholders(cfg, ex):
    """Resolve the legacy {{KEY}} bindings identically in setup and execution."""
    def resolve(value):
        v = str(value)
        return str((cfg.root / v).resolve()) if not v.startswith("/") and "/" in v else v
    return {k: resolve(v) for k, v in (ex.get("placeholders") or {}).items()}


def _probe_jvm_scaffold(cfg, ex, command, scaffold, region, sample_data, placeholders):
    """Verify compilation, execution and assertion propagation before generation."""
    import os
    from pathlib import Path
    import tempfile
    from uuid import uuid4

    work = (cfg.root / ex.get("work_dir", ".aideal_exec")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    preamble = (ex.get("preamble") or "").strip()
    if preamble.lower() == "auto":
        preamble = ""  # Generated later, as for the Python probe.
    for option in ("packages", "repositories"):
        items = ex.get(option) or []
        flag = f"--{option} " + ",".join(items) if items else ""
        command = command.replace("{" + option + "}", flag)
    for expected in ("true", "false"):
        # Never reuse compiled files between controls or count a compiler
        # failure as evidence that an invalid assertion was rejected.
        with tempfile.TemporaryDirectory(prefix="preflight-", dir=work) as folder:
            directory = Path(folder)
            test = directory / ex.get("test_filename", "ApiTest.scala")
            data, values, receipt = isolate_output_bindings(
                sample_data, directory, placeholders, ex.get("output_bindings"))
            template = _bind_scaffold(rebind_output_text(scaffold, receipt), cfg.language,
                                      data, rebind_output_text(preamble, receipt))
            marker = "AIDEAL_" + uuid4().hex
            if cfg.language.lower() == "java":
                snippet = f'assert {expected} : "{marker}"; System.out.println("{marker}");'
            else:
                snippet = f'assert({expected}, "{marker}")\nprintln("{marker}")'
            test.write_text(_fill_scaffold(template, snippet, region, values), encoding="utf-8")
            cmd = (command.replace("{test_file}", str(test)).replace("{scala_file}", str(test))
                   .replace("{work}", folder).replace("{root}", str(cfg.root)))
            result = _run_setup_command(cmd, cwd=directory, guard_dir=work,
                                        env=assertion_environment(os.environ, cfg.language, cmd),
                                        timeout=int(ex.get("timeout_seconds") or 60))
            reached = marker in result.stdout.splitlines()
            lines = (result.stderr + "\n" + result.stdout).splitlines()
            rejected = any("AssertionError" in line and marker in line for line in lines)
            if expected == "true":
                valid = result.returncode == 0 and reached and not rejected
            else:
                valid = result.returncode > 0 and not reached and rejected
            if not valid:
                detail = next((line for line in lines if "error" in line.lower()), "")
                raise ValueError(f"{cfg.language} scaffold assert {expected} probe failed "
                                 f"(exit {result.returncode}): {detail[:400]}")
    return "compiled_and_assertion_checked"


def _probe_python_scaffold(cfg, ex, command, scaffold, region, sample_data, placeholders):
    """Run a fixed setup marker once in the trusted worker, without a provider.

    A Python adapter that checks a per-task receipt cannot run before a task
    exists. In that case load the scaffold modules with its interpreter and
    leave the task-specific checks to the adapter's separate controls.
    """
    import os
    from pathlib import Path
    import shlex
    import tempfile
    marker = "__AIDEAL_SCAFFOLD_READY__"
    work = (cfg.root / ex.get("work_dir", ".aideal_exec")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="preflight-", dir=work) as folder:
        directory = Path(folder)
        test = directory / ex.get("test_filename", "ApiTest.scala")
        data, values, receipt = isolate_output_bindings(
            sample_data, directory, placeholders, ex.get("output_bindings"))
        # Automatic preambles require a model and belong to the next stage.
        preamble = (ex.get("preamble") or "").strip()
        if preamble.lower() == "auto":
            preamble = ""
        template = _bind_scaffold(rebind_output_text(scaffold, receipt), cfg.language,
                                  data, rebind_output_text(preamble, receipt))
        test.write_text(_fill_scaffold(template, f"print({marker!r})", region, values), encoding="utf-8")
        cmd = (command.replace("{test_file}", str(test)).replace("{scala_file}", str(test))
               .replace("{work}", folder).replace("{root}", str(cfg.root)))
        tokens = shlex.split(cmd)
        mode = "scaffold"
        if len(tokens) >= 3 and tokens[-1] == str(test) and tokens[-2].endswith(".py"):
            adapter = Path(tokens[-2])
            if not adapter.is_file():
                raise ValueError(f"Python adapter not found: {adapter}")
            # Use the wrapper's import directory without creating a fictitious
            # requested_target.json or passing a dummy program to its scorer.
            probe = (f"import runpy, sys\nsys.path.insert(0, {str(adapter.parent)!r})\n"
                     f"runpy.run_path({str(test)!r})\nprint({marker!r})")
            cmd = shlex.join(tokens[:-2] + ["-c", probe])
            mode = "adapter_imports"
        result = _run_setup_command(cmd, cwd=directory, guard_dir=work, env=dict(os.environ),
                                    timeout=int(ex.get("timeout_seconds") or 60))
        if result.returncode or marker not in result.stdout.splitlines():
            detail = result.stderr.strip().splitlines()[-1:] or ["setup marker not reached"]
            raise ValueError(f"Python scaffold probe failed (exit {result.returncode}): {detail[0][:400]}")
    return mode


def _check_api_access(cfg, ex, names, sample_data):
    """Check the fixed selection before generation, without looking at outcomes.

    The source defines visibility. A stricter study can also bind reviewed call
    routes and required input roles in the saved execution configuration.
    Missing evidence blocks the selection, never silently shrinks the score.
    """
    outside = set(names) - public_api_surface(cfg, override_filter="all")
    if outside:
        return ["No public API in the configured surface: " + ", ".join(sorted(outside)[:10])]
    if "api_eligibility" not in ex:
        return []
    reviews = ex["api_eligibility"]
    if not isinstance(reviews, dict):
        return ["execute.api_eligibility must map exact API IDs to reviews"]
    fixtures = fixture_input_paths(sample_data, ex.get("output_bindings"))
    issues = []
    for name in names:
        row = reviews.get(name)
        if not isinstance(row, dict):
            issues.append(f"{name}: missing eligibility review")
            continue
        evidence = row.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            issues.append(f"{name}: missing access or control evidence")
            continue
        if row.get("status") != "eligible":
            issues.append(f"{name}: ineligible for execution ({evidence})")
            continue
        if row.get("route") not in ("public_call", "public_constructor", "public_factory",
                                    "concrete_subtype", "enum_constant", "public_fixture"):
            issues.append(f"{name}: no reviewed public call route")
        roles = row.get("inputs")
        if not isinstance(roles, list) or not all(isinstance(r, str) and r.strip() for r in roles):
            issues.append(f"{name}: list the required input roles, or [] for no files")
            continue
        for role in roles:
            # Existing sample validation checks readability. A missing role,
            # a remote path or an output directory cannot serve as input proof.
            if fixtures.get(role) is None:
                issues.append(f"{name}: missing or unverified local input {role}")
    return issues


def prepare_environment(cfg, inventory, sample, seed, doc_source):
    """Check the selected workload without a model call or a program verdict.

    Both the offline preparation command and the real worker use this step.
    Keep the full manifest for provenance, even for a sampled run.
    """
    import subprocess

    ex = cfg.comprehension.get("execute", {}) if cfg.comprehension else {}
    runtime_profile = None
    if ex.get("runtime_profile"):
        # Optional repository operator support; ordinary standalone engine use
        # does not import workflow modules. Verify before spending model tokens.
        from workflow.runtime_profile import (load_runtime_profile, verify_runtime_profile,
                                              require_runtime_ready)
        runtime_profile = load_runtime_profile((cfg.root / ex["runtime_profile"]).resolve())
        verify_runtime_profile(runtime_profile, command=ex.get("command", ""))
        require_runtime_ready(runtime_profile)
    manifest_inventory_n = len(inventory)
    selected = _execution_targets(cfg, ex, inventory, sample, seed)
    if not selected:
        return _blocked_execution(doc_source, manifest_inventory_n, "blocked_inputs",
                                  "No targets remain after applying selection rules")
    try:
        scaffold_file, scaffold, cmd_template = _prepare_command(cfg, ex)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return _blocked_execution(doc_source, manifest_inventory_n, "blocked_setup", str(exc))
    try:
        sample_data, available_inputs, sample_data_warnings = _execute_sample_data(cfg, ex)
        if not sample_data_warnings:
            sample_data_warnings = _check_api_access(cfg, ex, [e.name for e in selected], sample_data)
    except (OSError, ImportError, ValueError) as exc:
        sample_data_warnings = [str(exc) or type(exc).__name__]
    if sample_data_warnings:
        return _blocked_execution(doc_source, manifest_inventory_n, "blocked_inputs",
                                  " | ".join(sample_data_warnings))
    try:
        issues = _check_python_requirements(cfg, ex, inventory=inventory, selected=selected)
    except (OSError, ImportError, ValueError) as exc:
        issues = [str(exc) or type(exc).__name__]
    if issues:
        return _blocked_execution(doc_source, manifest_inventory_n, "blocked_dependencies",
                                  " | ".join(issues))

    region = _scaffold_region(cfg, ex, scaffold)
    placeholders = _placeholders(cfg, ex)
    probe = jvm_probe = None
    try:
        if cfg.language.lower() == "python":
            probe = _probe_python_scaffold(cfg, ex, cmd_template, scaffold, region, sample_data, placeholders)
        elif cfg.language.lower() in {"java", "scala"}:
            jvm_probe = _probe_jvm_scaffold(cfg, ex, cmd_template, scaffold, region, sample_data, placeholders)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return _blocked_execution(doc_source, manifest_inventory_n, "blocked_setup", str(exc))

    return {"status": "ready", "runtime_profile": runtime_profile, "selected": selected,
            "region": region, "placeholders": placeholders, "python_probe": probe, "jvm_probe": jvm_probe,
            "scaffold_file": scaffold_file, "scaffold": scaffold, "command": cmd_template,
            "sample_data": sample_data, "available_inputs": available_inputs}


@exclusive_work_dir
def _comprehension_execute(cfg: AidealConfig, inventory, sample, seed, doc_source: str,
                           show_code: bool = False, class_context: bool = False,
                           max_fix_rounds: int | None = None,
                           resume: bool = False, timeout_s: int | None = None,
                           shared_doc: str | None = None,
                           doc_scope: str = "entry") -> dict:
    """Check setup, request one example per selected API and evaluate each attempt.

    A pass requires a successful exit and the configured markers. When correctness
    checking is enabled the program must also print a witness for this exact API.
    See native_check_passed for the rule shared with saved program replay.
    """
    import os
    import subprocess
    from pathlib import Path
    from .llm import invoke_text
    from .prompts import load as load_prompt

    from .llm import usage_snapshot, usage_delta
    import time as _time

    # Recheck Stage 2 inputs on the worker. Setup failures have no score.
    setup = prepare_environment(cfg, inventory, sample, seed, doc_source)
    if setup["status"] != "ready":
        return setup
    ex = cfg.comprehension["execute"]
    manifest_inventory_n = len(inventory)
    runtime_profile = setup["runtime_profile"]
    if runtime_profile is not None:
        from workflow.runtime_profile import verify_runtime_profile, require_runtime_ready
    scaffold_file, scaffold = setup["scaffold_file"], setup["scaffold"]
    sample_data, available_inputs = setup["sample_data"], setup["available_inputs"]
    cmd_template = setup["command"]

    # Stage 3. Generate the candidate only after setup passes. A bad path
    # introduced by a candidate remains part of its own execution history.
    region = setup["region"]
    _lang = cfg.language.lower()
    _is_py = _lang == "python"
    _is_java = _lang == "java"
    # A preamble can load typed inputs before the generated snippet runs.
    # The prompt lists recognized variables and path names, so it may hide
    # literal paths. Generated code can still misuse a path or invent one.
    preamble = _resolve_preamble(cfg, ex, sample_data)   # 'auto' -> LLM-generated, cached
    if preamble:
        if _is_py:
            preloaded = re.findall(
                r"^\s*(\w+)\s*(?::\s*\w+)?\s*=\s*(?:.*?#\s*type:\s*(.+))?",
                preamble, re.M)
        elif _is_java:
            preloaded = [(name, typ) for typ, name in re.findall(
                r"^\s*(?:final\s+)?([\w.$<>?, \[\]]+)\s+(\w+)\s*=", preamble, re.M)]
        else:
            preloaded = re.findall(r"val\s+(\w+)\s*:\s*([^=]+?)\s*=", preamble)
        preloaded = [(n, (t or "(see preamble)").strip()) for n, t in preloaded if n]
        if preloaded:
            available_inputs = (
                "Pre-loaded and already in scope — use these directly, do NOT re-load:\n"
                + "\n".join(f"- {n}: {t.strip()}" for n, t in preloaded)
                + "\n(raw input path strings also in scope if needed: "
                + ", ".join(sample_data) + ")"
                + preloaded_path_roles(sample_data, ex.get("output_bindings")))
    # legacy {{KEY}} placeholders still supported
    placeholders = setup["placeholders"]
    error_marker = ex.get("error_marker", "")
    # A native correctness witness must name this exact API on stdout.
    # This gate checks emitted evidence; it does not independently establish
    # that a model-written assertion is meaningful or its expectation is right.
    check_marker = ex.get("check_marker") or "__CHECK__"
    require_correctness = bool(ex.get("require_correctness", False))
    timeout = int(timeout_s or ex.get("timeout_seconds", 600) or 600)
    strip_snippet_imports = bool(ex.get("strip_snippet_imports", False))
    # Opt in for long schedules: preserve the failed unit, then stop on a
    # provider outage instead of sending the same failing request for every API.
    stop_on_provider_error = bool(ex.get("stop_on_provider_error", False))
    stopped_on_provider_error = False
    output_tail_chars = int(ex.get("output_tail_chars", 2000) or 2000)
    if max_fix_rounds is None:                                # CLI/bench override wins
        max_fix_rounds = int(ex.get("max_fix_rounds", 3) or 0)   # default 3 fixes (4 attempts)
    # stuck detector: N CONSECUTIVE identical errors -> stop this API's loop.
    # Evidence (g4 fix-all, gemini-2.5-pro, 2026-07-07): every fixable API
    # fixed within 12 rounds; unfixable ones repeated the SAME compile error
    # to the 100-round cap (addTile: 368K output tokens on one API). 0 disables.
    stuck_repeats = int(ex.get("stuck_repeats", 3) or 0)
    work_dir = (cfg.root / ex.get("work_dir", ".aideal_exec")).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    # A resume checkpoint is valid only for the exact experimental treatment.
    # Hash both the ordered denominator and the delivered document so A2 rows
    # can never leak into a repaired B2 run merely because both say "aideal".
    import hashlib as _hashlib
    import json as _json
    from .experiment_identity import digest_native, write_run_identity
    _manifest_payload = "\n".join(e.name for e in inventory).encode("utf-8")
    manifest_sha256 = _hashlib.sha256(_manifest_payload).hexdigest()
    _doc_payload = (shared_doc if shared_doc is not None else
                    "\n\0\n".join(f"{e.name}\n{e.body}" for e in inventory))
    doc_sha256 = _hashlib.sha256(_doc_payload.encode("utf-8")).hexdigest()
    fingerprint_components = _comprehension_fingerprint_components(
        cfg, ex=ex, doc_source=doc_source, doc_scope=doc_scope,
        max_fix_rounds=max_fix_rounds, manifest_sha256=manifest_sha256,
        document_sha256=doc_sha256, scaffold_file=scaffold_file,
        sample_data=sample_data, class_context=class_context, timeout=timeout)
    canonical_targets = _canonical_prompt_targets(cfg)
    if any(":" in entry.name for entry in inventory) and canonical_targets is None:
        raise ValueError("Qualified execution requires exact requested target metadata")
    if canonical_targets is not None:
        fingerprint_components["canonical_requested_targets"] = {
            "protocol_version": 1, "targets_sha256": digest_native(canonical_targets),
            "targets_count": len(canonical_targets),
        }
        missing = sorted({entry.name for entry in inventory} - set(canonical_targets))
        if missing:
            raise ValueError("Requested APIs lack a canonical target declaration: " + repr(missing))
    native_contract = execution_contract(cfg.language)
    fingerprint_components["native_execution_contract"] = native_contract
    experiment_fingerprint = digest_native(fingerprint_components)

    # Crash-proof progress: one JSONL row per finished API, flushed as it
    # completes. A killed/crashed full run loses NOTHING: rerun with --resume
    # and already-finished APIs are skipped and pre-filled into the results
    # (the 2026-07-01 all-API run died ~120/218 in and lost every result).
    # Without --resume the checkpoint restarts with the run.
    ckpt = work_dir / "comprehension_progress.jsonl"
    from .checkpoint_compatibility import load_compatibility
    write_run_identity(work_dir / "run_identity.json", fingerprint_components)
    reuse = load_compatibility(ckpt, fingerprint_components) if resume else {}
    legacy_fingerprint = reuse.get("legacy_fingerprint")
    done_rows: dict[str, dict] = {}
    if resume and ckpt.exists():
        for line in ckpt.read_text(encoding="utf-8").splitlines():
            try:
                row = _json.loads(line)
                # Provider/network failures are transient evidence, not a
                # completed API. An overnight restart must retry them instead
                # of silently preserving a quota outage in the final table.
                if (_checkpoint_row_reusable(row, experiment_fingerprint)
                        or (legacy_fingerprint and
                            _checkpoint_row_reusable(row, legacy_fingerprint))):
                    # Native current evidence takes precedence over legacy
                    # rows even when both versions append to the same journal.
                    previous = done_rows.get(row["name"], {})
                    if (previous.get("experiment_fingerprint") == experiment_fingerprint
                            and row.get("experiment_fingerprint") != experiment_fingerprint):
                        continue
                    done_rows[row["name"]] = row
            except Exception:
                continue
    elif ckpt.exists():
        try:
            ckpt.unlink()
        except OSError:          # e.g. cross-mount permission mismatch —
            try:                 # truncating is just as good as deleting
                ckpt.write_text("")
            except OSError:
                pass             # worst case: stale rows only matter under --resume

    inventory = setup["selected"]
    import sys as _count_sys
    _count_sys.stderr.write(
        f"[comprehension] APIs to execute: {len(inventory)} of "
        f"{manifest_inventory_n} (doc_source={doc_source}, doc_scope={doc_scope})\n"
    )
    _count_sys.stderr.flush()

    io_hints_text = _resolve_io_hints(cfg, ex, sample_data)   # 'auto' -> LLM-generated, cached

    # Build the Ivy --packages / --repositories flags from list config so the
    # generic spark-submit command can live in the scala-spark adapter and a
    # project only supplies its `packages:`/`repositories:` lists (empty -> the
    # flag disappears entirely).
    pkgs = ex.get("packages") or []
    repos = ex.get("repositories") or []
    packages_flag = ("--packages " + ",".join(pkgs)) if pkgs else ""
    repositories_flag = ("--repositories " + ",".join(repos)) if repos else ""

    log = ErrorLog(cfg.error_log)
    run_id = new_run_id()
    task = f"comprehension_exec_{doc_source}"
    per_api: dict[str, object] = {}
    passed_n = 0
    infra_n = 0            # runs that failed only on a missing dependency (infra);
                           # excluded from the doc-quality denominator in the result
    # receiver typing: the flat doc renders `value.method`; hand the snippet-writer
    # the DEFINING type per function so it calls the method on the right receiver.
    owner_map = _owner_map(cfg)
    # INDEX-FIRST: build the catalogue model once; prefix each body with its class
    # header (receiver + a verified sibling's proven call pattern). Off -> bare body.
    from .readme_agent import _class_context_body
    if shared_doc is not None:
        # FULL-DOCUMENT mode (2x2 experiment): every audience attempt receives
        # the ENTIRE selected documentation; only the target line differs.
        # No truncation — exposure is total and identical across the manifest.
        import sys as _s
        _s.stderr.write(f"[full-doc] audience context = {len(shared_doc):,} chars "
                        f"per API x {len(inventory)} APIs "
                        f"(~{len(shared_doc) // 4:,} tokens/call)\n")
        body_for = (lambda e: shared_doc
                    + f"\n\n===== TARGET =====\nWrite a snippet that calls `{e.name}`.")
        ctx = None
    else:
        ctx = _build_catalogue_context(cfg) if class_context else None
        body_for = (lambda e: _class_context_body(e, *ctx)) if ctx else (lambda e: e.body)
    # source attribution: which codebase definition each tested name targets
    # (canonical site = same election as `aideal dedup`), plus a basename→path
    # index so runtime stack frames can be mapped back to repo source lines.
    from .readme_agent import _subsume_overloads, _dedup_deprioritize
    import glob as _globmod
    _pub_details = [d for d in public_api_details(cfg) if (d["visibility"] == "public" or d.get("public_exposure_established"))]
    _by_name_det: dict[str, list] = {}
    for _d in _pub_details:
        _by_name_det.setdefault(target_key(_d), []).append(_d)
    _depri = _dedup_deprioritize(cfg)
    site_of: dict[str, dict] = {}
    for _n, _recs in _by_name_det.items():
        _mx, _ = _subsume_overloads(_recs, _depri)
        site_of[_n] = {"source": f"{_mx[0]['file']}:{_mx[0]['line']}",
                       "other_sites": len(_recs) - 1}
    file_index: dict[str, str] = {}
    for _g in list(cfg.source_globs) + [g.replace(".scala", ".java")
                                        for g in cfg.source_globs]:
        for _p in _globmod.glob(str(cfg.root / _g), recursive=True):
            file_index.setdefault(os.path.basename(_p),
                                  str(Path(_p).relative_to(cfg.root)))

    # micro-benchmark accounting (per API and per run): wall time + provider-
    # reported tokens + which model wrote/fixed. `fixer` role (fallback:
    # audience) handles attempts >0 — map `roles: fixer` (or CLI --role
    # fixer=google:gemini-2.5-pro) to benchmark a different fixer model.
    metrics: dict[str, dict] = {}
    run_t0 = _time.time()
    run_u0 = usage_snapshot()
    writer_spec = cfg.model_for_role("audience")
    fixer_spec = cfg.model_for_role("fixer")
    for entry in inventory:
        if entry.name in done_rows:      # --resume: finished in a previous run
            row = done_rows[entry.name]
            metrics[entry.name] = {k: row.get(k) for k in (
                "status", "attempts", "pass_round", "wall_s", "llm_calls",
                "input_tokens", "output_tokens", "by_model", "error_category",
                "error", "locus", "doc_chars", "document_sha256", "source",
                "source_other_sites", "codebase_frames", "rendered_prompt_sha256",
                "attempt_evidence")}
            metrics[entry.name]["evidence_fingerprint"] = row.get("experiment_fingerprint")
            per_api[entry.name] = row.get("execution_evidence") or f"resumed: {row.get('status')}"
            if row.get("status") == "pass":
                passed_n += 1
            if row.get("error_category") == "infra":
                infra_n += 1
            continue
        api_t0 = _time.time()
        api_u0 = usage_snapshot()
        work_api = work_dir / f"run_{api_storage_key(entry.name)}"
        work_api.mkdir(parents=True, exist_ok=True)
        # Initialize the evidence path even if the provider never returns code.
        scala_file = work_api / str(ex.get("test_filename", "ApiTest.scala"))

        ran = False
        last = {}
        last_run = {"stdout": "", "stderr": "", "exit_code": None}
        rounds_trace: list[dict] = []
        trial_failures = []
        prompt_hashes = []
        attempt_evidence = []
        prev_sig, same_sig = None, 0   # stuck detector state (per API)
        import sys as _sys
        receiver = _receiver_hint(entry.name, owner_map)
        requested_target = (canonical_targets or {}).get(entry.name)
        if ":" in entry.name:
            if requested_target is None:
                raise ValueError(f"Qualified target metadata missing: {entry.name}")
            # Adapters must not infer an API from a filesystem slug. This exact
            # identity is already included in the immutable run fingerprint.
            (work_api / "requested_target.json").write_text(_json.dumps(
                requested_target, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        for attempt in range(1 + max_fix_rounds):
            # Only this program's earlier attempts may guide its repairs.
            # The project log also contains other trials and interrupted runs.
            known = ErrorLog.format_failures(entry.name, trial_failures[-4:])
            # Keep each delivered request and answer, including failed provider
            # calls. Continue numbering on resume so earlier evidence is immutable.
            previous_attempts = [int(p.name[8:]) for p in work_api.glob("attempt_*")
                                 if p.is_dir() and p.name[8:].isdigit()]
            evidence_number = max(previous_attempts, default=0) + 1
            evidence_dir = work_api / f"attempt_{evidence_number:04d}"
            evidence_dir.mkdir()
            # Native adapters resolve the frozen target relative to {work}.
            # Since {work} is now per attempt, keep the exact target beside the
            # program as well as in the API-level provenance directory.
            if requested_target is not None:
                (evidence_dir / "requested_target.json").write_text(_json.dumps(
                    requested_target, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            (evidence_dir / "classes").mkdir()
            # Every API and repair attempt owns a fresh directory. A snippet
            # cannot turn another task's output filename into a directory.
            attempt_data, attempt_placeholders, output_receipt = isolate_output_bindings(
                sample_data, evidence_dir, placeholders, ex.get("output_bindings"))
            attempt_inputs = rebind_output_text(available_inputs, output_receipt)
            # State the representation as well as the destination. JVM local
            # filesystem constructors and URI-aware APIs accept different inputs.
            # This shared instruction is independent of the documentation arm.
            if str(attempt_data['output_dir']).startswith('file://'):
                output_format = (
                    "a file URI, not a filesystem path. For local filesystem APIs, "
                    "convert it with the language's URI/path utilities; URI-aware "
                    "APIs may use it directly")
            else:
                output_format = "a local filesystem path"
            attempt_inputs += (
                f"\nWritable output_dir is {output_format}. "
                "It identifies a directory unique to this attempt; "
                "keep generated files beneath it.")
            scala_file = evidence_dir / str(ex.get("test_filename", "ApiTest.scala"))
            cmd = (cmd_template.replace("{scala_file}", str(scala_file))
                   .replace("{test_file}", str(scala_file))
                   .replace("{root}", str(cfg.root))
                   .replace("{work}", str(evidence_dir))
                   .replace("{packages}", packages_flag)
                   .replace("{repositories}", repositories_flag))
            child_env = assertion_environment(os.environ, cfg.language, cmd)
            (evidence_dir / "execution_contract.json").write_text(_json.dumps({
                **native_contract, **output_receipt, "sample_data": attempt_data,
                "cwd": str(evidence_dir),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            attempt_evidence.append(str(evidence_dir))
            selected_model = writer_spec if attempt == 0 else fixer_spec
            if runtime_profile is not None:
                verify_runtime_profile(runtime_profile, command=cmd)
                require_runtime_ready(runtime_profile)
            provider_t0 = _time.time()
            provider_u0 = usage_snapshot()
            try:
                delivered_prompt = load_prompt(cfg, "aideal/comprehension_write_exec",
                                 api_body=body_for(entry), api_name=entry.name,
                                 available_inputs=attempt_inputs,
                                 receiver=receiver or "(receiver type not resolved)",
                                 known_failures=known or "(none yet)",
                                 execution_context=_requested_target_context(
                                     rebind_output_text(ex.get("execution_context", ""), output_receipt), requested_target),
                                 exec_hints=ex.get("exec_hints", ""),
                                 io_hints=rebind_output_text(io_hints_text, output_receipt))
                prompt_hashes.append(_hashlib.sha256(_json.dumps(delivered_prompt).encode()).hexdigest())
                # Store only the selected model and rendered messages, never
                # model configuration objects, credentials, or environment values.
                (evidence_dir / "request.json").write_text(_json.dumps({
                    "api": entry.name, "round": attempt, "run_id": run_id,
                    "attempt_number": evidence_number,
                    "execution_contract": native_contract,
                    "provider": selected_model.provider, "model": selected_model.model,
                    **({"max_output_tokens": selected_model.max_output_tokens}
                       if selected_model.max_output_tokens is not None else {}),
                    "system": delivered_prompt[0], "user": delivered_prompt[1],
                    **({"requested_target_declaration": requested_target}
                       if requested_target is not None else {}),
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                raw_response = invoke_text(selected_model, *delivered_prompt)
                (evidence_dir / "response.txt").write_text(raw_response, encoding="utf-8")
                (evidence_dir / "provider.json").write_text(_json.dumps({
                    "status": "returned", "wall_s": _time.time() - provider_t0,
                    "usage": usage_delta(provider_u0),
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                snippet = _strip_fences(raw_response, strip_imports=strip_snippet_imports)
            except Exception as llm_exc:
                # Preserve the failed unit before optionally stopping the outer
                # schedule. The default still continues to the next API.
                from .llm import ProviderOutputError
                provider_response = None
                cat = "llm-error"
                if isinstance(llm_exc, ProviderOutputError):
                    cat = llm_exc.category
                    provider_response = llm_exc.provider_evidence
                    (evidence_dir / "response.txt").write_text(
                        llm_exc.response_text, encoding="utf-8")
                msg = f"{type(llm_exc).__name__}: {llm_exc}"
                (evidence_dir / "provider.json").write_text(_json.dumps({
                    "status": "error", "error": msg, "category": cat,
                    **({"provider_response": provider_response}
                       if provider_response is not None else {}),
                    "wall_s": _time.time() - provider_t0,
                    "usage": usage_delta(provider_u0),
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                last = {"cat": cat, "msg": msg, "locus": "", "code": ""}
                rounds_trace.append({"round": attempt, "status": "fail",
                                     "category": cat, "error": msg[:160]})
                _sys.stderr.write(f"  [{entry.name}] round {attempt}: FAIL [{cat}] {msg[:90]}\n")
                _sys.stderr.flush()
                log.append(run_id=run_id, step="readme-exec-test", language=cfg.language,
                           task=task, status="fail", function=entry.name,
                           error_category=cat, error=msg[:500], round=attempt)
                break
            attempt_scaffold = _bind_scaffold(
                rebind_output_text(scaffold, output_receipt), cfg.language, attempt_data,
                rebind_output_text(preamble, output_receipt))
            scala = _fill_scaffold(attempt_scaffold, snippet, region, attempt_placeholders)
            if _is_py:
                from .evaluation_scope import bind_python_scaffold_inputs
                scala = bind_python_scaffold_inputs(scala, attempt_scaffold, region)
            scala_file.write_text(scala, encoding="utf-8")
            if runtime_profile is not None:
                verify_runtime_profile(runtime_profile, command=cmd)
            execution_t0 = _time.time()
            # A valid fixture may still be replaced by a model-chosen path.
            # Count that response as a failed attempt and allow the normal repair
            # budget. Never execute, silently patch or credit the invalid program.
            violation = input_path_issue(snippet, output_receipt['input_bindings']) if _is_py else ''
            try:
                if violation:
                    out, err_out, rc, output_decoding = "", "", None, None
                else:
                    from .execution import run_command
                    proc = run_command(cmd, cwd=evidence_dir, timeout=timeout,
                                       env=child_env, guard_dir=work_dir)
                    out, err_out, rc = proc.stdout, proc.stderr, proc.returncode
                    output_decoding = getattr(proc, "output_decoding", None)
            except subprocess.TimeoutExpired as e:
                # TimeoutExpired carries the captured streams as BYTES even with
                # text=True — concatenating raw killed the 2026-07-01 full run
                # ("can't concat str to bytes" at plotImage, ~120 APIs in).
                def _txt(b):
                    return b.decode("utf-8", "backslashreplace") if isinstance(b, (bytes, bytearray)) else (b or "")
                out, err_out, rc = _txt(e.stdout), _txt(e.stderr) + "\n[timeout]", 124
                output_decoding = getattr(e, "output_decoding", None)
            finally:
                if runtime_profile is not None:
                    verify_runtime_profile(runtime_profile, command=cmd)
            last_run = {"stdout": out or "", "stderr": err_out or "", "exit_code": rc}
            (evidence_dir / "stdout.txt").write_text(last_run["stdout"], encoding="utf-8")
            (evidence_dir / "stderr.txt").write_text(last_run["stderr"], encoding="utf-8")
            (evidence_dir / "execution.json").write_text(_json.dumps({
                "command": cmd, "cwd": str(evidence_dir), "timeout_s": timeout,
                "launched": not violation, "input_contract_error": violation or None,
                "execution_contract": native_contract, "output_root": output_receipt["output_root"],
                "exit_code": rc, "wall_s": _time.time() - execution_t0,
                "stdout_file": "stdout.txt", "stderr_file": "stderr.txt",
                "output_decoding": output_decoding,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            merged = (out or "") + "\n" + (err_out or "")
            ran = native_check_passed(out, err_out, rc, entry.name, ex)
            if ran:
                rounds_trace.append({"round": attempt, "status": "pass"})
                _sys.stderr.write(f"  [{entry.name}] round {attempt}: PASS\n"); _sys.stderr.flush()
                # record the PASSING snippet: a compiled-and-ran example is the
                # strongest grounding -> `aideal augment` folds it into the entry.
                log.append(run_id=run_id, step="readme-exec-test", language=cfg.language,
                           task=task, status="pass", function=entry.name,
                           code=snippet.strip()[:1500], round=attempt)
                # if this took a retry, also log the fix (error -> working code)
                if attempt > 0 and last:
                    log.append(run_id=run_id, step="readme-exec-test", language=cfg.language,
                               task=task, status="fixed", function=entry.name,
                               error_category=last.get("cat", ""), error=last.get("msg", ""),
                               root_cause=last.get("locus", ""), code=last.get("code", ""),
                               suggested_fix_code=snippet.strip()[:1000], round=attempt)
                break
            if violation:
                cat, msg, locus, fix_hint = 'input-contract', violation, '', ''
            else:
                from .fix_guide import classify as _classify_fix
                cat, msg, locus = _classify_error(merged, rc, error_marker, language=cfg.language)
                _, fix_hint = _classify_fix(merged)
            # A successful process can still report that verification was skipped.
            # Give the next repair a concrete reason, without suggesting an answer.
            if require_correctness and rc == 0 and not (error_marker and error_marker in merged):
                issue = native_witness_issue(out, entry.name, check_marker)
                if issue:
                    cat, msg, locus, fix_hint = "no-correctness-check", issue, "", issue
            # Keep the failed program and original error. Give both the single-round
            # export and the built-in repair loop the same file-specific guidance.
            input_hint = ''
            if rc and _lang in ("java", "scala") and "FileNotFoundException:" in merged:
                from .doc_check_errors import _jvm_path_hint
                input_hint = _jvm_path_hint(snippet, merged, output_receipt['input_bindings'],
                                            attempt_data.get("output_dir", ""), preamble or "")
                if input_hint:
                    fix_hint = input_hint
            feedback = f"{input_hint} {msg}" if input_hint else msg
            frames = _codebase_frames(merged, file_index)
            last = {"cat": cat, "msg": feedback, "locus": locus,
                    "code": snippet.strip()[:1000], "frames": frames}
            rounds_trace.append({"round": attempt, "status": "fail", "category": cat,
                                 "error": msg[:160],
                                 **({"codebase_frames": frames} if frames else {})})
            _sys.stderr.write(f"  [{entry.name}] round {attempt}: FAIL [{cat}] {msg[:90]}\n"); _sys.stderr.flush()
            failure = log.append(
                run_id=run_id, step="readme-exec-test", language=cfg.language,
                task=task, status="fail", function=entry.name,
                error_category=cat, error=msg, root_cause=locus,
                code=snippet.strip()[:1000], suggested_fix_code=fix_hint, round=attempt)
            trial_failures.append(failure)
            # infra (missing jar) won't be fixed by rewriting the snippet — stop
            # retrying and don't spam the log with identical dependency failures.
            if cat == "infra":
                break
            sig = (cat, (msg or "")[:120])
            same_sig = same_sig + 1 if sig == prev_sig else 1
            prev_sig = sig
            if stuck_repeats and same_sig >= stuck_repeats:
                rounds_trace.append({"round": attempt, "status": "stuck-stop",
                                     "note": f"same error {same_sig}x consecutively"})
                _sys.stderr.write(f"  [{entry.name}] STUCK: same error {same_sig}x — "
                                  f"stopping fix loop\n"); _sys.stderr.flush()
                break
        if ran:
            passed_n += 1
            status = "pass" if not last else "pass (after fix)"
            per_api[entry.name] = (
                {"status": status, "rounds": rounds_trace, "code": snippet.strip(),
                 "scala_file": str(scala_file), "exit_code": last_run["exit_code"],
                 "stdout_tail": last_run["stdout"][-output_tail_chars:],
                 "stderr_tail": last_run["stderr"][-output_tail_chars:]}
                if show_code else
                ({"status": status, "rounds": rounds_trace} if len(rounds_trace) > 1 else status)
            )
        else:
            status = f"fail [{last.get('cat','?')}]: {last.get('msg','')[:140]}"
            if last.get("cat") == "infra":
                infra_n += 1
            per_api[entry.name] = (
                {"status": "fail", "rounds": rounds_trace, "error_category": last.get("cat", ""),
                 "error": last.get("msg", ""), "code": last.get("code", ""),
                 "scala_file": str(scala_file), "exit_code": last_run["exit_code"],
                 "stdout_tail": last_run["stdout"][-output_tail_chars:],
                 "stderr_tail": last_run["stderr"][-output_tail_chars:]}
                if show_code else
                ({"status": status, "rounds": rounds_trace} if len(rounds_trace) > 1 else status)
            )
        u = usage_delta(api_u0)
        metrics[entry.name] = {
            "status": "pass" if ran else "fail",
            "attempts": len(rounds_trace),
            "rendered_prompt_sha256": prompt_hashes,
            "attempt_evidence": attempt_evidence,
            "pass_round": next((r["round"] for r in rounds_trace
                                if r["status"] == "pass"), None),
            "wall_s": round(_time.time() - api_t0, 1),
            "llm_calls": u["calls"],
            "input_tokens": u["input_tokens"],
            "output_tokens": u["output_tokens"],
            "by_model": u["by_model"],
            "error_category": None if ran else last.get("cat", ""),
            "error": None if ran else last.get("msg", ""),
            "locus": None if ran else last.get("locus", ""),
            "doc_chars": len(shared_doc if shared_doc is not None else entry.body),
            "document_sha256": _hashlib.sha256(
                (shared_doc if shared_doc is not None else entry.body).encode("utf-8")
            ).hexdigest(),
            # which RDPro definition this API targets (canonical file:line,
            # same election as `aideal dedup`) …
            "source": site_of.get(entry.name, {}).get("source"),
            "source_other_sites": site_of.get(entry.name, {}).get("other_sites"),
            # … and which codebase lines the run actually REACHED (JVM stack
            # frames from the last failing round; empty for compile failures
            # — those never enter rdpro code; None for passes — no trace).
            "codebase_frames": (last.get("frames") or None) if not ran else None,
        }
        with ckpt.open("a", encoding="utf-8") as _ck:   # flush per API — crash-safe
            _ck.write(_json.dumps({"name": entry.name, "doc_source": doc_source,
                                   "experiment_fingerprint": experiment_fingerprint,
                                   "execution_evidence": per_api[entry.name],
                                   **metrics[entry.name]}, ensure_ascii=False) + "\n")
        if stop_on_provider_error and (last.get("cat") == "llm-error"
                                      or last.get("cat", "").startswith("provider-")):
            stopped_on_provider_error = True
            _sys.stderr.write("[comprehension] Provider error saved; stopping the remaining API schedule.\n")
            _sys.stderr.flush()
            break
    n = len(inventory)
    attempted_n = len(metrics)
    # Doc-quality denominator excludes infra-only failures (missing-dependency runs
    # are environment noise, not documentation failures — see _classify_error). The
    # raw pass/n is kept as `score_with_infra` for transparency.
    scored_n = n - infra_n
    # Report all three denominators explicitly (no ambiguity):
    #   raw_surface       = every visible public def (regex surface)
    #   intended_surface  = surface_filter set (what gets documented)
    #   executed          = the runnable subset actually compiled/run here
    raw = public_api_surface(cfg, override_filter="all")
    intended = public_api_surface(cfg)
    covered = set(metrics)
    return {
        "check": "comprehension",
        "mode": "execute",
        "doc_source": doc_source,
        "run": {   # micro-benchmark header: everything a condition needs to be comparable
            "run_id": run_id,
            "api_count": n,
            "selected_api_count": n,
            "attempted_api_count": attempted_n,
            "remaining_api_count": n - attempted_n,
            "complete": attempted_n == n and not stopped_on_provider_error,
            "stopped_on_provider_error": stopped_on_provider_error,
            "manifest_api_count": manifest_inventory_n,
            "models": {"audience": f"{writer_spec.provider}:{writer_spec.model}",
                       "fixer": f"{fixer_spec.provider}:{fixer_spec.model}"},
            "max_fix_rounds": max_fix_rounds,
            "class_context": bool(class_context),
            "timeout_s": timeout,
            "wall_s": round(_time.time() - run_t0, 1),
            "usage": usage_delta(run_u0),
            "checkpoint": str(ckpt),
            "resumed_apis": len([k for k in done_rows if k in metrics]),
            "manifest_sha256": manifest_sha256,
            "document_sha256": doc_sha256,
            "experiment_fingerprint": experiment_fingerprint,
            "fingerprint_components": fingerprint_components,
            "checkpoint_reuse": reuse,
            "execution_contract": native_contract,
            "doc_scope": doc_scope,
        },
        # Retain the historical selected-API denominator. An interrupted score
        # is only a lower bound; callers must check run.complete before reporting
        # a final evaluation result. Unattempted APIs have no fabricated metrics.
        "score_scope": "selected_apis_incomplete" if stopped_on_provider_error else "selected_apis",
        "passed": bool(scored_n) and passed_n == scored_n,
        "score": round(passed_n / scored_n, 3) if scored_n else 0.0,
        "score_with_infra": round(passed_n / n, 3) if n else 0.0,
        "infra_excluded": infra_n,
        "coverage": {
            "raw_surface": len(raw),
            "intended_surface": len(intended),
            "surface_filter": cfg.surface_filter,
            "selected": n,
            "executed": attempted_n,
            "scored": scored_n,
            "infra_excluded": infra_n,
            "untested_intended": sorted(intended - covered)[:20],
        },
        # Retained for compatibility. Invalid local inputs now block the run.
        "sample_data_warnings": [],
        "metrics": metrics,   # per-API: status, attempts, pass_round, wall_s, tokens, by_model
        "details": per_api,
    }

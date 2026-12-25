"""Use the previous study's pinned renderer and checker in a new trial directory.

Only configuration and API documentation are loaded from the previous study.
A model never sees test-bank answers, earlier evaluation trials or lab paths.
"""

import importlib.util
import json
import os
import re
import sys
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

import grounding
import meter
from meter import digest, read, require, save
from runtime_layout import directory
from worker_cache import WorkerCache

ROOT = Path(__file__).resolve().parent
HEAD = re.compile(r"^## API Test: `([^`\n]+)`[ \t]*$", re.M)
SKIP = re.compile(
    r"(?:^|[\s(])(?:status\s*[:=]\s*)?(?:skip(?:ped|ping)?|unverifiable|unverified"
    r"|not[ _-]+(?:verified|verifiable|tested|executed|run))(?=$|[\s_):;,.!-])"
    r"|(?<![A-Za-z0-9])(?:"
    r"(?:dependency|package|module|library|import|fixture|infrastructure)[ _-]*"
    r"(?:missing|unavailable|not[ _-]*installed)"
    r"|(?:missing|unavailable)[ _-]*(?:dependency|package|module|library|fixture)"
    r"|insufficient[ _-]+(?:fixtures?|data|contract)"
    r"|binary[ _-]+not[ _-]+found"
    r"|dependency[ _-]+error(?=[=: ]+true))"
    r"(?![A-Za-z0-9]|\s*[:=]\s*(?:false|0)\b)"
    r"|^(?:status[ :=]+)?failed(?:[ _:.-]|$)"
    r"|(?:^|_)or_unverifiable(?:$|[:_\s])",
    re.I,
)


def adapter():
    path = directory("baseline") / "r0.py"
    require(
        digest(path.read_bytes())
        == "182df6a2730310c8a97e9583a90eb843dd64e3ed5120110500dbf2d219620da3",
        "Pinned native renderer changed",
    )
    spec = importlib.util.spec_from_file_location("native_template", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sections(text):
    headings = list(HEAD.finditer(text))
    entries = {
        h[1]: text[h.start() : headings[i + 1].start() if i + 1 < len(headings) else None]
        for i, h in enumerate(headings)
    }
    require(entries and len(headings) == len(entries), "Missing or duplicate D1 entry")
    return text[: headings[0].start()], entries


def key(api):
    return digest(api.encode())[:20]


def immutable(path, data):
    if path.is_file():
        require(read(path) == data, "Receipt changed: " + str(path))
    else:
        save(path, data)


def public(text):
    """Keep logical variable names and basenames, never send machine-specific paths."""
    text = re.sub(
        r"(?:file:/*|/)(?:home|Users|private|tmp|var|mnt)/[^\s\x60\"\'();,<>]+",
        lambda m: "<local>/" + m[0].split("/")[-1],
        text,
    )
    require(
        not re.search(
            r"(?:GEMINI_API_KEY|GOOGLE_API_KEY|/home/|/Users/|BEGIN PRIVATE KEY|oracle\.json|checker\.json)",
            text,
        ),
        "Private material in prompt",
    )
    return text


def setup(bank):
    require(bank in meter.BANKS and ROOT == directory("release"), "Unknown study")
    require(
        not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")),
        "Keep provider environment isolated",
    )
    root = ROOT / bank
    ids = read(root / "eligible.json")
    old = adapter()
    count, fingerprint, *_ = old.BANKS[bank]
    require(
        len(set(ids)) == len(ids) == count
        and digest("\n".join(sorted(ids)).encode()) == fingerprint,
        "Eligible API list changed",
    )
    # Template mode loads D1, never a prior D2 entry, program or outcome.
    env = old.prepare(bank, root, True)
    _, _, cfg, launch, _, _, _ = env
    raw = Path(launch["document"]["path"]).read_bytes()
    require(digest(raw) == launch["document"]["sha256"], "D1 changed")
    header, entries = sections(raw.decode())
    require(set(ids) <= set(entries), "Missing D1 entries")
    # One setup per worker. D1 and D2 share the source inventory only.
    env[0].revision_cache = WorkerCache(cfg)
    if (ROOT / "release.json").is_file():
        # Resume also needs a live runtime check. Never replace frozen receipts.
        from controls import run_controls, validate_controls

        validate_controls(bank, ids)
        run_controls(bank, env, ids)
    return env, ids, raw, header, entries


class Preview(BaseException):
    pass


def native_attempt(env, bank, api, root, invoke):
    """One program, one private execution directory. Actual charges live in meter/."""
    engine, ctl, cfg, launch, _, _, routes = env
    import aideal.execution as execution
    import aideal.llm as llm

    current = deepcopy(cfg)
    current.error_log = root / "error_log.jsonl"
    current.raw["files"]["error_log"] = str(current.error_log)
    ex = current.comprehension["execute"]
    ex.update(
        work_dir=str(root / "execution"),
        output_dir=str(root / "output"),
        study_repair_protocol={"logical_round": 0, "policy": "separate-development-v1"},
    )
    current.raw["comprehension"] = current.comprehension
    root.mkdir(parents=True, exist_ok=True)
    manifest = root / "api_manifest.json"
    ctl.frozen_json(engine, manifest, [api])
    route = ctl.receiver_route_context(api, routes) if api in routes else nullcontext()
    provider = llm.invoke_text
    run = execution.run_command
    requests = []

    def dispatch(model, system, user):
        require(
            not requests and model.model == meter.MODEL and model.provider == "google",
            "Wrong model or extra call",
        )
        requests.append(api)
        return invoke(public(system), public(user))

    def isolated_execution(command, **kw):
        import isolated

        attempt = Path(kw["cwd"])
        require(attempt.resolve().is_relative_to(root.resolve()), "Attempt outside study")
        wrapped = isolated.wrap(bank, command, attempt, attempt / "output", ex)
        (root / "isolated-command.txt").write_text(wrapped)
        return run(wrapped, **kw)

    llm.invoke_text = dispatch
    execution.run_command = isolated_execution
    try:
        with (
            engine.revision_cache.use(current, launch["document"]),
            ctl.prompt_context("", ""),
            route,
            (root / "console.log").open("a") as log,
            redirect_stdout(log),
            redirect_stderr(log),
        ):
            result = engine.comprehension_check(
                current,
                doc_source="aideal",
                api=api,
                execute=True,
                show_code=True,
                class_context=False,
                max_fix_rounds=0,
                resume=False,
                doc_scope="relevant",
                sample=None,
                manifest=str(manifest),
            )
    finally:
        llm.invoke_text = provider
        execution.run_command = run
    require(
        requests == [api] and list(result.get("metrics", {})) == [api],
        "Incomplete execution: " + str(root),
    )
    metric = result["metrics"][api]
    save(root / "result.json", result)
    require(len(metric["attempt_evidence"]) == 1, "Unexpected attempt count")
    loc = Path(metric["attempt_evidence"][0])
    require(loc.resolve().is_relative_to(root.resolve()), "Escaped evidence directory")
    check = read(loc / "execution.json") if (loc / "execution.json").exists() else {}
    out = (loc / "stdout.txt").read_text(errors="replace") if (loc / "stdout.txt").is_file() else ""
    err = (loc / "stderr.txt").read_text(errors="replace") if (loc / "stderr.txt").is_file() else ""
    require(
        (root / "isolated-command.txt").exists() or check.get("input_contract_error"),
        "Missing isolated execution: " + str(root),
    )
    require(
        "bwrap:" not in err and "prlimit:" not in err and check.get("exit_code") not in (126, 127),
        "Runner failure: " + str(root),
    )
    marker = "__CHECK__ " + api + " "
    witness = next(
        (
            line[len(marker) :].strip()
            for line in out.splitlines()
            if line.startswith(marker)
            and line[len(marker) :].strip()
            and not SKIP.search(line[len(marker) :].strip())
        ),
        None,
    )
    passed = metric["status"] == "pass" and check.get("exit_code") == 0 and bool(witness)
    problem = (
        metric.get("error")
        or check.get("input_contract_error")
        or "Missing a verifiable target-specific check"
    )
    return dict(
        passed=passed,
        witness=witness,
        category=("pass" if passed else metric.get("error_category") or "missing_check"),
        diagnostic="" if passed else public(str(problem)[:1700]),
        path=str(loc.relative_to(ROOT)),
        status=metric["status"],
        rc=check.get("exit_code"),
    )


def prepare(bank):
    env, ids, raw, _, entries = setup(bank)
    root = ROOT / bank
    document = root / "D1.md"
    if not document.exists():
        document.write_bytes(raw)
    require(document.read_bytes() == raw, "Frozen D1 does not match original launch")
    base = directory("grounding") / bank
    inventory = []
    for api in ids:
        ref = grounding.reference(base, api, entries[api])
        public(entries[api])
        if ref:
            public(ref["excerpt"])
        inventory.append(
            dict(
                api=api,
                key=key(api),
                entry=digest(entries[api].encode()),
                reference=digest(json.dumps(ref, sort_keys=True).encode()) if ref else None,
            )
        )
    require(len(set(x["key"] for x in inventory)) == len(ids), "Collision")
    save(root / "inventory.json", inventory)

    def capture(system, user):
        save(root / "preview.json", dict(system=system, user=user))
        raise Preview

    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=root) as tmp:
        try:
            native_attempt(env, bank, ids[0], Path(tmp), capture)
        except Preview:
            pass
        else:
            raise RuntimeError("No prompt preview")
    print(
        bank,
        len(ids),
        sum(bool(x["reference"]) for x in inventory),
        "sources, no model calls",
        flush=True,
    )


if __name__ == "__main__":
    os.umask(0o077)
    prepare(sys.argv[1])

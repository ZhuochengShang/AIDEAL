"""One shared $30 meter for development and the fresh, paired R0 evaluation.

The earlier study supplies only its pinned scheduler and provider adapter.
The new study owns every ticket, slot receipt, prompt, response and STOP file.
One unit is $0.00000025. Output usage includes thinking tokens.
"""

import contextlib
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

from runtime_layout import directory

HERE = Path(__file__).resolve().parent
SHARED_SHA = "e335df92efa133a49aa8991bed5a6ab5ecc7961abb2568ec7b9e97def2c6e404"
MODEL = "gemini-3.1-flash-lite"
CAP_USD = 30
LIMIT = CAP_USD * 4_000_000
BANKS = {"rdpro_scala", "sedonadb", "mdanalysis", "tslearn", "mir_eval", "thumbnailator"}
DEV = {"R0", "R1", "R2", "author"}
EVAL = {"eval_d1", "eval_d2"}
_lease = None


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    """Replace one receipt atomically while holding the study lock."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        json.dump(data, stream, sort_keys=True, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def local(relative):
    path = HERE / relative
    require(
        not Path(relative).is_absolute() and path.resolve() == path and path.is_relative_to(HERE),
        "Unexpected study path",
    )
    return path


def shared():
    """Load exactly the audited budget module, without writing to its tree."""
    path = directory("baseline") / "budget.py"
    source = path.read_bytes()
    require(digest(source) == SHARED_SHA, "Original scheduler binding changed")
    module = types.ModuleType("_read_only_budget")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def preflight():
    """Verify the original plan, adapter and scheduler without using a key."""
    old = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        return shared().preflight()
    finally:
        sys.dont_write_bytecode = old


def release(name):
    raw = local(name).read_bytes()
    manifest = json.loads(raw)
    require(
        manifest["model"] == MODEL and manifest["cap_usd"] == CAP_USD and manifest["files"],
        "Unapproved release settings",
    )
    for filename, expected in manifest["files"].items():
        require(
            digest(local(filename).read_bytes()) == expected, "Released file changed: " + filename
        )
    return manifest, digest(raw)


def verify(bank, api, stage):
    require(
        bank in BANKS and stage in DEV | EVAL and isinstance(api, str) and api,
        "Unknown bank, stage or identity",
    )
    manifest, identity = release("release.json")
    eligible = bank + "/eligible.json"
    require({"meter.py", eligible} <= manifest["files"].keys(), "Missing release bindings")
    if stage in DEV:
        require(api in read(local(eligible)), "API outside development cohort")
        return identity, None
    # One library can reach native evaluation while another is still developing.
    # Only the independent bank requires the global holdout audit.
    if api.startswith("native-"):
        evaluation, evaluation_id = release(f"{bank}/evaluation-release.json")
        require(
            evaluation["development"] == identity
            and evaluation["repairs"] == 0
            and set(evaluation["problems"]) == {bank}
            and {"evaluate.py", f"{bank}/verified.json", f"{bank}/D2.md"}
            <= evaluation["files"].keys(),
            "Wrong native release",
        )
    else:
        evaluation, evaluation_id = release("independent-release.json")
    problems = evaluation["problems"][bank]
    require(isinstance(problems, list) and api in problems, "Unreleased evaluation problem")
    return identity, evaluation_id


@contextlib.contextmanager
def worker_lease():
    """Use the lab-wide slot manager for the whole worker, including execution."""
    global _lease
    require(_lease is None and not local("STOP").exists(), "Worker active or study paused")
    manager, config, ref = preflight()
    pid = os.getpid()
    slot_dir = local(f"meter/slots/{pid}")
    slot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with manager.provider_slot(config, ref, slot_dir, {}):
        require(not local("STOP").exists(), "Study paused while awaiting a slot")
        _lease = pid, manager, config, ref
        try:
            yield
        finally:
            _lease = None


def pause(message):
    local("STOP").touch(mode=0o600, exist_ok=True)
    raise RuntimeError(message)


@contextlib.contextmanager
def ledger():
    """A crashed worker leaves its reservation in place and loses its OS lock."""
    root = local("meter")
    root.mkdir(mode=0o700, exist_ok=True)
    total = local("meter/total.json")
    with local("meter/guard").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if total.exists():
            data = read(total)
        else:
            if any(root.glob("*/[0-9a-f]*.json")):
                pause("Budget ledger missing")
            data = dict(charged_or_held=0, requests=0, settled=0, pending={})
        if (
            not 0 <= data["settled"] <= data["requests"]
            or data["requests"] - data["settled"] != len(data["pending"])
            or data["charged_or_held"] < 0
        ):
            pause("Inconsistent meter totals")
        yield data


def assert_active(data):
    for owner in data["pending"].values():
        with local(owner).open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            pause("Unsettled provider attempt. Reconcile before continuing")


def invoke(req):
    """Credentials exist only in the provider subprocess environment."""
    _, manager, cfg, ref = _lease
    # Verify the scheduler and adapter bytes again after a potentially long wait.
    checked_manager, checked_cfg, checked_ref = preflight()
    require(
        checked_manager is manager and checked_cfg == cfg and checked_ref == ref,
        "Provider plan changed during the lease",
    )
    bindings = shared()
    with manager.private_provider_environment(Path(cfg["key_file"])) as env:
        require(not local("STOP").exists(), "Delivery held")
        env["AIDEAL_GOOGLE_MAX_RETRIES"] = "1"
        process = subprocess.run(
            [str(bindings.APP / "venv/bin/python"), "-B", str(bindings.ADAPTER)],
            input=json.dumps(req),
            env=env,
            text=True,
            capture_output=True,
            timeout=340,
        )
    if process.returncode:
        codes = (
            "RESOURCE_EXHAUSTED",
            "DEADLINE_EXCEEDED",
            "PERMISSION_DENIED",
            "UNAVAILABLE",
            "INVALID_ARGUMENT",
        )
        raise ProviderError(next((c for c in codes if c in process.stderr), "provider_error"))
    return json.loads(process.stdout)


class ProviderError(RuntimeError):
    """Only allowlisted provider codes may appear in local diagnostics."""


def settle(ticket, response, value):
    """Save the exact answer before clearing its reservation."""
    save(response, value)
    usage = value["usage"]
    incoming, outgoing = usage["input_tokens"], usage["output_tokens"]
    require(
        type(incoming) is int and incoming > 0 and type(outgoing) is int and outgoing >= 0,
        "Invalid usage",
    )
    require(
        isinstance(value.get("code"), str) and value.get("finish_reason"),
        "Missing provider completion metadata",
    )
    cost = incoming + 6 * outgoing
    with ledger() as data:
        item = read(ticket)
        require(item["state"] == "reserved", "Missing reservation")
        del data["pending"][ticket.stem]
        data["charged_or_held"] += cost - item["upper"]
        data["settled"] += 1
        save(
            ticket,
            dict(
                item,
                state="reported",
                tokens_in=incoming,
                tokens_out=outgoing,
                ended=time.time(),
                units=cost,
                response=digest(response.read_bytes()),
            ),
        )
        save(local("meter/total.json"), data)
        require(cost <= item["upper"], "Reservation exceeded")


def answer(value):
    if (
        value["finish_reason"] == "STOP"
        and not value.get("truncated")
        and value.get("solution_state", {}).get("executable", True)
    ):
        return value["code"]
    return ""


def ask(bank, api, stage, folder, system, user, max_tokens=4096):
    """Reuse only an identical settled request. Never retry a possibly billed call."""
    identity, evaluation_id = verify(bank, api, stage)
    require(
        type(max_tokens) is int
        and 0 < max_tokens <= 32768
        and all(isinstance(s, str) and s.strip() for s in (system, user)),
        "Invalid prompt",
    )
    folder = Path(folder).resolve()
    require(folder.is_relative_to(local(bank)), "Output outside bank")
    prompt, response = folder / "request.json", folder / "response.json"
    require(not prompt.is_symlink() and not response.is_symlink(), "Unexpected evidence link")
    req = dict(model=MODEL, temperature=0, max_output_tokens=max_tokens, system=system, prompt=user)
    payload = json.dumps(req, ensure_ascii=False, sort_keys=True).encode()
    upper = len(payload) + 1024 + 6 * max_tokens
    key = digest(json.dumps([bank, api, stage]).encode())
    ticket = local(f"meter/{bank}/{key}.json")
    owner = f"meter/slots/{os.getpid()}/active.lock"
    binding = dict(
        bank=bank,
        api=api,
        stage=stage,
        folder=str(folder.relative_to(HERE)),
        request=digest(payload),
        release=identity,
        evaluation_release=evaluation_id,
    )
    with contextlib.ExitStack() as stack:
        with ledger() as data:
            require(data.setdefault("release", identity) == identity, "Study release changed")
            if evaluation_id and api.startswith("native-"):
                # Retain one global ceiling. Never merge legacy and partitioned
                # tickets, even when their API IDs happen to match.
                require("evaluation_release" not in data, "Existing global evaluation release")
                native_ids = data.setdefault("native_releases", {})
                require(
                    native_ids.setdefault(bank, evaluation_id) == evaluation_id,
                    "Native release changed",
                )
            elif evaluation_id:
                require(
                    data.setdefault("independent_release", evaluation_id) == evaluation_id,
                    "Independent release changed",
                )
            assert_active(data)
            if ticket.exists():
                item = read(ticket)
                require(all(item[k] == v for k, v in binding.items()), "Changed request")
                require(
                    item["state"] == "reported" and key not in data["pending"],
                    "Request already reserved",
                )
                if (
                    not prompt.exists()
                    or read(prompt) != req
                    or not response.exists()
                    or digest(response.read_bytes()) != item["response"]
                ):
                    pause("Saved evidence missing or changed")
                return answer(read(response))
            require(_lease is not None and _lease[0] == os.getpid(), "No provider lease")
            require(not local("STOP").exists(), "Study paused")
            if prompt.exists() or response.exists() or key in data["pending"]:
                pause("Ambiguous prior request")
            if data["charged_or_held"] + upper >= LIMIT:
                pause("Insufficient remaining authorization")
            lock = stack.enter_context(local(owner).open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data["charged_or_held"] += upper
            data["requests"] += 1
            data["pending"][key] = owner
            save(local("meter/total.json"), data)
            save(ticket, dict(binding, upper=upper, state="reserved", started=time.time()))
            save(prompt, req)
        try:
            result = invoke(req)
            settle(ticket, response, result)
        except BaseException as exc:
            local("STOP").touch(mode=0o600, exist_ok=True)
            category = str(exc) if isinstance(exc, ProviderError) else type(exc).__name__
            save(folder / "provider_error.json", {"error": category})
            raise RuntimeError("Provider paused for reconciliation: " + category) from None
        return answer(result)

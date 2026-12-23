"""Offline lab benchmark. Read the reference study but write only temporary controls here."""

import argparse
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from time import monotonic

import controls
import meter
import native
from evaluate import document_config, variant
from worker_cache import WorkerCache


def profile(reference, bank):
    def offline(*args, **kwargs):
        raise RuntimeError("Provider disabled in offline tests")

    meter.ask = meter.invoke = offline
    reference = reference.resolve(strict=True)
    meter.require(
        reference != native.ROOT and not (native.ROOT / "release.json").exists(),
        "Run only in an isolated checks directory",
    )
    source = reference / "native.py"
    pinned = meter.read(reference / "release.json")
    meter.require(
        meter.digest(source.read_bytes()) == pinned["files"]["native.py"],
        "Reference adapter changed",
    )
    spec = importlib.util.spec_from_file_location("reference_adapter", source)
    baseline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline)
    env, ids, raw, header, entries = baseline.setup(bank)
    env[0].revision_cache = WorkerCache(env[2])
    api, _, answer = controls.PROBES[bank]
    meter.require(api in ids, "Control outside population")
    location = native.ROOT / bank
    location.mkdir(exist_ok=True)
    elapsed = {}
    with tempfile.TemporaryDirectory(dir=location) as tmp:
        folder = Path(tmp)

        def render(case, target, label):
            def capture(s, u):
                raise native.Preview(dict(system=s, user=u))

            start = monotonic()
            try:
                native.native_attempt(case, bank, target, folder / label, capture)
            except native.Preview as hit:
                elapsed[label] = round(monotonic() - start, 3)
                return hit.args[0]
            raise RuntimeError("Expected prompt only")

        first = render(env, ids[0], "cold")
        meter.require(
            first == meter.read(reference / bank / "preview.json"), "Frozen prompt differs"
        )
        meter.require(render(env, ids[0], "warm") == first, "Cached prompt differs")
        # Use a different API with an existing pre-provider template.
        for target in ids[1:]:
            stored = reference / bank / "development" / native.key(target) / "template.json"
            if stored.exists():
                expected = meter.read(stored)
                other = render(env, target, "different_api")
                meter.require(
                    all(other[k] == expected[k] for k in other), "Different API prompt drift"
                )
                break
        else:
            raise RuntimeError("No second frozen template")
        entries[ids[0]] = entries[ids[0]].replace(
            "### Valid Call Patterns", "### Valid Call Patterns\nPreview test only.", 1
        )
        doc = folder / "preview.md"
        doc.write_text(header + "".join(entries.values()))
        changed = document_config(env, doc)
        wanted = variant(first, env[4][ids[0]], changed[5][ids[0]])
        meter.require(
            first != wanted and render(changed, ids[0], "revised") == wanted, "Wrong revised prompt"
        )
        meter.require(
            render(env, ids[0], "return_to_d1") == first, "Revised content leaked into D1"
        )
        doc.write_text("tamper")
        try:
            render(changed, ids[0], "reject_drift")
        except RuntimeError as exc:
            meter.require("README changed" in str(exc), "Unexpected error during mutation test")
        else:
            raise RuntimeError("Changed README accepted")
        control_prompts = []
        for mode, expected in [("correct", answer), ("wrong", answer + 10)]:

            def respond(s, u):
                control_prompts.append((s, u))
                return controls.example(bank, expected)

            start = monotonic()
            result = native.native_attempt(env, bank, api, folder / mode, respond)
            elapsed[mode] = round(monotonic() - start, 3)
            meter.require(result["passed"] == (mode == "correct"), "Wrong control verdict")
            if mode == "wrong":
                err = (native.ROOT / result["path"] / "stderr.txt").read_text(errors="replace")
                meter.require(
                    "AssertionError" in err and result["rc"] not in (None, 0, 124),
                    "Negative control did not reach its assertion",
                )
        meter.require(
            len(control_prompts) == 2 and control_prompts[0] == control_prompts[1],
            "Control prompts differ",
        )
    print(
        json.dumps(
            dict(
                bank=bank,
                seconds=elapsed,
                prompts_equal=True,
                drift_rejected=True,
                controls="pass/reject",
                provider_calls=0,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("bank", choices=sorted(meter.BANKS))
    args = parser.parse_args()
    profile(args.reference, args.bank)

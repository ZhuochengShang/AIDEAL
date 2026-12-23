"""Prove that only the selected README excerpt varies. No network or trial outcomes."""

import sys
import tempfile
from pathlib import Path

import native as n
from evaluate import document_config, variant
from revise import render


def preview(bank):
    root = n.ROOT / bank
    env, ids, raw, head, entries = n.setup(bank)
    target = ids[0]
    with tempfile.TemporaryDirectory(dir=root) as directory:
        folder = Path(directory)
        doc = folder / "example.md"
        entries[target] = entries[target].replace(
            "### Valid Call Patterns", "### Valid Call Patterns\nPreview test only.", 1
        )
        doc.write_text(head + "".join(entries.values()))
        revised = document_config(env, doc)
        n.require(
            env[4][target] != revised[5][target], "Positive document control has no difference"
        )
        base = render(env, bank, target, folder / "template")

        def capture(system, user):
            wanted = variant(base, env[4][target], revised[5][target])
            n.require(wanted == dict(system=system, user=user), "Unexpected prompt difference")
            raise n.Preview

        try:
            n.native_attempt(revised, bank, target, folder / "edited", capture)
        except n.Preview:
            pass
        else:
            raise RuntimeError("Preview did not reach model boundary")
        n.require(
            base
            == variant(
                base, env[4][target], revised[5][target].replace("\nPreview test only.", "")
            ),
            "Unedited prompt changed",
        )
        print(bank, "R0 pair preflight OK, zero calls", flush=True)


if __name__ == "__main__":
    preview(sys.argv[1])

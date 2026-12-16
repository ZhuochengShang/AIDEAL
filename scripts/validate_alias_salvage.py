#!/usr/bin/env python3
"""Inventory and fail-closed validation of old aliases against a current bank."""

from argparse import ArgumentParser
import json
from pathlib import Path

from workflow.alias_salvage import salvage_aliases


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True)
    parser.add_argument("--language", required=True, choices=("Python", "Java", "Scala"))
    parser.add_argument("--proposals-root", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--selected", type=Path, required=True)
    parser.add_argument("--selection-records", type=Path)
    parser.add_argument("--receipts-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = salvage_aliases(
        library=args.library,
        language=args.language,
        proposals_root=args.proposals_root,
        ledger_path=args.ledger,
        selected_path=args.selected,
        selection_records_path=args.selection_records,
        receipts_root=args.receipts_root,
        output=args.output,
    )
    print(json.dumps({"status": result["status"], "counts": result["counts"],
                      "inventory_sha256": result["inventory_sha256"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


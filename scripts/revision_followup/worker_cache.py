"""One process, one pinned library. Reuse facts, never programs or verdicts.

The engine validates all declarations on the first lookup. Before and after
each attempt we recheck the manifest, provenance, source bytes, checkout,
runtime facts and the selected README. No disk cache is shared with another
worker. New inventory types take the uncached engine path.
"""

import importlib.metadata
import json
import subprocess
from contextlib import ExitStack, contextmanager
from copy import copy, deepcopy
from functools import wraps
from pathlib import Path

from meter import digest, require


def _identity(cfg):
    # Output paths and round logs are deliberately absent. The API selector
    # reads only source configuration. Documents are bound separately below.
    return (
        Path(cfg.root).resolve(strict=True),
        cfg.language,
        cfg.surface_filter,
        frozenset(cfg.exclude_names),
        json.dumps(cfg.raw["codebase"], sort_keys=True, default=str),
    )


class WorkerCache:
    def __init__(self, cfg):
        self.identity = _identity(cfg)
        self.facts = {}
        self.documents = {}
        self.files = {}
        self.checkout = None
        self.cython = False
        root = cfg.root
        code = cfg.raw["codebase"]

        def bound(data, field):
            path = root / data[field]
            raw = path.read_bytes()
            require(digest(raw) == data[field + "_sha256"], "Changed " + field)
            self._bind(path, data[field + "_sha256"])
            return json.loads(raw)

        inventory = bound(code, "api_inventory")
        if inventory.get("kind") not in ("qualified_source_api_inventory", "registered_sql"):
            return
        selected = bound(inventory, "canonical_selection")
        if inventory["kind"] == "registered_sql":
            self.checkout = root / selected["source_root"]
            self.revision = [selected["source_revision"], selected["source_tree"]]
            for row in inventory["definitions"]:
                self._bind(root / row["file"], row["file_sha256"])
            sources = selected["source_evidence"]
        else:
            ledger = bound(inventory, "source_inventory")
            self.checkout = root / inventory["source_root"]
            self.revision = [inventory["source_commit"], inventory["source_tree"]]
            for field in ("selection_exclusions", "receiver_routes"):
                if field in inventory:
                    bound(inventory, field)
            for item in ledger.get("binding_environment", {}).get("facts", {}).values():
                self._bind(root / item["evidence_path"], item["evidence_sha256"])
            sources = ledger["source_files"]
            self.cython = bool(ledger.get("package_roots")) and any(
                entry["path"].endswith(".pyx") for entry in sources
            )
        self.resolved_root = self.checkout.resolve(strict=True)
        for item in sources:
            path = self.checkout / item["path"]
            require(
                path.resolve(strict=True).is_relative_to(self.resolved_root),
                "Source outside checkout",
            )
            self._bind(path, item["sha256"])
        self.origins = {
            root / p: (root / p).resolve(strict=True)
            for p in code.get("api_origin", {}).get("source_roots", [])
        }

    def _bind(self, path, expected):
        record = path.resolve(strict=True), expected
        require(self.files.setdefault(path, record) == record, "Conflicting source bindings")

    def verify(self, cfg, document):
        require(self.identity == _identity(cfg), "API configuration changed")
        require(
            Path(cfg.llm_readme) == Path(document["path"])
            and digest(Path(document["path"]).read_bytes()) == document["sha256"],
            "README changed while running",
        )
        if self.checkout is None:
            return
        require(
            self.checkout.resolve(strict=True) == self.resolved_root
            and all(p.resolve(strict=True) == r for p, r in self.origins.items()),
            "Source origin changed",
        )
        if self.cython:
            require(importlib.metadata.version("Cython") == "3.3.1", "Cython version changed")

        def git(*args):
            return subprocess.run(
                ["git", "--no-optional-locks", "-C", str(self.resolved_root), *args],
                capture_output=True,
                check=True,
                text=True,
                timeout=30,
            ).stdout.splitlines()

        require(
            git("rev-parse", "HEAD", "HEAD^{tree}") == self.revision
            and not git("status", "--porcelain", "--untracked-files=no"),
            "Source checkout changed",
        )
        for path, (resolved, sha) in self.files.items():
            require(
                path.resolve(strict=True) == resolved and digest(path.read_bytes()) == sha,
                "Changed source or inventory file: " + path.name,
            )

    def _lookup(self, original, name):
        @wraps(original)
        def validated(cfg, *args, **kwargs):
            if _identity(cfg) != self.identity:
                return original(cfg, *args, **kwargs)
            # No alias, receiver hint, task, error, prompt or program goes
            # into this cache. The caller can freely mutate its own copy.
            key = name, args, tuple(sorted(kwargs.items()))
            if key not in self.facts:
                self.facts[key] = original(cfg, *args, **kwargs)
            return deepcopy(self.facts[key])

        return validated

    @contextmanager
    def use(self, cfg, document):
        """Bind only the engine's read-only lookups for one native attempt."""
        self.verify(cfg, document)
        if self.checkout is None:
            yield
            return
        from aideal import (
            doc_check_execution,
            doc_check_sources,
            readme_agent,
            readme_format,
        )

        path = Path(document["path"])
        doc_key = (path, document["sha256"])

        def entries(requested):
            if Path(requested) != path:
                return readme_format.parse_readme(requested)
            if doc_key not in self.documents:
                self.documents[doc_key] = readme_format.parse_readme(path)
            # ApiEntry has four string fields.
            return [copy(row) for row in self.documents[doc_key]]

        try:
            with ExitStack() as stack:
                # Some consumers import the function at module load time.
                # Restore those bindings even on a prompt-only preview.
                for module, names in (
                    (readme_agent, ("public_api_details", "parse_readme")),
                    (doc_check_sources, ("public_api_surface", "parse_readme")),
                    (
                        doc_check_execution,
                        ("public_api_details", "public_api_surface", "_canonical_prompt_targets"),
                    ),
                ):
                    for name in names:
                        old = getattr(module, name)
                        stack.callback(setattr, module, name, old)
                        setattr(
                            module,
                            name,
                            entries if name == "parse_readme" else self._lookup(old, name),
                        )
                yield
        finally:
            try:
                self.verify(cfg, document)
            except BaseException:
                self.facts.clear()
                self.documents.clear()
                raise

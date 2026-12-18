"""Load register paths from a chip's regmap and resolve user patterns against them."""

from __future__ import annotations

import difflib
import fnmatch
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import yaml

from .chips import ChipSpec

RegPath = tuple[Any, ...]

_GLOB_CHARS = set("*?[")

# Bump when register predicates / skip_keys change so cached indexes are rebuilt.
INDEX_VERSION = 1


class RegisterError(ValueError):
    """A register pattern could not be resolved."""


def default_cache_dir() -> Path:
    env = os.environ.get("SLOWCONTROL_CONFIG_CACHE")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "slowcontrol_config"


def _parse_regmap(raw: bytes, suffix: str) -> Any:
    if suffix == ".json":
        return json.loads(raw)
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(raw, Loader=loader)


def _walk(node: Any, chip: ChipSpec, prefix: RegPath, out: list[RegPath]) -> None:
    if not isinstance(node, dict):
        return
    if prefix and chip.is_register(node):
        out.append(prefix)
        return
    for key, child in node.items():
        _walk(child, chip, prefix if key in chip.skip_keys else prefix + (key,), out)


def load_register_paths(
    chip: ChipSpec, use_cache: bool = True, cache_dir: Path | None = None
) -> list[RegPath]:
    """Return every register path in the chip's regmap, in regmap order.

    Paths keep the original key types (e.g. int keys in YAML maps). The flat
    list is cached on disk, keyed on a hash of the regmap contents, so a
    changed regmap always produces a fresh index.
    """
    raw = chip.regmap.read_bytes()
    cache_file = None
    if use_cache:
        digest = hashlib.sha1(raw + f"v{INDEX_VERSION}".encode()).hexdigest()[:12]
        cache_file = (cache_dir or default_cache_dir()) / f"{chip.name}-{digest}.json"
        try:
            return [tuple(p) for p in json.loads(cache_file.read_text())]
        except (OSError, ValueError):
            pass

    paths: list[RegPath] = []
    _walk(_parse_regmap(raw, chip.regmap.suffix.lower()), chip, (), paths)

    if cache_file is not None:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(paths))
            tmp.replace(cache_file)
        except OSError:
            pass  # caching is best-effort
    return paths


def dotted(path: RegPath) -> str:
    return ".".join(str(k) for k in path)


def resolve(pattern: str, paths: list[RegPath]) -> list[RegPath]:
    """Resolve a dotted register name or glob pattern to matching register paths."""
    names = [dotted(p) for p in paths]
    if _GLOB_CHARS & set(pattern):
        matches = [p for p, n in zip(paths, names) if fnmatch.fnmatchcase(n, pattern)]
    else:
        matches = [p for p, n in zip(paths, names) if n == pattern]
    if matches:
        return matches

    msg = f"no register matches '{pattern}'"
    close = difflib.get_close_matches(pattern, names, n=10, cutoff=0.6)
    if not close:
        leaf = pattern.rsplit(".", 1)[-1].strip("*?")
        if leaf:
            close = [n for n in names if leaf in n][:10]
    if close:
        msg += "; did you mean:\n  " + "\n  ".join(close)
    raise RegisterError(msg)

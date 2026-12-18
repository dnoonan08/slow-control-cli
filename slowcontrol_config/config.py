"""Turn register specs into the nested config dict and the ``file_conf`` upload tuple."""

from __future__ import annotations

from typing import Any, Iterable

import yaml

from .regmap import RegPath, resolve


def parse_spec(spec: str) -> tuple[str, int]:
    """Split ``"A.B.c:5"`` into ``("A.B.c", 5)``. No ``:`` means value 0."""
    pattern, sep, value = spec.partition(":")
    pattern = pattern.strip()
    if not pattern:
        raise ValueError(f"empty register name in '{spec}'")
    if not sep:
        return pattern, 0
    try:
        return pattern, int(value.strip(), 0)
    except ValueError:
        raise ValueError(f"invalid value '{value}' in '{spec}' (expected an integer)") from None


def build_config(specs: Iterable[str], paths: list[RegPath]) -> dict[Any, Any]:
    """Build the nested config dict; the value goes in the lowest key of each register."""
    config: dict[Any, Any] = {}
    for spec in specs:
        pattern, value = parse_spec(spec)
        for path in resolve(pattern, paths):
            node = config
            for key in path[:-1]:
                node = node.setdefault(key, {})
            node[path[-1]] = value
    return config


def build_file_conf(config: dict[Any, Any]) -> dict[str, tuple[str, bytes]]:
    contents = yaml.safe_dump(config, sort_keys=False)
    return {"file": ("conf.yaml", contents.encode("utf-8"))}

"""Registry of supported chips and their register maps.

To add a chip, add a ``ChipSpec`` to ``CHIPS`` with:
  - ``regmap``: path to its JSON or YAML map,
  - ``is_register``: predicate telling whether a node is a register (the lowest
    level a value is assigned to),
  - ``flags``: command line flags that select it, mapped to the chip type
    (``cType``) sent to the REST server (e.g. ``{"--econd": "econ_d"}``),
  - ``skip_keys``: purely structural keys to drop from register paths.

If you change a predicate or ``skip_keys``, bump ``regmap.INDEX_VERSION`` so
cached indexes are rebuilt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REG_MAPS = Path(__file__).resolve().parent / "reg_maps"


@dataclass(frozen=True)
class ChipSpec:
    name: str
    regmap: Path
    is_register: Callable[[dict[Any, Any]], bool]
    flags: dict[str, str] = field(default_factory=dict)
    skip_keys: frozenset[Any] = frozenset()


def _has_address(node: dict[Any, Any]) -> bool:
    """ECON-D/T: register entries carry an address. lpGBT: the top-level register
    entry carries the address next to its bit-field dicts."""
    return "address" in node


def _is_roc_parameter(node: dict[Any, Any]) -> bool:
    """HGCROC: a parameter (e.g. Bx_offset) holds numbered pieces, each with R0/R1."""
    return bool(node) and all(isinstance(v, dict) and "R0" in v for v in node.values())


def _has_commands(node: dict[Any, Any]) -> bool:
    """GBT-SCA: a block (e.g. ADC.MUX) holds its read/write commands."""
    return "commands" in node


_CHIP_LIST = [
    ChipSpec("econd", REG_MAPS / "ECOND_I2C_params_regmap.json", _has_address,
             flags={"--econd": "econ_d"}),
    ChipSpec("econt", REG_MAPS / "ECONT_I2C_params_regmap.json", _has_address,
             flags={"--econt": "econ_t"}),
    ChipSpec("roc_si", REG_MAPS / "si_rocv3b_regmap.yaml", _is_roc_parameter,
             flags={f: "hgcroc_si" for f in ("--roc", "--hgcroc", "--hgcroc_si", "--roc_si")}),
    ChipSpec("roc_sipm", REG_MAPS / "sipm_rocv3b_regmap.yaml", _is_roc_parameter,
             flags={"--roc_sipm": "hgcroc_sipm", "--hgcroc_sipm": "hgcroc_sipm"}),
    ChipSpec("lpgbt", REG_MAPS / "lpgbt_regmap.yaml", _has_address,
             flags={"--lpgbt": "lpgbt", "--daq": "daq", "--trig": "trg"}),
    ChipSpec("gbtsca", REG_MAPS / "gbtsca_commandmap.yaml", _has_commands,
             flags={"--gbtsca": "gbt_sca"}, skip_keys=frozenset({"blocks"})),
    ChipSpec("vtrx", REG_MAPS / "vtrx_regmap.yaml", _has_address,
             flags={"--vtrx": "vtrxp"}),
]

CHIPS: dict[str, ChipSpec] = {c.name: c for c in _CHIP_LIST}

DEFAULT_FLAG = "--econd"
DEFAULT_CHIP = "econd"

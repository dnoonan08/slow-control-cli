"""Generate slow-control register configs validated against chip regmaps."""

from .chips import CHIPS, ChipSpec
from .config import build_config, build_file_conf, parse_spec
from .regmap import RegisterError, load_register_paths, resolve

__all__ = [
    "CHIPS", "ChipSpec", "RegisterError",
    "build_config", "build_file_conf", "parse_spec", "load_register_paths", "resolve",
]

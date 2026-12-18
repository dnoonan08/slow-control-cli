"""Command line entry point: build ``file_conf`` from ``-r`` register specs and
optionally list matching registers or read/write them through the REST server."""

from __future__ import annotations

import argparse
import sys
from typing import Any

import yaml

from .chips import CHIPS, DEFAULT_CHIP, DEFAULT_FLAG
from .client import DEFAULT_URL, RequestError, send
from .config import build_config, build_file_conf, parse_spec
from .regmap import RegisterError, dotted, load_register_paths, resolve


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="slowcontrol_cli.py",
        description="Generate a slow-control register config (conf.yaml) from register names, "
                    "and optionally read or write those registers through the REST server.",
    )
    p.add_argument(
        "-r", "--register", action="append", default=[], metavar="NAME[:VALUE]",
        help="Dotted register name or glob pattern (e.g. '*pusm_state', 'ERx.*.enable'). "
             "Optional ':VALUE' sets the value (default 0). Repeatable.",
    )

    chips = p.add_argument_group("chip (pick one)").add_mutually_exclusive_group()
    for chip in CHIPS.values():
        # One option per distinct server type, so aliases share a help line.
        by_ctype: dict[str, list[str]] = {}
        for flag, ctype in chip.flags.items():
            by_ctype.setdefault(ctype, []).append(flag)
        for ctype, flags in by_ctype.items():
            default = " (default)" if DEFAULT_FLAG in flags else ""
            chips.add_argument(
                *flags, dest="target", action="store_const", const=(chip.name, ctype),
                help=f"{chip.regmap.name}, server type '{ctype}'{default}.",
            )
    p.set_defaults(target=(DEFAULT_CHIP, CHIPS[DEFAULT_CHIP].flags[DEFAULT_FLAG]))

    actions = p.add_argument_group("action (default: print the conf.yaml contents)")
    action = actions.add_mutually_exclusive_group()
    action.add_argument("--list", dest="action", action="store_const", const="list",
                        help="List matching registers, one per line (all registers if no -r).")
    action.add_argument("--read", dest="action", action="store_const", const="read",
                        help="Read the registers from the server and print the returned data.")
    action.add_argument("--write", dest="action", action="store_const", const="write",
                        help="Write (configure) the registers on the server and print the returned data.")

    server = p.add_argument_group("server (for --read / --write)")
    server.add_argument("--url", default=DEFAULT_URL, help=f"Server base URL (default: {DEFAULT_URL}).")
    server.add_argument("--train", help="Train to address (required for --read / --write).")

    p.add_argument("--no-cache", action="store_true", help="Don't read/write the register index cache.")
    return p


def _list_registers(specs: list[str], paths: list[tuple[Any, ...]]) -> list[str]:
    if not specs:
        return [dotted(p) for p in paths]
    seen: dict[str, None] = {}
    for spec in specs:
        pattern, _ = parse_spec(spec)
        for path in resolve(pattern, paths):
            seen.setdefault(dotted(path), None)
    return list(seen)


def main(argv: list[str] | None = None) -> Any:
    """Run the CLI. Returns the printed result: the register list for --list, the
    server's ``data`` for --read/--write, otherwise ``file_conf``."""
    parser = make_parser()
    args = parser.parse_args(argv)
    chip_name, ctype = args.target

    if args.action != "list" and not args.register:
        parser.error("at least one -r/--register is required")
    if args.action in ("read", "write") and not args.train:
        parser.error(f"--train is required with --{args.action}")

    paths = load_register_paths(CHIPS[chip_name], use_cache=not args.no_cache)
    try:
        if args.action == "list":
            names = _list_registers(args.register, paths)
            sys.stdout.write("".join(n + "\n" for n in names))
            return names
        config = build_config(args.register, paths)
    except (RegisterError, ValueError) as e:
        parser.error(str(e))

    file_conf = build_file_conf(config)
    if args.action is None:
        sys.stdout.write(file_conf["file"][1].decode("utf-8"))
        return file_conf

    try:
        data = send(args.url, args.train, ctype, args.action, file_conf)
    except RequestError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
    if isinstance(data, (dict, list)):
        sys.stdout.write(yaml.safe_dump(data, sort_keys=False))
    else:
        print(data)
    return data

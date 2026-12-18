"""Command line entry point: build ``file_conf`` from ``-r`` register specs and
optionally list matching registers or read/write them through the REST server."""

from __future__ import annotations

import argparse
import sys
from typing import Any

import yaml

from .chips import CHIPS, DEFAULT_CHIP, DEFAULT_FLAG
from .client import DEFAULT_URL, RequestError, attach_trains, deactivate, send, start_cassettes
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

    server = p.add_argument_group("server (for --hwcfg / --read / --write / --deactivate)")
    server.add_argument("--url", default=DEFAULT_URL, help=f"Server base URL (default: {DEFAULT_URL}).")
    server.add_argument("--train", action="append", default=[],
                        help="Train to address. Repeatable; --read/--write run on each train. "
                             "Required for --hwcfg, --read and --write.")
    server.add_argument("--hwcfg", metavar="HWCFG",
                        help="Start the server with this hardware config and attach the --train "
                             "trains before anything else. Can be used without -r.")
    server.add_argument("--deactivate", action="store_true",
                        help="Deactivate all trains and shut the server's cassettes down after "
                             "everything else (runs even if an earlier request failed). "
                             "Can be used without -r or --train.")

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


def _print_data(data: Any) -> None:
    """Print the server's ``data``.

    The server returns one entry per chip whose value is already YAML text. That
    text is printed as-is, indented under the chip name: dumping it again would
    escape it into one quoted string, and re-parsing it would change keys such as
    ``00``/``01`` into numbers.
    """
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, str) and "\n" in value.strip("\n"):
                print(f"{key}:")
                for line in value.rstrip("\n").split("\n"):
                    print(f"  {line}" if line else "")
            elif isinstance(value, str):
                print(f"{key}: {value}")
            else:
                sys.stdout.write(yaml.safe_dump({key: value}, sort_keys=False))
    elif isinstance(data, list):
        sys.stdout.write(yaml.safe_dump(data, sort_keys=False))
    elif isinstance(data, str):
        print(data.rstrip("\n"))
    else:
        print(data)


def main(argv: list[str] | None = None) -> Any:
    """Run the CLI. Returns the printed result: the register list for --list, the
    server's ``data`` for --read/--write (a ``{train: data}`` dict when several
    trains are given), ``None`` for --hwcfg / --deactivate on their own, otherwise
    ``file_conf``."""
    parser = make_parser()
    args = parser.parse_args(argv)
    chip_name, ctype = args.target

    setup_only = args.action is None and (args.hwcfg or args.deactivate)
    for flag in ("hwcfg", "deactivate"):
        if getattr(args, flag) and args.action == "list":
            parser.error(f"--{flag} cannot be used with --list")
    if args.action != "list" and not args.register and not setup_only:
        parser.error("at least one -r/--register is required")
    if (args.action in ("read", "write") or args.hwcfg) and not args.train:
        parser.error(f"--train is required with --{args.action or 'hwcfg'}")

    # Validate registers before touching the server.
    file_conf = None
    if args.register or args.action == "list":
        paths = load_register_paths(CHIPS[chip_name], use_cache=not args.no_cache)
        try:
            if args.action == "list":
                names = _list_registers(args.register, paths)
                sys.stdout.write("".join(n + "\n" for n in names))
                return names
            file_conf = build_file_conf(build_config(args.register, paths))
        except (RegisterError, ValueError) as e:
            parser.error(str(e))

    result: Any = None
    failed = False
    try:
        result = _run(args, ctype, file_conf)
    except RequestError as e:
        print(f"error: {e}", file=sys.stderr)
        failed = True

    # Teardown runs last, even if an earlier request failed.
    if args.deactivate:
        try:
            deactivate(args.url)
            print("Server deactivated.")
        except RequestError as e:
            print(f"error: {e}", file=sys.stderr)
            failed = True

    if failed:
        sys.exit(1)
    return result


def _run(args: argparse.Namespace, ctype: str, file_conf: dict[str, tuple[str, bytes]] | None) -> Any:
    """Setup, then print the config or read/write it. Raises RequestError on failure."""
    if args.hwcfg:
        start_cassettes(args.url, args.hwcfg)
        print("Server is running...")
        attach_trains(args.url, args.train)

    if file_conf is None:
        return None
    if args.action is None:
        sys.stdout.write(file_conf["file"][1].decode("utf-8"))
        return file_conf

    results = {}
    for train in args.train:
        data = send(args.url, train, ctype, args.action, file_conf)
        if len(args.train) > 1:
            print(f"train {train}:")
        _print_data(data)
        results[train] = data
    return results if len(args.train) > 1 else results[args.train[0]]

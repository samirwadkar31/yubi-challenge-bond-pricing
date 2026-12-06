"""Command line. `python -m bond_engine run` is the graded entrypoint."""

from __future__ import annotations

import argparse
import sys

from bond_engine.errors import BondEngineError
from bond_engine.runner import execute


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bond_engine")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="price a book, check invariants, write out/")
    run.add_argument("--input", required=True, help="book.json or a directory containing it")
    run.add_argument("--output", required=True, help="directory for results.json, benchmark.json, report.html")
    run.add_argument("--stress", type=int, default=60, help="seeded out-of-sample bonds to prove")
    run.add_argument("--stress-seed", type=int, default=7)
    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            return execute(args.input, args.output, args.stress, args.stress_seed)
        except BondEngineError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

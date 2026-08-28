"""Command line interface for pyperclip.

Examples:
    python -m pyperclip -c "hello"
    printf "hello" | python -m pyperclip -c
    python -m pyperclip -p
"""

from __future__ import annotations

import argparse
import sys

import pyperclip


def build_parser():
    parser = argparse.ArgumentParser(prog="pyperclip")
    parser.add_argument(
        "-c",
        "--copy",
        nargs="?",
        const=argparse.SUPPRESS,
        help="text to copy; omit the value to read text from stdin",
    )
    parser.add_argument(
        "-p",
        "--paste",
        action="store_true",
        help="paste text from the clipboard to stdout",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if getattr(args, "copy", None) is not None:
        text = sys.stdin.read() if args.copy is argparse.SUPPRESS else args.copy
        pyperclip.copy(text)
    elif args.paste:
        sys.stdout.write(pyperclip.paste())
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

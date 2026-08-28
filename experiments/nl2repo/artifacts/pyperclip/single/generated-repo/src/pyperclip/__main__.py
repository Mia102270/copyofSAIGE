"""Command-line entry point for pyperclip."""

import sys

import pyperclip


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "-c":
        if len(sys.argv) > 2:
            pyperclip.copy(sys.argv[2])
        else:
            pyperclip.copy(sys.stdin.read())
    elif len(sys.argv) > 1 and sys.argv[1] == "-p":
        sys.stdout.write(pyperclip.paste())
    else:
        print("Usage: python -m pyperclip [-c TEXT | -p]")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

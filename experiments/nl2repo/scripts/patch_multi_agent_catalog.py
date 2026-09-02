#!/usr/bin/env python3
"""Declare Codex multi-agent v1 support in a CC Switch model catalog."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--model", default="deepseek-v4-pro")
    args = parser.parse_args()

    catalog = args.catalog.resolve()
    data = json.loads(catalog.read_text(encoding="utf-8"))
    matches = [item for item in data.get("models", []) if item.get("slug") == args.model]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one {args.model!r} model, found {len(matches)}")

    matches[0]["multi_agent_version"] = "v1"
    catalog.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"patched {args.model} with multi_agent_version=v1 in {catalog}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

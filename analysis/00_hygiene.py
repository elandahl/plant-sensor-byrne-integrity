#!/usr/bin/env python3
"""Build a cleaned per-impulse index from DATA_ROOT daily CSVs.

See protocols/PLAN.md §1. Writes derived tables (path TBD under plant-sensor-data/derived/).
"""
from __future__ import annotations

import os
import sys


def main() -> int:
    root = os.environ.get("DATA_ROOT")
    if not root or not os.path.isdir(root):
        print("Set DATA_ROOT to plant-sensor-data/.../impulse-staircase-2026q4/raw", file=sys.stderr)
        return 1
    print(f"TODO hygiene on {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

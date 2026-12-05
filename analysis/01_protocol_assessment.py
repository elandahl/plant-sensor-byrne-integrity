#!/usr/bin/env python3
"""A protocol assessment. See protocols/PLAN.md."""
from __future__ import annotations
import os, sys

def main() -> int:
    root = os.environ.get("DATA_ROOT")
    if not root or not os.path.isdir(root):
        print("Set DATA_ROOT to plant-sensor-data/.../raw", file=sys.stderr)
        return 1
    print(f"TODO: A protocol assessment on {root}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

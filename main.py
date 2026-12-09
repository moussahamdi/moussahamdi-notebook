#!/usr/bin/env python3
"""MOUSSAHAMDI Notebook 1.3.0 Gold — Thin application entry point (run: python main.py)."""

from __future__ import annotations

import sys
from notebook_app.run import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

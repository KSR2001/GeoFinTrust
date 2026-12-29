"""Entrypoint for ``python -m geofintrust.operator_cli``."""

from __future__ import annotations

import sys

from geofintrust.operator_cli.cli import run_cli

if __name__ == "__main__":
    raise SystemExit(run_cli(sys.argv[1:]))

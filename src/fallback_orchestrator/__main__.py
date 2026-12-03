"""Demo entry point: ``python -m fallback_orchestrator``.

Runs the gateway with three fictional models and prints the answers of the
four acceptance scenarios. Everything is local: no vendor is contacted.
"""
from __future__ import annotations

from .demo import main

raise SystemExit(main())

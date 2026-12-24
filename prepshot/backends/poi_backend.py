#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Official PyOptInterface solver loader (zero-fork wrapper)."""

from __future__ import annotations

import importlib
import logging
from typing import Any, Dict, Optional, Tuple

POI_SOLVERS: Tuple[str, ...] = ("mosek", "gurobi", "highs", "copt", "xpress")


def _import_poi_solver(key: str) -> Any:
    """Lazily import only the requested PyOptInterface solver submodule."""
    try:
        return importlib.import_module(f"pyoptinterface.{key}")
    except ImportError as exc:
        if key == "xpress":
            raise ImportError(
                "PyOptInterface in this environment does not include 'xpress'. "
                "Upgrade pyoptinterface to use the Xpress backend."
            ) from exc
        raise


def load_poi_solver(
    solver_name: str,
    *,
    solver_path: Optional[str] = None,
    solver_map_overrides: Optional[Dict[str, Any]] = None,
) -> Any:
    """Load and return the requested PyOptInterface solver module."""
    key = solver_name.strip().lower()
    if solver_map_overrides and key in solver_map_overrides:
        poi_solver = solver_map_overrides[key]
    elif key in POI_SOLVERS:
        poi_solver = _import_poi_solver(key)
    else:
        raise ValueError(f"Unsupported PyOptInterface solver: {solver_name}")
    if not poi_solver.autoload_library():
        logging.warning(
            "%s library failed to load automatically. "
            "Attempting to load manually.",
            key,
        )
        if not solver_path:
            raise ValueError(
                f"Solver path for {key} not found in the configuration."
            )
        if not poi_solver.load_library(solver_path):
            raise ValueError(f"Failed to load {key} library.")
        logging.info("Loaded %s library manually.", key)
    else:
        logging.info("Loaded %s library automatically.", key)
    return poi_solver

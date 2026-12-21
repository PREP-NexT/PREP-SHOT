#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Official PyOptInterface solver loader (zero-fork wrapper)."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

from pyoptinterface import copt, gurobi, highs, mosek

POI_SOLVERS: Tuple[str, ...] = ("mosek", "gurobi", "highs", "copt", "xpress")


def _get_poi_solver_map(
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    solver_map: Dict[str, Any] = {
        "mosek": mosek,
        "gurobi": gurobi,
        "highs": highs,
        "copt": copt,
    }
    try:
        from pyoptinterface import xpress  # type: ignore[attr-defined]

        solver_map["xpress"] = xpress
    except ImportError:
        pass
    if overrides:
        solver_map.update(overrides)
    return solver_map


def load_poi_solver(
    solver_name: str,
    *,
    solver_path: Optional[str] = None,
    solver_map_overrides: Optional[Dict[str, Any]] = None,
) -> Any:
    """Load and return the requested PyOptInterface solver module."""
    key = solver_name.strip().lower()
    solver_map = _get_poi_solver_map(solver_map_overrides)
    if key not in solver_map:
        if key == "xpress":
            raise ImportError(
                "PyOptInterface in this environment does not include 'xpress'. "
                "Upgrade pyoptinterface to use the Xpress backend."
            )
        raise ValueError(f"Unsupported PyOptInterface solver: {solver_name}")

    poi_solver = solver_map[key]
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

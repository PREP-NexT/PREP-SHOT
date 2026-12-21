#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Pluggable driver registry for matrix-based LP/MILP solvers.

External or custom solver packages can register drivers automatically via the
standard Python entry-point group ``"prepshot.solvers"`` in their
``pyproject.toml``::

    [project.entry-points."prepshot.solvers"]
    my_solver = "my_pkg:make_driver"

Each entry point must resolve to a factory callable with signature
``factory(solver_path: Optional[str] = None) -> SolverDriver``.
"""

from __future__ import annotations

import logging
from importlib import metadata as importlib_metadata
from typing import Any, Callable, Dict, FrozenSet, Iterable, Optional, Protocol, Tuple

import numpy as np

from prepshot.backends.problem import MatrixProblem, SolveResult

ENTRY_POINT_GROUP: str = "prepshot.solvers"


class SolverDriver(Protocol):
    """Protocol implemented by all matrix solver drivers."""

    name: str
    capabilities: FrozenSet[str]

    def solve(
        self,
        problem: MatrixProblem,
        options: Dict[str, Any],
        *,
        silent: bool = False,
        warm_start: Optional[Tuple[Optional[np.ndarray], Optional[np.ndarray]]] = None,
    ) -> SolveResult:
        """Solve a canonical ``MatrixProblem`` and return a ``SolveResult``."""
        ...


DriverFactory = Callable[[Optional[str]], SolverDriver]

_DRIVER_ALIASES: Dict[str, str] = {
    "highs": "highs_matrix",
    "highs-matrix": "highs_matrix",
    "highs_matrix": "highs_matrix",
    "highspy": "highs_matrix",
    "scipy": "scipy",
    "cuopt": "cuopt",
}


def normalize_driver_name(name: str) -> str:
    """Normalize a user-supplied solver/driver name to its canonical key."""
    key = name.strip().lower()
    return _DRIVER_ALIASES.get(key, key)


def _make_highs_matrix(solver_path: Optional[str] = None) -> SolverDriver:
    from prepshot.backends.drivers.highs_matrix import HighsMatrixDriver

    return HighsMatrixDriver(solver_path=solver_path)


def _make_scipy(solver_path: Optional[str] = None) -> SolverDriver:
    from prepshot.backends.drivers.scipy_driver import ScipyDriver

    return ScipyDriver(solver_path=solver_path)


def _make_cuopt(solver_path: Optional[str] = None) -> SolverDriver:
    from prepshot.backends.drivers.cuopt import CuOptDriver

    return CuOptDriver(solver_path=solver_path)


_DRIVER_FACTORIES: Dict[str, DriverFactory] = {
    "highs_matrix": _make_highs_matrix,
    "scipy": _make_scipy,
    "cuopt": _make_cuopt,
}

_ENTRY_POINTS_LOADED: bool = False


def _iter_solver_entry_points() -> Iterable[Any]:
    """Return installed entry points for ``ENTRY_POINT_GROUP`` (Py 3.9–3.12+)."""
    try:
        return importlib_metadata.entry_points(group=ENTRY_POINT_GROUP)
    except TypeError:
        all_eps = importlib_metadata.entry_points()
        if hasattr(all_eps, "select"):
            return all_eps.select(group=ENTRY_POINT_GROUP)
        return all_eps.get(ENTRY_POINT_GROUP, ())


def _make_lazy_ep_factory(ep: Any) -> DriverFactory:
    def _factory(solver_path: Optional[str] = None) -> SolverDriver:
        target = ep.load()
        return target(solver_path)

    return _factory


def _ensure_entry_points_loaded() -> None:
    """Discover and register installed ``prepshot.solvers`` plugins once."""
    global _ENTRY_POINTS_LOADED
    if _ENTRY_POINTS_LOADED:
        return
    _ENTRY_POINTS_LOADED = True
    try:
        eps = _iter_solver_entry_points()
    except Exception as exc:  # pragma: no cover
        logging.warning("Failed to scan '%s' entry points: %s", ENTRY_POINT_GROUP, exc)
        return

    for ep in eps:
        key = str(ep.name).strip().lower()
        if not key or key in _DRIVER_FACTORIES:
            continue
        _DRIVER_FACTORIES[key] = _make_lazy_ep_factory(ep)


def refresh_entry_points() -> None:
    """Force re-scanning installed ``prepshot.solvers`` entry points."""
    global _ENTRY_POINTS_LOADED
    _ENTRY_POINTS_LOADED = False
    _ensure_entry_points_loaded()


def register_driver(name: str, factory: DriverFactory) -> None:
    """Register a custom matrix solver driver factory programmatically.

    Parameters
    ----------
    name : str
        Canonical name used in ``solver_parameters["solver"]``.
    factory : callable
        ``factory(solver_path: Optional[str]) -> SolverDriver``.
    """
    key = name.strip().lower()
    _DRIVER_FACTORIES[key] = factory


def list_drivers() -> Tuple[str, ...]:
    """Return canonical names of all registered matrix solver drivers."""
    _ensure_entry_points_loaded()
    return tuple(sorted(_DRIVER_FACTORIES.keys()))


def has_driver(name: str) -> bool:
    """Return True if ``name`` (or one of its aliases) maps to a driver."""
    _ensure_entry_points_loaded()
    return normalize_driver_name(name) in _DRIVER_FACTORIES


def get_driver(
    name: str, *, solver_path: Optional[str] = None
) -> SolverDriver:
    """Instantiate a registered matrix solver driver by name."""
    _ensure_entry_points_loaded()
    canonical = normalize_driver_name(name)
    factory = _DRIVER_FACTORIES.get(canonical)
    if factory is None:
        avail = ", ".join(list_drivers())
        raise ValueError(
            f"Unsupported matrix solver driver: {name!r}. "
            f"Available drivers: {avail}"
        )
    return factory(solver_path)

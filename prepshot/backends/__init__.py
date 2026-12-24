#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Pluggable solver backend routing for PREP-SHOT.

Routes ``solver_parameters`` from ``config.json`` to either:

* ``"poi"``: official ``PyOptInterface`` C++ solver wrappers
  (``highs``, ``gurobi``, ``copt``, ``mosek``, ``xpress``).
* ``"matrix"``: direct-CSR ``MatrixModel`` backed by a matrix solver driver
  (built-in ``cuopt``, ``highs_matrix``, ``scipy``, programmatic drivers via
  ``register_driver``, or installed ``prepshot.solvers`` entry-point plugins).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from prepshot.backends.drivers import (
    get_driver,
    has_driver,
    list_drivers,
    normalize_driver_name,
    register_driver,
)
from prepshot.backends.matrix_model import MatrixConstraintIndex, MatrixModel
from prepshot.backends.poi_backend import POI_SOLVERS, load_poi_solver
from prepshot.backends.problem import (
    MatrixProblem,
    SolveResult,
    TerminationStatus,
)

__all__ = [
    "MatrixConstraintIndex",
    "MatrixModel",
    "MatrixProblem",
    "MatrixSolverFactory",
    "POI_SOLVERS",
    "SolveResult",
    "TerminationStatus",
    "apply_solver_parameters",
    "create_solver_model",
    "get_driver",
    "get_solver_backend",
    "list_drivers",
    "register_driver",
    "resolve_backend",
]

_SOLVER_META_KEYS = frozenset({"solver", "solver_path", "backend"})


class MatrixSolverFactory:
    """Factory matching ``PyOptInterface`` solver modules' ``.Model()`` API."""

    def __init__(
        self, driver_name: str, *, solver_path: Optional[str] = None
    ) -> None:
        self.driver_name = normalize_driver_name(driver_name)
        self.solver_path = solver_path
        # Validate driver registration eagerly at get_solver() time.
        if not has_driver(self.driver_name):
            avail = ", ".join(list_drivers())
            raise ValueError(
                f"Unsupported matrix solver: {driver_name!r}. "
                f"Available matrix drivers: {avail}"
            )

    def Model(self) -> MatrixModel:  # noqa: N802 (matches PoI convention)
        """Instantiate a fresh ``MatrixModel`` for the configured driver."""
        return MatrixModel(self.driver_name, solver_path=self.solver_path)


def resolve_backend(solver_cfg: Dict[str, Any]) -> str:
    """Resolve ``backend`` (``'poi'`` or ``'matrix'``) from ``params['solver']``."""
    solver_name = str(solver_cfg["solver"]).strip().lower()
    explicit = str(solver_cfg.get("backend", "auto")).strip().lower()
    if explicit == "poi":
        return "poi"
    if explicit == "matrix":
        return "matrix"
    if explicit != "auto":
        raise ValueError(
            f"Unsupported backend: {explicit!r}. Expected 'auto', 'poi', or 'matrix'."
        )
    if solver_name in POI_SOLVERS:
        return "poi"
    if has_driver(solver_name):
        return "matrix"
    raise ValueError(
        f"Unsupported solver: {solver_cfg['solver']}. "
        f"Supported PoI solvers: {', '.join(POI_SOLVERS)}; "
        f"matrix drivers: {', '.join(list_drivers())}."
    )


def get_solver_backend(
    params: Dict[str, Any],
    *,
    poi_solver_overrides: Optional[Dict[str, Any]] = None,
) -> Any:
    """Return a solver factory with ``.Model()`` for the configured backend."""
    solver_cfg = params["solver"]
    solver_name = str(solver_cfg["solver"]).strip()
    solver_path = solver_cfg.get("solver_path")
    backend = resolve_backend(solver_cfg)

    if backend == "poi":
        return load_poi_solver(
            solver_name,
            solver_path=solver_path,
            solver_map_overrides=poi_solver_overrides,
        )
    return MatrixSolverFactory(solver_name, solver_path=solver_path)


def apply_solver_parameters(model: Any, solver_cfg: Dict[str, Any]) -> None:
    """Forward solver-specific options from ``solver_cfg`` to ``model``.

    For PyOptInterface HiGHS (``solver == 'highs'`` on the ``'poi'`` backend),
    HiGHS's own algorithm selector option is also named ``'solver'``, which
    collides with PREP-SHOT's backend selector key. Matching ``highs_matrix``,
    ``'method'`` (e.g. ``'ipm'``, ``'simplex'``, ``'pdlp'``, ``'choose'``) is
    translated to HiGHS's raw ``'solver'`` option.
    """
    solver_name = str(solver_cfg.get("solver", "")).strip().lower()
    is_poi_highs = solver_name == "highs" and not isinstance(model, MatrixModel)
    for key, value in solver_cfg.items():
        if key in _SOLVER_META_KEYS:
            continue
        if is_poi_highs and key == "method":
            model.set_raw_parameter("solver", str(value))
        else:
            model.set_raw_parameter(key, value)


def create_solver_model(params: Dict[str, Any]) -> Any:
    """Create and configure a solver model from ``params``."""
    solver_factory = get_solver_backend(params)
    model = solver_factory.Model()
    model.params = params
    apply_solver_parameters(model, params["solver"])
    return model

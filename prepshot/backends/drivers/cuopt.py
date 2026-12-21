#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""NVIDIA cuOpt GPU LP/MILP matrix solver driver.

Supports LP (PDLP, Barrier, DualSimplex, Concurrent) and MILP through
``cuopt.linear_programming`` with lazy imports so CPU-only installs remain
lightweight.
"""

from __future__ import annotations

import time
from typing import Any, Dict, FrozenSet, Optional, Tuple

import numpy as np

from prepshot.backends.problem import (
    MatrixProblem,
    SolveResult,
    TerminationStatus,
)

_METHOD_NAMES: Dict[str, str] = {
    "concurrent": "Concurrent",
    "pdlp": "PDLP",
    "dualsimplex": "DualSimplex",
    "dual_simplex": "DualSimplex",
    "simplex": "DualSimplex",
    "barrier": "Barrier",
    "ipm": "Barrier",
    "unset": "Unset",
}


def _map_cuopt_status(reason: Any) -> TerminationStatus:
    text = getattr(reason, "name", str(reason)).strip().lower()
    if text in ("optimal", "lpterminationstatus.optimal", "mipterminationstatus.optimal"):
        return TerminationStatus.OPTIMAL
    if "optimal" in text and "sub" not in text and "infeasible" not in text:
        return TerminationStatus.OPTIMAL
    if "primalinfeasible" in text or "infeasible" in text:
        if "unbounded" in text or "dual" in text:
            return TerminationStatus.INFEASIBLE_OR_UNBOUNDED
        return TerminationStatus.INFEASIBLE
    if "dualinfeasible" in text or "unbounded" in text:
        return TerminationStatus.DUAL_INFEASIBLE
    if "timelimit" in text or "time_limit" in text:
        return TerminationStatus.TIME_LIMIT
    if "iterationlimit" in text or "iteration_limit" in text:
        return TerminationStatus.ITERATION_LIMIT
    if "numerical" in text:
        return TerminationStatus.NUMERICAL_ERROR
    return TerminationStatus.OTHER_ERROR


def _resolve_cuopt_method(value: Any, solver_settings_mod: Any) -> Any:
    if not isinstance(value, str):
        return value
    enum_cls = getattr(solver_settings_mod, "SolverMethod", None)
    if enum_cls is None:
        return value
    attr = _METHOD_NAMES.get(value.strip().lower(), value)
    if hasattr(enum_cls, attr):
        return getattr(enum_cls, attr)
    raise ValueError(
        f"Unsupported cuOpt method: {value!r}. "
        f"Expected one of Concurrent, PDLP, DualSimplex, Barrier."
    )


class CuOptDriver:
    """Solve canonical CSR LP/MILP problems on NVIDIA GPUs via ``cuOpt``."""

    name: str = "cuopt"
    capabilities: FrozenSet[str] = frozenset({"lp", "milp", "duals", "warm_start"})

    def __init__(self, solver_path: Optional[str] = None) -> None:
        self.solver_path = solver_path

    def solve(
        self,
        problem: MatrixProblem,
        options: Dict[str, Any],
        *,
        silent: bool = False,
        warm_start: Optional[Tuple[Optional[np.ndarray], Optional[np.ndarray]]] = None,
    ) -> SolveResult:
        try:
            from cuopt.linear_programming import (
                data_model,
                solver,
                solver_settings,
            )
        except ImportError as exc:
            raise ImportError(
                "The 'cuopt' driver requires NVIDIA cuOpt. "
                "Install the matching CUDA wheel (e.g. `pip install cuopt-cu12`)."
            ) from exc

        t0 = time.perf_counter()
        A = problem.A
        dm = data_model.DataModel()
        dm.set_csr_constraint_matrix(
            np.ascontiguousarray(A.data, dtype=np.float64),
            np.ascontiguousarray(A.indices, dtype=np.int32),
            np.ascontiguousarray(A.indptr, dtype=np.int32),
        )
        dm.set_constraint_lower_bounds(problem.c_l)
        dm.set_constraint_upper_bounds(problem.c_u)
        dm.set_objective_coefficients(problem.c)
        dm.set_objective_offset(problem.obj_offset)
        dm.set_variable_lower_bounds(problem.l)
        dm.set_variable_upper_bounds(problem.u)
        if problem.sense == "max":
            dm.set_maximize(True)

        if problem.is_mip and problem.is_integer is not None:
            var_types = np.where(problem.is_integer, "I", "C")
            dm.set_variable_types(var_types)

        use_warm_start = bool(options.get("warm_start", False))
        if use_warm_start and not problem.is_mip and warm_start is not None:
            x0, y0 = warm_start
            if (
                x0 is not None
                and len(x0) == problem.n
                and np.all(np.isfinite(x0))
                and hasattr(dm, "set_initial_primal_solution")
            ):
                dm.set_initial_primal_solution(
                    np.ascontiguousarray(x0, dtype=np.float64)
                )
            if (
                y0 is not None
                and len(y0) == problem.m
                and np.all(np.isfinite(y0))
                and hasattr(dm, "set_initial_dual_solution")
            ):
                dm.set_initial_dual_solution(
                    np.ascontiguousarray(y0, dtype=np.float64)
                )

        ss = solver_settings.SolverSettings()
        if "log_to_console" not in options:
            ss.set_parameter("log_to_console", not silent)

        for key, value in options.items():
            if key == "warm_start":
                continue
            if key in ("tol", "optimality_tolerance"):
                if hasattr(ss, "set_optimality_tolerance"):
                    ss.set_optimality_tolerance(float(value))
                else:
                    ss.set_parameter("absolute_primal_tolerance", float(value))
                    ss.set_parameter("relative_primal_tolerance", float(value))
                    ss.set_parameter("absolute_dual_tolerance", float(value))
                    ss.set_parameter("relative_dual_tolerance", float(value))
                    ss.set_parameter("absolute_gap_tolerance", float(value))
                    ss.set_parameter("relative_gap_tolerance", float(value))
            elif key == "method":
                ss.set_parameter(
                    "method", _resolve_cuopt_method(value, solver_settings)
                )
            elif key == "mip_rel_gap":
                ss.set_parameter("mip_relative_gap", float(value))
            elif key == "threads":
                ss.set_parameter("num_cpu_threads", int(value))
            elif key == "max_iters":
                ss.set_parameter("iteration_limit", int(value))
            else:
                ss.set_parameter(key, value)

        sol = solver.Solve(dm, ss)
        wall = time.perf_counter() - t0

        raw_reason = sol.get_termination_reason()
        status = _map_cuopt_status(raw_reason)

        x: Optional[np.ndarray] = None
        y: Optional[np.ndarray] = None
        objective: Optional[float] = None

        try:
            raw_x = sol.get_primal_solution()
            if raw_x is not None and len(raw_x) == problem.n:
                x = np.asarray(raw_x, dtype=np.float64)
        except Exception:
            x = None

        # Always derive objective from (c^T x + obj_offset) when primal x is
        # available: cuOpt 26.04 Barrier's get_primal_objective() omits
        # obj_offset, whereas evaluating directly matches PoI across all modes.
        if x is not None:
            objective = float(np.dot(problem.c, x) + problem.obj_offset)
        else:
            try:
                objective = float(sol.get_primal_objective())
            except Exception:
                objective = None

        if not problem.is_mip:
            try:
                raw_y = sol.get_dual_solution()
                if raw_y is not None and len(raw_y) == problem.m:
                    y = np.asarray(raw_y, dtype=np.float64)
            except Exception:
                y = None

        info: Dict[str, Any] = {}
        for attr_name, info_key in (
            ("get_solve_time", "solver_time"),
            ("get_lp_stats", "lp_stats"),
            ("get_milp_stats", "milp_stats"),
        ):
            getter = getattr(sol, attr_name, None)
            if callable(getter):
                try:
                    info[info_key] = getter()
                except Exception:
                    pass

        return SolveResult(
            status=status,
            x=x,
            y=y,
            objective=objective,
            wall_time=wall,
            raw_status=getattr(raw_reason, "name", str(raw_reason)),
            info=info,
        )

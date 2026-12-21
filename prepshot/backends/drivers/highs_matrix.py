#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Direct CSR driver for HiGHS via ``highspy``."""

from __future__ import annotations

import time
from typing import Any, Dict, FrozenSet, Optional, Tuple

import numpy as np

from prepshot.backends.problem import (
    MatrixProblem,
    SolveResult,
    TerminationStatus,
)


def _map_highs_status(status: Any) -> TerminationStatus:
    name = getattr(status, "name", str(status))
    if name == "kOptimal":
        return TerminationStatus.OPTIMAL
    if name == "kInfeasible":
        return TerminationStatus.INFEASIBLE
    if name == "kUnbounded":
        return TerminationStatus.DUAL_INFEASIBLE
    if name == "kUnboundedOrInfeasible":
        return TerminationStatus.INFEASIBLE_OR_UNBOUNDED
    if name == "kTimeLimit":
        return TerminationStatus.TIME_LIMIT
    if name == "kIterationLimit":
        return TerminationStatus.ITERATION_LIMIT
    if name == "kNotset":
        return TerminationStatus.NOT_CALLED
    return TerminationStatus.OTHER_ERROR


class HighsMatrixDriver:
    """Solve canonical CSR problems directly with ``highspy``."""

    name: str = "highs_matrix"
    capabilities: FrozenSet[str] = frozenset({"lp", "milp", "duals"})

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
        del warm_start  # HiGHS passModel cold-starts cleanly
        try:
            import highspy
        except ImportError as exc:
            raise ImportError(
                "The 'highs_matrix' driver requires 'highspy'. "
                "Install it with `pip install highspy`."
            ) from exc

        t0 = time.perf_counter()
        h = highspy.Highs()
        h.setOptionValue("output_flag", not silent)

        for key, value in options.items():
            if key == "tol":
                h.setOptionValue("primal_feasibility_tolerance", float(value))
                h.setOptionValue("dual_feasibility_tolerance", float(value))
            elif key == "method":
                h.setOptionValue("solver", str(value))
            else:
                h.setOptionValue(key, value)

        lp = highspy.HighsLp()
        lp.num_col_ = problem.n
        lp.num_row_ = problem.m
        lp.col_cost_ = problem.c
        lp.col_lower_ = problem.l
        lp.col_upper_ = problem.u
        lp.row_lower_ = problem.c_l
        lp.row_upper_ = problem.c_u
        lp.offset_ = problem.obj_offset
        if problem.sense == "max":
            lp.sense_ = highspy.ObjSense.kMaximize
        else:
            lp.sense_ = highspy.ObjSense.kMinimize

        if problem.is_mip and problem.is_integer is not None:
            k_int = highspy.HighsVarType.kInteger
            k_cont = highspy.HighsVarType.kContinuous
            lp.integrality_ = [
                k_int if flag else k_cont for flag in problem.is_integer
            ]

        A = problem.A
        lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_ = np.ascontiguousarray(A.indptr, dtype=np.int32)
        lp.a_matrix_.index_ = np.ascontiguousarray(A.indices, dtype=np.int32)
        lp.a_matrix_.value_ = np.ascontiguousarray(A.data, dtype=np.float64)

        pass_status = h.passModel(lp)
        if getattr(pass_status, "name", "") == "kError":
            raise RuntimeError("highspy.passModel failed with kError")

        h.run()
        wall = time.perf_counter() - t0

        raw_status = h.getModelStatus()
        status = _map_highs_status(raw_status)
        sol = h.getSolution()

        x: Optional[np.ndarray] = None
        y: Optional[np.ndarray] = None
        objective: Optional[float] = None

        if len(sol.col_value) == problem.n:
            x = np.asarray(sol.col_value, dtype=np.float64)
            objective = float(h.getObjectiveValue())
        if not problem.is_mip and len(sol.row_dual) == problem.m:
            y = np.asarray(sol.row_dual, dtype=np.float64)

        return SolveResult(
            status=status,
            x=x,
            y=y,
            objective=objective,
            wall_time=wall,
            raw_status=getattr(raw_status, "name", str(raw_status)),
        )

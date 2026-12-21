#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Zero-extra-dependency matrix driver backed by ``scipy.optimize``."""

from __future__ import annotations

import time
from typing import Any, Dict, FrozenSet, Optional, Tuple

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from prepshot.backends.problem import (
    MatrixProblem,
    SolveResult,
    TerminationStatus,
)


def _map_scipy_status(code: int) -> TerminationStatus:
    if code == 0:
        return TerminationStatus.OPTIMAL
    if code == 1:
        return TerminationStatus.ITERATION_LIMIT
    if code == 2:
        return TerminationStatus.INFEASIBLE
    if code == 3:
        return TerminationStatus.DUAL_INFEASIBLE
    if code == 4:
        return TerminationStatus.NUMERICAL_ERROR
    return TerminationStatus.OTHER_ERROR


class ScipyDriver:
    """Solve canonical LP/MILP problems via ``scipy.optimize.linprog``/``milp``."""

    name: str = "scipy"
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
        del warm_start
        t0 = time.perf_counter()
        is_max = problem.sense == "max"
        sign = -1.0 if is_max else 1.0
        c_eff = sign * problem.c

        scipy_opts: Dict[str, Any] = {"disp": not silent}
        for key, value in options.items():
            if key == "tol":
                scipy_opts["primal_feasibility_tolerance"] = float(value)
                scipy_opts["dual_feasibility_tolerance"] = float(value)
            else:
                scipy_opts[key] = value

        if problem.is_mip:
            return self._solve_mip(problem, c_eff, sign, scipy_opts, t0)
        return self._solve_lp(problem, c_eff, sign, scipy_opts, t0)

    def _solve_mip(
        self,
        problem: MatrixProblem,
        c_eff: np.ndarray,
        sign: float,
        scipy_opts: Dict[str, Any],
        t0: float,
    ) -> SolveResult:
        integrality = (
            problem.is_integer.astype(np.int8)
            if problem.is_integer is not None
            else np.zeros(problem.n, dtype=np.int8)
        )
        bounds = Bounds(lb=problem.l, ub=problem.u)
        constraints = (
            LinearConstraint(problem.A, problem.c_l, problem.c_u)
            if problem.m > 0
            else ()
        )
        res = milp(
            c=c_eff,
            integrality=integrality,
            bounds=bounds,
            constraints=constraints,
            options=scipy_opts,
        )
        wall = time.perf_counter() - t0
        status = _map_scipy_status(int(res.status))
        x = np.asarray(res.x, dtype=np.float64) if res.x is not None else None
        obj = (
            float(sign * res.fun + problem.obj_offset)
            if res.fun is not None
            else None
        )
        return SolveResult(
            status=status,
            x=x,
            y=None,
            objective=obj,
            wall_time=wall,
            raw_status=str(res.message),
        )

    def _solve_lp(
        self,
        problem: MatrixProblem,
        c_eff: np.ndarray,
        sign: float,
        scipy_opts: Dict[str, Any],
        t0: float,
    ) -> SolveResult:
        A = problem.A
        c_l = problem.c_l
        c_u = problem.c_u
        m = problem.m

        eq_mask = np.isfinite(c_l) & np.isfinite(c_u) & (c_l == c_u)
        le_mask = (~eq_mask) & np.isfinite(c_u)
        ge_mask = (~eq_mask) & np.isfinite(c_l)

        A_eq = A[eq_mask] if np.any(eq_mask) else None
        b_eq = c_u[eq_mask] if np.any(eq_mask) else None

        ub_mats = []
        ub_rhs = []
        n_le = int(np.count_nonzero(le_mask))
        n_ge = int(np.count_nonzero(ge_mask))
        if n_le > 0:
            ub_mats.append(A[le_mask])
            ub_rhs.append(c_u[le_mask])
        if n_ge > 0:
            ub_mats.append(-A[ge_mask])
            ub_rhs.append(-c_l[ge_mask])

        A_ub = sp.vstack(ub_mats, format="csr") if ub_mats else None
        b_ub = np.concatenate(ub_rhs) if ub_rhs else None

        lb_arg = np.where(np.isfinite(problem.l), problem.l, -np.inf)
        ub_arg = np.where(np.isfinite(problem.u), problem.u, np.inf)
        bounds = np.column_stack((lb_arg, ub_arg))

        res = linprog(
            c=c_eff,
            A_ub=A_ub,
            b_ub=b_ub,
            A_eq=A_eq,
            b_eq=b_eq,
            bounds=bounds,
            method="highs",
            options=scipy_opts,
        )
        wall = time.perf_counter() - t0
        status = _map_scipy_status(int(res.status))
        x = np.asarray(res.x, dtype=np.float64) if res.x is not None else None
        obj = (
            float(sign * res.fun + problem.obj_offset)
            if res.fun is not None
            else None
        )

        y: Optional[np.ndarray] = None
        if status == TerminationStatus.OPTIMAL:
            y = np.zeros(m, dtype=np.float64)
            if A_eq is not None and res.eqlin is not None and res.eqlin.marginals is not None:
                y[eq_mask] = np.asarray(res.eqlin.marginals, dtype=np.float64)
            if A_ub is not None and res.ineqlin is not None and res.ineqlin.marginals is not None:
                marg = np.asarray(res.ineqlin.marginals, dtype=np.float64)
                if n_le > 0:
                    y[le_mask] += marg[:n_le]
                if n_ge > 0:
                    # -A x <= -c_l has marginal <= 0; negate for A x >= c_l (>= 0)
                    y[ge_mask] -= marg[n_le:]
            if sign < 0.0:
                y = -y

        return SolveResult(
            status=status,
            x=x,
            y=y,
            objective=obj,
            wall_time=wall,
            raw_status=str(res.message),
        )

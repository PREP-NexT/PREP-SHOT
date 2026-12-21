#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Canonical matrix-form LP/MILP intermediate representation.

This module intentionally depends only on ``numpy`` and ``scipy`` so that
solver drivers (``cuopt``, ``highs_matrix``, ``scipy``, or external plugins)
remain decoupled from any algebraic modelling layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional

import numpy as np
import scipy.sparse as sp


class TerminationStatus(str, Enum):
    """Normalized solver termination status shared across all drivers."""

    OPTIMAL = "OPTIMAL"
    ALMOST_OPTIMAL = "ALMOST_OPTIMAL"
    INFEASIBLE = "INFEASIBLE"
    DUAL_INFEASIBLE = "DUAL_INFEASIBLE"
    INFEASIBLE_OR_UNBOUNDED = "INFEASIBLE_OR_UNBOUNDED"
    ITERATION_LIMIT = "ITERATION_LIMIT"
    TIME_LIMIT = "TIME_LIMIT"
    NUMERICAL_ERROR = "NUMERICAL_ERROR"
    OTHER_ERROR = "OTHER_ERROR"
    NOT_CALLED = "NOT_CALLED"


@dataclass
class MatrixProblem:
    """Canonical two-sided LP/MILP in CSR format.

    Formulation (for ``sense == "min"``; negate ``c``/``obj_offset`` for max)::

        min   c^T x + obj_offset
        s.t.  c_l <= A x <= c_u
              l   <=   x <= u
              x_j in Z  for j where is_integer[j] is True

    Unbounded entries use ``-np.inf`` and ``+np.inf``.
    """

    c: np.ndarray
    A: sp.csr_matrix
    c_l: np.ndarray
    c_u: np.ndarray
    l: np.ndarray
    u: np.ndarray
    obj_offset: float = 0.0
    sense: str = "min"
    is_integer: Optional[np.ndarray] = None
    name: str = ""

    def __post_init__(self) -> None:
        if self.sense not in ("min", "max"):
            raise ValueError(f"sense must be 'min' or 'max', got {self.sense!r}")
        if not sp.isspmatrix_csr(self.A):
            self.A = sp.csr_matrix(self.A, dtype=np.float64)
        self.c = np.ascontiguousarray(self.c, dtype=np.float64)
        self.c_l = np.ascontiguousarray(self.c_l, dtype=np.float64)
        self.c_u = np.ascontiguousarray(self.c_u, dtype=np.float64)
        self.l = np.ascontiguousarray(self.l, dtype=np.float64)
        self.u = np.ascontiguousarray(self.u, dtype=np.float64)
        self.obj_offset = float(self.obj_offset)
        if self.is_integer is not None:
            self.is_integer = np.ascontiguousarray(self.is_integer, dtype=bool)
            if self.is_integer.shape != (self.n,):
                raise ValueError(
                    f"is_integer shape {self.is_integer.shape} != ({self.n},)"
                )
        m, n = self.A.shape
        if self.c.shape != (n,) or self.l.shape != (n,) or self.u.shape != (n,):
            raise ValueError(
                f"Variable vector shapes c={self.c.shape}, l={self.l.shape}, "
                f"u={self.u.shape} do not match n={n}"
            )
        if self.c_l.shape != (m,) or self.c_u.shape != (m,):
            raise ValueError(
                f"Constraint bound shapes c_l={self.c_l.shape}, "
                f"c_u={self.c_u.shape} do not match m={m}"
            )

    @property
    def m(self) -> int:
        """Number of linear constraints."""
        return int(self.A.shape[0])

    @property
    def n(self) -> int:
        """Number of decision variables."""
        return int(self.A.shape[1])

    @property
    def nnz(self) -> int:
        """Number of structural nonzeros in A."""
        return int(self.A.nnz)

    @property
    def is_mip(self) -> bool:
        """True if at least one variable is constrained to be integer."""
        return bool(self.is_integer is not None and np.any(self.is_integer))


@dataclass
class SolveResult:
    """Result returned by any matrix solver driver.

    Dual sign convention (for ``sense == "min"`` on ``c_l <= A x <= c_u``):

    * ``y[i] <= 0`` when the upper constraint bound ``c_u[i]`` is active.
    * ``y[i] >= 0`` when the lower constraint bound ``c_l[i]`` is active.
    * Reduced costs satisfy ``r = c - A^T y``.

    This matches ``PyOptInterface`` (HiGHS/Gurobi/COPT/MOSEK), ``highspy``,
    and ``cuOpt`` identically so callers can extract shadow prices without
    backend-specific sign flips.
    """

    status: TerminationStatus
    x: Optional[np.ndarray] = None
    y: Optional[np.ndarray] = None
    objective: Optional[float] = None
    wall_time: float = 0.0
    raw_status: str = ""
    info: Dict[str, Any] = field(default_factory=dict)

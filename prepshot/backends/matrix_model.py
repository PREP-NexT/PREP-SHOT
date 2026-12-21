#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Direct-CSR ``MatrixModel`` duck-typed to the PyOptInterface Model API.

Allows every PREP-SHOT physical modelling module in ``prepshot/_model/``,
``prepshot/pcm.py``, and ``prepshot/output_data.py`` to build and solve
models on any matrix-native backend (``cuopt``, ``highs_matrix``, ``scipy``,
or external ``prepshot.solvers`` plugins) without modifying a single physical
constraint or forking ``PyOptInterface``.
"""

from __future__ import annotations

import itertools
import math
from array import array
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pyoptinterface as poi
import scipy.sparse as sp

from prepshot.backends.drivers import SolverDriver, get_driver
from prepshot.backends.problem import (
    MatrixProblem,
    SolveResult,
    TerminationStatus,
)

try:
    from pyoptinterface._src.tupledict import tupledict as _poi_tupledict
except ImportError:  # pragma: no cover
    _poi_tupledict = poi.tupledict


class MatrixConstraintIndex:
    """Lightweight handle returned by ``MatrixModel.add_linear_constraint``."""

    __slots__ = ("index",)

    def __init__(self, index: int) -> None:
        self.index = index

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, MatrixConstraintIndex)
            and self.index == other.index
        )

    def __hash__(self) -> int:
        return hash(self.index)

    def __repr__(self) -> str:
        return f"MatrixConstraintIndex({self.index})"


_STATUS_TO_POI = {
    TerminationStatus.OPTIMAL: poi.TerminationStatusCode.OPTIMAL,
    TerminationStatus.ALMOST_OPTIMAL: poi.TerminationStatusCode.ALMOST_OPTIMAL,
    TerminationStatus.INFEASIBLE: poi.TerminationStatusCode.INFEASIBLE,
    TerminationStatus.DUAL_INFEASIBLE: poi.TerminationStatusCode.DUAL_INFEASIBLE,
    TerminationStatus.INFEASIBLE_OR_UNBOUNDED: (
        poi.TerminationStatusCode.INFEASIBLE_OR_UNBOUNDED
    ),
    TerminationStatus.ITERATION_LIMIT: poi.TerminationStatusCode.ITERATION_LIMIT,
    TerminationStatus.TIME_LIMIT: poi.TerminationStatusCode.TIME_LIMIT,
    TerminationStatus.NUMERICAL_ERROR: poi.TerminationStatusCode.NUMERICAL_ERROR,
    TerminationStatus.OTHER_ERROR: poi.TerminationStatusCode.OTHER_ERROR,
    TerminationStatus.NOT_CALLED: poi.TerminationStatusCode.OPTIMIZE_NOT_CALLED,
}


def _extract_linear(expr: Any) -> Tuple[Any, Any, float]:
    """Extract ``(var_indices, coefficients, constant)`` from a PoI expression."""
    if isinstance(expr, poi.ScalarAffineFunction):
        return expr.variables, expr.coefficients, float(expr.constant or 0.0)
    if isinstance(expr, poi.ExprBuilder):
        if expr.degree() > 1:
            raise ValueError(
                "Quadratic expressions are not supported by matrix solver "
                "backends."
            )
        saf = poi.ScalarAffineFunction(expr)
        return saf.variables, saf.coefficients, float(saf.constant or 0.0)
    if isinstance(expr, poi.VariableIndex):
        return (expr.index,), (1.0,), 0.0
    if isinstance(expr, (int, float, np.number)):
        return (), (), float(expr)
    if hasattr(poi, "ScalarQuadraticFunction") and isinstance(
        expr, poi.ScalarQuadraticFunction
    ):
        raise ValueError(
            "Quadratic expressions are not supported by matrix solver backends."
        )
    raise TypeError(f"Unsupported expression type for MatrixModel: {type(expr)!r}")


class MatrixModel:
    """PyOptInterface-compatible LP/MILP model assembling CSR directly.

    Row nonzeros are accumulated straight into typed ``array.array`` buffers
    (``'i'`` for indices/indptr, ``'d'`` for values) and converted zero-copy
    to a canonical ``scipy.sparse.csr_matrix`` on ``optimize()``.
    """

    def __init__(
        self,
        driver: Union[str, SolverDriver],
        *,
        solver_path: Optional[str] = None,
    ) -> None:
        if isinstance(driver, str):
            self._driver: SolverDriver = get_driver(
                driver, solver_path=solver_path
            )
        else:
            self._driver = driver

        # Variables
        self._n_vars: int = 0
        self._var_lb = array("d")
        self._var_ub = array("d")
        self._var_is_int = bytearray()
        self._has_int: bool = False
        self._var_names: Dict[int, str] = {}
        self._primal_start: Dict[int, float] = {}

        # Constraints (direct CSR buffers)
        self._n_cons: int = 0
        self._indptr = array("i", [0])
        self._indices = array("i")
        self._data = array("d")
        self._con_lb = array("d")
        self._con_ub = array("d")
        self._con_names: Dict[int, str] = {}
        # Tracks in-place edits via set_normalized_coefficient (e.g. head iteration)
        self._coeff_overrides: Dict[Tuple[int, int], float] = {}
        self._pending_overrides: Dict[Tuple[int, int], float] = {}

        # Objective
        self._obj_vars: List[int] = []
        self._obj_coefs: List[float] = []
        self._obj_offset: float = 0.0
        self._obj_sense = poi.ObjectiveSense.Minimize

        # Solver configuration and cached compile/solve state
        self._options: Dict[str, Any] = {}
        self._silent: bool = False
        self._name: str = ""
        self._structure_dirty: bool = True
        self._cached_A: Optional[sp.csr_matrix] = None
        self._result: Optional[SolveResult] = None

    # ------------------------------------------------------------------
    # Variable construction

    def add_variable(
        self,
        lb: float = -math.inf,
        ub: float = math.inf,
        domain: Any = poi.VariableDomain.Continuous,
        name: str = "",
    ) -> poi.VariableIndex:
        idx = self._n_vars
        self._n_vars += 1

        lb_f = float(lb)
        ub_f = float(ub)
        if domain == poi.VariableDomain.Continuous:
            is_int = 0
        elif domain == poi.VariableDomain.Integer:
            is_int = 1
            self._has_int = True
        elif domain == poi.VariableDomain.Binary:
            is_int = 1
            self._has_int = True
            lb_f = max(lb_f, 0.0)
            ub_f = min(ub_f, 1.0)
        else:
            raise ValueError(
                f"Unsupported variable domain for MatrixModel: {domain!r}"
            )

        self._var_lb.append(lb_f)
        self._var_ub.append(ub_f)
        self._var_is_int.append(is_int)
        if name:
            self._var_names[idx] = str(name)
        self._structure_dirty = True
        return poi.VariableIndex(idx)

    def add_variables(
        self,
        *coords: Any,
        lb: float = -math.inf,
        ub: float = math.inf,
        domain: Any = poi.VariableDomain.Continuous,
        name: str = "",
    ) -> Any:
        if not coords:
            raise ValueError("add_variables requires at least one coordinate set")
        d = _poi_tupledict()
        if len(coords) == 1:
            for k in coords[0]:
                vname = f"{name}[{k}]" if name else ""
                d[k] = self.add_variable(
                    lb=lb, ub=ub, domain=domain, name=vname
                )
        else:
            for key in itertools.product(*coords):
                vname = f"{name}[{key}]" if name else ""
                d[key] = self.add_variable(
                    lb=lb, ub=ub, domain=domain, name=vname
                )
        return d

    # ------------------------------------------------------------------
    # Constraint & objective construction

    def add_linear_constraint(
        self,
        expr: Any,
        arg1: Any,
        arg2: Any = None,
        *,
        name: str = "",
    ) -> MatrixConstraintIndex:
        vs, cs, const = _extract_linear(expr)

        # Support both (expr, sense, rhs) and ranged (expr, (lb, ub))
        if isinstance(arg1, tuple) and arg2 is None:
            lb_raw, ub_raw = arg1
            cl = float(lb_raw) - const
            cu = float(ub_raw) - const
        elif arg1 == poi.ConstraintSense.Equal:
            rhs = float(arg2) - const
            cl = rhs
            cu = rhs
        elif arg1 == poi.ConstraintSense.LessEqual:
            cl = -math.inf
            cu = float(arg2) - const
        elif arg1 == poi.ConstraintSense.GreaterEqual:
            cl = float(arg2) - const
            cu = math.inf
        elif arg1 == poi.ConstraintSense.Within:
            lb_raw, ub_raw = arg2
            cl = float(lb_raw) - const
            cu = float(ub_raw) - const
        else:
            raise ValueError(f"Unsupported constraint sense: {arg1!r}")

        row = self._n_cons
        self._n_cons += 1
        if vs:
            self._indices.extend(vs)
            self._data.extend(cs)
        self._indptr.append(len(self._indices))
        self._con_lb.append(cl)
        self._con_ub.append(cu)
        if name:
            self._con_names[row] = str(name)
        self._structure_dirty = True
        return MatrixConstraintIndex(row)

    def set_objective(
        self,
        expr: Any,
        sense: Any = poi.ObjectiveSense.Minimize,
    ) -> None:
        vs, cs, const = _extract_linear(expr)
        self._obj_vars = list(vs)
        self._obj_coefs = [float(v) for v in cs]
        self._obj_offset = const
        self._obj_sense = sense

    # ------------------------------------------------------------------
    # Post-build mutations (head_iteration.py, pcm.py)

    def set_normalized_coefficient(
        self,
        con: MatrixConstraintIndex,
        var: poi.VariableIndex,
        coeff: float,
    ) -> None:
        row = con.index
        col = var.index
        if row < 0 or row >= self._n_cons:
            raise IndexError(f"Constraint index out of range: {row}")
        if col < 0 or col >= self._n_vars:
            raise IndexError(f"Variable index out of range: {col}")
        self._coeff_overrides[(row, col)] = float(coeff)
        self._pending_overrides[(row, col)] = float(coeff)

    def set_variable_attribute(
        self, var: poi.VariableIndex, attr: Any, value: Any
    ) -> None:
        idx = var.index
        if attr == poi.VariableAttribute.LowerBound:
            self._var_lb[idx] = float(value)
        elif attr == poi.VariableAttribute.UpperBound:
            self._var_ub[idx] = float(value)
        elif attr == poi.VariableAttribute.Domain:
            if value == poi.VariableDomain.Continuous:
                self._var_is_int[idx] = 0
                self._has_int = any(self._var_is_int)
            elif value == poi.VariableDomain.Integer:
                self._var_is_int[idx] = 1
                self._has_int = True
            elif value == poi.VariableDomain.Binary:
                self._var_is_int[idx] = 1
                self._has_int = True
                self._var_lb[idx] = max(self._var_lb[idx], 0.0)
                self._var_ub[idx] = min(self._var_ub[idx], 1.0)
            else:
                raise ValueError(f"Unsupported variable domain: {value!r}")
        elif attr == poi.VariableAttribute.PrimalStart:
            self._primal_start[idx] = float(value)
        elif attr == poi.VariableAttribute.Name:
            self._var_names[idx] = str(value)
        else:
            raise AttributeError(f"Unsupported VariableAttribute: {attr!r}")

    def get_variable_attribute(
        self, var: poi.VariableIndex, attr: Any
    ) -> Any:
        idx = var.index
        if attr == poi.VariableAttribute.LowerBound:
            return float(self._var_lb[idx])
        if attr == poi.VariableAttribute.UpperBound:
            return float(self._var_ub[idx])
        if attr == poi.VariableAttribute.Value:
            return self.get_value(var)
        if attr == poi.VariableAttribute.Domain:
            return (
                poi.VariableDomain.Integer
                if self._var_is_int[idx]
                else poi.VariableDomain.Continuous
            )
        if attr == poi.VariableAttribute.Name:
            return self._var_names.get(idx, "")
        raise AttributeError(f"Unsupported VariableAttribute: {attr!r}")

    # ------------------------------------------------------------------
    # Solver options & model attributes

    def set_raw_parameter(self, name: str, value: Any) -> None:
        self._options[name] = value

    def set_model_attribute(self, attr: Any, value: Any) -> None:
        if attr == poi.ModelAttribute.Silent:
            self._silent = bool(value)
        elif attr == poi.ModelAttribute.TimeLimitSec:
            self._options["time_limit"] = float(value)
        elif attr == poi.ModelAttribute.NumberOfThreads:
            self._options["threads"] = int(value)
        elif attr == poi.ModelAttribute.Name:
            self._name = str(value)
        elif attr == poi.ModelAttribute.ObjectiveSense:
            self._obj_sense = value
        else:
            self._options[str(attr)] = value

    def get_model_attribute(self, attr: Any) -> Any:
        if attr == poi.ModelAttribute.TerminationStatus:
            if self._result is None:
                return poi.TerminationStatusCode.OPTIMIZE_NOT_CALLED
            return _STATUS_TO_POI.get(
                self._result.status, poi.TerminationStatusCode.OTHER_ERROR
            )
        if attr == poi.ModelAttribute.ObjectiveValue:
            if self._result is None or self._result.objective is None:
                raise RuntimeError("No objective value available")
            return float(self._result.objective)
        if attr == poi.ModelAttribute.SolveTimeSec:
            return float(self._result.wall_time) if self._result else 0.0
        if attr == poi.ModelAttribute.RawStatusString:
            return self._result.raw_status if self._result else ""
        if attr == poi.ModelAttribute.SolverName:
            return self._driver.name
        if attr == poi.ModelAttribute.Silent:
            return self._silent
        if attr == poi.ModelAttribute.ObjectiveSense:
            return self._obj_sense
        raise AttributeError(f"Unsupported ModelAttribute: {attr!r}")

    # ------------------------------------------------------------------
    # Matrix assembly & solve

    def _build_csr(self) -> sp.csr_matrix:
        if self._structure_dirty or self._cached_A is None:
            indptr = np.frombuffer(self._indptr, dtype=np.int32).copy()
            indices = np.frombuffer(self._indices, dtype=np.int32).copy()
            data = np.frombuffer(self._data, dtype=np.float64).copy()
            A = sp.csr_matrix(
                (data, indices, indptr),
                shape=(self._n_cons, self._n_vars),
                dtype=np.float64,
            )
            A.sum_duplicates()
            A.eliminate_zeros()
            A.sort_indices()
            self._cached_A = A
            self._structure_dirty = False
            overrides_to_apply = dict(self._coeff_overrides)
        else:
            A = self._cached_A
            overrides_to_apply = dict(self._pending_overrides)

        if overrides_to_apply:
            missing_rows: List[int] = []
            missing_cols: List[int] = []
            missing_vals: List[float] = []
            indptr = A.indptr
            indices = A.indices
            data = A.data
            for (row, col), val in overrides_to_apply.items():
                start = indptr[row]
                end = indptr[row + 1]
                pos = int(np.searchsorted(indices[start:end], col))
                if start + pos < end and indices[start + pos] == col:
                    data[start + pos] = val
                elif val != 0.0:
                    missing_rows.append(row)
                    missing_cols.append(col)
                    missing_vals.append(val)
            if missing_rows:
                add_mat = sp.csr_matrix(
                    (
                        np.asarray(missing_vals, dtype=np.float64),
                        (
                            np.asarray(missing_rows, dtype=np.int32),
                            np.asarray(missing_cols, dtype=np.int32),
                        ),
                    ),
                    shape=A.shape,
                    dtype=np.float64,
                )
                A = (A + add_mat).tocsr()
                A.sum_duplicates()
                A.sort_indices()
                self._cached_A = A
            self._pending_overrides.clear()

        return A

    def to_matrix_problem(self) -> MatrixProblem:
        """Assemble and return the canonical ``MatrixProblem``."""
        A = self._build_csr()
        c = np.zeros(self._n_vars, dtype=np.float64)
        if self._obj_vars:
            np.add.at(c, self._obj_vars, self._obj_coefs)

        lb = np.frombuffer(self._var_lb, dtype=np.float64).copy()
        ub = np.frombuffer(self._var_ub, dtype=np.float64).copy()
        cl = np.frombuffer(self._con_lb, dtype=np.float64).copy()
        cu = np.frombuffer(self._con_ub, dtype=np.float64).copy()
        is_int = (
            np.frombuffer(self._var_is_int, dtype=np.bool_).copy()
            if self._has_int
            else None
        )
        sense = (
            "max"
            if self._obj_sense == poi.ObjectiveSense.Maximize
            else "min"
        )
        return MatrixProblem(
            c=c,
            A=A,
            c_l=cl,
            c_u=cu,
            l=lb,
            u=ub,
            obj_offset=self._obj_offset,
            sense=sense,
            is_integer=is_int,
            name=self._name,
        )

    def optimize(self) -> None:
        problem = self.to_matrix_problem()
        if problem.is_mip and "milp" not in self._driver.capabilities:
            raise ValueError(
                f"Solver '{self._driver.name}' does not support integer "
                f"variables (MILP). Switch to a MILP-capable solver "
                f"('cuopt', 'highs', 'gurobi', 'scipy') or set "
                f"uc_relaxation='continuous'."
            )

        warm_start: Optional[Tuple[Optional[np.ndarray], Optional[np.ndarray]]] = None
        if "warm_start" in self._driver.capabilities:
            x0: Optional[np.ndarray] = None
            y0: Optional[np.ndarray] = None
            if (
                self._result is not None
                and self._result.x is not None
                and len(self._result.x) == problem.n
            ):
                x0 = self._result.x
            if (
                self._result is not None
                and self._result.y is not None
                and len(self._result.y) == problem.m
            ):
                y0 = self._result.y
            if self._primal_start:
                x0 = np.zeros(problem.n, dtype=np.float64) if x0 is None else x0.copy()
                for idx, val in self._primal_start.items():
                    if idx < problem.n:
                        x0[idx] = val
            if x0 is not None or y0 is not None:
                warm_start = (x0, y0)

        self._result = self._driver.solve(
            problem,
            dict(self._options),
            silent=self._silent,
            warm_start=warm_start,
        )

    @property
    def last_result(self) -> Optional[SolveResult]:
        """Return the raw ``SolveResult`` from the most recent ``optimize()``."""
        return self._result

    # ------------------------------------------------------------------
    # Solution extraction

    def get_value(self, expr: Any) -> float:
        if isinstance(expr, (int, float, np.number)):
            return float(expr)
        if self._result is None or self._result.x is None:
            raise RuntimeError(
                f"Primal solution is not available from solver '{self._driver.name}'."
            )
        x = self._result.x
        if isinstance(expr, poi.VariableIndex):
            return float(x[expr.index])
        if isinstance(expr, poi.ExprBuilder):
            saf = poi.ScalarAffineFunction(expr)
        elif isinstance(expr, poi.ScalarAffineFunction):
            saf = expr
        else:
            raise TypeError(f"Unsupported expression in get_value: {type(expr)!r}")

        vs = saf.variables
        cs = saf.coefficients
        total = float(saf.constant or 0.0)
        n_terms = len(vs)
        if n_terms == 0:
            return total
        if n_terms < 32:
            for idx, coef in zip(vs, cs):
                total += coef * float(x[idx])
            return total
        return total + float(np.dot(cs, x[vs]))

    def get_constraint_dual(self, con: MatrixConstraintIndex) -> float:
        if self._result is None or self._result.y is None:
            raise RuntimeError(
                f"Dual solution is not available from solver '{self._driver.name}'."
            )
        return float(self._result.y[con.index])

    def get_constraint_attribute(
        self, con: MatrixConstraintIndex, attr: Any
    ) -> Any:
        if attr == poi.ConstraintAttribute.Dual:
            return self.get_constraint_dual(con)
        if attr == poi.ConstraintAttribute.Primal:
            if self._result is None or self._result.x is None:
                raise RuntimeError("Primal solution is not available.")
            A = self._build_csr()
            row = con.index
            start, end = A.indptr[row], A.indptr[row + 1]
            return float(
                np.dot(A.data[start:end], self._result.x[A.indices[start:end]])
            )
        if attr == poi.ConstraintAttribute.Name:
            return self._con_names.get(con.index, "")
        raise AttributeError(f"Unsupported ConstraintAttribute: {attr!r}")

    def get_constraint_raw_attribute_double(
        self, con: MatrixConstraintIndex, name: str
    ) -> float:
        if name.lower() in ("pi", "dual"):
            return self.get_constraint_dual(con)
        raise AttributeError(
            f"Unsupported raw constraint attribute {name!r} on MatrixModel"
        )

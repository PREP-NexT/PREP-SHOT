#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains solver creation, parameter binding, and solve entrypoints."""

import pyoptinterface as poi
from pyoptinterface import copt, gurobi, highs, mosek

from prepshot._model.head_iteration import run_model_iteration
from prepshot.backends import get_solver_backend
from prepshot.logs import timer

_SOLVER_META_KEYS = ("solver", "solver_path", "backend")


def get_solver(params: dict) -> object:
    """Retrieve a solver factory (providing ``.Model()``) based on parameters.

    Parameters
    ----------
    params : dict
        Configuration dictionary with ``params['solver']`` details. Supports
        ``PyOptInterface`` solvers (``highs``, ``gurobi``, ``copt``, ``mosek``,
        ``xpress``) as well as matrix-native solvers (``cuopt``,
        ``highs_matrix``, ``scipy``, or installed ``prepshot.solvers``
        plugins) via ``backend="auto" | "poi" | "matrix"``.

    Returns
    -------
    object
        Solver factory exposing ``.Model()``.
    """
    return get_solver_backend(
        params,
        poi_solver_overrides={
            "mosek": mosek,
            "gurobi": gurobi,
            "highs": highs,
            "copt": copt,
        },
    )


def set_solver_parameters(model: object) -> None:
    """Set solver-specific parameters for the model.

    Parameters
    ----------
    model : object
        Model to configure.
    """
    for key, value in model.params["solver"].items():
        if key not in _SOLVER_META_KEYS:
            model.set_raw_parameter(key, value)


@timer
def solve_model(model: object, params: dict) -> bool:
    """Solve the model using the provided parameters.

    Parameters
    ----------
    model : object
        Model to solve.
    params : dict
        Configuration parameters for solving the model.

    Returns
    -------
    bool
        True if the model is solved optimally, False otherwise.
    """
    if params["isinflow"]:
        error_threshold = params["error_threshold"]
        iteration_number = params["iteration_number"]
        return run_model_iteration(
            model, params, error_threshold, iteration_number
        )
    model.optimize()
    try:
        status = model.get_model_attribute(poi.ModelAttribute.TerminationStatus)
    except AttributeError:
        # Older pyoptinterface releases raise AttributeError("Infeasible")
        # inside highs.get_terminationstatus when HiGHS reports infeasibility.
        return False
    if status != poi.TerminationStatusCode.OPTIMAL:
        return False
    return True

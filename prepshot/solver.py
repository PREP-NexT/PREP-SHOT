#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains solver creation, parameter binding, and solve entrypoints."""

import importlib

import pyoptinterface as poi

from prepshot._model.head_iteration import run_model_iteration
from prepshot.backends import apply_solver_parameters, get_solver_backend
from prepshot.backends.poi_backend import POI_SOLVERS
from prepshot.logs import timer


def __getattr__(name: str) -> object:
    """Lazily expose PyOptInterface solver submodules (e.g. ``solver.highs``).

    Avoids eagerly importing unused commercial solver wrappers (such as
    ``copt``, ``gurobi``, or ``mosek``) when running with ``highs``.
    """
    if name in POI_SOLVERS:
        mod = importlib.import_module(f"pyoptinterface.{name}")
        globals()[name] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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
    overrides = {
        name: globals()[name]
        for name in POI_SOLVERS
        if name in globals()
    }
    return get_solver_backend(
        params,
        poi_solver_overrides=overrides or None,
    )


def set_solver_parameters(model: object) -> None:
    """Set solver-specific parameters for the model.

    Parameters
    ----------
    model : object
        Model to configure.
    """
    apply_solver_parameters(model, model.params["solver"])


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

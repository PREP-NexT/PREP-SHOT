#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains utility functions related to the head iteration.
"""

import datetime
import logging
from typing import Tuple, List, Dict, Any

import numpy as np
import pandas as pd

import pyoptinterface as poi

from prepshot.utils import interpolate_z_by_q_or_s

def initialize_waterhead(
    stations : List[str], year : List[int],
    month : List[int], hour : List[int],
    params : Dict[str, Any]
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Initialize water head.

    Parameters
    ----------
    stations : List[str]
        List of stations.
    year : List[int]
        List of years.
    month : List[int] 
        List of months.
    hour : List[int] 
        List of hours.
    params : Dict[str, Any]
        Dictionary of parameters for the model.

    Returns
    -------
    Tuple[pd.DataFrame, pd.DataFrame]
        A tuple of two pandas.DataFrame objects, the first one is 
        the old water head, the second one is the new water head.
    """
    old_waterhead = pd.DataFrame(
        index=stations,
        columns=pd.MultiIndex.from_product(
            [year, month, hour], names=['year', 'month', 'hour']
        )
    )
    new_waterhead = old_waterhead.copy(deep=True)

    for s in stations:
        old_waterhead.loc[s, :] = [
            params['reservoir_head'][s]
        ] * (len(hour) * len(month) * len(year))
    return old_waterhead, new_waterhead

def compute_error(
    old_waterhead : pd.DataFrame, new_waterhead : pd.DataFrame
) -> float:
    """Calculate the error of the water head.

    Parameters
    ----------
    old_waterhead : pandas.DataFrame
        The water head before the solution.
    new_waterhead : pandas.DataFrame
        The water head after the solution.

    Returns
    -------
    float
        The error of the water head.
    """
    denom = new_waterhead.where(new_waterhead > 0, 1.0)
    error = (
        abs(new_waterhead - old_waterhead)
        / denom
    ).mean(axis='columns').mean()
    return float(error)

def process_model_solution(
    model : object, stations : List[str], year : List[int], month : List[int],
    hour : List[int], params : Dict[str, Any],
    old_waterhead : pd.DataFrame, new_waterhead : pd.DataFrame
) -> bool:
    """Process the solution of the model, updating the water head data.

    Parameters
    ----------
    model : object
        Model to be solved.
    stations : list
        List  f hydropower stations.
    year : list
        List of years.
    month : list
        List of months.
    hour : list
        List of hours.
    params : dict
        Dictionary of parameters for the model.
    old_waterhead : pandas.DataFrame
        The water head before the solution.
    new_waterhead : pandas.DataFrame
        The water head after the solution.

    Returns
    -------
    bool
        True if the model is solved, False otherwise.
    """
    head_arr = old_waterhead.to_numpy(dtype=float, copy=False)
    row_pos = {s: i for i, s in enumerate(old_waterhead.index)}
    col_pos = {col: j for j, col in enumerate(old_waterhead.columns)}
    eff_map = params['reservoir_coefficient']
    output_cons = model.output_calc_cons
    genflow = model.genflow
    set_coeff = model.set_normalized_coefficient
    for s in stations:
        head_row = head_arr[row_pos[s]]
        neg_eff = -eff_map[s] * 1e-3
        for y in year:
            for m in month:
                for h in hour:
                    set_coeff(
                        output_cons[s, h, m, y],
                        genflow[s, h, m, y],
                        neg_eff * float(head_row[col_pos[(y, m, h)]]),
                    )
    # Solve the model and check the solution status.
    # Only enable solver console logging by default when the user has not
    # explicitly configured a solver-specific logging/silence option.
    _log_option_keys = {
        "output_flag",
        "outputflag",
        "log_to_console",
        "logtoconsole",
        "logging",
        "outputlog",
        "verbose",
        "disp",
        "silent",
        "log",
        "msk_ipar_log",
    }
    solver_cfg = params.get("solver") or {}
    has_explicit_log_opt = any(
        str(k).strip().lower() in _log_option_keys for k in solver_cfg
    )
    if not has_explicit_log_opt:
        model.set_model_attribute(poi.ModelAttribute.Silent, False)
    model.optimize() # add log into log file
    try:
        status = model.get_model_attribute(poi.ModelAttribute.TerminationStatus)
    except AttributeError as exc:
        # Older pyoptinterface releases raise AttributeError("Infeasible")
        # inside highs.get_terminationstatus when HiGHS reports infeasibility.
        import logging as _lg
        _lg.warning(
            "head_iteration: solver termination status lookup raised %r "
            "(non-optimal/infeasible) -- returning False.", exc
        )
        return False
    if status != poi.TerminationStatusCode.OPTIMAL:
        # Log the actual status so CI failures are diagnostic rather
        # than just "solve_model returned False". HiGHS occasionally
        # reports near-optimal-but-not-strictly-optimal codes on
        # numerically conditioned problems; knowing which one tells
        # us whether to widen the tolerance or fix the formulation.
        import logging as _lg
        _lg.warning(
            "head_iteration: solver termination status %r != OPTIMAL "
            "-- returning False from process_model_solution.", status
        )
        return False
    if params['iteration_number'] <= 1:
        # If fixed head is True, do not update water head.
        return True
    # Iterate over each station (station_id is now a tech name string).
    storage_scale = float(getattr(model, '_storage_scale', 1.0))
    for station_id in stations:
        outflow = np.array([[
            [model.get_value(model.outflow[station_id, h, m, y]) for h in hour]
            for m in month] for y in year]
        )
        storage = np.array([[
            [model.get_value(model.storage_reservoir[station_id, h, m, y])
             * storage_scale
            for h in model.hour_p] for m in month] for y in year]
        )

        tail = interpolate_z_by_q_or_s(
            station_id, outflow,
            params['reservoir_tailrace_level_discharge_function']
        )
        storage = interpolate_z_by_q_or_s(
            station_id, storage,
            params['reservoir_forebay_level_volume_function']
        )

        # Calculate the new water head. Use positional slicing (``:-1``)
        # instead of value-based (``:hour[-1]``): the third axis has
        # length ``len(hour) + 1`` regardless of what numbers ``hour``
        # contains, so ``:-1`` always pairs correctly with ``1:``. The
        # old form happened to work only when hour starts at 1 with step
        # 1 (CEM default); PCM windows whose hour ranges don't start at
        # 1 would silently produce a shape mismatch.
        fore = (storage[:, :, :-1] + storage[:, :, 1:]) / 2
        h = np.maximum(fore - tail, 0)
        new_waterhead.loc[station_id, :] = h.ravel()
    return True

def run_model_iteration(
    model : object, params : Dict[str, Any],
    error_threshold=0.001, max_iterations=5
) -> bool:
    """Run the model iteratively.

    Parameters
    ----------
    model : object 
        Model to be solved.
    params : dict
        Dictionary of parameters for the model.
    error_threshold : float, optional
        The error threshold, by default 0.001
    max_iterations : int, optional
        The maximum number of iterations, by default 5

    Returns
    -------
    bool
        True if the model is solved, False otherwise.
    """
    logging.info(
        'Starting iteration recorded at %s.', 
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    # Initialize water head.
    stations, years, months, hours =                                          \
        params['station_id'], params['year'], params['month'], params['hour']
    old_waterhead, new_waterhead = initialize_waterhead(
        stations, years, months, hours, params
    )

    # Variables for iteration.
    error = 1
    errors = []
    # Perform water head iteration.
    for iteration in range(1, max_iterations+1):
        alpha = 1 / iteration
        success = process_model_solution(
            model, stations, years, months, hours, params,
            old_waterhead, new_waterhead
        )
        if not success:
            return False

        # Calculate error.
        if  max_iterations <= 1:
            logging.warning(
                "Maximum iteration is set to 1 and " 
                + "the model will be solved with fixed head."
            )
            error = 0
        else:
            error = compute_error(old_waterhead, new_waterhead)
        errors.append(error)
        logging.info('Water head error: %.2f%%', error * 100)
        if error < error_threshold:
            return True

        # Update old water head for next iteration.
        old_waterhead += alpha * (new_waterhead - old_waterhead)

    logging.warning(
        "Ending iteration recorded at %s."
        + "Failed to converge. Maximum iteration exceeded.",
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    return True

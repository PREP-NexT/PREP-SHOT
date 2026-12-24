#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains functions to set up logging for the model run and to log
the start and end of functions.
"""

import logging
import time
from typing import Any, Union
from pathlib import Path
from functools import wraps


def setup_logging(log_dir : Union[str, Path] = 'log') -> None:
    """Set up logging configuration for the model run.

    Parameters
    ----------
    log_dir : str or Path, optional
        Directory where the timestamped log file is created. Defaults
        to ``'log'`` in the current working directory.
    """
    # Ensure the log directory itself exists. (The previous version
    # called .parent.mkdir(...) which only created the parent, not
    # `log/` itself.) The directory is no longer tracked in git --
    # set_up creates it lazily for each run.
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_time = time.strftime("%Y-%m-%d-%H-%M-%S")
    log_file = log_dir / f'main_{log_time}.log'

    logging.basicConfig(
        filename=log_file,
        level=logging.INFO,
        format='%(asctime)s %(levelname)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        force=True
    )

    # Set up console logging.
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s', '%Y-%m-%d %H:%M:%S'
    ))
    logging.getLogger().addHandler(console)

def log_parameter_info(config_data : dict) -> None:
    """Log key parameters used for the model.

    Parameters
    ----------
    config_data : dict
        Dictionary containing configuration data for the model.
    """
    logging.info(
        "Set parameter solver to value %s",
        config_data['solver_parameters']['solver']
    )
    logging.info(
        "Set parameter input folder to value %s",
        config_data['general_parameters']['input_folder']
    )
    logging.info(
        "Set parameter output_filename to value %s.nc",
        config_data['general_parameters']['output_filename']
    )
    logging.info(
        "Set parameter time_length to value %s",
        config_data['general_parameters']['hour']
    )
    base_year = config_data['general_parameters'].get('base_year')
    if base_year is not None:
        logging.info(
            "Set parameter base_year to value %s",
            base_year
        )

def timer(func : object) -> Any:
    """Decorator to log the start and end of a function and its runtime.

    Parameters
    ----------
    func : function
        The function to be decorated.

    Returns
    ----------
    Any
        The return value of decorated function.
    """
    @wraps(func)
    def wrapper(*args, **kwargs):
        logging.info("Start running %s", repr(func.__name__))
        start_time = time.time()
        result = func(*args, **kwargs)
        run_time = time.time() - start_time
        logging.info(
            "Finished %s in %.2f secs", repr(func.__name__),
            run_time
        )
        return result
    return wrapper

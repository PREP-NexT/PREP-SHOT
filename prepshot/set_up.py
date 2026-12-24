#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains functions for setting parameters and configuring
logging. 
"""

import logging
import argparse
from os import path, makedirs
from pathlib import Path
from typing import Dict, List, Any, Optional, Union

from prepshot.load_data import load_json, extract_config_data, process_data
from prepshot.logs import setup_logging, log_parameter_info


def parse_cli_arguments(
    params_list : List[str],
    argv : Optional[List[str]] = None,
) -> argparse.Namespace:
    """Parse command-line arguments from a list of names of parameters.

    Uses ``parse_known_args`` so unknown flags injected by host runners
    (such as Jupyter/IPython ``-f kernel.json`` or pytest options) do not
    abort programmatic ``initialize_environment`` calls.

    Parameters
    ----------
    params_list : List[str]
        List of parameters.
    argv : List[str], optional
        Explicit argument list to parse (e.g. ``[]`` to ignore ``sys.argv``).
        Defaults to ``None`` (reads ``sys.argv[1:]``).

    Returns
    -------
    argparse.Namespace
        Parsed command-line arguments.
    """
    parser = argparse.ArgumentParser(
        description='Command-line arguments parser'
    )
    for param in params_list:
        parser.add_argument(
            f'--{param}', type=str, default=None,
            help=f'Suffix of input parameters: {param}'
        )
    known_args, _unknown = parser.parse_known_args(argv)
    return known_args


def initialize_environment(
    config_files : Union[str, Path, Dict[str, str]],
    cli_args : Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Load configuration data, set up logging, and process input parameters.

    Parameters
    ----------
    config_files : str, Path, or Dict[str, str]
        Either a path to a scenario directory containing ``config.json``
        and ``params.json``, or a dictionary with keys ``'filepath'``,
        ``'config_filename'``, and ``'params_filename'``.
    cli_args : List[str], optional
        Optional explicit CLI override arguments (e.g. ``['--demand=high']``
        or ``[]``). When ``None`` (default), parses known scenario flags
        from ``sys.argv[1:]``.

    Returns
    -------
    Dict[str, Any]
        Dictionary containing the global parameters.
    """
    if isinstance(config_files, (str, Path)):
        root = path.abspath(str(config_files))
        config_files = {
            'filepath': root,
            'config_filename': path.join(root, 'config.json'),
            'params_filename': path.join(root, 'params.json'),
        }

    params_filename = config_files['params_filename']
    config_filename = config_files['config_filename']
    filepath = path.abspath(config_files['filepath'])

    config_data = load_json(config_filename)
    required_config_data = extract_config_data(config_data)

    setup_logging(log_dir=Path(filepath) / 'log')
    log_parameter_info(config_data)

    params = load_json(params_filename)
    # Underscore-prefixed keys (e.g. _schema_version) are metadata stamps,
    # not input-file descriptors; skip them when iterating params.
    file_param_keys = [k for k in params if not k.startswith("_")]
    # CLI arguments are registered by param-key name (the dict key in
    # params.json), not by file_name -- the two can diverge after a file
    # rename (e.g. key='existing_fleet', file_name='fleet_existing'). The
    # CLI value is appended as a suffix to the file_name, so users still
    # opt into a scenario via --<param_key> <suffix>.
    args = parse_cli_arguments(file_param_keys, argv=cli_args)

    # Determine the input folder path.
    input_filename = str(config_data['general_parameters']['input_folder'])
    input_filepath = path.join(filepath, input_filename)

    # Update params with command-line arguments if provided.
    for param in file_param_keys:
        if getattr(args, param) is not None:
            params[param]["file_name"] = params[param]["file_name"] \
                + f"_{getattr(args, param)}"

    # Load and process params data (pass base_year before compute_cost_factors)
    params = process_data(
        params,
        input_filepath,
        base_year=required_config_data.get('base_year'),
    )
    params['command_line_args'] = args

    # Combine the configuration data with processed parameter data.
    params.update(required_config_data)

    # Resolve output folder relative to the scenario directory so library
    # calls from another working directory never litter CWD with outputs.
    raw_output_folder = str(config_data['general_parameters']['output_folder'])
    if path.isabs(raw_output_folder):
        output_folder = raw_output_folder
    else:
        output_folder = path.join(filepath, raw_output_folder)
    if not path.exists(output_folder):
        makedirs(output_folder)
        logging.warning(
            "Folder %s created", output_folder
        )

    # Determine the output filename.
    output_filename = path.join(
        output_folder,
        str(config_data['general_parameters']['output_filename']),
    )

    params['output_filename'] = output_filename
    return params

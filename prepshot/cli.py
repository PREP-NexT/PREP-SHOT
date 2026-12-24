#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Command-line entry point for PREP-SHOT.

Run as a console script after ``pip install``::

    prepshot                           # solve CEM in current directory
    prepshot --demand=high             # override input/demand_high.csv
    prepshot init my_scenario          # scaffold a minimal starter scenario
    prepshot --version                 # print installed version

Or as a Python module::

    python -m prepshot
    python -m prepshot init my_scenario

Both forms look for ``config.json`` and ``params.json`` in the current
working directory by default. The legacy entry point (``python run.py``)
remains supported and reads those files relative to ``run.py`` instead.
"""
import argparse
import os
import sys

from prepshot import __version__
from prepshot.scaffold import init_scenario

CONFIG_FILENAME = 'config.json'
PARAMS_FILENAME = 'params.json'


def _handle_init_cli(argv: list) -> bool:
    """Parse and run ``prepshot init [target_dir] [--force]``."""
    parser = argparse.ArgumentParser(
        prog="prepshot init",
        description=(
            "Create a minimal, runnable 2-zone PREP-SHOT starter scenario."
        ),
    )
    parser.add_argument(
        "target_dir",
        nargs="?",
        default="prepshot_scenario",
        help="Destination directory (default: ./prepshot_scenario).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow writing into an existing non-empty directory.",
    )
    args = parser.parse_args(argv)
    created = init_scenario(args.target_dir, force=args.force)
    print(f"Created PREP-SHOT starter scenario at: {created}")
    print("Next steps:")
    print(f"  cd {created}")
    print("  prepshot                     # capacity expansion (CEM)")
    print("  python -m prepshot.pcm .     # rolling-horizon dispatch (PCM)")
    return True


def main(root_dir : str = None) -> bool:
    """Run a full PREP-SHOT solve (or handle CLI subcommands).

    Parameters
    ----------
    root_dir : str, optional
        Directory containing ``config.json`` and ``params.json``. Defaults
        to the current working directory.

    Returns
    -------
    bool
        ``True`` if the model solved to optimality and results were saved
        (or a CLI utility command succeeded), ``False`` otherwise.
    """
    if root_dir is None and len(sys.argv) > 1:
        cmd = sys.argv[1]
        if cmd in ("--version", "-V"):
            print(f"prepshot {__version__}")
            return True
        if cmd == "init":
            return _handle_init_cli(sys.argv[2:])

    # Lazy-import solver/modeling stack so `--version` and `init` stay fast
    # and do not probe native solver libraries unnecessarily.
    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.solver import solve_model
    from prepshot.output_data import save_result

    if root_dir is None:
        root_dir = os.getcwd()
    config_files = {
        "filepath": root_dir,
        "config_filename": os.path.join(root_dir, CONFIG_FILENAME),
        "params_filename": os.path.join(root_dir, PARAMS_FILENAME),
    }
    parameters = initialize_environment(config_files)
    model = create_model(parameters)
    solved = solve_model(model, parameters)
    if solved:
        save_result(model)
    return solved


def cli_main() -> None:
    """Console-script entry point translating ``main()`` bool to POSIX exit code."""
    sys.exit(0 if main() else 1)


if __name__ == "__main__":
    cli_main()

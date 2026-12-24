#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PREP-SHOT package metadata and lazy top-level public API exports."""

__version__ = "1.30.1"
__author__ = "Zhanwei Liu"
__email__ = "liuzhanwei@u.nus.edu"
__license__ = "GPL-3.0"
__url__ = "https://github.com/PREP-NexT/PREP-SHOT"
__description__ = (
    "Pathways for Renewable Energy Planning "
    "coupling Short-term Hydropower OperaTion (PREP-SHOT)"
)

__all__ = [
    "__version__",
    "__author__",
    "__email__",
    "__license__",
    "__url__",
    "__description__",
    "initialize_environment",
    "create_model",
    "solve_model",
    "save_result",
    "extract_results_non_hydro",
    "extract_results_hydro",
    "run_cem",
    "run_pcm",
    "init_scenario",
]

_LAZY_EXPORTS = {
    "initialize_environment": ("prepshot.set_up", "initialize_environment"),
    "create_model": ("prepshot.model", "create_model"),
    "solve_model": ("prepshot.solver", "solve_model"),
    "save_result": ("prepshot.output_data", "save_result"),
    "extract_results_non_hydro": (
        "prepshot.output_data",
        "extract_results_non_hydro",
    ),
    "extract_results_hydro": ("prepshot.output_data", "extract_results_hydro"),
    "run_cem": ("prepshot.cli", "main"),
    "run_pcm": ("prepshot.pcm", "run_pcm"),
    "init_scenario": ("prepshot.scaffold", "init_scenario"),
}


def __getattr__(name: str):
    """Lazily expose top-level public entry points without eager heavy imports."""
    target = _LAZY_EXPORTS.get(name)
    if target is not None:
        module_name, attr_name = target
        module = __import__(module_name, fromlist=[attr_name])
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

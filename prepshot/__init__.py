""" Description: PREP-SHOT package metadata.
"""
__version__ = "1.29.0"
__author__ = "Zhanwei Liu"
__email__ = "liuzhanwei@u.nus.edu"
__license__ = "GPL-3.0"
__url__ = "https://github.com/PREP-NexT/PREP-SHOT"
__description__ = (
    "Pathways for Renewable Energy Planning "
    "coupling Short-term Hydropower OperaTion (PREP-SHOT)"
)


def __getattr__(name: str):
    """Lazily expose top-level public entry points without eager heavy imports."""
    if name == "create_model":
        from prepshot.model import create_model
        return create_model
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

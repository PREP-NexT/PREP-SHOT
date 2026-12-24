.. _Installation:

Installation
============

This page covers PREP-SHOT setup and library use. For a hands-on first
solve, see :doc:`Quickstart`.


Step 1: Download
++++++++++++++++

Clone the repository:

.. code-block:: bash

    git clone https://github.com/PREP-NexT/PREP-SHOT.git

Or download a `zip archive <https://github.com/PREP-NexT/PREP-SHOT/archive/refs/heads/main.zip>`__.


Step 2: Install
+++++++++++++++

PREP-SHOT requires Python 3.10--3.12. A dedicated `conda environment
<https://conda.io/projects/conda/en/latest/user-guide/tasks/manage-environments.html>`_
is recommended so the optimization-solver dependencies stay isolated:

.. code-block:: bash

    cd PREP-SHOT
    conda create -n prep-shot python=3.11 -y
    conda activate prep-shot
    pip install -e .

``pip install -e .`` installs PREP-SHOT itself in editable mode AND
pulls in every runtime dependency declared in ``pyproject.toml``. The
default solver `HiGHS <https://highs.dev/>`_ is installed
automatically as a wheel; commercial solvers need a separate install
and a ``solver`` change in the scenario's ``config.json``.

.. tabs::

   .. tab:: HiGHS (default)

      No extra install needed -- ``pip install -e .`` already pulled
      in ``highsbox``, which ships HiGHS as a wheel. Confirm with:

      .. code-block:: bash

         python -c "import highsbox; print('OK')"

      In ``config.json``:

      .. code-block:: json

         "solver_parameters": {"solver": "highs"}

   .. tab:: Gurobi

      Install Gurobi from `gurobi.com
      <https://www.gurobi.com/features/academic-named-user-license/>`_
      and obtain an academic license. Then:

      .. code-block:: bash

         pip install gurobipy

      In ``config.json``:

      .. code-block:: json

         "solver_parameters": {"solver": "gurobi"}

   .. tab:: COPT

      Install COPT from `copt.de <https://www.copt.de/>`_; academic
      licenses are free. Then:

      .. code-block:: bash

         pip install coptpy

      In ``config.json``:

      .. code-block:: json

         "solver_parameters": {"solver": "copt"}

   .. tab:: MOSEK

      Install MOSEK from `mosek.com <https://www.mosek.com/>`_; an
      academic license is free. Then:

      .. code-block:: bash

         pip install mosek

      In ``config.json``:

      .. code-block:: json

         "solver_parameters": {"solver": "mosek"}

   .. tab:: NVIDIA cuOpt (GPU)

      Requires an NVIDIA GPU with CUDA. Install the matching cuOpt
      wheel from `NVIDIA cuOpt <https://docs.nvidia.com/cuopt/>`_ (e.g.
      ``cuopt-cu12``).

      In ``config.json``:

      .. code-block:: json

         "solver_parameters": {
             "solver": "cuopt",
             "method": "PDLP",
             "tol": 1e-6,
             "time_limit": 300
         }

      Supported ``method`` values: ``"PDLP"``, ``"Barrier"``,
      ``"DualSimplex"``, and ``"Concurrent"`` (plus MILP when integer
      unit commitment is enabled).

   .. tab:: Custom Plugins

      External matrix-based solvers can register themselves via the
      ``prepshot.solvers`` Python entry-point group in their own
      ``pyproject.toml``:

      .. code-block:: toml

         [project.entry-points."prepshot.solvers"]
         my_solver = "my_pkg:make_driver"

      Once installed, set ``"solver": "my_solver"`` in ``config.json``
      and PREP-SHOT discovers it automatically.

Optional dependency groups:

.. code-block:: bash

    pip install -e .[highs-matrix]  # highspy direct-CSR matrix driver
    pip install -e .[notebook]      # jupyterlab, matplotlib, h5netcdf
    pip install -e .[dev,docs]      # pytest, sphinx

A PyPI release (``pip install prepshot``) is planned alongside the v2.0
stability promise. To pin a specific version meanwhile, install
directly from GitHub:

.. code-block:: bash

    pip install git+https://github.com/PREP-NexT/PREP-SHOT@<tag>   # e.g. v1.29.0 or main


Step 3: Run a scenario
++++++++++++++++++++++

Each subdirectory of ``examples/`` is a self-contained scenario. Pick
one and run from inside it; see :doc:`Quickstart` for a hands-on
walkthrough on the ``three_zone`` dataset.

.. code-block:: bash

    # Capacity expansion (CEM): three_zone, southeast_asia, thailand
    cd examples/three_zone
    python -m prepshot

    # Rolling-horizon PCM: thailand_pcm, pjm5, rts79, rts96, cambodia, laos, pypsa_germany
    cd examples/pjm5
    python -m prepshot.pcm .

Ten scenarios ship with the repo:

* **Case-study & tutorial scenarios (4):** ``three_zone`` (synthetic
  3-zone, used by :doc:`Quickstart`), ``southeast_asia`` (Lower Mekong,
  5 countries, 57 reservoirs), ``thailand`` (single-zone CEM with 13
  Mekong-basin reservoirs), and ``thailand_pcm`` (full-year 472-bus
  rolling-horizon PCM).
* **External validation benchmarks (6):** ``pjm5`` (PJM 5-bus DC-OPF),
  ``rts79`` (IEEE RTS-79), ``rts96`` (IEEE RTS-96), ``cambodia`` and
  ``laos`` (PowNet ports), and ``pypsa_germany`` (PyPSA SciGRID-DE).

To run your own scenario, copy ``examples/three_zone/`` as a starting
template and edit ``input/*.csv`` + ``config.json``.


Step 4: Use PREP-SHOT as a Python library
+++++++++++++++++++++++++++++++++++++++++

After ``pip install -e .``, PREP-SHOT can be imported and driven
directly from your own Python code. The simplest entry point is
``prepshot.cli.main``, which mirrors the ``prepshot`` console script
and runs a full build-solve-save cycle on a directory containing
``config.json`` and ``params.json``:

.. code-block:: python

    from prepshot.cli import main

    solved = main(root_dir="/path/to/my/scenario")
    if not solved:
        raise RuntimeError("PREP-SHOT did not reach optimality")

For finer-grained control -- multiple scenarios in the same Python
process, inspecting the model after solving, skipping the default
Excel output -- use the lower-level functions:

.. code-block:: python

    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.solver import solve_model

    parameters = initialize_environment({
        "filepath": "/path/to/scenario",
        "config_filename": "/path/to/scenario/config.json",
        "params_filename": "/path/to/scenario/params.json",
    })

    model = create_model(parameters)
    solved = solve_model(model, parameters)
    print("objective:", model.get_value(model.cost))

The Python API is stable across the v1.x series; it is the recommended
surface for downstream code that depends on PREP-SHOT. See
:doc:`Stability` for the full stability policy.

.. _Model_input_output:

Model Inputs/Outputs
=====================

PREP-SHOT loads its inputs from a folder of CSV files and writes its
results to a NetCDF file (plus an Excel workbook). ``params.json`` (in
the scenario directory, e.g. ``examples/three_zone/``) maps each model
parameter to its CSV file name, declares whether the file is required,
and supplies a default value when an optional file is absent.

Input file format
-----------------

Since v1.5.0, all inputs are **long-format ("tidy") CSV** -- one
dimension column per index plus a single ``value`` column at the end.
Annotation columns named ``unit``, ``name``, ``commodity``, ``comment``,
``note``, ``label``, or any column ending in ``_name`` are treated as
documentation and ignored by the loader. A typical 2-dim file looks
like::

    zone,year,unit,value
    BA1,2020,USD/tonneCO2,0
    BA1,2025,USD/tonneCO2,5
    BA2,2020,USD/tonneCO2,0

Table-format ("Group 3") lookups (such as carbon emission limits,
generation and transmission expansion candidates, piecewise reservoir
functions, cascading water-delay edge lists, technology registry,
piecewise heat-rate curves, and N-1 transmission contingencies) are
loaded as DataFrames because they carry multiple structured columns
sliced by name.

The current input-file schema version is stamped at the top of
``params.json`` as ``"_schema_version": 2``. See ``Stability.rst`` and
``Changelog.rst`` for migration notes from older releases.

File-name prefixes group inputs by domain:

* ``demand`` -- electricity demand
* ``economic_`` -- discount factors
* ``finance_`` -- (optional) WACC and public-debt accounting
* ``policy_`` -- carbon limits, taxes, offsets
* ``reserve_`` -- operating-reserve requirements
* ``reservoir_`` -- per-station reservoir parameters
* ``storage_`` -- storage-tech parameters
* ``tech_`` -- technology registry, costs, capacity, profiles
* ``transmission_`` -- transmission-line parameters

Inputs
------

Required inputs
~~~~~~~~~~~~~~~

.. list-table::
  :widths: 22 56 22
  :header-rows: 1

  * - Parameter [Unit]
    - Description
    - Input file

  * - demand [MW]
    - Hourly electricity demand by zone, year, and month-hour. PREP-SHOT
      multiplies by ``dt`` internally to convert MW to MWh per timestep,
      matching ``gen`` and ``charge``.
    - demand
  * - economic discount factor [fraction]
    - Discount rate per zone and year. Used to discount fixed, variable,
      and (when finance is OFF) investment cash flows.
    - economic_discount_factor

  * - tech registry [N/A]
    - Per-technology metadata: ``tech``, ``name``, ``carrier`` (free-form
      string -- ``hydro`` is special-cased), ``is_storage`` (boolean
      flag). Drives the model's hydro / storage / dispatchable
      partitioning.
    - tech_registry
  * - tech existing fleet [MW]
    - One row per existing-capacity block: ``(tech, zone,
      commission_year, capacity)``. Sparse -- only non-zero entries
      listed. Replaced ``historical_capacity`` in v1.7.0.
    - tech_existing
  * - tech candidates [MW]
    - Buildable expansion options per ``(zone, tech, year)`` with
      ``capacity_min`` / ``capacity_max`` columns. Absence of an entry
      means "this combination cannot be expanded".
    - tech_candidates
  * - tech capacity max [MW]
    - Upper bound on total installed capacity per ``(zone, tech, year)``.
      ``inf`` disables the cap.
    - tech_capacity_max
  * - tech lifetime [yr]
    - Per-tech, per-vintage lifetime. Looked up at the commissioning
      year, so a unit built in ``cy`` retires at ``cy + lifetime[te,
      cy]``. (Bug fixed in v1.8.1.)
    - tech_lifetime

  * - tech investment cost [dollar/MW]
    - Overnight investment cost per tech and year.
    - tech_investment_cost
  * - tech fixed OM cost [dollar/MW/yr]
    - Fixed O&M cost per tech and year.
    - tech_fixed_OM_cost
  * - tech variable OM cost [dollar/MWh]
    - Variable O&M cost per tech and year.
    - tech_variable_OM_cost
  * - tech fuel price [dollar/MWh]
    - Fuel price per tech and year.
    - tech_fuel_price
  * - tech emission factor [tCO2/MWh]
    - Emission factor per tech and year.
    - tech_emission_factor
  * - tech ramp up / ramp down [fraction of capacity per hour]
    - Hourly ramp limits per tech: the largest change in power output
      over one hour, as a fraction of installed capacity.
    - tech_ramp_up,
      tech_ramp_down

  * - storage charge / discharge efficiency [fraction]
    - Round-trip efficiency of storage technologies.
    - storage_charge_efficiency,
      storage_discharge_efficiency
  * - storage energy-to-power ratio [MWh/MW]
    - Energy capacity per unit of power capacity for storage
      technologies.
    - storage_energy_to_power_ratio
  * - storage initial level [fraction]
    - Initial state of charge of storage technologies (fraction of
      energy capacity).
    - storage_initial_level

  * - transmission existing [MW]
    - Existing transmission-line capacity per ``(zone1, zone2,
      commission_year)``. Lifetime-driven retirements via
      ``transmission_lifetime``. Symmetric to ``tech_existing``.
    - transmission_existing
  * - transmission candidates [MW]
    - Buildable transmission options per ``(zone1, zone2, year)`` with
      ``capacity_min`` / ``capacity_max`` columns.
    - transmission_candidates
  * - transmission distance [km]
    - Inter-zone distance (drives investment and fixed O&M cost).
    - transmission_distance
  * - transmission efficiency [fraction]
    - Per-line transmission efficiency.
    - transmission_efficiency
  * - transmission investment cost [dollar/MW/km]
    - Per-line investment cost (multiplied by distance).
    - transmission_investment_cost
  * - transmission fixed OM cost [dollar/MW/km/yr] / variable OM cost
      [dollar/MWh]
    - Per-line fixed O&M cost (multiplied by distance) and variable
      O&M cost (charged on the flow in each direction).
    - transmission_fixed_OM_cost,
      transmission_variable_OM_cost
  * - transmission lifetime [yr]
    - Per-line lifetime; controls retirements of both existing and
      newly built transmission lines.
    - transmission_lifetime

Hydropower inputs (active when ``isinflow=true`` in ``config.json``)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Hydro plants are first-class technologies (``carrier='hydro'`` in
``tech_registry``); these per-station reservoir parameters tie them to
the rest of the model.

.. list-table::
  :widths: 22 56 22
  :header-rows: 1

  * - Parameter [Unit]
    - Description
    - Input file

  * - reservoir zone
    - Maps each hydro station to its home zone.
    - reservoir_zone
  * - reservoir inflow [m**3/s]
    - Hourly inflow per station.
    - reservoir_inflow
  * - reservoir water delay time [hr]
    - Directed edge list ``(upstream_tech, downstream_tech, delay)``
      giving water travel time between connected reservoirs (table
      format).
    - reservoir_water_delay_time
  * - reservoir coefficient
    - Power-generation coefficient per station.
    - reservoir_coefficient
  * - reservoir head [m]
    - Designed water head per station.
    - reservoir_head
  * - reservoir capacity max / min [MW]
    - Installed-capacity bounds per station.
    - reservoir_capacity_max,
      reservoir_capacity_min
  * - reservoir outflow max / min, generation flow max [m**3/s]
    - Outflow and generation-flow constraints per station, hour, month.
    - reservoir_outflow_max,
      reservoir_outflow_min,
      reservoir_generation_flow_max
  * - reservoir storage max / min [m**3]
    - Volume bounds per station, month, hour.
    - reservoir_storage_max,
      reservoir_storage_min
  * - reservoir initial / final storage level [m**3]
    - Volume of each station at the start / end of each year.
    - reservoir_initial_storage_level,
      reservoir_final_storage_level
  * - reservoir tailrace level-discharge function [m and m**3/s]
    - Piecewise lookup of tailrace level as a function of total discharge
      (table format).
    - reservoir_tailrace_level_discharge_function
  * - reservoir forebay level-volume function [m and m**3]
    - Piecewise lookup of forebay level as a function of volume (table
      format).
    - reservoir_forebay_level_volume_function

Optional inputs (skipped when absent)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
  :widths: 22 56 22
  :header-rows: 1

  * - Parameter [Unit]
    - Description (default when absent)
    - Input file

  * - tech max gen profile [fraction]
    - Time-varying upper bound on dispatch (PyPSA-style ``p_max_pu``).
      Default: ``1`` (no cap below installed capacity). Replaced
      ``capacity_factor`` in v1.8.0.
    - tech_max_gen_profile
  * - tech min gen profile [fraction]
    - Time-varying lower bound on dispatch (``p_min_pu``). Default:
      ``0``. Subsumes the legacy "must-run" behavior.
    - tech_min_gen_profile
  * - tech capacity min [MW]
    - Floor on total installed capacity per ``(zone, tech, year)``.
      Default: ``0``.
    - tech_capacity_min

  * - policy carbon emission limit [tCO2]
    - Cap on net emissions per limit-region (rows carry a comma-separated
      ``zones`` field; one row per region per year). Wide-table format.
    - policy_carbon_emission_limit
  * - policy carbon tax [dollar/tCO2]
    - Per-zone, per-year carbon tax on net emissions. Default: ``0``.
    - policy_carbon_tax
  * - policy carbon offset price [dollar/tCO2]
    - Per-zone, per-year offset price. Default: ``0``.
    - policy_carbon_offset_price
  * - policy carbon offset limit [fraction]
    - Per-zone, per-year maximum fraction of gross zonal emissions
      that may be offset (``carbon_offset <= rate * raw_emissions``).
      Default: ``0``.
    - policy_carbon_offset_limit

  * - finance public / private debt ratio [fraction]
    - Per-tech share of project capital financed by public and private
      debt. Equity ratio is the residual ``1 - public - private``.
      Activates the v1.9.0 finance module.
    - finance_public_debt_ratio,
      finance_private_debt_ratio
  * - finance cost of public / private debt, private equity [fraction]
    - Per-(tech, zone) cost of each financing tranche. Combined into a
      project-level WACC that discounts construction outlays.
    - finance_cost_of_public_debt,
      finance_cost_of_private_debt,
      finance_cost_of_private_equity
  * - finance public debt max system / zone [dollar]
    - System-wide and per-zone **total** caps on upfront public-debt
      principal taken on for new-tech investments in each modeled year
      (undiscounted, in the same constant real-dollar currency basis as
      ``tech_investment_cost.csv``, with no automatic stage-length
      scaling -- consistent with ``tech_candidates.csv``). ``inf`` (or
      a missing entry) disables the cap.
    - finance_public_debt_max_system,
      finance_public_debt_max_zone

  * - transmission susceptance [MW/rad]
    - Line electrical susceptance per unordered ``(zone1, zone2)`` pair
      for linearised DC optimal power flow (active when
      ``dc_parameters.is_dc_flow=true``). Default: ``0`` (no DC line
      constraint).
    - transmission_susceptance
  * - transmission contingencies [N/A]
    - List of ``(zone1, zone2)`` lines protected under preventive N-1
      security (table format; active when ``dc_parameters.is_dc_flow``
      and ``is_n1_secure`` are ``true``).
    - transmission_contingencies

  * - tech reserve eligible [N/A]
    - Boolean eligibility per ``(tech, product)`` for multi-product
      operating reserves (e.g. ``regulation_up``, ``regulation_down``,
      ``spinning``, ``non_spinning``; active when
      ``reserve_parameters.is_reserve=true``). Default: ``0``.
    - tech_reserve_eligible
  * - reserve requirement [MW]
    - Zonal operating-reserve requirement per ``(zone, year, product)``
      (active when ``reserve_parameters.is_reserve=true``). Default:
      ``0``.
    - reserve_requirement

  * - tech UC eligible [N/A]
    - Boolean flag marking technologies included in the clustered
      unit-commitment overlay (active when ``uc_parameters.is_uc=true``).
      Default: ``0``.
    - tech_uc_eligible
  * - tech unit size [MW]
    - Individual unit nameplate size for clustered unit commitment.
      Default: ``1``.
    - tech_unit_size
  * - tech min up / down time [hr]
    - Minimum online and offline durations for UC-eligible technologies.
      Default: ``1``.
    - tech_min_up_time,
      tech_min_down_time
  * - tech startup / no-load cost [dollar/MW, dollar/MW/hr]
    - Startup cost per MW started and no-load cost per online MW-hour
      for UC-eligible technologies. Default: ``0``.
    - tech_startup_cost,
      tech_no_load_cost

  * - tech heat rate [N/A]
    - Convex piecewise-linear heat-rate curve per ``(tech, segment)``
      with columns ``frac_max`` and non-decreasing ``multiplier``
      (table format; active when
      ``cost_parameters.is_piecewise_heat_rate=true``).
    - tech_heat_rate

.. note::

  * ``inf`` in a value cell means "no upper bound" -- the model skips
    the corresponding constraint.
  * Empty cells (NaN) are dropped by the loader for files declared with
    ``"drop_na": true``.
  * The finance module is OFF unless ``finance_public_debt_ratio.csv``
    is provided. With finance OFF, ``inv_factor`` falls back to the
    zonal discount rate -- so a fresh deployment without finance inputs
    matches the v1.8.x objective exactly.
  * Internally, PREP-SHOT normalizes reservoir storage to ``Mm**3``
    (``model._storage_scale = 1e6``), carbon-cap rows to ``ktCO2``
    (``model._emission_scale = 1e3``, with a 3-level sparse reduction
    tree when ``len(hour) * len(month) > 48``), and public-debt cap
    rows to ``MUSD`` (``model._finance_scale = 1e6``) for LP numerical
    conditioning. All input CSVs, NetCDF/Excel outputs, and
    ``shadow_price_demand`` remain in their documented physical units.

Outputs
-------

Results are written to a NetCDF file (``year.nc`` by default; see
``output_filename`` in ``config.json``) alongside an Excel workbook
(``year.xlsx``). Use `xarray
<https://docs.xarray.dev/en/stable/>`_ to read the NetCDF file; this
`tutorial
<https://xiaoganghe.github.io/python-climate-visuals/chapters/data-analytics/xarray-basic.html>`_
is a good entry point.

.. list-table:: Output Variables
  :widths: 26 14 60
  :header-rows: 1

  * - Variable name
    - Unit
    - Description

  * - trans_export
    - MWh per timestep
    - Power dispatched from ``zone1`` toward ``zone2`` per
      ``(hour, month, year, zone1, zone2)``, before transmission losses.
  * - gen
    - MWh per timestep
    - Generation per ``(hour, month, year, zone, tech)``.
  * - install
    - MW
    - Total installed capacity per ``(year, zone, tech)`` after
      additions and retirements.
  * - charge
    - MWh per timestep
    - Storage charging energy per ``(hour, month, year, zone, tech)``.
  * - reserve [#res]_
    - MWh per timestep
    - Operating-reserve allocation per
      ``(hour, month, year, zone, tech, product)``. Emitted only when
      ``reserve_parameters.is_reserve=true``.
  * - lns [#lns]_
    - MWh per timestep
    - Unserved demand (load not served) per
      ``(hour, month, year, zone)``. Emitted only when
      ``reliability_parameters.allow_load_shedding=true``.
  * - online, startup, shutdown [#uc]_
    - units
    - Clustered unit-commitment online, startup, and shutdown counts
      per ``(hour, month, year, zone, tech)``. Emitted only when
      ``uc_parameters.is_uc=true``.
  * - carbon, carbon_breakdown
    - tCO2
    - Total emissions per year, and the per-(year, zone, tech)
      breakdown.
  * - cost
    - dollar
    - Net present value of total system cost over the planning horizon
      (equals ``cost_var + cost_fix + cost_newtech + cost_newline +
      cost_carbon + cost_carbon_offset + cost_uc + cost_lns - income``).
  * - cost_var, cost_var_breakdown, cost_fuel_breakdown
    - dollar
    - Variable O&M + fuel cost (total and per-(year, zone, tech)),
      plus the per-(year, zone, tech) fuel cost component on its own
      (including piecewise heat-rate fuel costs when enabled).
  * - cost_fix, cost_fix_breakdown
    - dollar
    - Fixed O&M cost (total and per-(year, zone, tech)).
  * - cost_newtech, cost_newtech_breakdown
    - dollar
    - Discounted investment cost of new tech additions (total and
      per-(year, zone, tech)).
  * - cost_newline, cost_newline_breakdown
    - dollar
    - Discounted investment cost of new transmission lines (total and
      per-(year, zone1, zone2)).
  * - cost_carbon, cost_carbon_offset, cost_uc, cost_lns
    - dollar
    - Discounted carbon tax, carbon offset purchase, unit-commitment
      (startup + no-load), and load-shedding penalty totals (each zero
      when the corresponding feature is inactive).
  * - shadow_price_demand
    - dollar/MWh (NPV)
    - Locational marginal price -- the marginal cost of meeting one
      extra MWh of demand at each ``(hour, month, year, zone)``.
      Because operational costs in the objective are scaled by
      ``var_factor[year, zone] / weight`` (where
      ``weight = hour * month * dt / hours_in_year``), recover
      undiscounted real-year prices via
      ``shadow_price_demand * weight / var_factor[year, zone]``.
      Sign flipped from the raw dual so positive means "more expensive
      to serve more demand". Skipped (with a warning logged) if the
      solver does not return duals (e.g. MIP).
  * - public_debt_newtech [#opt]_
    - dollar
    - Undiscounted upfront public-debt principal incurred by new-tech
      investments (``tic * cap_newtech * public_debt_ratio``). Emitted
      only when the v1.9.0 finance module is active.
  * - income
    - dollar
    - Discounted income from water-withdrawal services (only when
      ``isinflow=true``).
  * - genflow, spillflow
    - m**3/s
    - Per-station hydro generation flow and spill flow (only when
      ``isinflow=true``).
  * - storage_reservoir
    - m**3
    - Per-station reservoir storage trajectory per
      ``(station, hour, month, year)`` in physical cubic meters (only
      when ``isinflow=true``).

.. [#opt] Optional output -- present in the NetCDF file only when
   ``finance_public_debt_ratio.csv`` is provided.
.. [#res] Optional output -- present in the NetCDF file only when
   ``reserve_parameters.is_reserve=true``.
.. [#lns] Optional output -- present in the NetCDF file only when
   ``reliability_parameters.allow_load_shedding=true``.
.. [#uc] Optional output -- present in the NetCDF file only when
   ``uc_parameters.is_uc=true``.

Running scenarios
-----------------

You can swap any single input file at the command line via
``--<param_key>=<suffix>`` (or ``--<param_key> <suffix>``). PREP-SHOT
appends ``_<suffix>`` to the parameter's ``file_name`` and loads the
resulting CSV instead. Output filenames receive ``_<param_key>_<suffix>``
so baseline results are never overwritten. For example, to run a "low
demand" scenario, prepare ``input/demand_low.csv`` inside the scenario
directory and invoke::

  cd examples/three_zone
  python -m prepshot --demand=low
  # or from anywhere: python /path/to/run.py examples/three_zone --demand=low

This writes ``output/year_demand_low.nc`` (and ``.xlsx``). CLI flags are
registered by **param key** (the dict key in ``params.json``), not by
file name -- the two can diverge after a file rename.

Setting global parameters
-------------------------

``config.json`` (in each scenario directory) holds the model-wide
settings, grouped into top-level parameter blocks:

.. list-table::
   :widths: 32 68
   :header-rows: 1
   :align: left

   * - Setting (section.key)
     - Description

   * - ``general_parameters.input_folder``
     - Folder containing the input CSVs (relative to the scenario
       directory).
   * - ``general_parameters.output_folder``
     - Folder where NetCDF and Excel outputs are written (relative to
       the scenario directory unless absolute, default ``output``).
   * - ``general_parameters.output_filename``
     - Base name (without extension) of the result files written under
       ``output_folder``.
   * - ``general_parameters.hour``
     - Number of representative hours per period.
   * - ``general_parameters.month``
     - Number of representative months per period.
   * - ``general_parameters.dt``
     - Hours per timestep. ``demand`` is in MW; the balance constraint
       multiplies by ``dt`` to convert to MWh per timestep.
   * - ``general_parameters.hours_in_year``
     - Hours-per-year scalar used for representative-period scaling
       (``weight = hour * month * dt / hours_in_year``, typically 8760).
   * - ``general_parameters.base_year``
     - Optional positive integer (``<= min(year)``) setting the NPV
       discounting reference year ``y_min`` used across all cost factors
       (``inv_factor``, ``trans_inv_factor``, ``fix_factor``,
       ``var_factor``). Defaults to the first modeled year when omitted.
       Under uniform discount rates, shifting ``base_year`` uniformly
       scales the NPV objective without altering optimal buildouts or
       upfront public-debt accounting; under heterogeneous zonal or
       annual discount rates, shifting ``base_year`` changes relative
       discount weights across zones/years.
   * - ``general_parameters.price``
     - Unit price (``dollar/m**3``) for reservoir water-withdrawal
       income when ``isinflow=true``. Setting ``price <= 0`` disables
       reservoir water withdrawal (``withdraw = 0``) so inflow is
       strictly conserved through storage, turbine flow, and spillage.
   * - ``general_parameters.save_excel``
     - Optional boolean (default ``true``). When ``false``, ``save_result``
       writes only the NetCDF output (``*.nc``) and skips the ``*.xlsx``
       export, avoiding multi-minute Excel writes on large 8,760-hour runs.
   * - ``hydro_parameters.isinflow``
     - Toggles the hydropower / reservoir constraints. With ``false``,
       the model skips all reservoir math.
   * - ``hydro_parameters.error_threshold``
     - Convergence threshold for the hydropower head-iteration loop.
   * - ``hydro_parameters.iteration_number``
     - Maximum head-iteration count.
   * - ``dc_parameters.is_dc_flow``
     - Enables linearised DC optimal power flow (Kirchhoff phase-angle
       constraints; default ``false``).
   * - ``dc_parameters.reference_zone``
     - Slack bus whose phase angle is fixed to ``0`` (defaults to the
       first zone).
   * - ``dc_parameters.is_n1_secure``
     - Adds preventive N-1 security constraints for every line listed in
       ``transmission_contingencies.csv`` (requires ``is_dc_flow=true``,
       default ``false``).
   * - ``reserve_parameters.is_reserve``
     - Enables multi-product operating-reserve constraints (default
       ``false``).
   * - ``uc_parameters.is_uc``
     - Enables clustered unit commitment (default ``false``).
   * - ``uc_parameters.uc_relaxation``
     - ``"integer"`` (true MILP, default) or ``"continuous"`` (LP
       relaxation).
   * - ``cost_parameters.is_piecewise_heat_rate``
     - Enables convex piecewise-linear fuel heat-rate curves from
       ``tech_heat_rate.csv`` (default ``false``).
   * - ``reliability_parameters.allow_load_shedding``
     - Adds a non-negative unserved-load slack variable (``lns``) to
       nodal power balance (default ``false``).
   * - ``reliability_parameters.voll``
     - Value of lost load penalty (``dollar/MWh``, default ``10000``)
       applied to ``lns`` when load shedding is enabled.
   * - ``pcm_parameters.year`` / ``horizon_h`` / ``step_h`` / ``cap_source``
     - Rolling-horizon Production Cost Modeling settings consumed by
       :mod:`prepshot.pcm` (modeled year, look-ahead window length in
       hours, commit step in hours, and optional capacity source).
   * - ``pcm_parameters.terminal_storage_penalty``
     - Soft penalty (``dollar/MWh``, default ``50.0`` in rolling PCM
       mode via :mod:`prepshot.pcm`; set to ``0`` to disable; inactive
       in CEM mode) on end-of-window storage shortfall below the target
       state of charge, preventing artificial window-end drawdown
       without risking infeasibility.
   * - ``solver_parameters.solver``
     - Optimization solver: PyOptInterface solvers (``highs``, ``gurobi``,
       ``copt``, ``mosek``, ``xpress``), built-in direct-CSR matrix drivers
       (``cuopt``, ``highs_matrix``, ``scipy``), or any installed
       ``prepshot.solvers`` entry-point plugin.
   * - ``solver_parameters.backend``
     - Optional backend routing override inside ``solver_parameters``:
       ``"auto"`` (default), ``"poi"`` (PyOptInterface), or ``"matrix"``
       (direct-CSR ``MatrixModel``).
   * - ``solver_parameters.solver_path``
     - Path to the solver's dynamic library or runtime; only needed when
       auto-detection fails. See the
       `PyOptInterface setup notes <https://metab0t.github.io/PyOptInterface/getting_started.html#setup-of-optimizers>`_.
   * - ``solver_parameters.*``
     - Any additional keys inside ``solver_parameters`` are forwarded as
       solver-specific options for `mosek
       <https://docs.mosek.com/latest/capi/parameters.html>`_, `gurobi
       <https://www.gurobi.com/documentation/11.0/refman/parameters.html>`_,
       `highs <https://ergo-code.github.io/HiGHS/dev/options/definitions/>`_,
       `copt <https://guide.coap.online/copt/en-doc/parameter.html>`_, and
       `NVIDIA cuOpt <https://docs.nvidia.com/cuopt/>`_ (e.g., ``method``,
       ``tol``, ``time_limit``, ``mip_rel_gap``).

After tuning ``config.json``, run the model as described in
:ref:`installation`. Each shipped scenario under ``examples/`` (such as
``examples/three_zone/``) is a working self-contained example.

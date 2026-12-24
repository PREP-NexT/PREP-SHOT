#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains functions for loading and processing data from JSON
and Excel files.
"""

import json
import sys
import logging
from collections import defaultdict
from os import path

import pandas as pd

from prepshot.utils import (
    calc_inv_cost_factor, calc_cost_factor, calc_interest_rate,
    calc_period_lengths,
)


# The input-file schema version this PREP-SHOT release expects. Bumped
# whenever a breaking change to the params.json / input/ shape lands. See
# doc/source/Stability.rst and doc/source/Changelog.rst for the migration
# story across versions.
#
# Schema 1 (v1.1.0): wide-format xlsx with hierarchical headers.
# Schema 2 (v1.5.0): long-format CSV (tidy) is the default; only the
#     four "Group 3" table-shaped lookups remain wide.
CURRENT_SCHEMA = 2


# Column names treated as annotations / metadata in long-format CSVs.
# The loader filters them out before keying so they never appear in the
# dim tuples. Any column whose name (case-insensitive) is in this set,
# or that ends in "_name" (e.g. zone_name, tech_name, station_name),
# is treated as a comment column rather than a dimension.
_LONG_CSV_META_COLS = frozenset({
    "unit", "units",
    "name",
    "commodity",
    "comment", "comments",
    "description", "desc",
    "note", "notes",
    "label",
})


def check_schema(params_info : dict) -> None:
    """Validate that ``params.json`` declares a compatible ``_schema_version``.

    Raises a :class:`RuntimeError` with a clear migration hint if the file
    is missing the stamp or carries a different version than this release
    supports.

    Parameters
    ----------
    params_info : dict
        Parsed contents of ``params.json``.
    """
    stamped = params_info.get("_schema_version")
    if stamped is None:
        raise RuntimeError(
            "params.json is missing '_schema_version'. This file was likely "
            "written for an older PREP-SHOT release (pre-v1.1.0). Add "
            f"'\"_schema_version\": {CURRENT_SCHEMA}' as the first key in "
            "params.json, and make sure your input directory matches the "
            f"v{CURRENT_SCHEMA} schema. See doc/source/Changelog.rst and "
            "doc/source/Stability.rst."
        )
    if stamped != CURRENT_SCHEMA:
        if stamped == 1 and CURRENT_SCHEMA >= 2:
            raise RuntimeError(
                "params.json declares _schema_version=1, which used wide "
                "Excel inputs. Schema 2 (v1.5.0+) uses long-format CSV. "
                "Run 'python tools/migrate_to_long.py <input_dir>' to "
                "convert your input files, then bump _schema_version to "
                f"{CURRENT_SCHEMA} in params.json. See "
                "doc/source/Changelog.rst for full migration notes."
            )
        raise RuntimeError(
            f"params.json declares _schema_version={stamped}, but this "
            f"PREP-SHOT release requires _schema_version={CURRENT_SCHEMA}. "
            "Migrate your input directory and update the stamp; see "
            "doc/source/Changelog.rst for the migration story."
        )


def load_json(file_path : str) -> dict:
    """Load data from a JSON file.

    Parameters
    ----------
    file_path : str
        Path to the JSON file.

    Returns
    -------
    dict
        Dictionary containing data from the JSON file.
    """
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _validate_base_year(raw_base_year) -> int:
    """Validate that ``base_year`` is a positive integer (excluding ``bool``)."""
    if (
        isinstance(raw_base_year, bool)
        or not isinstance(raw_base_year, int)
        or raw_base_year <= 0
    ):
        raise ValueError(
            "general_parameters.base_year must be a positive integer, "
            f"got {raw_base_year!r}"
        )
    return raw_base_year


def extract_config_data(config_data : dict) -> dict:
    """Extract necessary data from configuration settings.

    Parameters
    ----------
    config_data : dict
        Configuration data for the model.

    Returns
    -------
    dict
        Dictionary containing necessary configuration data.
    """
    # Extract parameters from configuration data.
    hour = int(config_data['general_parameters']['hour'])
    month = int(config_data['general_parameters']['month'])
    dt = int(config_data['general_parameters']['dt'])
    hours_in_year = int(config_data['general_parameters']['hours_in_year'])
    price = float(config_data['general_parameters']['price'])
    raw_base_year = config_data['general_parameters'].get('base_year')
    base_year = (
        _validate_base_year(raw_base_year)
        if raw_base_year is not None else None
    )
    raw_save_excel = config_data['general_parameters'].get('save_excel', True)
    if not isinstance(raw_save_excel, bool):
        raise ValueError(
            "general_parameters.save_excel must be a boolean, "
            f"got {raw_save_excel!r}"
        )
    save_excel = raw_save_excel
    includes_hydrological_constraints =                                       \
        config_data['hydro_parameters']['isinflow']
    error_threshold = float(
        config_data['hydro_parameters']['error_threshold']
    )
    iteration_number = int(
        config_data['hydro_parameters']['iteration_number']
    )
    # Reserve module is opt-in. Missing section -> disabled, preserves
    # behavior of any pre-reserve config.json.
    is_reserve = bool(
        config_data.get('reserve_parameters', {}).get('is_reserve', False)
    )
    # DC linearised power-flow is opt-in for the same reason.
    dc_params = config_data.get('dc_parameters') or {}
    is_dc_flow = bool(dc_params.get('is_dc_flow', False))
    reference_zone = dc_params.get('reference_zone')  # None -> first zone
    # N-1 security-constrained DC OPF is opt-in on top of DC flow.
    is_n1_secure = bool(dc_params.get('is_n1_secure', False))
    # Unit commitment is opt-in. When on, the model becomes a MILP --
    # several-fold slower than the underlying LP. Default off so any
    # pre-1.15 config.json stays LP and behaves identically.
    uc_params_cfg = config_data.get('uc_parameters') or {}
    is_uc = bool(uc_params_cfg.get('is_uc', False))
    uc_relaxation = uc_params_cfg.get('uc_relaxation', 'integer')
    # Piecewise-linear heat rates (v1.19+). LP-stable, opt-in.
    cost_params_cfg = config_data.get('cost_parameters') or {}
    is_piecewise_heat_rate = bool(
        cost_params_cfg.get('is_piecewise_heat_rate', False)
    )
    # Load shedding (lost-load slack) -- when on, every nodal
    # power-balance constraint admits a non-negative ``lns`` slack
    # priced at ``voll`` ($/MWh) in the objective. Lets PCM windows
    # complete even when the dispatch can't physically meet demand
    # (e.g. cascaded-hydro storage exhaustion at a window boundary)
    # and reveals which (hour, zone) pairs are reliability-binding.
    rel_params_cfg = config_data.get('reliability_parameters') or {}
    allow_load_shedding = bool(
        rel_params_cfg.get('allow_load_shedding', False)
    )
    voll = float(rel_params_cfg.get('voll', 10000.0))
    # Soft terminal storage shortfall penalty ($/MWh) for PCM rolling
    # windows (Issue #55). None defers to PCM's default; 0 disables it.
    pcm_params_cfg = config_data.get('pcm_parameters') or {}
    raw_tsp = pcm_params_cfg.get('terminal_storage_penalty')
    if raw_tsp is not None:
        terminal_storage_penalty = float(raw_tsp)
        if terminal_storage_penalty < 0:
            raise ValueError(
                "pcm_parameters.terminal_storage_penalty must be "
                f"non-negative, got {terminal_storage_penalty}"
            )
    else:
        terminal_storage_penalty = None

    # Create dictionary with necessary configuration data.
    required_config_data = {
        'dt': dt,
        'price': price,
        'hours_in_year': hours_in_year,
        'base_year': base_year,
        'save_excel': save_excel,
        'weight': (month * hour * dt) / hours_in_year,
        'solver': config_data['solver_parameters'],
        'isinflow': includes_hydrological_constraints,
        'error_threshold': error_threshold,
        'iteration_number': iteration_number,
        'is_reserve': is_reserve,
        'is_dc_flow': is_dc_flow,
        'reference_zone': reference_zone,
        'is_n1_secure': is_n1_secure,
        'is_uc': is_uc,
        'uc_relaxation': uc_relaxation,
        'is_piecewise_heat_rate': is_piecewise_heat_rate,
        'allow_load_shedding': allow_load_shedding,
        'voll': voll,
        'terminal_storage_penalty': terminal_storage_penalty,
    }

    return required_config_data


def load_excel_data(
    input_folder : str, params_info : dict, data_store : dict
) -> None:
    """Load input data based on the provided parameters.

    The function dispatches on ``"format"``:

    * ``"format": "long"`` (default) -- load from a ``.csv`` file in tidy
      form (dimension columns first, value column last). See
      :func:`read_long_csv`.
    * ``"format": "table"`` -- load from a ``.csv`` file with multiple
      value columns, returned as a DataFrame so consumers can use
      ``groupby``, column-by-name access, etc.

    Each entry may also declare ``"required": false`` and a ``"default"``
    value. If the file for an optional parameter is missing, the loader
    silently substitutes the default (or an empty dict if none is given)
    and logs a debug message. Required parameters with missing files
    still terminate the process.

    The legacy function name is kept for backwards-compatible imports;
    despite the ``_excel_`` in the name, all on-disk inputs are CSV as
    of v1.5.0.

    Parameters
    ----------
    input_folder : str
        Path to the input folder.
    params_info : dict
        Dictionary containing parameter names and their corresponding file
        information.
    data_store : dict
        Dictionary to store loaded data.
    """
    for key, value in params_info.items():
        fmt = value.get("format", "long")
        ext = "csv"
        filename = path.join(input_folder, f"{value['file_name']}.{ext}")
        required = value.get("required", True)
        try:
            if fmt == "long":
                data_store[key] = read_long_csv(
                    filename,
                    dropna=value.get("drop_na", True),
                )
            elif fmt == "table":
                # Inherently table-shaped data (e.g. piecewise-function
                # lookups, delay matrices). Loaded as a DataFrame so the
                # consumer can slice by columns / groupby.
                data_store[key] = pd.read_csv(filename)
            else:
                raise ValueError(
                    f"Unknown format {fmt!r} for parameter {key}; expected "
                    "'long' or 'table'."
                )
        except FileNotFoundError as e:
            if required:
                logging.error("Error loading %s data: %s", value["file_name"], e)
                sys.exit(1)
            default = value.get("default", {})
            if not isinstance(default, dict):
                # Scalar default: wrap in a defaultdict so any tuple-key
                # lookup (e.g. params['carbon_tax'][z, y]) returns the
                # scalar without the model code needing to know whether
                # the file was loaded or not. Bind ``s=default`` early so
                # multiple missing optional files do not share one closure.
                default = defaultdict(lambda s=default: s)
            else:
                default = dict(default)
            data_store[key] = default
            logging.debug(
                "Optional input '%s' not found at %s; using default.",
                key, filename,
            )


def read_long_csv(filename : str, dropna : bool = True) -> dict:
    """Read a long-format ("tidy") CSV input file.

    The convention is: dimension columns first, value column last. For
    example a 2-dim input ``carbon_tax`` looks like::

        zone,year,value
        BA1,2020,0
        BA1,2025,5
        BA2,2020,0

    The returned dict matches the shape produced by the wide-format
    reader for the same parameter:

    * 1 dimension column -> ``{key: value}`` (scalar keys)
    * 2+ dimension columns -> ``{(d1, d2, ...): value}`` (tuple keys)

    The ORDER of the dimension columns in the CSV determines the order
    of elements in the output keys, so model-side lookups work
    unchanged regardless of which format the file is in on disk.

    Parameters
    ----------
    filename : str
        Path to the CSV file.
    dropna : bool
        If True, rows with any NaN are dropped before keying.

    Returns
    -------
    dict
        Mapping from dimension key (or tuple of keys) to the value.
    """
    df = pd.read_csv(filename)
    # Drop documentation-only annotation columns. These are
    # human-readable annotations stored alongside the data (the
    # TransitionZero pattern: an ID column paired with a friendly name
    # column, plus per-row unit/commodity tags). The loader treats them
    # as informational so they never appear in the dim-key tuples.
    meta_cols = [
        c for c in df.columns
        if c.strip().lower() in _LONG_CSV_META_COLS
        or c.strip().lower().endswith("_name")
    ]
    if meta_cols:
        df = df.drop(columns=meta_cols)
    if dropna:
        df = df.dropna()
    cols = list(df.columns)
    if len(cols) < 2:
        raise ValueError(
            f"Long-format CSV {filename} needs at least one dimension column "
            f"plus a value column; got columns {cols}."
        )
    dim_cols = cols[:-1]
    value_col = cols[-1]

    # Cell-level type coercion. When a CSV value column mixes numeric and
    # string entries (e.g. reservoir_characteristics has both "Grand
    # Coulee" and 6765 in its value column), pandas reads the whole
    # column as strings. Try float per cell so numeric values come back
    # as numbers; non-numeric strings are passed through unchanged.
    def _coerce(v):
        if isinstance(v, str):
            try:
                return float(v)
            except ValueError:
                return v
        return v

    values = [_coerce(v) for v in df[value_col]]

    if len(dim_cols) == 1:
        return dict(zip(df[dim_cols[0]], values))
    keys = list(zip(*(df[c] for c in dim_cols)))
    return dict(zip(keys, values))


def extract_sets(data_store : dict) -> None:
    """Extract simple sets from loaded parameters.
    
    Parameters
    ----------
    data_store : dict
        Dictionary containing loaded parameters.
    """
    # discount_factor is now keyed by (zone, year) -- extract the year
    # set from the second element of each tuple key.
    data_store["year"] = sorted({y for (_, y) in data_store["discount_factor"].keys()})
    if "reservoir_zone" in data_store.keys():
        # reservoir_zone is keyed by hydro plant tech name (single-dim
        # long format). station_id is kept as an alias for back-compat
        # with code that referred to the old separate-station concept.
        data_store["station_id"] = list(data_store["reservoir_zone"].keys())
    data_store["hour"] = sorted({
        i[3] for i in data_store["demand"].keys() if isinstance(i[3], int)
    })
    data_store["month"] = sorted({
        i[2] for i in data_store["demand"].keys() if isinstance(i[2], int)
    })
    data_store["zone"] = sorted({i[0] for i in data_store["demand"].keys()})
    data_store["tech"] = data_store["technologies"]["tech"].tolist()


def compute_cost_factors(data_store : dict) -> None:
    """Calculate cost factors for various transmission investment and 
    operational costs.

    Parameters
    ----------
    data_store : dict
        Dictionary containing loaded parameters.
    """
    # Cost factors are computed per-zone because the discount rate can
    # differ by region (different cost of capital). Indices:
    #   trans_inv_factor[year, zone]
    #   inv_factor[tech, year, zone]
    #   fix_factor[year, zone]
    #   var_factor[year, zone]
    data_store["trans_inv_factor"] = {}
    data_store["inv_factor"] = {}
    data_store["fix_factor"] = {}
    data_store["var_factor"] = {}

    trans_line_lifetime = max(data_store["transmission_line_lifetime"].values())
    lifetime = data_store["lifetime"]
    y_first, y_max = min(data_store["year"]), max(data_store["year"])
    raw_base_year = data_store.get("base_year")
    if raw_base_year is not None:
        base_year = _validate_base_year(raw_base_year)
        if base_year > y_first:
            raise ValueError(
                f"base_year ({base_year}) must be less than or equal to "
                f"the first modeled year ({y_first})."
            )
        y_min = base_year
    else:
        y_min = y_first
    period_lengths = calc_period_lengths(data_store["year"])

    # Optional WACC: when the user supplies a finance model
    # (public_debt_ratio + cost-of-capital tables), inv_factor
    # discounts the construction outlay at a project-level WACC; fixed
    # / variable / transmission factors keep using the zonal discount
    # rate. With finance disabled, WACC == discount_rate, preserving
    # the v1.8.x objective.
    have_finance = bool(data_store.get("public_debt_ratio"))
    for zone in data_store["zone"]:
        for tech in data_store["tech"]:
            for year in data_store["year"]:
                discount_rate = data_store["discount_factor"][zone, year]
                next_year = year + period_lengths[year]
                if have_finance:
                    interest_rate = calc_interest_rate(
                        data_store["public_debt_ratio"][tech],
                        data_store["private_debt_ratio"][tech],
                        data_store["cost_of_public_debt"][tech, zone],
                        data_store["cost_of_private_equity"][tech, zone],
                        data_store["cost_of_private_debt"][tech, zone],
                    )
                else:
                    interest_rate = discount_rate
                data_store["trans_inv_factor"][year, zone] = calc_inv_cost_factor(
                    trans_line_lifetime, discount_rate, year, discount_rate,
                    y_min, y_max
                )
                data_store["inv_factor"][tech, year, zone] = calc_inv_cost_factor(
                    lifetime[tech, year], interest_rate, year, discount_rate,
                    y_min, y_max
                )
                data_store["fix_factor"][year, zone] = calc_cost_factor(
                    discount_rate, year, y_min, next_year
                )
                data_store["var_factor"][year, zone] = calc_cost_factor(
                    discount_rate, year, y_min, next_year
                )


def compute_active_zone_tech(data_store : dict) -> None:
    """Stamp the data store with the sparse ``(zone, tech)`` set
    derived from the loaded inputs.

    A ``(z, te)`` pair is "active" iff the tech has nonzero capacity
    at the zone in some commission year (``existing_fleet``) OR can
    be built there per ``expansion_candidates`` (``capacity_max > 0``).
    For everything else the model would carry pure-zero variables and
    constraints with no impact on the LP.

    On the full Thai PCM (472 zones x 212 techs, 100 064 dense pairs)
    only ~212 pairs are active -- a ~470x reduction. We compute it
    here at load time so every downstream caller (incl. the per-PCM-
    window ``create_model``) reuses the same precomputed sparsity
    instead of re-deriving it from the fleet dict each time.

    Stamps:
      ``data_store['active_zt']``    -- sorted list of ``(z, te)`` tuples
      ``data_store['tech_zones']``   -- dict ``te -> [z, ...]``
      ``data_store['zone_techs']``   -- dict ``z -> [te, ...]``
      ``data_store['active_zt_storage']`` -- ``active_zt`` filtered to
        techs in ``tech_registry`` flagged ``is_storage``.
    """
    active = set()
    fleet = data_store.get('existing_fleet') or {}
    for (te, z, _cy), cap in fleet.items():
        if cap and cap > 0:
            active.add((z, te))

    candidates = data_store.get('expansion_candidates')
    if candidates is not None and hasattr(candidates, 'iterrows'):
        for _, r in candidates.iterrows():
            if r.capacity_max > 0:
                active.add((str(r.zone), str(r.tech)))

    if not active:
        # Fallback: dense product (toy datasets / pre-existing_fleet
        # configs). Speedup just doesn't apply.
        active = {
            (z, te) for z in data_store.get('zone', [])
            for te in data_store.get('tech', [])
        }

    active_zt = sorted(active)
    tech_zones = defaultdict(list)
    zone_techs = defaultdict(list)
    for z, te in active_zt:
        tech_zones[te].append(z)
        zone_techs[z].append(te)
    data_store['active_zt'] = active_zt
    data_store['tech_zones'] = dict(tech_zones)
    data_store['zone_techs'] = dict(zone_techs)

    # Storage subset (techs flagged is_storage in tech_registry).
    techs_df = data_store.get('technologies')
    storage_set = set()
    if techs_df is not None and hasattr(techs_df, 'iterrows'):
        for _, r in techs_df.iterrows():
            if bool(r['is_storage']):
                storage_set.add(str(r['tech']))
    data_store['active_zt_storage'] = [
        (z, te) for (z, te) in active_zt if te in storage_set
    ]


def compute_active_lines(data_store : dict) -> None:
    """Stamp the data store with the sparse set of directed
    transmission lines that actually exist or are buildable.

    A pair ``(z1, z2)`` is in the active set iff it appears in
    ``transmission_existing`` (with any commission year) OR in
    ``transmission_candidates`` (with ``capacity_max > 0``). Both
    directions of every undirected line are kept -- the LP models
    them as separate flow variables so transmission losses on each
    direction price independently.

    On the Thai PCM 472-bus topology this is ~615 directed pairs,
    vs 472**2 = 222 784 dense bus-pair combinations. The 360x
    reduction propagates into ``trans_export``, ``cap_newline``,
    ``cap_lines_existing``, and the 5 transmission constraint
    families.
    """
    active = set()
    existing = data_store.get('transmission_existing') or {}
    for key in existing:
        # Existing keys may be 2-tuples ``(z1, z2)`` (legacy) or
        # 3-tuples ``(z1, z2, commission_year)`` (current).
        if len(key) == 3:
            z1, z2, _cy = key
        else:
            z1, z2 = key
        active.add((str(z1), str(z2)))

    cand = data_store.get('transmission_candidates')
    if cand is not None and hasattr(cand, 'iterrows'):
        for _, r in cand.iterrows():
            if r.capacity_max > 0:
                active.add((str(r.zone1), str(r.zone2)))

    if not active:
        # Toy / pre-existing-fleet datasets: fall back to dense.
        active = {
            (z1, z2) for z1 in data_store.get('zone', [])
            for z2 in data_store.get('zone', []) if z1 != z2
        }

    active_lines = sorted(active)
    # Per-zone neighbour lists for power-balance quicksums.
    out_neighbours = defaultdict(list)
    in_neighbours = defaultdict(list)
    for (z1, z2) in active_lines:
        out_neighbours[z1].append(z2)
        in_neighbours[z2].append(z1)
    data_store['active_lines'] = active_lines
    data_store['out_neighbours'] = dict(out_neighbours)
    data_store['in_neighbours'] = dict(in_neighbours)


def process_data(
    params_info : dict, input_folder : str, base_year : int = None
) -> dict:
    """Load and process data from input folder based on parameters settings.

    Parameters
    ----------
    params_info : dict
        Dictionary containing parameters information.
    input_folder : str
        Path to the input folder.
    base_year : int, optional
        Optional NPV discounting reference year (``<= min(year)``). When
        ``None`` (default), ``compute_cost_factors`` discounts to the first
        modeled year.

    Returns
    -------
    dict
        Dictionary containing processed parameters.
    """
    check_schema(params_info)
    file_params = {
        k: v for k, v in params_info.items() if not k.startswith("_")
    }
    data_store = {}
    if base_year is not None:
        data_store["base_year"] = _validate_base_year(base_year)
    load_excel_data(input_folder, file_params, data_store)
    extract_sets(data_store)
    compute_cost_factors(data_store)
    compute_active_zone_tech(data_store)
    compute_active_lines(data_store)

    return data_store

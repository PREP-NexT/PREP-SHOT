#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight starter scenario generator (``prepshot init``).

Creates a self-contained, minimal 2-zone / 2-year / 24-hour PREP-SHOT
scenario directory using the canonical ``_schema_version: 2`` input
layout so users who install PREP-SHOT from PyPI (without cloning the
multi-megabyte ``examples/`` tree) can run their first CEM and PCM
solves in seconds.
"""
import csv
import json
import math
from pathlib import Path
from typing import Union


# Canonical schema-version-2 params.json descriptor. Optional modules
# (reservoir hydro, finance, reserves, DC-OPF, UC, piecewise heat rates)
# are pre-registered with ``"required": false`` so users can drop CSVs
# into ``input/`` without editing ``params.json``.
STARTER_PARAMS_JSON = {
    "_schema_version": 2,
    "existing_fleet": {
        "file_name": "tech_existing",
        "format": "long",
        "drop_na": True,
    },
    "max_gen_profile": {
        "file_name": "tech_max_gen_profile",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 1,
    },
    "min_gen_profile": {
        "file_name": "tech_min_gen_profile",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "carbon_emission_limit": {
        "file_name": "policy_carbon_emission_limit",
        "format": "table",
        "drop_na": False,
        "required": False,
    },
    "emission_factor": {
        "file_name": "tech_emission_factor",
        "format": "long",
        "drop_na": True,
    },
    "water_delay_time": {
        "file_name": "reservoir_water_delay_time",
        "format": "table",
        "drop_na": False,
        "required": False,
    },
    "demand": {
        "file_name": "demand",
        "format": "long",
        "drop_na": True,
    },
    "discount_factor": {
        "file_name": "economic_discount_factor",
        "format": "long",
        "drop_na": True,
    },
    "distance": {
        "file_name": "transmission_distance",
        "format": "long",
        "drop_na": True,
    },
    "discharge_efficiency": {
        "file_name": "storage_discharge_efficiency",
        "format": "long",
        "drop_na": True,
    },
    "charge_efficiency": {
        "file_name": "storage_charge_efficiency",
        "format": "long",
        "drop_na": True,
    },
    "energy_to_power_ratio": {
        "file_name": "storage_energy_to_power_ratio",
        "format": "long",
        "drop_na": True,
    },
    "fuel_price": {
        "file_name": "tech_fuel_price",
        "format": "long",
        "drop_na": True,
    },
    "inflow": {
        "file_name": "reservoir_inflow",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "initial_energy_storage_level": {
        "file_name": "storage_initial_level",
        "format": "long",
        "drop_na": True,
    },
    "lifetime": {
        "file_name": "tech_lifetime",
        "format": "long",
        "drop_na": True,
    },
    "expansion_candidates": {
        "file_name": "tech_candidates",
        "format": "table",
        "drop_na": False,
    },
    "ramp_down": {
        "file_name": "tech_ramp_down",
        "format": "long",
        "drop_na": True,
    },
    "ramp_up": {
        "file_name": "tech_ramp_up",
        "format": "long",
        "drop_na": True,
    },
    "reservoir_zone": {
        "file_name": "reservoir_zone",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_coefficient": {
        "file_name": "reservoir_coefficient",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_outflow_min": {
        "file_name": "reservoir_outflow_min",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_outflow_max": {
        "file_name": "reservoir_outflow_max",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_generation_flow_max": {
        "file_name": "reservoir_generation_flow_max",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_capacity_min": {
        "file_name": "reservoir_capacity_min",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_capacity_max": {
        "file_name": "reservoir_capacity_max",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_head": {
        "file_name": "reservoir_head",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_storage_max": {
        "file_name": "reservoir_storage_max",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reservoir_storage_min": {
        "file_name": "reservoir_storage_min",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "final_reservoir_storage_level": {
        "file_name": "reservoir_final_storage_level",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "initial_reservoir_storage_level": {
        "file_name": "reservoir_initial_storage_level",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "technology_fixed_OM_cost": {
        "file_name": "tech_fixed_OM_cost",
        "format": "long",
        "drop_na": True,
    },
    "technology_investment_cost": {
        "file_name": "tech_investment_cost",
        "format": "long",
        "drop_na": True,
    },
    "technology_capacity_max": {
        "file_name": "tech_capacity_max",
        "format": "long",
        "drop_na": True,
    },
    "technology_capacity_min": {
        "file_name": "tech_capacity_min",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "carbon_tax": {
        "file_name": "policy_carbon_tax",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "carbon_offset_price": {
        "file_name": "policy_carbon_offset_price",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "carbon_offset_limit": {
        "file_name": "policy_carbon_offset_limit",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "technology_variable_OM_cost": {
        "file_name": "tech_variable_OM_cost",
        "format": "long",
        "drop_na": True,
    },
    "transmission_existing": {
        "file_name": "transmission_existing",
        "format": "long",
        "drop_na": True,
    },
    "transmission_candidates": {
        "file_name": "transmission_candidates",
        "format": "table",
        "drop_na": False,
    },
    "transmission_line_efficiency": {
        "file_name": "transmission_efficiency",
        "format": "long",
        "drop_na": True,
    },
    "transmission_line_investment_cost": {
        "file_name": "transmission_investment_cost",
        "format": "long",
        "drop_na": True,
    },
    "transmission_line_fixed_OM_cost": {
        "file_name": "transmission_fixed_OM_cost",
        "format": "long",
        "drop_na": True,
    },
    "transmission_line_variable_OM_cost": {
        "file_name": "transmission_variable_OM_cost",
        "format": "long",
        "drop_na": True,
    },
    "transmission_line_lifetime": {
        "file_name": "transmission_lifetime",
        "format": "long",
        "drop_na": True,
    },
    "technologies": {
        "file_name": "tech_registry",
        "format": "table",
        "drop_na": False,
    },
    "reservoir_tailrace_level_discharge_function": {
        "file_name": "reservoir_tailrace_level_discharge_function",
        "format": "table",
        "drop_na": False,
        "required": False,
    },
    "reservoir_forebay_level_volume_function": {
        "file_name": "reservoir_forebay_level_volume_function",
        "format": "table",
        "drop_na": False,
        "required": False,
    },
    "public_debt_ratio": {
        "file_name": "finance_public_debt_ratio",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "private_debt_ratio": {
        "file_name": "finance_private_debt_ratio",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "cost_of_public_debt": {
        "file_name": "finance_cost_of_public_debt",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "cost_of_private_debt": {
        "file_name": "finance_cost_of_private_debt",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "cost_of_private_equity": {
        "file_name": "finance_cost_of_private_equity",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "public_debt_max_system": {
        "file_name": "finance_public_debt_max_system",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "public_debt_max_zone": {
        "file_name": "finance_public_debt_max_zone",
        "format": "long",
        "drop_na": True,
        "required": False,
    },
    "reserve_eligible": {
        "file_name": "tech_reserve_eligible",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "reserve_requirement": {
        "file_name": "reserve_requirement",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "transmission_susceptance": {
        "file_name": "transmission_susceptance",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "uc_eligible": {
        "file_name": "tech_uc_eligible",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "uc_unit_size": {
        "file_name": "tech_unit_size",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 1,
    },
    "uc_min_up_time": {
        "file_name": "tech_min_up_time",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 1,
    },
    "uc_min_down_time": {
        "file_name": "tech_min_down_time",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 1,
    },
    "uc_startup_cost": {
        "file_name": "tech_startup_cost",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "uc_no_load_cost": {
        "file_name": "tech_no_load_cost",
        "format": "long",
        "drop_na": True,
        "required": False,
        "default": 0,
    },
    "contingencies": {
        "file_name": "transmission_contingencies",
        "format": "table",
        "drop_na": True,
        "required": False,
    },
    "heat_rate": {
        "file_name": "tech_heat_rate",
        "format": "table",
        "drop_na": True,
        "required": False,
    },
}

STARTER_CONFIG_JSON = {
    "general_parameters": {
        "input_folder": "input",
        "output_folder": "output",
        "output_filename": "baseline",
        "hour": 24,
        "month": 1,
        "dt": 1,
        "hours_in_year": 8760,
        "price": 0.0,
        "save_excel": True,
    },
    "hydro_parameters": {
        "isinflow": False,
        "error_threshold": 0.001,
        "iteration_number": 1,
    },
    "solver_parameters": {
        "solver": "highs",
    },
    "reserve_parameters": {
        "is_reserve": False,
    },
    "dc_parameters": {
        "is_dc_flow": False,
        "reference_zone": "North",
        "is_n1_secure": False,
    },
    "uc_parameters": {
        "is_uc": False,
        "uc_relaxation": "continuous",
    },
    "cost_parameters": {
        "is_piecewise_heat_rate": False,
    },
    "pcm_parameters": {
        "year": 2025,
        "horizon_h": 24,
        "step_h": 24,
    },
}


def _write_csv(path: Path, header: list, rows: list) -> None:
    """Write a tidy UTF-8 CSV file with Unix newlines."""
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def init_scenario(
    target_dir: Union[str, Path] = "prepshot_scenario",
    *,
    force: bool = False,
) -> Path:
    """Create a minimal, runnable 2-zone PREP-SHOT starter scenario.

    The generated directory contains ``config.json``, ``params.json``
    (``_schema_version: 2``), and ``input/*.csv`` for a 2-zone
    (``North`` / ``South``), 2-year (``2025``, ``2030``), 24-hour
    system with ``Gas``, ``Solar``, ``Battery``, and one inter-zone
    transmission corridor. Both CEM (``prepshot``) and rolling PCM
    (``python -m prepshot.pcm .``) solve cleanly out of the box with
    HiGHS.

    Parameters
    ----------
    target_dir : str or Path, optional
        Directory to create. Defaults to ``"prepshot_scenario"``.
    force : bool, optional
        Allow writing into an existing non-empty directory. Defaults
        to ``False`` (raises ``FileExistsError`` if non-empty).

    Returns
    -------
    Path
        Resolved path to the created scenario directory.
    """
    root = Path(target_dir).resolve()
    if root.exists() and any(root.iterdir()) and not force:
        raise FileExistsError(
            f"Target directory '{root}' already exists and is not empty. "
            "Pass force=True (or --force) to overwrite."
        )

    input_dir = root / "input"
    input_dir.mkdir(parents=True, exist_ok=True)

    (root / "config.json").write_text(
        json.dumps(STARTER_CONFIG_JSON, indent=4) + "\n",
        encoding="utf-8",
    )
    (root / "params.json").write_text(
        json.dumps(STARTER_PARAMS_JSON, indent=4) + "\n",
        encoding="utf-8",
    )

    zones = ["North", "South"]
    years = [2025, 2030]
    hours = list(range(1, 25))
    techs = ["Gas", "Solar", "Battery"]

    # Technology registry
    _write_csv(
        input_dir / "tech_registry.csv",
        ["tech", "name", "carrier", "is_storage"],
        [
            ["Gas", "Combined-Cycle Gas", "gas", False],
            ["Solar", "Utility Solar PV", "solar", False],
            ["Battery", "4-Hour Li-ion Battery", "storage", True],
        ],
    )

    # Demand (MW): smooth diurnal profile, higher in South and growing in 2030
    demand_rows = []
    for z in zones:
        base_mw = 60.0 if z == "North" else 90.0
        for y in years:
            growth = 1.0 if y == 2025 else 1.25
            for h in hours:
                diurnal = 0.8 + 0.35 * math.sin((h - 8) * math.pi / 12.0)
                val = round(base_mw * growth * max(0.55, diurnal), 2)
                demand_rows.append([z, y, 1, h, "MW", val])
    _write_csv(
        input_dir / "demand.csv",
        ["zone", "year", "month", "hour", "unit", "value"],
        demand_rows,
    )

    # Discount factor
    _write_csv(
        input_dir / "economic_discount_factor.csv",
        ["zone", "year", "unit", "value"],
        [[z, y, "fraction", 0.07] for z in zones for y in years],
    )

    # Existing fleet (MW)
    _write_csv(
        input_dir / "tech_existing.csv",
        ["tech", "zone", "commission_year", "unit", "capacity"],
        [
            ["Gas", "North", 2020, "MW", 90.0],
            ["Gas", "South", 2020, "MW", 120.0],
            ["Solar", "North", 2022, "MW", 40.0],
            ["Battery", "South", 2023, "MW", 20.0],
        ],
    )

    # Expansion candidates (MW)
    cand_rows = []
    for z in zones:
        for te in techs:
            for y in years:
                cap_max = 300.0 if te == "Solar" else 200.0
                cand_rows.append([z, te, y, "MW", 0.0, cap_max])
    _write_csv(
        input_dir / "tech_candidates.csv",
        ["zone", "tech", "year", "unit", "capacity_min", "capacity_max"],
        cand_rows,
    )

    # Capacity max (MW)
    _write_csv(
        input_dir / "tech_capacity_max.csv",
        ["zone", "tech", "year", "unit", "value"],
        [[z, te, y, "MW", "inf"] for z in zones for te in techs for y in years],
    )

    # Lifetime (yr) -- looked up at commissioning year (both historical
    # vintages from tech_existing.csv and modeled expansion years).
    lifetimes = {"Gas": 30, "Solar": 25, "Battery": 15}
    lifetime_years = sorted(set(years) | {2020, 2022, 2023})
    _write_csv(
        input_dir / "tech_lifetime.csv",
        ["tech", "year", "unit", "value"],
        [
            [te, y, "years", lifetimes[te]]
            for te in techs
            for y in lifetime_years
        ],
    )

    # Costs and emissions
    inv_cost = {
        ("Gas", 2025): 1_000_000.0,
        ("Gas", 2030): 1_000_000.0,
        ("Solar", 2025): 750_000.0,
        ("Solar", 2030): 600_000.0,
        ("Battery", 2025): 800_000.0,
        ("Battery", 2030): 600_000.0,
    }
    fix_cost = {"Gas": 25_000.0, "Solar": 12_000.0, "Battery": 15_000.0}
    var_cost = {"Gas": 4.0, "Solar": 0.0, "Battery": 0.5}
    fuel_cost = {"Gas": 42.0, "Solar": 0.0, "Battery": 0.0}
    ef_val = {"Gas": 0.40, "Solar": 0.0, "Battery": 0.0}

    _write_csv(
        input_dir / "tech_investment_cost.csv",
        ["tech", "year", "unit", "value"],
        [[te, y, "USD/MW", inv_cost[(te, y)]] for te in techs for y in years],
    )
    _write_csv(
        input_dir / "tech_fixed_OM_cost.csv",
        ["tech", "year", "unit", "value"],
        [[te, y, "USD/MW/year", fix_cost[te]] for te in techs for y in years],
    )
    _write_csv(
        input_dir / "tech_variable_OM_cost.csv",
        ["tech", "year", "unit", "value"],
        [[te, y, "USD/MWh", var_cost[te]] for te in techs for y in years],
    )
    _write_csv(
        input_dir / "tech_fuel_price.csv",
        ["tech", "year", "unit", "value"],
        [[te, y, "USD/MWh", fuel_cost[te]] for te in techs for y in years],
    )
    _write_csv(
        input_dir / "tech_emission_factor.csv",
        ["tech", "year", "unit", "value"],
        [[te, y, "tonneCO2/MWh", ef_val[te]] for te in techs for y in years],
    )

    # Ramp rates (fraction of capacity per hour)
    ramps = {"Gas": 0.6, "Solar": 1.0, "Battery": 1.0}
    _write_csv(
        input_dir / "tech_ramp_up.csv",
        ["tech", "unit", "value"],
        [[te, "fraction", ramps[te]] for te in techs],
    )
    _write_csv(
        input_dir / "tech_ramp_down.csv",
        ["tech", "unit", "value"],
        [[te, "fraction", ramps[te]] for te in techs],
    )

    # Solar hourly availability profile (p_max_pu)
    solar_rows = []
    for z in zones:
        peak_cf = 0.85 if z == "North" else 0.70
        for y in years:
            for h in hours:
                if 7 <= h <= 18:
                    cf = round(peak_cf * math.sin((h - 6) * math.pi / 13.0), 4)
                else:
                    cf = 0.0
                solar_rows.append(["Solar", z, y, 1, h, "fraction", cf])
    _write_csv(
        input_dir / "tech_max_gen_profile.csv",
        ["tech", "zone", "year", "month", "hour", "unit", "value"],
        solar_rows,
    )

    # Storage parameters
    _write_csv(
        input_dir / "storage_charge_efficiency.csv",
        ["tech", "year", "unit", "value"],
        [["Battery", y, "fraction", 0.92] for y in years],
    )
    _write_csv(
        input_dir / "storage_discharge_efficiency.csv",
        ["tech", "year", "unit", "value"],
        [["Battery", y, "fraction", 0.92] for y in years],
    )
    _write_csv(
        input_dir / "storage_energy_to_power_ratio.csv",
        ["tech", "unit", "value"],
        [["Battery", "hours", 4.0]],
    )
    _write_csv(
        input_dir / "storage_initial_level.csv",
        ["tech", "zone", "unit", "value"],
        [["Battery", z, "fraction", 0.5] for z in zones],
    )

    # Transmission corridor North <-> South (both directions)
    pairs = [("North", "South"), ("South", "North")]
    _write_csv(
        input_dir / "transmission_existing.csv",
        ["zone1", "zone2", "commission_year", "unit", "capacity"],
        [[z1, z2, 2020, "MW", 40.0] for z1, z2 in pairs],
    )
    _write_csv(
        input_dir / "transmission_candidates.csv",
        ["zone1", "zone2", "year", "unit", "capacity_min", "capacity_max"],
        [[z1, z2, y, "MW", 0.0, 200.0] for z1, z2 in pairs for y in years],
    )
    _write_csv(
        input_dir / "transmission_distance.csv",
        ["zone1", "zone2", "unit", "value"],
        [[z1, z2, "km", 150.0] for z1, z2 in pairs],
    )
    _write_csv(
        input_dir / "transmission_efficiency.csv",
        ["zone1", "zone2", "unit", "value"],
        [[z1, z2, "fraction", 0.97] for z1, z2 in pairs],
    )
    _write_csv(
        input_dir / "transmission_investment_cost.csv",
        ["zone1", "zone2", "year", "unit", "value"],
        [[z1, z2, y, "USD/MW/km", 1200.0] for z1, z2 in pairs for y in years],
    )
    _write_csv(
        input_dir / "transmission_fixed_OM_cost.csv",
        ["zone1", "zone2", "year", "unit", "value"],
        [[z1, z2, y, "USD/MW/km/year", 20.0] for z1, z2 in pairs for y in years],
    )
    _write_csv(
        input_dir / "transmission_variable_OM_cost.csv",
        ["zone1", "zone2", "year", "unit", "value"],
        [[z1, z2, y, "USD/MWh", 0.5] for z1, z2 in pairs for y in years],
    )
    line_lifetime_years = sorted(set(years) | {2020})
    _write_csv(
        input_dir / "transmission_lifetime.csv",
        ["zone1", "zone2", "year", "unit", "value"],
        [
            [z1, z2, y, "years", 40]
            for z1, z2 in pairs
            for y in line_lifetime_years
        ],
    )

    # Example carbon policy (unconstrained in 2025, 2030 cap encourages Solar + Battery)
    _write_csv(
        input_dir / "policy_carbon_emission_limit.csv",
        ["limit_id", "year", "unit", "value", "zones"],
        [
            ["system_cap", 2025, "tonneCO2", "inf", "North,South"],
            ["system_cap", 2030, "tonneCO2", 350000.0, "North,South"],
        ],
    )

    return root

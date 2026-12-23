#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verification tests for internal numerical scaling and sparse CO2 tree.

Validates that the default numerical conditioning and sparsity improvements in
``hydro.py`` (``Mm^3`` storage scaling + skipping redundant flow/output bounds),
``co2.py`` (``ktCO2`` scaling + 3-level sparse reduction tree for ``> 48``
time steps + ``rate == 0`` shortcut), and ``finance.py`` (``MUSD`` budget row
scaling) are strictly mathematically equivalent to the unscaled formulation:

1. Exact primal & objective equivalence (< 1e-6 relative error) on a >48h
   (72h) multi-zone scenario with cascading hydro, dynamic water-head
   iteration (``iteration_number=2``), binding carbon cap, positive/zero
   carbon-offset rates, and binding zone/system public-debt caps.
2. Exact physical unit restoration (``m^3``) for ``storage_reservoir`` across
   ``head_iteration.py`` and ``pcm.py`` state extraction.
3. Redundant hydro flow/output bounds (``<= 0`` lower, ``inf`` upper) are
   skipped while finite bounds are strictly retained.
4. Scaled duals on ``emission_limit_cons`` (``USD/ktCO2``) and
   ``public_debt_max_*_cons`` (``USD/MUSD``) match unscaled shadow prices
   after dividing by ``model._emission_scale`` / ``model._finance_scale``.
5. Backend parity across PyOptInterface (``highs``) and ``MatrixModel``
   (``highs_matrix``, ``scipy``).
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

try:
    import pyoptinterface as poi
    from prepshot._model.co2 import AddCo2EmissionConstraints
    from prepshot._model.finance import AddFinanceConstraints
    from prepshot._model.hydro import AddHydropowerConstraints
    from prepshot.load_data import compute_cost_factors
    from prepshot.model import create_model
    from prepshot.output_data import extract_results_hydro
    from prepshot.pcm import _extract_window_state
    from prepshot.set_up import initialize_environment
    from prepshot.solver import solve_model
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False

try:
    import highspy  # noqa: F401
    HIGHSPY_AVAILABLE = True
except ImportError:
    HIGHSPY_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
THREE_ZONE_DIR = REPO_ROOT / 'examples' / 'three_zone'


def _build_72h_coupled_params(
    tmp_dir: Path,
    *,
    n_hours: int = 72,
    iteration_number: int = 2,
    price: float = 0.01,
    offset_rate_ba1: float = 0.05,
    offset_rate_ba2: float = 0.0,
    solver_cfg: dict = None,
):
    """Build a synthetic 72h cascading-hydro + carbon + finance CEM params dict.

    Uses two cascaded hydro stations from ``three_zone``:
    - ``Grand_Coulee`` (upstream, BA1): ``min_outflow=0``, ``max_outflow=inf``,
      ``max_genflow=inf``, ``min_capacity=0``, ``max_capacity=inf`` (tests
      redundant-bound skipping).
    - ``Chief_Joseph`` (downstream, BA1, 1h delay): finite positive lower and
      finite upper bounds on outflow, genflow, and output (tests retention of
      all finite bounds).
    Plus Coal (dirty, cheap) and Solar (clean, more expensive) so both the
    carbon emission cap and the public-debt caps bind cleanly.
    """
    sc = tmp_dir / 'sc'
    shutil.copytree(
        THREE_ZONE_DIR, sc,
        ignore=shutil.ignore_patterns('output', 'log'),
    )
    cfg_path = sc / 'config.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    cfg['general_parameters']['hour'] = n_hours
    cfg['general_parameters']['month'] = 1
    cfg['general_parameters']['dt'] = 1
    cfg['general_parameters']['price'] = price
    cfg['hydro_parameters']['isinflow'] = True
    cfg['hydro_parameters']['iteration_number'] = iteration_number
    cfg['hydro_parameters']['error_threshold'] = 1e-9  # force all iterations
    cfg['dc_parameters']['is_dc_flow'] = False
    cfg['uc_parameters']['is_uc'] = False
    cfg['cost_parameters']['is_piecewise_heat_rate'] = False
    cfg['reserve_parameters']['is_reserve'] = False
    if solver_cfg is not None:
        cfg['solver_parameters'] = dict(solver_cfg)
    cfg_path.write_text(json.dumps(cfg), encoding='utf-8')

    argv_before = sys.argv
    cwd_before = os.getcwd()
    sys.argv = [argv_before[0]]
    os.chdir(sc)
    try:
        params = initialize_environment({
            'filepath': str(sc),
            'config_filename': str(cfg_path),
            'params_filename': str(sc / 'params.json'),
        })
    finally:
        sys.argv = argv_before
        os.chdir(cwd_before)

    years = [2020]
    months = [1]
    hours = list(range(1, n_hours + 1))
    zones = ['BA1', 'BA2']
    hydro_stations = ['Grand_Coulee', 'Chief_Joseph']
    techs = ['Coal', 'Solar', 'Gas'] + hydro_stations

    params['year'] = years
    params['month'] = months
    params['hour'] = hours
    params['zone'] = zones
    params['tech'] = techs
    params['station_id'] = hydro_stations
    params['dt'] = 1
    params['hours_in_year'] = 8760
    params['weight'] = float(n_hours) / 8760.0
    params['price'] = price
    params['isinflow'] = True
    params['iteration_number'] = iteration_number
    params['error_threshold'] = 1e-9

    params['technologies'] = pd.DataFrame([
        {'tech': 'Coal', 'name': 'Coal', 'carrier': 'coal', 'is_storage': False},
        {'tech': 'Gas', 'name': 'Gas', 'carrier': 'gas', 'is_storage': False},
        {'tech': 'Solar', 'name': 'Solar', 'carrier': 'solar', 'is_storage': False},
        {'tech': 'Grand_Coulee', 'name': 'Grand Coulee', 'carrier': 'hydro', 'is_storage': False},
        {'tech': 'Chief_Joseph', 'name': 'Chief Joseph', 'carrier': 'hydro', 'is_storage': False},
    ])

    # Keep only 2-station cascade (Grand_Coulee -> Chief_Joseph, 1h delay).
    params['water_delay_time'] = pd.DataFrame([
        {'upstream_tech': 'Grand_Coulee', 'downstream_tech': 'Chief_Joseph', 'delay': 1},
    ])
    params['reservoir_zone'] = {
        'Grand_Coulee': 'BA1',
        'Chief_Joseph': 'BA1',
    }

    # Station bounds: Grand_Coulee has redundant/unbounded bounds; Chief_Joseph
    # has strictly finite bounds so both skip and retain paths are verified.
    params['reservoir_outflow_min'] = {
        'Grand_Coulee': 0.0,
        'Chief_Joseph': 50.0,
    }
    params['reservoir_outflow_max'] = {
        'Grand_Coulee': np.inf,
        'Chief_Joseph': 5000.0,
    }
    params['reservoir_generation_flow_max'] = {
        'Grand_Coulee': np.inf,
        'Chief_Joseph': 3500.0,
    }
    params['reservoir_capacity_min'] = {
        'Grand_Coulee': 0.0,
        'Chief_Joseph': 10.0,
    }
    params['reservoir_capacity_max'] = {
        'Grand_Coulee': np.inf,
        'Chief_Joseph': 2200.0,
    }

    # Extend inflow and storage bounds cleanly across all 72 hours (in m^3/s and m^3).
    base_inflow = params['inflow']
    base_smin = params['reservoir_storage_min']
    base_smax = params['reservoir_storage_max']
    new_inflow = {}
    new_smin = {}
    new_smax = {}
    for s in hydro_stations:
        for h in hours:
            h_src = ((h - 1) % 48) + 1
            new_inflow[(s, 2020, 1, h)] = float(base_inflow[(s, 2020, 1, h_src)])
            new_smin[(s, 1, h)] = float(base_smin[(s, 1, h_src)])
            new_smax[(s, 1, h)] = float(base_smax[(s, 1, h_src)])
    params['inflow'] = new_inflow
    params['reservoir_storage_min'] = new_smin
    params['reservoir_storage_max'] = new_smax

    # Existing fleet: hydro stations + modest coal; expansion needed for demand.
    params['existing_fleet'] = {
        ('Grand_Coulee', 'BA1', 2020): 6000.0,
        ('Chief_Joseph', 'BA1', 2020): 2200.0,
    }
    params['transmission_existing'] = {}
    params['transmission_candidates'] = pd.DataFrame(
        columns=['zone1', 'zone2', 'year', 'capacity_min', 'capacity_max']
    )

    cand_rows = []
    for z in zones:
        for te in ('Coal', 'Gas', 'Solar'):
            cand_rows.append({
                'zone': z, 'tech': te, 'year': 2020,
                'capacity_min': 0.0, 'capacity_max': np.inf,
            })
    params['expansion_candidates'] = pd.DataFrame(cand_rows)

    params['discount_factor'] = {(z, 2020): 0.07 for z in zones}
    params['lifetime'] = {(te, 2020): 30 for te in techs}
    params['technology_investment_cost'] = {
        ('Coal', 2020): 1_200_000.0,
        ('Gas', 2020): 1_600_000.0,
        ('Solar', 2020): 2_200_000.0,
        ('Grand_Coulee', 2020): 0.0,
        ('Chief_Joseph', 2020): 0.0,
    }
    params['technology_fixed_OM_cost'] = {(te, 2020): 10_000.0 for te in techs}
    params['technology_variable_OM_cost'] = {
        ('Coal', 2020): 15.0,
        ('Gas', 2020): 35.0,
        ('Solar', 2020): 2.0,
        ('Grand_Coulee', 2020): 0.0,
        ('Chief_Joseph', 2020): 0.0,
    }
    params['fuel_price'] = {
        ('Coal', 2020): 25.0,
        ('Gas', 2020): 55.0,
        ('Solar', 2020): 0.0,
        ('Grand_Coulee', 2020): 0.0,
        ('Chief_Joseph', 2020): 0.0,
    }
    params['emission_factor'] = {
        ('Coal', 2020): 0.90,
        ('Gas', 2020): 0.40,
        ('Solar', 2020): 0.0,
        ('Grand_Coulee', 2020): 0.0,
        ('Chief_Joseph', 2020): 0.0,
    }
    params['ramp_up'] = {te: 1.0 for te in techs}
    params['ramp_down'] = {te: 1.0 for te in techs}
    # Realistic diurnal Solar capacity factor with gentle day-to-day variation
    # so dispatch and peak scarcity hours are uniquely determined (non-degenerate).
    solar_profile = {}
    for z in zones:
        for h in hours:
            hod = (h - 1) % 24
            day = (h - 1) // 24
            base_cf = max(0.0, np.sin(np.pi * (hod - 6) / 12.0)) if 6 <= hod <= 18 else 0.0
            cf = min(1.0, base_cf * (0.85 + 0.07 * day))
            solar_profile[('Solar', z, 2020, 1, h)] = float(cf)
    params['max_gen_profile'] = solar_profile
    params['min_gen_profile'] = {}
    params['technology_capacity_max'] = {
        (z, te, 2020): np.inf for z in zones for te in techs
    }
    params['technology_capacity_min'] = {
        (z, te, 2020): 0.0 for z in zones for te in techs
    }

    # Non-periodic demand with a unique peak hour (eliminates tied-peak dual
    # degeneracy across hours) while forcing both hydro and thermal dispatch.
    demand = {}
    for h in hours:
        diurnal = 1.0 + 0.15 * np.sin(2.0 * np.pi * (h - 1) / 24.0)
        trend = 1.0 + 0.001 * (h - 1) + (0.04 if h == 42 else 0.0)
        demand[('BA1', 2020, 1, h)] = 5500.0 * diurnal * trend
        demand[('BA2', 2020, 1, h)] = 1000.0 * diurnal * trend
    params['demand'] = demand

    # Binding carbon cap across BA1 + BA2 (annualized emissions).
    params['carbon_emission_limit'] = pd.DataFrame([
        {
            'limit_id': 'sys_co2',
            'year': 2020,
            'unit': 'tonneCO2',
            'value': 16_000_000.0,
            'zones': 'BA1,BA2',
        }
    ])
    params['carbon_tax'] = {(z, 2020): 0.0 for z in zones}
    params['carbon_offset_price'] = {('BA1', 2020): 20.0, ('BA2', 2020): 20.0}
    params['carbon_offset_limit'] = {
        ('BA1', 2020): offset_rate_ba1,
        ('BA2', 2020): offset_rate_ba2,
    }

    # Finance module with binding BA2 public-debt cap AND binding system cap.
    params['public_debt_ratio'] = {
        'Coal': 0.80,
        'Gas': 0.50,
        'Solar': 0.35,
        'Grand_Coulee': 0.0,
        'Chief_Joseph': 0.0,
    }
    params['private_debt_ratio'] = {te: 0.15 for te in techs}
    params['cost_of_public_debt'] = {(te, z): 0.05 for te in techs for z in zones}
    params['cost_of_private_debt'] = {(te, z): 0.07 for te in techs for z in zones}
    params['cost_of_private_equity'] = {(te, z): 0.11 for te in techs for z in zones}
    params['public_debt_max_zone'] = {
        ('BA1', 2020): np.inf,
        ('BA2', 2020): 1_100_000_000.0,
    }
    params['public_debt_max_system'] = {
        2020: 5_200_000_000.0,
    }

    compute_cost_factors(params)
    for k in (
        'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
        'active_lines', 'out_neighbours', 'in_neighbours',
    ):
        params.pop(k, None)
    return params


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestNumericalScalingAndSparsity(unittest.TestCase):
    """Verify strict mathematical equivalence of scaling & sparse CO2 tree."""

    def test_scaled_matches_unscaled_reference_72h_coupled_problem(self):
        """72h hydro + 3-level CO2 tree + finance matches unscaled to < 1e-6."""
        with tempfile.TemporaryDirectory() as tmp:
            params_scaled = _build_72h_coupled_params(
                Path(tmp) / 'scaled',
                n_hours=72,
                iteration_number=1,
                price=0.01,
                offset_rate_ba1=0.05,
                offset_rate_ba2=0.0,
            )
            params_ref = copy.deepcopy(params_scaled)

            # 1. Default scaled + 3-level CO2 sparse tree solve
            m_scaled = create_model(params_scaled)
            self.assertEqual(m_scaled._storage_scale, 1e6)
            self.assertEqual(m_scaled._emission_scale, 1e3)
            self.assertEqual(m_scaled._finance_scale, 1e6)
            self.assertIn((2020, 'BA1'), m_scaled._co2_raw_em_kt)
            self.assertIn((2020, 'BA2'), m_scaled._co2_raw_em_kt)
            self.assertTrue(solve_model(m_scaled, params_scaled))

            # 2. Unscaled reference solve (all scales=1.0, sparse tree disabled)
            with (
                mock.patch.object(AddHydropowerConstraints, '_STORAGE_SCALE', 1.0),
                mock.patch.object(AddCo2EmissionConstraints, '_EMISSION_SCALE', 1.0),
                mock.patch.object(
                    AddCo2EmissionConstraints, '_SPARSE_TREE_THRESHOLD', 10**9
                ),
                mock.patch.object(AddFinanceConstraints, '_FINANCE_SCALE', 1.0),
            ):
                m_ref = create_model(params_ref)
                self.assertEqual(m_ref._storage_scale, 1.0)
                self.assertEqual(m_ref._emission_scale, 1.0)
                self.assertEqual(m_ref._finance_scale, 1.0)
                self.assertEqual(m_ref._co2_raw_em_kt, {})
                self.assertTrue(solve_model(m_ref, params_ref))

            # Objective value matches within 1e-6 relative error (machine precision).
            obj_scaled = float(m_scaled.get_value(m_scaled.cost))
            obj_ref = float(m_ref.get_value(m_ref.cost))
            self.assertGreater(obj_ref, 0.0)
            self.assertLess(abs(obj_scaled - obj_ref) / abs(obj_ref), 1e-6)

            # Extracted NetCDF results: install, carbon, public_debt, LMPs.
            ds_scaled = extract_results_hydro(m_scaled)
            ds_ref = extract_results_hydro(m_ref)

            np.testing.assert_allclose(
                ds_scaled['install'].values,
                ds_ref['install'].values,
                rtol=1e-6, atol=1e-3,
            )
            np.testing.assert_allclose(
                ds_scaled['carbon'].values,
                ds_ref['carbon'].values,
                rtol=1e-6, atol=1e-2,
            )
            np.testing.assert_allclose(
                ds_scaled['public_debt_newtech'].values,
                ds_ref['public_debt_newtech'].values,
                rtol=1e-6, atol=1e2,
            )
            np.testing.assert_allclose(
                ds_scaled['shadow_price_demand'].values,
                ds_ref['shadow_price_demand'].values,
                rtol=1e-6, atol=1e-3,
            )

            # Physical terminal reservoir storage (m^3) matches exactly
            # (pinned by init/end storage equalities -> unique m^3 value).
            for s in m_scaled.station:
                for h_anchor in (m_scaled.hour_p[0], m_scaled.hour_p[-1]):
                    v_scaled_m3 = (
                        float(m_scaled.get_value(
                            m_scaled.storage_reservoir[s, h_anchor, 1, 2020]
                        )) * m_scaled._storage_scale
                    )
                    v_ref_m3 = float(
                        m_ref.get_value(
                            m_ref.storage_reservoir[s, h_anchor, 1, 2020]
                        )
                    )
                    self.assertLess(
                        abs(v_scaled_m3 - v_ref_m3) / max(abs(v_ref_m3), 1.0),
                        1e-6,
                    )

            # PCM state extractor restores physical m^3 storage cleanly.
            state_scaled = _extract_window_state(m_scaled, params_scaled, 72)
            state_ref = _extract_window_state(m_ref, params_ref, 72)
            for s in m_scaled.station:
                self.assertAlmostEqual(
                    state_scaled['hydro_storage'][s],
                    state_ref['hydro_storage'][s],
                    delta=max(abs(state_ref['hydro_storage'][s]) * 1e-6, 1.0),
                )

            # Zero offset-rate zone (BA2) must have zero carbon_offset.
            self.assertAlmostEqual(
                float(m_scaled.get_value(m_scaled.carbon_offset[2020, 'BA2'])),
                0.0,
                places=6,
            )

            # Binding duals match after dividing by scale factors.
            co2_dual_scaled = float(
                m_scaled.get_constraint_dual(
                    m_scaled.emission_limit_cons[('sys_co2', 2020)]
                )
            )
            co2_dual_ref = float(
                m_ref.get_constraint_dual(
                    m_ref.emission_limit_cons[('sys_co2', 2020)]
                )
            )
            self.assertNotAlmostEqual(co2_dual_ref, 0.0, places=3)
            self.assertLess(
                abs(co2_dual_scaled / m_scaled._emission_scale - co2_dual_ref)
                / abs(co2_dual_ref),
                1e-6,
            )

            zone_debt_dual_scaled = float(
                m_scaled.get_constraint_dual(
                    m_scaled.public_debt_max_zone_cons[2020, 'BA2']
                )
            )
            zone_debt_dual_ref = float(
                m_ref.get_constraint_dual(
                    m_ref.public_debt_max_zone_cons[2020, 'BA2']
                )
            )
            self.assertNotAlmostEqual(zone_debt_dual_ref, 0.0, places=5)
            self.assertLess(
                abs(
                    zone_debt_dual_scaled / m_scaled._finance_scale
                    - zone_debt_dual_ref
                ) / abs(zone_debt_dual_ref),
                1e-6,
            )

            sys_debt_dual_scaled = float(
                m_scaled.get_constraint_dual(
                    m_scaled.public_debt_max_system_cons[2020]
                )
            )
            sys_debt_dual_ref = float(
                m_ref.get_constraint_dual(
                    m_ref.public_debt_max_system_cons[2020]
                )
            )
            self.assertNotAlmostEqual(sys_debt_dual_ref, 0.0, places=5)
            self.assertLess(
                abs(
                    sys_debt_dual_scaled / m_scaled._finance_scale
                    - sys_debt_dual_ref
                ) / abs(sys_debt_dual_ref),
                1e-6,
            )

    def test_dynamic_head_iteration_restores_physical_storage_m3(self):
        """Multi-iteration dynamic water-head solve matches unscaled to < 1e-6."""
        with tempfile.TemporaryDirectory() as tmp:
            params_scaled = _build_72h_coupled_params(
                Path(tmp) / 'head_iter',
                n_hours=72,
                iteration_number=2,
                price=0.01,
            )
            # Pin a tight storage envelope around initial_storage so the
            # reservoir storage trajectory (and thus nonlinear forebay head on
            # iteration 2) is uniquely determined rather than LP-degenerate.
            for s in params_scaled['station_id']:
                s0 = float(params_scaled['initial_reservoir_storage_level'][s])
                params_scaled['final_reservoir_storage_level'][s] = s0
                for h in params_scaled['hour']:
                    params_scaled['reservoir_storage_min'][(s, 1, h)] = s0
                    params_scaled['reservoir_storage_max'][(s, 1, h)] = s0

            params_ref = copy.deepcopy(params_scaled)

            m_scaled = create_model(params_scaled)
            self.assertTrue(solve_model(m_scaled, params_scaled))

            with (
                mock.patch.object(AddHydropowerConstraints, '_STORAGE_SCALE', 1.0),
                mock.patch.object(AddCo2EmissionConstraints, '_EMISSION_SCALE', 1.0),
                mock.patch.object(
                    AddCo2EmissionConstraints, '_SPARSE_TREE_THRESHOLD', 10**9
                ),
                mock.patch.object(AddFinanceConstraints, '_FINANCE_SCALE', 1.0),
            ):
                m_ref = create_model(params_ref)
                self.assertTrue(solve_model(m_ref, params_ref))

            # If head_iteration failed to multiply storage_reservoir by
            # _storage_scale, forebay interpolation would use Mm^3 instead of
            # m^3 and iteration 2 objective / hydro generation would diverge.
            obj_scaled = float(m_scaled.get_value(m_scaled.cost))
            obj_ref = float(m_ref.get_value(m_ref.cost))
            self.assertLess(abs(obj_scaled - obj_ref) / abs(obj_ref), 1e-6)

            ds_scaled = extract_results_hydro(m_scaled)
            ds_ref = extract_results_hydro(m_ref)
            np.testing.assert_allclose(
                ds_scaled['gen'].values,
                ds_ref['gen'].values,
                rtol=1e-6, atol=1e-2,
            )
            for s in m_scaled.station:
                for h in m_scaled.hour_p:
                    v_scaled_m3 = (
                        float(m_scaled.get_value(
                            m_scaled.storage_reservoir[s, h, 1, 2020]
                        )) * m_scaled._storage_scale
                    )
                    v_ref_m3 = float(
                        m_ref.get_value(m_ref.storage_reservoir[s, h, 1, 2020])
                    )
                    self.assertLess(
                        abs(v_scaled_m3 - v_ref_m3) / max(abs(v_ref_m3), 1.0),
                        1e-6,
                    )

    def test_redundant_hydro_bounds_skipped_and_finite_retained(self):
        """Redundant <= 0 / inf hydro bounds are skipped; finite bounds kept."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _build_72h_coupled_params(
                Path(tmp) / 'bounds', n_hours=24, iteration_number=1
            )
            m = create_model(params)

            # 24h <= 48 threshold -> sparse CO2 tree stays inactive.
            self.assertEqual(m._co2_raw_em_kt, {})

            # Grand_Coulee has min_outflow=0, max_outflow=inf, max_genflow=inf,
            # min_capacity=0, max_capacity=inf -> all skipped.
            # Chief_Joseph has strictly finite bounds -> all 24 hours retained.
            for cons_dict in (
                m.outflow_low_bound_cons,
                m.outflow_up_bound_cons,
                m.genflow_up_bound_cons,
                m.output_low_bound_cons,
                m.output_up_bound_cons,
            ):
                self.assertEqual(len(cons_dict), 24)
                for h in m.hour:
                    self.assertNotIn(('Grand_Coulee', h, 1, 2020), cons_dict)
                    self.assertIn(('Chief_Joseph', h, 1, 2020), cons_dict)

    def test_zero_price_income_short_circuit(self):
        """income_rule returns zero expression cleanly when price == 0."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _build_72h_coupled_params(
                Path(tmp) / 'zero_price',
                n_hours=24,
                iteration_number=1,
                price=0.0,
            )
            m = create_model(params)
            self.assertTrue(solve_model(m, params))
            self.assertAlmostEqual(float(m.get_value(m.income)), 0.0, places=9)

    def test_matrix_backends_match_poi_highs_on_scaled_72h_problem(self):
        """PyOptInterface HiGHS matches MatrixModel (highs_matrix, scipy)."""
        available = ['scipy']
        if HIGHSPY_AVAILABLE:
            available.insert(0, 'highs_matrix')

        with tempfile.TemporaryDirectory() as tmp:
            params_poi = _build_72h_coupled_params(
                Path(tmp) / 'poi',
                n_hours=72,
                iteration_number=1,
                price=0.01,
                solver_cfg={'solver': 'highs'},
            )
            m_poi = create_model(params_poi)
            self.assertTrue(solve_model(m_poi, params_poi))
            obj_poi = float(m_poi.get_value(m_poi.cost))
            ds_poi = extract_results_hydro(m_poi)
            co2_dual_poi = float(
                m_poi.get_constraint_dual(
                    m_poi.emission_limit_cons[('sys_co2', 2020)]
                )
            )
            debt_dual_poi = float(
                m_poi.get_constraint_dual(
                    m_poi.public_debt_max_zone_cons[2020, 'BA2']
                )
            )
            self.assertNotAlmostEqual(co2_dual_poi, 0.0, places=3)
            self.assertNotAlmostEqual(debt_dual_poi, 0.0, places=3)

            for drv in available:
                with self.subTest(backend=drv):
                    params_mat = copy.deepcopy(params_poi)
                    params_mat['solver'] = {'solver': drv}
                    m_mat = create_model(params_mat)
                    self.assertTrue(solve_model(m_mat, params_mat))
                    obj_mat = float(m_mat.get_value(m_mat.cost))
                    self.assertLess(
                        abs(obj_mat - obj_poi) / abs(obj_poi), 1e-5
                    )
                    ds_mat = extract_results_hydro(m_mat)
                    np.testing.assert_allclose(
                        ds_mat['install'].values,
                        ds_poi['install'].values,
                        rtol=1e-4, atol=1e-2,
                    )
                    np.testing.assert_allclose(
                        ds_mat['carbon'].values,
                        ds_poi['carbon'].values,
                        rtol=1e-5, atol=1e-1,
                    )
                    np.testing.assert_allclose(
                        ds_mat['shadow_price_demand'].values,
                        ds_poi['shadow_price_demand'].values,
                        rtol=1e-4, atol=1e-2,
                    )
                    co2_dual_mat = float(
                        m_mat.get_constraint_dual(
                            m_mat.emission_limit_cons[('sys_co2', 2020)]
                        )
                    )
                    debt_dual_mat = float(
                        m_mat.get_constraint_dual(
                            m_mat.public_debt_max_zone_cons[2020, 'BA2']
                        )
                    )
                    self.assertLess(
                        abs(co2_dual_mat - co2_dual_poi) / abs(co2_dual_poi),
                        1e-4,
                    )
                    self.assertLess(
                        abs(debt_dual_mat - debt_dual_poi) / abs(debt_dual_poi),
                        1e-4,
                    )


if __name__ == '__main__':
    unittest.main()

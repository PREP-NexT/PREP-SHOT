#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for P0 bug fixes across DC-OPF N-1, load_data, PCM, and hydro.

Covers:
1. Sparse N-1 security-constrained DC-OPF (``is_n1_secure=True``) builds and
   solves without ``KeyError`` on both full and genuinely sparse topologies,
   enforces zero flow on outaged lines, and works on both POI and MatrixModel.
2. PCM ``_lock_no_expansion`` pins ``cap_newline`` (not only ``cap_newtech``).
3. PCM ``run_pcm`` and CLI respect ``config.json`` ``pcm_parameters.horizon_h``
   and ``step_h`` when not explicitly overridden, and validate step <= horizon.
4. PCM ``_extract_window_state`` preserves multi-window lookback history when
   ``delay > step_h`` or ``min_up/min_down > step_h``, resolves time-indexed
   reservoir storage bounds at ``terminal_hour``, and handles infinite upper
   bounds without producing ``NaN``.
5. Zero-price hydropower (``general_parameters.price <= 0``) pins
   ``model.withdraw`` to 0 so water balance cannot silently evaporate inflow.
"""
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

try:
    import pyoptinterface as poi
    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.solver import solve_model
    from prepshot.pcm import (
        _build_window_params,
        _extract_window_state,
        _lock_no_expansion,
        run_pcm,
        main as pcm_main,
    )
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
THREE_ZONE_DIR = REPO_ROOT / 'examples' / 'three_zone'


def _load_three_zone(
    scenario_dir: Path, config_overrides=None, hours: int = 8
) -> dict:
    """Copy ``three_zone`` into ``scenario_dir``, patch config, and load."""
    shutil.copytree(
        THREE_ZONE_DIR, scenario_dir,
        ignore=shutil.ignore_patterns('output', 'log'),
    )
    cfg_path = scenario_dir / 'config.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    cfg['general_parameters']['hour'] = hours
    cfg['hydro_parameters']['isinflow'] = False
    cfg['hydro_parameters']['iteration_number'] = 1
    cfg['dc_parameters']['is_dc_flow'] = False
    cfg['dc_parameters']['is_n1_secure'] = False
    cfg['uc_parameters']['is_uc'] = False
    cfg['cost_parameters']['is_piecewise_heat_rate'] = False
    cfg['reserve_parameters']['is_reserve'] = False
    if config_overrides:
        for section, vals in config_overrides.items():
            cfg.setdefault(section, {}).update(vals)
    cfg_path.write_text(json.dumps(cfg), encoding='utf-8')

    argv_before = sys.argv
    cwd_before = os.getcwd()
    sys.argv = [argv_before[0]]
    os.chdir(scenario_dir)
    try:
        return initialize_environment({
            'filepath': str(scenario_dir),
            'config_filename': str(cfg_path),
            'params_filename': str(scenario_dir / 'params.json'),
        })
    finally:
        sys.argv = argv_before
        os.chdir(cwd_before)


def _trim_single_year(params: dict, year: int = 2020) -> None:
    """Restrict loaded params to a single planning year for fast tests."""
    params['year'] = [year]
    cel = params.get('carbon_emission_limit')
    if cel is not None and hasattr(cel, 'iterrows'):
        params['carbon_emission_limit'] = cel[cel['year'] == year].copy()


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestDCFlowN1Fixes(unittest.TestCase):
    """P0-1: Sparse N-1 security-constrained DC-OPF."""

    def _setup_n1_dispatch_case(self, params: dict) -> None:
        """Make N-1 genuinely binding on three_zone's 3-line triangle.

        BA1 has cheap Coal (10 $/MWh); BA2 and BA3 have expensive Coal
        (100 $/MWh). Each line is capped at 100 MW existing (no new line
        build), demand is 150 MW at BA2 and 0 MW at BA1/BA3.
        In base DC-OPF, BA1 can send up to 150 MW to BA2 across direct line
        BA1-BA2 (100 MW) + parallel path BA1-BA3-BA2 (50 MW).
        Under N-1 outage of BA1-BA2, ALL flow from BA1 to BA2 must go via
        BA1-BA3-BA2 (capped at 100 MW), forcing BA2 to generate at least
        50 MW locally at 100 $/MWh -> preventive N-1 cost strictly > base!
        """
        y = 2020
        _trim_single_year(params, y)
        params['carbon_emission_limit'] = None
        params['existing_fleet'] = {
            ('Coal', 'BA1', y): 500.0,
            ('Coal', 'BA2', y): 500.0,
            ('Coal', 'BA3', y): 500.0,
        }
        cand = params['expansion_candidates']
        cand = cand.copy()
        cand['capacity_max'] = 0.0
        params['expansion_candidates'] = cand

        tcand = params['transmission_candidates'].copy()
        tcand['capacity_max'] = 0.0
        params['transmission_candidates'] = tcand
        params['transmission_existing'] = {
            ('BA1', 'BA2', y): 100.0,
            ('BA2', 'BA1', y): 100.0,
            ('BA1', 'BA3', y): 100.0,
            ('BA3', 'BA1', y): 100.0,
            ('BA2', 'BA3', y): 100.0,
            ('BA3', 'BA2', y): 100.0,
        }
        params['transmission_line_efficiency'] = {
            (z1, z2): 1.0
            for (z1, z2, _) in params['transmission_existing']
        }
        params['transmission_susceptance'] = {
            ('BA1', 'BA2'): 1000.0,
            ('BA1', 'BA3'): 1000.0,
            ('BA2', 'BA3'): 1000.0,
        }
        params['contingencies'] = pd.DataFrame([
            {'zone1': 'BA1', 'zone2': 'BA2'},
            {'zone1': 'BA1', 'zone2': 'BA3'},
        ])
        params['fuel_price'][('Coal', y)] = 0.0
        params['technology_variable_OM_cost'][('Coal', y)] = 10.0
        # Put cheap Coal in BA1 and expensive dispatchable Wind (p_max_pu=1)
        # in BA2/BA3 so importing from BA1 is strictly preferred.
        params['existing_fleet'] = {
            ('Coal', 'BA1', y): 500.0,
            ('Wind', 'BA2', y): 500.0,
            ('Wind', 'BA3', y): 500.0,
        }
        params['fuel_price'][('Wind', y)] = 0.0
        params['technology_variable_OM_cost'][('Wind', y)] = 100.0
        for z in params['zone']:
            for h in params['hour']:
                params['max_gen_profile'][('Wind', z, y, 1, h)] = 1.0
                params['min_gen_profile'][('Wind', z, y, 1, h)] = 0.0
                params['demand'][(z, y, 1, h)] = 150.0 if z == 'BA2' else 0.0
        for k in (
            'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
            'active_lines', 'out_neighbours', 'in_neighbours',
        ):
            params.pop(k, None)
        from prepshot.load_data import (
            compute_active_zone_tech,
            compute_active_lines,
        )
        compute_active_zone_tech(params)
        compute_active_lines(params)

    def test_n1_secure_solves_and_is_preventively_binding(self):
        """N-1 DC-OPF solves cleanly on POI and MatrixModel, enforces zero
        outaged-line flow, and raises cost when contingency limits bind."""
        with tempfile.TemporaryDirectory() as tmp:
            # Base DC-OPF (is_n1_secure=False)
            p_base = _load_three_zone(
                Path(tmp) / 'base',
                {'dc_parameters': {'is_dc_flow': True, 'is_n1_secure': False}},
                hours=4,
            )
            self._setup_n1_dispatch_case(p_base)
            m_base = create_model(p_base)
            self.assertTrue(solve_model(m_base, p_base))
            cost_base = float(m_base.get_value(m_base.cost))

            # N-1 DC-OPF (is_n1_secure=True) on POI HiGHS
            p_n1 = _load_three_zone(
                Path(tmp) / 'n1',
                {'dc_parameters': {'is_dc_flow': True, 'is_n1_secure': True}},
                hours=4,
            )
            self._setup_n1_dispatch_case(p_n1)
            m_n1 = create_model(p_n1)
            # trans_export_c must be sparse (no self-loops (z, z))
            for key in m_n1.trans_export_c:
                self.assertNotEqual(key[3], key[4])
            self.assertTrue(solve_model(m_n1, p_n1))
            cost_n1 = float(m_n1.get_value(m_n1.cost))

            # Preventive N-1 must cost strictly more than base DC-OPF
            self.assertGreater(cost_n1, cost_base + 1e-2)

            # Outaged line BA1-BA2 (c=0) must carry zero flow in both directions
            for h in m_n1.hour:
                self.assertAlmostEqual(
                    float(m_n1.get_value(
                        m_n1.trans_export_c[h, 1, 2020, 'BA1', 'BA2', 0]
                    )),
                    0.0,
                    places=6,
                )
                self.assertAlmostEqual(
                    float(m_n1.get_value(
                        m_n1.trans_export_c[h, 1, 2020, 'BA2', 'BA1', 0]
                    )),
                    0.0,
                    places=6,
                )
                # BA1 coal dispatch is capped at 100 MWh/h so c=0 stays feasible
                coal_ba1 = float(m_n1.get_value(
                    m_n1.gen[h, 1, 2020, 'BA1', 'Coal']
                ))
                self.assertAlmostEqual(coal_ba1, 100.0, delta=1e-3)

            # Also verify MatrixModel (scipy) matches POI HiGHS on N-1
            p_scipy = _load_three_zone(
                Path(tmp) / 'n1_scipy',
                {
                    'dc_parameters': {'is_dc_flow': True, 'is_n1_secure': True},
                    'solver_parameters': {'solver': 'scipy'},
                },
                hours=4,
            )
            self._setup_n1_dispatch_case(p_scipy)
            m_scipy = create_model(p_scipy)
            self.assertTrue(solve_model(m_scipy, p_scipy))
            cost_scipy = float(m_scipy.get_value(m_scipy.cost))
            self.assertAlmostEqual(
                (cost_scipy - cost_n1) / cost_n1, 0.0, places=5
            )

    def test_dc_flow_ignores_non_active_edges_in_susceptance_and_contingencies(
        self,
    ):
        """Genuinely sparse topology (missing edge BA2-BA3) must not crash
        even when BA2-BA3 still appears in susceptance and contingencies."""
        with tempfile.TemporaryDirectory() as tmp:
            p = _load_three_zone(
                Path(tmp) / 'sparse_dc',
                {'dc_parameters': {'is_dc_flow': True, 'is_n1_secure': True}},
                hours=4,
            )
            self._setup_n1_dispatch_case(p)
            # Remove BA2 <-> BA3 completely from active lines (radial network)
            p['transmission_existing'].pop(('BA2', 'BA3', 2020), None)
            p['transmission_existing'].pop(('BA3', 'BA2', 2020), None)
            # Keep BA2-BA3 in susceptance AND list it as a contingency!
            p['contingencies'] = pd.DataFrame([
                {'zone1': 'BA2', 'zone2': 'BA3'},  # inactive -> ignored
                {'zone1': 'BA1', 'zone2': 'BA2'},  # active -> enforced
            ])
            from prepshot.load_data import compute_active_lines
            compute_active_lines(p)
            self.assertNotIn(('BA2', 'BA3'), p['active_lines'])

            m = create_model(p)
            # Only the 1 active contingency should be created
            self.assertEqual(m.contingency_idx, [0])
            self.assertTrue(solve_model(m, p))


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestPCMFixes(unittest.TestCase):
    """P0-3: PCM expansion lock, config horizon/step, and state carry-over."""

    def test_lock_no_expansion_pins_cap_newline(self):
        """_lock_no_expansion must prevent building new transmission lines."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone(Path(tmp) / 'lock_line', hours=4)
            y = 2020
            _trim_single_year(params, y)
            params['carbon_emission_limit'] = None
            params['existing_fleet'] = {
                ('Coal', 'BA1', y): 1000.0,
                ('Wind', 'BA2', y): 1000.0,
                ('Wind', 'BA3', y): 1000.0,
            }
            params['fuel_price'][('Coal', y)] = 0.0
            params['technology_variable_OM_cost'][('Coal', y)] = 1.0
            params['fuel_price'][('Wind', y)] = 0.0
            params['technology_variable_OM_cost'][('Wind', y)] = 500.0
            for z in params['zone']:
                for h in params['hour']:
                    params['max_gen_profile'][('Wind', z, y, 1, h)] = 1.0
                    params['min_gen_profile'][('Wind', z, y, 1, h)] = 0.0
            # Existing line capacity is tiny (10 MW), candidate line is free
            # and huge -> without locking cap_newline, solver would build lines!
            for k in list(params['transmission_existing']):
                params['transmission_existing'][k] = 10.0
            tcand = params['transmission_candidates'].copy()
            tcand['capacity_max'] = 5000.0
            params['transmission_candidates'] = tcand
            for k in list(params['transmission_line_investment_cost']):
                params['transmission_line_investment_cost'][k] = 0.01
            for k in list(params['transmission_line_fixed_OM_cost']):
                params['transmission_line_fixed_OM_cost'][k] = 0.0
            for z in params['zone']:
                for h in params['hour']:
                    params['demand'][(z, y, 1, h)] = (
                        300.0 if z == 'BA2' else 0.0
                    )
            for k in ('active_zt', 'tech_zones', 'zone_techs',
                      'active_zt_storage'):
                params.pop(k, None)

            m = create_model(params)
            _lock_no_expansion(m)
            for v in m.cap_newline.values():
                self.assertEqual(
                    m.get_variable_attribute(
                        v, poi.VariableAttribute.UpperBound
                    ),
                    0.0,
                )
            self.assertTrue(solve_model(m, params))
            for v in m.cap_newline.values():
                self.assertAlmostEqual(float(m.get_value(v)), 0.0, places=6)

    def test_run_pcm_honors_config_horizon_step_and_overrides(self):
        """run_pcm and CLI use config.json pcm_parameters when args omitted."""
        with tempfile.TemporaryDirectory() as tmp:
            sc = Path(tmp) / 'pcm_cfg'
            shutil.copytree(
                THREE_ZONE_DIR, sc,
                ignore=shutil.ignore_patterns('output', 'log'),
            )
            cfg_path = sc / 'config.json'
            cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
            cfg['general_parameters']['hour'] = 24
            cfg['hydro_parameters']['isinflow'] = False
            cfg['hydro_parameters']['iteration_number'] = 1
            cfg['dc_parameters']['is_dc_flow'] = False
            cfg['uc_parameters']['is_uc'] = False
            cfg['cost_parameters']['is_piecewise_heat_rate'] = False
            cfg['reserve_parameters']['is_reserve'] = False
            cfg['reliability_parameters'] = {
                'allow_load_shedding': True, 'voll': 10000.0,
            }
            cfg['pcm_parameters'] = {
                'horizon_h': 12,
                'step_h': 6,
                'year': 2020,
                'total_h': 18,
            }
            cfg_path.write_text(json.dumps(cfg), encoding='utf-8')

            cap_csv = sc / 'input' / 'capacity_pcm.csv'
            cap_csv.write_text(
                'zone,tech,year,capacity\n'
                'BA1,Coal,2020,10000\n'
                'BA2,Coal,2020,10000\n'
                'BA3,Coal,2020,10000\n',
                encoding='utf-8',
            )

            captured = []

            def _fake_save(merged, out_path, cost_summary=None):
                captured.append(cost_summary)

            # 1. Calling run_pcm without horizon_h/step_h uses config (12/6)
            with mock.patch('prepshot.pcm._save_pcm_netcdf', _fake_save):
                cwd_before = os.getcwd()
                os.chdir(sc)
                try:
                    run_pcm(sc, cap_source='input/capacity_pcm.csv')
                finally:
                    os.chdir(cwd_before)

            self.assertEqual(len(captured), 1)
            wins = captured[0]['windows']
            self.assertEqual(
                [(w['window_start'], w['window_end'],
                  w['commit_start'], w['commit_end']) for w in wins],
                [(1, 12, 1, 6), (7, 18, 7, 12), (13, 18, 13, 18)],
            )

            # 2. CLI without --horizon/--step also uses config (12/6)
            captured.clear()
            with mock.patch('prepshot.pcm._save_pcm_netcdf', _fake_save), \
                 mock.patch.object(
                     sys, 'argv',
                     ['pcm', str(sc), '--cap-source', 'input/capacity_pcm.csv'],
                 ):
                cwd_before = os.getcwd()
                os.chdir(sc)
                try:
                    pcm_main()
                finally:
                    os.chdir(cwd_before)
            self.assertEqual(len(captured[0]['windows']), 3)

            # 3. Explicit args override config.json
            captured.clear()
            with mock.patch('prepshot.pcm._save_pcm_netcdf', _fake_save):
                cwd_before = os.getcwd()
                os.chdir(sc)
                try:
                    run_pcm(
                        sc, horizon_h=18, step_h=18,
                        cap_source='input/capacity_pcm.csv',
                    )
                finally:
                    os.chdir(cwd_before)
            self.assertEqual(len(captured[0]['windows']), 1)
            self.assertEqual(captured[0]['windows'][0]['window_end'], 18)

            # 4. Invalid step_h > horizon_h raises ValueError
            with self.assertRaises(ValueError):
                run_pcm(
                    sc, horizon_h=6, step_h=12,
                    cap_source='input/capacity_pcm.csv',
                )

    def test_extract_window_state_preserves_long_lookback_and_inf_bounds(self):
        """Carry forward prior_outflow / prior_uc_* when lookback > step_h,
        and handle infinite / time-varying reservoir storage bounds cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone(
                Path(tmp) / 'lookback',
                {
                    'hydro_parameters': {
                        'isinflow': True, 'iteration_number': 1,
                    },
                    'uc_parameters': {
                        'is_uc': True, 'uc_relaxation': 'continuous',
                    },
                },
                hours=16,
            )
            y = 2020
            _trim_single_year(params, y)
            params['carbon_emission_limit'] = None
            params['allow_load_shedding'] = True
            params['voll'] = 10000.0
            # Set delay=6 (> step_h=4) on an upstream hydro pair and
            # min_up=6 (> step_h=4) on Coal.
            wdt = params['water_delay_time'].copy()
            self.assertFalse(wdt.empty)
            wdt['delay'] = 6
            params['water_delay_time'] = wdt
            ups_station = str(wdt['upstream_tech'].iloc[0])

            params['uc_eligible'] = {'Coal': 1}
            params['uc_min_up_time'] = {'Coal': 6}
            params['uc_min_down_time'] = {'Coal': 6}

            # Set one station's storage max at terminal_hour=8 to inf and
            # make (s, 1, 8) min bound distinct from (s, 1, 1).
            s_test = ups_station
            params['reservoir_storage_max'][(s_test, 1, 8)] = float('inf')
            params['reservoir_storage_min'][(s_test, 1, 1)] = 0.0
            s_lo_h8 = float(params['reservoir_storage_min'][(s_test, 1, 8)])

            # Window 1: hours 1..8, commit 1..4 (terminal_hour = 4)
            init_state = {
                'hydro_storage': dict(
                    params['initial_reservoir_storage_level']
                ),
                'battery_storage': {},
            }
            wp1 = _build_window_params(
                params, y, list(range(1, 9)), init_state
            )
            m1 = create_model(wp1)
            _lock_no_expansion(m1)
            self.assertTrue(solve_model(m1, wp1))
            state1 = _extract_window_state(m1, wp1, 4, prev_state=init_state)
            for h in range(1, 5):
                self.assertIn((ups_station, h, 1, y), state1['prior_outflow'])
                self.assertIn(('BA1', 'Coal', h), state1['prior_uc_startup'])

            # Window 2: hours 5..12, commit 5..8 (terminal_hour = 8)
            wp2 = _build_window_params(params, y, list(range(5, 13)), state1)
            m2 = create_model(wp2)
            _lock_no_expansion(m2)
            self.assertTrue(solve_model(m2, wp2))
            state2 = _extract_window_state(m2, wp2, 8, prev_state=state1)

            # Lookback window for terminal_hour=8 with delay=6 / min_up=6 is
            # hours [3, 4, 5, 6, 7, 8]: hours 3 and 4 MUST be carried over
            # from state1, NOT dropped!
            for h in (3, 4):
                self.assertIn((ups_station, h, 1, y), state2['prior_outflow'])
                self.assertAlmostEqual(
                    state2['prior_outflow'][(ups_station, h, 1, y)],
                    state1['prior_outflow'][(ups_station, h, 1, y)],
                    places=9,
                )
                self.assertIn(('BA1', 'Coal', h), state2['prior_uc_startup'])
                self.assertAlmostEqual(
                    state2['prior_uc_startup'][('BA1', 'Coal', h)],
                    state1['prior_uc_startup'][('BA1', 'Coal', h)],
                    places=9,
                )
                self.assertIn(('BA1', 'Coal', h), state2['prior_uc_shutdown'])
            for h in (5, 6, 7, 8):
                self.assertIn((ups_station, h, 1, y), state2['prior_outflow'])
                self.assertIn(('BA1', 'Coal', h), state2['prior_uc_startup'])

            # Backward-compatible 3-arg call (omitting prev_state) also
            # preserves hours 3 and 4 via wp2's prior_* dicts.
            state2_compat = _extract_window_state(m2, wp2, 8)
            for h in (3, 4):
                self.assertIn(
                    (ups_station, h, 1, y), state2_compat['prior_outflow']
                )
                self.assertIn(
                    ('BA1', 'Coal', h), state2_compat['prior_uc_startup']
                )

            # Infinite upper bound at terminal_hour=8 must NOT produce NaN/inf
            hs_val = state2['hydro_storage'][s_test]
            self.assertTrue(math.isfinite(hs_val))
            self.assertGreaterEqual(hs_val, s_lo_h8)
            # And must equal the exact physical storage (no 0.1% fabrication)
            raw_val = (
                float(m2.get_value(m2.storage_reservoir[s_test, 8, 1, y]))
                * float(getattr(m2, '_storage_scale', 1.0))
            )
            self.assertAlmostEqual(
                hs_val, max(raw_val, s_lo_h8), delta=1e-3
            )


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestZeroPriceWithdrawFix(unittest.TestCase):
    """P0-4: Zero-price hydro withdraw must not act as a free water sink."""

    def _build_hydro_case(self, tmp: Path, price: float, solver: str = 'highs'):
        params = _load_three_zone(
            tmp,
            {
                'general_parameters': {'price': price},
                'hydro_parameters': {'isinflow': True, 'iteration_number': 1},
                'solver_parameters': {'solver': solver},
            },
            hours=6,
        )
        _trim_single_year(params, 2020)
        params['carbon_emission_limit'] = None
        params['allow_load_shedding'] = True
        params['voll'] = 10000.0
        # Decouple cascades and relax min_outflow to 0 so each station's
        # water balance is standalone and cleanly testable.
        params['water_delay_time'] = pd.DataFrame(
            columns=['upstream_tech', 'downstream_tech', 'delay']
        )
        for st in list(params['reservoir_outflow_min']):
            params['reservoir_outflow_min'][st] = 0.0
        return params

    def test_zero_price_enforces_water_conservation_and_blocks_free_sink(self):
        """With price=0, withdraw is pinned to 0; excess inflow must spill
        and inflow exceeding max_outflow + storage headroom is infeasible."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Feasible case with price=0: excess inflow must go to spillflow,
            #    withdraw must be identically 0, and water mass is conserved.
            p0 = self._build_hydro_case(Path(tmp) / 'p0', price=0.0)
            s = p0['technologies'].loc[
                p0['technologies']['carrier'] == 'hydro', 'tech'
            ].iloc[0]
            # Equal init/final storage and inflow > max_genflow -> forces spill
            s_init = float(p0['initial_reservoir_storage_level'][s])
            p0['final_reservoir_storage_level'][s] = s_init
            gmax = float(p0['reservoir_generation_flow_max'][s])
            omax = max(gmax + 500.0, float(p0['reservoir_outflow_max'][s]))
            p0['reservoir_outflow_max'][s] = omax
            forced_inflow = gmax + 200.0
            for h in p0['hour']:
                p0['inflow'][(s, 2020, 1, h)] = forced_inflow

            m0 = create_model(p0)
            self.assertTrue(solve_model(m0, p0))
            total_withdraw = sum(
                float(m0.get_value(m0.withdraw[s, h, 1, 2020]))
                for h in m0.hour
            )
            total_outflow = sum(
                float(m0.get_value(m0.outflow[s, h, 1, 2020]))
                for h in m0.hour
            )
            total_inflow = forced_inflow * len(m0.hour)
            self.assertAlmostEqual(total_withdraw, 0.0, places=6)
            self.assertAlmostEqual(total_outflow, total_inflow, delta=1e-2)
            self.assertAlmostEqual(float(m0.get_value(m0.income)), 0.0, places=6)

            # 2. Infeasible flood case with price=0: inflow > max_outflow and
            #    storage fixed (init == final == min == max). Previously solved
            #    as Optimal by silently evaporating excess via withdraw!
            p_flood = self._build_hydro_case(Path(tmp) / 'flood', price=0.0)
            p_flood['initial_reservoir_storage_level'][s] = s_init
            p_flood['final_reservoir_storage_level'][s] = s_init
            p_flood['reservoir_outflow_max'][s] = 100.0
            for h in p_flood['hour']:
                p_flood['reservoir_storage_min'][(s, 1, h)] = s_init
                p_flood['reservoir_storage_max'][(s, 1, h)] = s_init
                p_flood['inflow'][(s, 2020, 1, h)] = 500.0
            m_flood = create_model(p_flood)
            self.assertFalse(
                solve_model(m_flood, p_flood),
                "Flooded reservoir with price=0 must be infeasible (no free "
                "withdraw sink).",
            )

            # 3. Positive price > 0: withdraw remains active and earns income.
            p_pos = self._build_hydro_case(Path(tmp) / 'pos', price=0.01)
            m_pos = create_model(p_pos)
            self.assertTrue(solve_model(m_pos, p_pos))
            max_w_pos = max(
                float(m_pos.get_value(v)) for v in m_pos.withdraw.values()
            )
            self.assertGreater(max_w_pos, 0.0)
            self.assertGreater(float(m_pos.get_value(m_pos.income)), 0.0)

            # 4. MatrixModel (scipy) compatibility with price=0 (ub=0.0) and
            #    price>0 (default ub=inf, NOT None).
            p_mat = self._build_hydro_case(
                Path(tmp) / 'mat_p0', price=0.0, solver='scipy'
            )
            m_mat = create_model(p_mat)
            self.assertTrue(solve_model(m_mat, p_mat))
            self.assertAlmostEqual(
                max(float(m_mat.get_value(v)) for v in m_mat.withdraw.values()),
                0.0,
                places=6,
            )


if __name__ == '__main__':
    unittest.main()

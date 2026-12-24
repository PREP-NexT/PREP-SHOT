#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for Group 3 multi-module consistency and reproducibility fixes.

Covers:
1. Unit commitment ``cap_existing``-based unit cap (retirements + new builds)
   and ``dt``-scaled ``min_up`` / ``min_down`` lookback steps.
2. UC + Reserve consistency:
   - Offline UC units stay feasible when ``p_min_pu > 0`` (downward reserve
     uses ``online * unit_size * p_min_pu``).
   - Online upward reserves (``spinning``, ``regulation_up``) require
     synchronized capacity (``online * unit_size``), whereas offline
     ``non_spinning`` can still be supplied by uncommitted capacity up to
     ``cap_existing``.
3. Piecewise-linear heat rate + CO2 consistency: combustion emissions scale
   with segment heat-rate multipliers in both direct ``carbon_breakdown`` and
   the 3-level sparse emission reduction tree (``> 48`` time steps).
4. Reproducibility & numerical guards:
   - ``load_data.extract_sets`` produces deterministically sorted ``zone``.
   - ``head_iteration.compute_error`` does not mutate ``new_waterhead``.
   - ``utils.calc_inv_cost_factor`` rejects ``discount_rate <= 0``.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from prepshot.load_data import extract_sets
from prepshot.utils import calc_inv_cost_factor

try:
    import pyoptinterface as poi
    from prepshot._model.head_iteration import compute_error
    from prepshot.load_data import compute_active_zone_tech
    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.solver import solve_model
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
THREE_ZONE_DIR = REPO_ROOT / 'examples' / 'three_zone'


def _load_scenario(
    scenario_dir: Path, config_overrides=None, hours: int = 6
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
        params = initialize_environment({
            'filepath': str(scenario_dir),
            'config_filename': str(cfg_path),
            'params_filename': str(scenario_dir / 'params.json'),
        })
    finally:
        sys.argv = argv_before
        os.chdir(cwd_before)
    params['hour'] = params['hour'][:hours]
    params['year'] = [2020]
    cel = params.get('carbon_emission_limit')
    if cel is not None and hasattr(cel, 'iterrows'):
        params['carbon_emission_limit'] = cel[cel['year'] == 2020].copy()
    return params


class TestReproducibilityAndUtilsGuards(unittest.TestCase):
    """Deterministic zone ordering, non-mutating compute_error, and discount_rate guard."""

    def test_extract_sets_sorts_zones_deterministically(self):
        """data_store['zone'] must be sorted regardless of dict key order."""
        ds = {
            'discount_factor': {('Z_C', 2030): 0.05, ('Z_A', 2020): 0.05},
            'demand': {
                ('Z_C', 2030, 1, 2): 10.0,
                ('Z_A', 2020, 1, 1): 10.0,
                ('Z_B', 2020, 1, 1): 10.0,
            },
            'technologies': pd.DataFrame({'tech': ['Coal', 'Solar']}),
        }
        extract_sets(ds)
        self.assertEqual(ds['zone'], ['Z_A', 'Z_B', 'Z_C'])
        self.assertEqual(ds['year'], [2020, 2030])
        self.assertEqual(ds['hour'], [1, 2])
        self.assertEqual(ds['month'], [1])

    def test_calc_inv_cost_factor_rejects_non_positive_discount_rate(self):
        """discount_rate <= 0 raises ValueError instead of ZeroDivisionError."""
        with self.assertRaises(ValueError):
            calc_inv_cost_factor(20, 0.05, 2025, 0.0, 2020, 2050)
        with self.assertRaises(ValueError):
            calc_inv_cost_factor(20, 0.05, 2025, -0.05, 2020, 2050)

    @unittest.skipUnless(
        SOLVER_AVAILABLE, "pyoptinterface not available in this env"
    )
    def test_compute_error_does_not_mutate_new_waterhead(self):
        """compute_error leaves zero/negative entries in new_waterhead untouched."""
        cols = pd.MultiIndex.from_product(
            [[2020], [1], [1, 2]], names=['year', 'month', 'hour']
        )
        old_wh = pd.DataFrame([[10.0, 20.0]], index=['S1'], columns=cols)
        new_wh = pd.DataFrame([[0.0, 22.0]], index=['S1'], columns=cols)
        err = compute_error(old_wh, new_wh)
        # Entry (S1, (2020, 1, 1)) must remain 0.0, not overwritten to 1.0!
        self.assertEqual(float(new_wh.iloc[0, 0]), 0.0)
        self.assertEqual(float(new_wh.iloc[0, 1]), 22.0)
        expected = 0.5 * (abs(0.0 - 10.0) / 1.0 + abs(22.0 - 20.0) / 22.0)
        self.assertAlmostEqual(err, expected, places=9)


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestMultiModulePhysicalConsistency(unittest.TestCase):
    """UC+capacity/retirement/dt, UC+Reserve, and Heat-Rate+CO2 consistency."""

    def test_uc_tracks_new_builds_and_retirements(self):
        """UC online cap uses cap_existing (new builds allowed, retired blocked)."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Zero existing Coal -> newly built Coal MUST be commit-able.
            p_new = _load_scenario(
                Path(tmp) / 'uc_new',
                {'uc_parameters': {'is_uc': True, 'uc_relaxation': 'integer'}},
                hours=2,
            )
            y = 2020
            p_new['carbon_emission_limit'] = None
            p_new['existing_fleet'] = {}
            cand = p_new['expansion_candidates'].copy()
            cand['capacity_max'] = 0.0
            cand.loc[
                (cand['zone'] == 'BA1') & (cand['tech'] == 'Coal')
                & (cand['year'] == y),
                'capacity_max',
            ] = 1000.0
            p_new['expansion_candidates'] = cand
            p_new['uc_eligible'] = {'Coal': 1}
            p_new['uc_unit_size'] = {'Coal': 250.0}
            p_new['uc_min_up_time'] = {'Coal': 1}
            p_new['uc_min_down_time'] = {'Coal': 1}
            p_new['uc_startup_cost'] = {'Coal': 0.0}
            p_new['uc_no_load_cost'] = {'Coal': 0.0}
            p_new['min_gen_profile'] = {}
            for z in p_new['zone']:
                for h in p_new['hour']:
                    p_new['demand'][(z, y, 1, h)] = 400.0 if z == 'BA1' else 0.0
            compute_active_zone_tech(p_new)

            m_new = create_model(p_new)
            self.assertTrue(solve_model(m_new, p_new))
            built = float(m_new.get_value(m_new.cap_newtech[y, 'BA1', 'Coal']))
            on_h1 = float(m_new.get_value(m_new.online[1, 1, y, 'BA1', 'Coal']))
            gen_h1 = float(m_new.get_value(m_new.gen[1, 1, y, 'BA1', 'Coal']))
            self.assertGreaterEqual(built, 500.0 - 1e-3)
            self.assertAlmostEqual(on_h1, 2.0, places=4)
            self.assertAlmostEqual(gen_h1, 400.0, delta=1e-2)

            # 2. Retired existing Coal in 2030 cannot be committed online.
            p_ret = _load_scenario(
                Path(tmp) / 'uc_ret',
                {
                    'uc_parameters': {'is_uc': True, 'uc_relaxation': 'integer'},
                    'reliability_parameters': {
                        'allow_load_shedding': True, 'voll': 10000.0,
                    },
                },
                hours=2,
            )
            p_ret['year'] = [2020, 2030]
            p_ret['carbon_emission_limit'] = None
            p_ret['existing_fleet'] = {('Coal', 'BA1', 2020): 500.0}
            p_ret['lifetime'][('Coal', 2020)] = 5  # retires before 2030!
            cand_r = p_ret['expansion_candidates'].copy()
            cand_r['capacity_max'] = 0.0
            p_ret['expansion_candidates'] = cand_r
            p_ret['uc_eligible'] = {'Coal': 1}
            p_ret['uc_unit_size'] = {'Coal': 250.0}
            p_ret['uc_min_up_time'] = {'Coal': 1}
            p_ret['uc_min_down_time'] = {'Coal': 1}
            p_ret['min_gen_profile'] = {}
            for yy in p_ret['year']:
                for z in p_ret['zone']:
                    for h in p_ret['hour']:
                        p_ret['demand'][(z, yy, 1, h)] = (
                            300.0 if z == 'BA1' else 0.0
                        )
            compute_active_zone_tech(p_ret)

            m_ret = create_model(p_ret)
            self.assertTrue(solve_model(m_ret, p_ret))
            # Active in 2020 -> online=2, gen=300
            self.assertAlmostEqual(
                float(m_ret.get_value(m_ret.online[1, 1, 2020, 'BA1', 'Coal'])),
                2.0,
                places=4,
            )
            # Retired in 2030 -> online=0, gen=0
            self.assertAlmostEqual(
                float(m_ret.get_value(m_ret.online[1, 1, 2030, 'BA1', 'Coal'])),
                0.0,
                places=4,
            )
            self.assertAlmostEqual(
                float(m_ret.get_value(m_ret.gen[1, 1, 2030, 'BA1', 'Coal'])),
                0.0,
                places=4,
            )

    def test_uc_min_up_time_scales_with_dt(self):
        """With dt=2h and min_up=4h, unit must stay on for 2 steps (not 4)."""
        with tempfile.TemporaryDirectory() as tmp:
            p = _load_scenario(
                Path(tmp) / 'uc_dt',
                {
                    'general_parameters': {'dt': 2},
                    'uc_parameters': {'is_uc': True, 'uc_relaxation': 'integer'},
                },
                hours=5,
            )
            y = 2020
            p['carbon_emission_limit'] = None
            p['existing_fleet'] = {('Coal', 'BA1', y): 100.0}
            cand = p['expansion_candidates'].copy()
            cand['capacity_max'] = 0.0
            p['expansion_candidates'] = cand
            p['uc_eligible'] = {'Coal': 1}
            p['uc_unit_size'] = {'Coal': 100.0}
            p['uc_min_up_time'] = {'Coal': 4}    # 4 h / 2 h = 2 steps
            p['uc_min_down_time'] = {'Coal': 1}
            p['uc_startup_cost'] = {'Coal': 0.0}
            p['uc_no_load_cost'] = {'Coal': 500.0}  # strongly prefers turning off
            p['prior_uc_online'] = {('BA1', 'Coal'): 0.0}
            p['ramp_up']['Coal'] = 1.0
            p['ramp_down']['Coal'] = 1.0
            p['min_gen_profile'] = {}
            for z in p['zone']:
                for h in p['hour']:
                    # Demand pulse at step 1 (starting from prior_uc_online=0)
                    # makes [1, 1, 0, 0, 0] the unique optimal schedule for
                    # mu_steps = ceil(4 / 2) = 2 (vs [1, 1, 1, 1, 0] if unscaled).
                    p['demand'][(z, y, 1, h)] = (
                        100.0 if (z == 'BA1' and h == 1) else 0.0
                    )
            compute_active_zone_tech(p)

            m = create_model(p)
            self.assertTrue(solve_model(m, p))
            on_seq = [
                round(float(m.get_value(m.online[h, 1, y, 'BA1', 'Coal'])))
                for h in p['hour']
            ]
            # Starts at step 1, must hold step 2 (total 4h), shuts down at step 3
            self.assertEqual(on_seq, [1, 1, 0, 0, 0])

    def test_uc_plus_reserve_offline_pmin_and_online_spinning_bound(self):
        """UC+Reserve: offline p_min stays feasible; spinning needs online, non_spinning doesn't."""
        with tempfile.TemporaryDirectory() as tmp:
            def _make_uc_reserve_case(subdir: str, reqs: dict):
                p = _load_scenario(
                    Path(tmp) / subdir,
                    {
                        'uc_parameters': {
                            'is_uc': True, 'uc_relaxation': 'integer',
                        },
                        'reserve_parameters': {'is_reserve': True},
                    },
                    hours=2,
                )
                y = 2020
                p['carbon_emission_limit'] = None
                p['existing_fleet'] = {
                    ('Coal', 'BA1', y): 500.0,
                    ('Wind', 'BA1', y): 500.0,
                }
                cand = p['expansion_candidates'].copy()
                cand['capacity_max'] = 0.0
                p['expansion_candidates'] = cand
                p['fuel_price'][('Coal', y)] = 0.0
                p['technology_variable_OM_cost'][('Coal', y)] = 50.0
                p['fuel_price'][('Wind', y)] = 0.0
                p['technology_variable_OM_cost'][('Wind', y)] = 0.0
                p['uc_eligible'] = {'Coal': 1}
                p['uc_unit_size'] = {'Coal': 500.0}
                p['uc_min_up_time'] = {'Coal': 1}
                p['uc_min_down_time'] = {'Coal': 1}
                p['uc_startup_cost'] = {'Coal': 0.0}
                p['uc_no_load_cost'] = {'Coal': 1000.0}
                p['reserve_eligible'] = {
                    ('Coal', 'spinning'): 1,
                    ('Coal', 'non_spinning'): 1,
                    ('Coal', 'regulation_down'): 1,
                }
                p['reserve_requirement'] = dict(reqs)
                p['max_gen_profile'] = {}
                p['min_gen_profile'] = {}
                for h in p['hour']:
                    p['max_gen_profile'][('Wind', 'BA1', y, 1, h)] = 1.0
                    p['min_gen_profile'][('Coal', 'BA1', y, 1, h)] = 0.4
                    for z in p['zone']:
                        p['demand'][(z, y, 1, h)] = (
                            300.0 if z == 'BA1' else 0.0
                        )
                compute_active_zone_tech(p)
                return p

            # 1. Zero reserve req: Coal stays offline even with p_min_pu=0.4
            #    (Wind supplies all 300 MW; previously infeasible!).
            p_off = _make_uc_reserve_case('off', {})
            m_off = create_model(p_off)
            self.assertTrue(solve_model(m_off, p_off))
            self.assertAlmostEqual(
                float(m_off.get_value(m_off.online[1, 1, 2020, 'BA1', 'Coal'])),
                0.0,
                places=4,
            )

            # 2. non_spinning req = 100 MW: Coal CAN stay offline (online=0)!
            p_ns = _make_uc_reserve_case(
                'non_spin', {('BA1', 2020, 'non_spinning'): 100.0}
            )
            m_ns = create_model(p_ns)
            self.assertTrue(solve_model(m_ns, p_ns))
            self.assertAlmostEqual(
                float(m_ns.get_value(m_ns.online[1, 1, 2020, 'BA1', 'Coal'])),
                0.0,
                places=4,
            )
            self.assertAlmostEqual(
                float(m_ns.get_value(
                    m_ns.reserve[1, 1, 2020, 'BA1', 'Coal', 'non_spinning']
                )),
                100.0,
                delta=1e-2,
            )

            # 3. spinning req = 100 MW: Coal MUST commit online (online=1)!
            p_sp = _make_uc_reserve_case(
                'spin', {('BA1', 2020, 'spinning'): 100.0}
            )
            m_sp = create_model(p_sp)
            self.assertTrue(solve_model(m_sp, p_sp))
            self.assertAlmostEqual(
                float(m_sp.get_value(m_sp.online[1, 1, 2020, 'BA1', 'Coal'])),
                1.0,
                places=4,
            )
            # And if we force online == 0, spinning=100 MW becomes infeasible!
            for v in m_sp.online.values():
                m_sp.set_variable_attribute(
                    v, poi.VariableAttribute.UpperBound, 0.0
                )
            self.assertFalse(solve_model(m_sp, p_sp))

            # 4. regulation_down req = 100 MW on 500 MW Coal (p_min=200 MW):
            #    requires online=1 and gen >= 200 + 100 = 300 MW.
            p_dn = _make_uc_reserve_case(
                'reg_down', {('BA1', 2020, 'regulation_down'): 100.0}
            )
            m_dn = create_model(p_dn)
            self.assertTrue(solve_model(m_dn, p_dn))
            self.assertAlmostEqual(
                float(m_dn.get_value(m_dn.online[1, 1, 2020, 'BA1', 'Coal'])),
                1.0,
                places=4,
            )
            self.assertGreaterEqual(
                float(m_dn.get_value(m_dn.gen[1, 1, 2020, 'BA1', 'Coal'])),
                300.0 - 1e-2,
            )

    def test_piecewise_heat_rate_scales_co2_direct_and_sparse_tree(self):
        """Piecewise heat-rate multipliers scale CO2 in both direct and 72h tree paths."""
        with tempfile.TemporaryDirectory() as tmp:
            for n_hours in (4, 72):
                p = _load_scenario(
                    Path(tmp) / f'hr_co2_{n_hours}',
                    {'cost_parameters': {'is_piecewise_heat_rate': True}},
                    hours=min(n_hours, 48),
                )
                y = 2020
                if n_hours > 48:
                    # Extend hours cleanly to 72 to exercise the 3-level CO2 tree
                    p['hour'] = list(range(1, n_hours + 1))
                    p['weight'] = n_hours / p['hours_in_year']
                p['existing_fleet'] = {('Coal', 'BA1', y): 100.0}
                cand = p['expansion_candidates'].copy()
                cand['capacity_max'] = 0.0
                p['expansion_candidates'] = cand
                p['heat_rate'] = pd.DataFrame([
                    {'tech': 'Coal', 'segment': 1, 'frac_max': 0.5, 'multiplier': 1.0},
                    {'tech': 'Coal', 'segment': 2, 'frac_max': 1.0, 'multiplier': 1.2},
                ])
                ef = 1.0
                p['emission_factor'][('Coal', y)] = ef
                p['carbon_offset_limit'] = {('BA1', y): 0.0}
                p['max_gen_profile'] = {}
                p['min_gen_profile'] = {}
                for z in p['zone']:
                    for h in p['hour']:
                        p['demand'][(z, y, 1, h)] = (
                            100.0 if z == 'BA1' else 0.0
                        )
                compute_active_zone_tech(p)

                # Expected annualised emissions at 100 MW full load:
                # 50 MWh * 1.0 + 50 MWh * 1.2 = 110 MWh-eq/h -> 1.10x flat!
                flat_em = ef * (100.0 * n_hours) / p['weight']
                expected_em = 1.10 * flat_em

                # 1. Generous cap -> solves and matches 1.10x flat emissions
                p['carbon_emission_limit'] = pd.DataFrame([{
                    'limit_id': 'sys', 'year': y, 'zones': 'BA1',
                    'value': expected_em * 1.5,
                }])
                m = create_model(p)
                if n_hours > 48:
                    self.assertIn((y, 'BA1'), m._co2_raw_em_kt)
                self.assertTrue(solve_model(m, p))
                actual_em = float(m.get_value(m.carbon_breakdown[y, 'BA1', 'Coal']))
                self.assertAlmostEqual(
                    actual_em / expected_em, 1.0, places=5,
                    msg=f"n_hours={n_hours}: expected {expected_em}, got {actual_em}",
                )
                if n_hours > 48:
                    tree_em = (
                        float(m.get_value(m._co2_raw_em_kt[(y, 'BA1')]))
                        * m._emission_scale
                    )
                    self.assertAlmostEqual(
                        tree_em / expected_em, 1.0, places=5
                    )

                # 2. Cap at 1.05x flat (< 1.10x actual): MUST be infeasible!
                #    (Without heat-rate CO2 scaling, flat 1.0x < 1.05x passed!)
                p['carbon_emission_limit'] = pd.DataFrame([{
                    'limit_id': 'sys', 'year': y, 'zones': 'BA1',
                    'value': 1.05 * flat_em,
                }])
                m_tight = create_model(p)
                self.assertFalse(
                    solve_model(m_tight, p),
                    f"n_hours={n_hours}: cap between 1.0x and 1.1x must be infeasible",
                )


if __name__ == '__main__':
    unittest.main()

"""Unit tests for output_data, transmission line retirement, and solver path lookup.

Verifies fixes for:
1. ``prepshot/output_data.py``:
   - ``gen`` and ``trans_export`` NetCDF unit attributes are ``'MWh'`` (not ``'TWh'``).
   - ``cost_fuel_breakdown`` is exported (covering both flat-rate and piecewise
     heat-rate fuel costs) and ``cost_var_breakdown`` includes VOM + fuel.
   - ``create_data_array`` fills missing entries in sparse tupledicts with 0.0.
   - ``update_output_filename`` separates CLI suffixes with a leading underscore.
2. ``prepshot/_model/transmission.py``:
   - Newly built transmission lines retire once ``y - yy >= lifetime[z, z1, yy]``.
3. ``prepshot/solver.py``:
   - Manual ``solver_path`` lookup checks ``params['solver']``, not top-level ``params``.
"""
import argparse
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
    from prepshot.load_data import compute_active_lines, compute_cost_factors
    from prepshot.model import create_model
    from prepshot.output_data import (
        extract_results_hydro,
        extract_results_non_hydro,
        update_output_filename,
    )
    from prepshot.set_up import initialize_environment
    from prepshot.solver import get_solver, solve_model
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
THREE_ZONE_DIR = REPO_ROOT / 'examples' / 'three_zone'


def _solve_status(model, params) -> bool:
    """Handle older pyoptinterface (0.2.x) AttributeError on infeasible status."""
    try:
        return solve_model(model, params)
    except AttributeError:
        return False


def _load_three_zone_params(
    tmp_dir: Path, *, is_piecewise_heat_rate: bool = False
) -> dict:
    sc = tmp_dir / 'sc'
    shutil.copytree(
        THREE_ZONE_DIR, sc,
        ignore=shutil.ignore_patterns('output', 'log'),
    )
    cfg_path = sc / 'config.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    cfg['hydro_parameters']['isinflow'] = False
    cfg['hydro_parameters']['iteration_number'] = 1
    cfg['dc_parameters']['is_dc_flow'] = False
    cfg['uc_parameters']['is_uc'] = False
    cfg['cost_parameters']['is_piecewise_heat_rate'] = is_piecewise_heat_rate
    cfg['reserve_parameters']['is_reserve'] = False
    cfg_path.write_text(json.dumps(cfg), encoding='utf-8')

    argv_before = sys.argv
    cwd_before = os.getcwd()
    sys.argv = [argv_before[0]]
    os.chdir(sc)
    try:
        return initialize_environment({
            'filepath': str(sc),
            'config_filename': str(cfg_path),
            'params_filename': str(sc / 'params.json'),
        })
    finally:
        sys.argv = argv_before
        os.chdir(cwd_before)


class TestUpdateOutputFilenameAndSolverPath(unittest.TestCase):
    """Pure unit tests that do not require solving an LP."""

    def test_update_output_filename_separator(self):
        """Non-empty CLI suffixes are separated by a leading underscore."""
        empty = argparse.Namespace(demand=None, fuel_price=None)
        self.assertEqual(
            update_output_filename('./output/year', empty),
            './output/year',
        )
        with_args = argparse.Namespace(
            demand='high', fuel_price=None, carbon_tax='50'
        )
        self.assertEqual(
            update_output_filename('./output/year', with_args),
            './output/year_demand_high_carbon_tax_50',
        )

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface not available")
    def test_get_solver_manual_library_path_lookup(self):
        """Manual solver_path lookup reads params['solver']['solver_path']."""
        with mock.patch(
            'prepshot.solver.highs.autoload_library', return_value=False
        ), mock.patch(
            'prepshot.solver.highs.load_library', return_value=True
        ) as mock_load:
            params = {
                'solver': {
                    'solver': 'highs',
                    'solver_path': '/opt/highs/libhighs.so',
                }
            }
            solver_mod = get_solver(params)
            self.assertIsNotNone(solver_mod)
            mock_load.assert_called_once_with('/opt/highs/libhighs.so')

        with mock.patch(
            'prepshot.solver.highs.autoload_library', return_value=False
        ):
            with self.assertRaises(ValueError):
                get_solver({'solver': {'solver': 'highs'}})

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface not available")
    def test_highs_solver_load_does_not_eagerly_import_copt(self):
        """Selecting highs must not eagerly import unused commercial POI modules."""
        import subprocess
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "from prepshot.solver import get_solver; "
                    "get_solver({'solver': {'solver': 'highs'}}); "
                    "assert 'pyoptinterface.copt' not in sys.modules; "
                    "assert 'pyoptinterface.gurobi' not in sys.modules; "
                    "assert 'pyoptinterface.mosek' not in sys.modules; "
                    "print('LAZY_OK')"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("LAZY_OK", proc.stdout)

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface not available")
    def test_highs_method_option_forwards_to_raw_solver_parameter(self):
        """PoI HiGHS translates 'method' -> raw 'solver' while other backends keep 'method'."""
        from prepshot.backends import MatrixModel, apply_solver_parameters
        from prepshot.solver import set_solver_parameters

        calls = []

        class FakePoiModel:
            def __init__(self, solver_cfg):
                self.params = {'solver': solver_cfg}

            def set_raw_parameter(self, key, value):
                calls.append((key, value))

        # PoI HiGHS translates 'method' -> 'solver'
        m_highs = FakePoiModel({'solver': 'highs', 'method': 'ipm', 'threads': 4})
        set_solver_parameters(m_highs)
        self.assertEqual(calls, [('solver', 'ipm'), ('threads', 4)])

        # Other PoI solvers preserve 'method' unchanged
        calls.clear()
        m_gurobi = FakePoiModel({'solver': 'gurobi', 'method': 2})
        set_solver_parameters(m_gurobi)
        self.assertEqual(calls, [('method', 2)])

        # MatrixModel preserves 'method' for its driver
        mm = MatrixModel('scipy')
        apply_solver_parameters(mm, {'solver': 'highs', 'backend': 'matrix', 'method': 'ipm'})
        self.assertEqual(mm._options.get('method'), 'ipm')
        self.assertNotIn('solver', mm._options)

        # Real PoI HiGHS accepts method='ipm' + output_flag=False end-to-end
        from pyoptinterface import highs
        highs.autoload_library()
        real_m = highs.Model()
        real_m.params = {'solver': {'solver': 'highs', 'method': 'ipm', 'output_flag': False}}
        set_solver_parameters(real_m)
        x = real_m.add_variable(lb=0.0)
        real_m.add_linear_constraint(x >= 2.0)
        real_m.set_objective(3.0 * x)
        real_m.optimize()
        self.assertAlmostEqual(real_m.get_obj_value(), 6.0, places=5)

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface not available")
    def test_head_iteration_respects_explicit_solver_log_option(self):
        """process_model_solution does not force Silent=False if user configured log flags."""
        import pyoptinterface as poi
        from prepshot._model.head_iteration import process_model_solution

        class StubHydroModel:
            def __init__(self):
                self.output_calc_cons = {}
                self.genflow = {}
                self.silent_calls = []

            def set_normalized_coefficient(self, con, var, val):
                pass

            def set_model_attribute(self, attr, value):
                if attr == poi.ModelAttribute.Silent:
                    self.silent_calls.append(value)

            def optimize(self):
                pass

            def get_model_attribute(self, attr):
                if attr == poi.ModelAttribute.TerminationStatus:
                    return poi.TerminationStatusCode.OPTIMAL
                raise AttributeError(attr)

        empty_wh = pd.DataFrame()
        base_params = {
            'reservoir_coefficient': {},
            'iteration_number': 1,
        }

        # Default (no explicit log flag) -> keeps Silent=False
        m_default = StubHydroModel()
        ok = process_model_solution(
            m_default, [], [2025], [1], [1],
            {**base_params, 'solver': {'solver': 'highs'}},
            empty_wh, empty_wh,
        )
        self.assertTrue(ok)
        self.assertEqual(m_default.silent_calls, [False])

        # Explicit output_flag / OutputFlag -> does NOT force Silent=False
        for cfg in (
            {'solver': 'highs', 'output_flag': False},
            {'solver': 'gurobi', 'OutputFlag': 0},
            {'solver': 'cuopt', 'log_to_console': False},
        ):
            m_quiet = StubHydroModel()
            ok = process_model_solution(
                m_quiet, [], [2025], [1], [1],
                {**base_params, 'solver': cfg},
                empty_wh, empty_wh,
            )
            self.assertTrue(ok)
            self.assertEqual(m_quiet.silent_calls, [])


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestOutputDataAndTransmissionRetirement(unittest.TestCase):
    """Solver-backed tests for output_data extraction and line retirement."""

    def test_output_units_fuel_breakdown_and_sparse_extraction(self):
        """Units are MWh, fuel + VOM appear in breakdowns, sparse zeros work."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(
                Path(tmp) / 'flat', is_piecewise_heat_rate=False
            )
            zones = list(params['zone'])
            techs = list(params['technologies']['tech'])
            years = [2020]
            params['year'] = years
            params['month'] = [1]
            params['hour'] = [1]
            params['dt'] = 1
            params['weight'] = 1.0
            params['carbon_emission_limit'] = None
            params['existing_fleet'] = {('Coal', 'BA1', 2020): 500.0}
            params['expansion_candidates'] = pd.DataFrame(
                columns=['zone', 'tech', 'year', 'capacity_min', 'capacity_max']
            )
            params['transmission_existing'] = {}
            params['transmission_candidates'] = pd.DataFrame(
                columns=['zone1', 'zone2', 'year', 'capacity_min', 'capacity_max']
            )
            params['discount_factor'] = {(z, 2020): 0.07 for z in zones}
            params['lifetime'] = {(te, 2020): 40 for te in techs}
            params['technology_variable_OM_cost'] = {
                (te, 2020): (10.0 if te == 'Coal' else 0.0) for te in techs
            }
            params['fuel_price'] = {
                (te, 2020): (50.0 if te == 'Coal' else 0.0) for te in techs
            }
            params['technology_fixed_OM_cost'] = {
                (te, 2020): 0.0 for te in techs
            }
            params['technology_investment_cost'] = {
                (te, 2020): 0.0 for te in techs
            }
            params['carbon_tax'] = {(z, 2020): 0.0 for z in zones}
            params['carbon_offset_price'] = {(z, 2020): 0.0 for z in zones}
            params['carbon_offset_limit'] = {(z, 2020): 0.0 for z in zones}
            params['max_gen_profile'] = {}
            params['min_gen_profile'] = {}
            params['demand'] = {
                (z, 2020, 1, 1): (100.0 if z == 'BA1' else 0.0) for z in zones
            }
            compute_cost_factors(params)
            compute_active_lines(params)
            for k in (
                'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
            ):
                params.pop(k, None)

            m = create_model(params)
            self.assertTrue(_solve_status(m, params))
            ds = extract_results_non_hydro(m)

            self.assertEqual(ds['gen'].attrs['unit'], 'MWh')
            self.assertEqual(ds['trans_export'].attrs['unit'], 'MWh')
            self.assertEqual(ds['cost_fuel_breakdown'].attrs['unit'], 'dollar')
            self.assertEqual(ds['cost_var_breakdown'].attrs['unit'], 'dollar')

            # Sparse inactive (zone, tech) pairs extract cleanly as 0.0.
            self.assertAlmostEqual(
                float(ds['gen'].sel(hour=1, month=1, year=2020, zone='BA2', tech='Coal')),
                0.0,
            )
            vf = params['var_factor'][2020, 'BA1']
            expected_fuel = 100.0 * 50.0 * vf
            expected_var = 100.0 * (10.0 + 50.0) * vf
            self.assertAlmostEqual(
                float(ds['cost_fuel_breakdown'].sel(year=2020, zone='BA1', tech='Coal')),
                expected_fuel,
                places=4,
            )
            self.assertAlmostEqual(
                float(ds['cost_var_breakdown'].sel(year=2020, zone='BA1', tech='Coal')),
                expected_var,
                places=4,
            )
            self.assertAlmostEqual(
                float(ds['cost_var_breakdown'].sum()),
                float(ds['cost_var']),
                places=4,
            )

    def test_piecewise_heat_rate_fuel_cost_in_output_breakdown(self):
        """Piecewise heat-rate fuel cost appears in cost_fuel_breakdown & cost_var_breakdown."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(
                Path(tmp) / 'hr', is_piecewise_heat_rate=True
            )
            zones = list(params['zone'])
            techs = list(params['technologies']['tech'])
            params['year'] = [2020]
            params['month'] = [1]
            params['hour'] = [1]
            params['dt'] = 1
            params['weight'] = 1.0
            params['carbon_emission_limit'] = None
            params['existing_fleet'] = {('Coal', 'BA1', 2020): 200.0}
            params['expansion_candidates'] = pd.DataFrame(
                columns=['zone', 'tech', 'year', 'capacity_min', 'capacity_max']
            )
            params['transmission_existing'] = {}
            params['transmission_candidates'] = pd.DataFrame(
                columns=['zone1', 'zone2', 'year', 'capacity_min', 'capacity_max']
            )
            params['discount_factor'] = {(z, 2020): 0.07 for z in zones}
            params['lifetime'] = {(te, 2020): 40 for te in techs}
            params['technology_variable_OM_cost'] = {
                (te, 2020): (5.0 if te == 'Coal' else 0.0) for te in techs
            }
            params['fuel_price'] = {
                (te, 2020): (40.0 if te == 'Coal' else 0.0) for te in techs
            }
            params['technology_fixed_OM_cost'] = {
                (te, 2020): 0.0 for te in techs
            }
            params['technology_investment_cost'] = {
                (te, 2020): 0.0 for te in techs
            }
            params['carbon_tax'] = {(z, 2020): 0.0 for z in zones}
            params['carbon_offset_price'] = {(z, 2020): 0.0 for z in zones}
            params['carbon_offset_limit'] = {(z, 2020): 0.0 for z in zones}
            params['max_gen_profile'] = {}
            params['min_gen_profile'] = {}
            params['demand'] = {
                (z, 2020, 1, 1): (150.0 if z == 'BA1' else 0.0) for z in zones
            }
            compute_cost_factors(params)
            compute_active_lines(params)
            for k in (
                'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
            ):
                params.pop(k, None)

            m = create_model(params)
            self.assertTrue(_solve_status(m, params))
            ds = extract_results_non_hydro(m)

            fuel_val = float(
                ds['cost_fuel_breakdown'].sel(year=2020, zone='BA1', tech='Coal')
            )
            self.assertGreater(fuel_val, 0.0)
            self.assertAlmostEqual(
                float(ds['cost_var_breakdown'].sum()),
                float(ds['cost_var']),
                places=4,
            )

    def test_new_transmission_line_retires_after_lifetime(self):
        """A line built in 2020 retires before 2030 when lifetime=5, stays when lifetime=15."""
        def _run_with_line_lifetime(tmp_sub: Path, line_life: int) -> bool:
            params = _load_three_zone_params(tmp_sub, is_piecewise_heat_rate=False)
            zones = list(params['zone'])
            techs = list(params['technologies']['tech'])
            years = [2020, 2030]
            params['year'] = years
            params['month'] = [1]
            params['hour'] = [1]
            params['dt'] = 1
            params['weight'] = 1.0
            params['carbon_emission_limit'] = None
            # Only BA1 has generation; BA2 needs 100 MW in both 2020 and 2030.
            params['existing_fleet'] = {('Coal', 'BA1', 2020): 500.0}
            params['expansion_candidates'] = pd.DataFrame(
                columns=['zone', 'tech', 'year', 'capacity_min', 'capacity_max']
            )
            params['transmission_existing'] = {}
            # Allow building BA1 <-> BA2 ONLY in 2020 (blocked in 2030).
            params['transmission_candidates'] = pd.DataFrame([
                {'zone1': 'BA1', 'zone2': 'BA2', 'year': 2020,
                 'capacity_min': 0.0, 'capacity_max': 500.0},
                {'zone1': 'BA2', 'zone2': 'BA1', 'year': 2020,
                 'capacity_min': 0.0, 'capacity_max': 500.0},
            ])
            params['transmission_line_lifetime'] = {
                (z1, z2, y): float(line_life)
                for z1 in zones for z2 in zones for y in years
            }
            params['transmission_line_investment_cost'] = {
                (z1, z2, y): 1000.0
                for z1 in zones for z2 in zones for y in years
            }
            params['transmission_line_fixed_OM_cost'] = {
                (z1, z2, y): 0.0
                for z1 in zones for z2 in zones for y in years
            }
            params['transmission_line_variable_OM_cost'] = {
                (z1, z2, y): 0.0
                for z1 in zones for z2 in zones for y in years
            }
            params['transmission_line_efficiency'] = {
                (z1, z2): 1.0 for z1 in zones for z2 in zones
            }
            params['distance'] = {
                (z1, z2): 1.0 for z1 in zones for z2 in zones
            }
            params['discount_factor'] = {
                (z, y): 0.07 for z in zones for y in years
            }
            params['lifetime'] = {
                (te, y): 40 for te in techs for y in years
            }
            params['technology_variable_OM_cost'] = {
                (te, y): 10.0 for te in techs for y in years
            }
            params['fuel_price'] = {
                (te, y): 0.0 for te in techs for y in years
            }
            params['technology_fixed_OM_cost'] = {
                (te, y): 0.0 for te in techs for y in years
            }
            params['technology_investment_cost'] = {
                (te, y): 0.0 for te in techs for y in years
            }
            params['carbon_tax'] = {(z, y): 0.0 for z in zones for y in years}
            params['carbon_offset_price'] = {
                (z, y): 0.0 for z in zones for y in years
            }
            params['carbon_offset_limit'] = {
                (z, y): 0.0 for z in zones for y in years
            }
            params['max_gen_profile'] = {}
            params['min_gen_profile'] = {}
            params['demand'] = {
                (z, y, 1, 1): (100.0 if z == 'BA2' else 0.0)
                for z in zones for y in years
            }
            compute_cost_factors(params)
            compute_active_lines(params)
            for k in (
                'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
            ):
                params.pop(k, None)

            m = create_model(params)
            return _solve_status(m, params)

        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(_run_with_line_lifetime(Path(tmp) / 'short', 5))
            self.assertTrue(_run_with_line_lifetime(Path(tmp) / 'long', 15))

    def test_cost_closure_and_optional_lns_uc_exports(self):
        """Optional lns/UC variables and all cost scalars export with exact cost closure."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(
                Path(tmp) / 'opt_exports', is_piecewise_heat_rate=False
            )
            zones = list(params['zone'])
            techs = list(params['technologies']['tech'])
            params['year'] = [2020]
            params['month'] = [1]
            params['hour'] = [1, 2]
            params['dt'] = 1
            params['weight'] = 1.0
            params['carbon_emission_limit'] = None
            params['existing_fleet'] = {('Coal', 'BA1', 2020): 100.0}
            params['expansion_candidates'] = pd.DataFrame(
                columns=['zone', 'tech', 'year', 'capacity_min', 'capacity_max']
            )
            params['transmission_existing'] = {}
            params['transmission_candidates'] = pd.DataFrame(
                columns=['zone1', 'zone2', 'year', 'capacity_min', 'capacity_max']
            )
            params['discount_factor'] = {(z, 2020): 0.07 for z in zones}
            params['lifetime'] = {(te, 2020): 40 for te in techs}
            params['technology_variable_OM_cost'] = {
                (te, 2020): (10.0 if te == 'Coal' else 0.0) for te in techs
            }
            params['fuel_price'] = {
                (te, 2020): (20.0 if te == 'Coal' else 0.0) for te in techs
            }
            params['technology_fixed_OM_cost'] = {
                (te, 2020): 0.0 for te in techs
            }
            params['technology_investment_cost'] = {
                (te, 2020): 0.0 for te in techs
            }
            params['emission_factor'] = {
                (te, 2020): (0.8 if te == 'Coal' else 0.0) for te in techs
            }
            params['carbon_tax'] = {(z, 2020): 50.0 for z in zones}
            params['carbon_offset_price'] = {(z, 2020): 0.0 for z in zones}
            params['carbon_offset_limit'] = {(z, 2020): 0.0 for z in zones}
            params['max_gen_profile'] = {}
            params['min_gen_profile'] = {}
            # Demand exceeds Coal 100 MW capacity in hour 2 -> triggers LNS.
            params['allow_load_shedding'] = True
            params['voll'] = 5000.0
            params['is_uc'] = True
            params['uc_relaxation'] = 'continuous'
            params['uc_eligible'] = {te: (te == 'Coal') for te in techs}
            params['unit_size'] = {te: 50.0 for te in techs}
            params['min_up_time'] = {te: 1 for te in techs}
            params['min_down_time'] = {te: 1 for te in techs}
            params['startup_cost'] = {te: (100.0 if te == 'Coal' else 0.0) for te in techs}
            params['no_load_cost'] = {te: (5.0 if te == 'Coal' else 0.0) for te in techs}
            params['demand'] = {
                (z, 2020, 1, h): (
                    (80.0 if h == 1 else 130.0) if z == 'BA1' else 0.0
                )
                for z in zones for h in (1, 2)
            }
            compute_cost_factors(params)
            compute_active_lines(params)
            for k in (
                'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
            ):
                params.pop(k, None)

            m = create_model(params)
            self.assertTrue(_solve_status(m, params))
            ds = extract_results_non_hydro(m)

            # Optional arrays present with documented units.
            for var_name, expected_unit in (
                ('lns', 'MWh'),
                ('online', 'units'),
                ('startup', 'units'),
                ('shutdown', 'units'),
            ):
                self.assertIn(var_name, ds.data_vars)
                self.assertEqual(ds[var_name].attrs['unit'], expected_unit)

            # Hour 2 sheds exactly 30 MWh in BA1.
            self.assertAlmostEqual(
                float(ds['lns'].sel(hour=2, month=1, year=2020, zone='BA1')),
                30.0,
                places=4,
            )
            self.assertGreater(float(ds['cost_carbon']), 0.0)
            self.assertGreater(float(ds['cost_uc']), 0.0)
            self.assertGreater(float(ds['cost_lns']), 0.0)

            # Exact total cost closure across all exported cost scalars.
            reconstructed = (
                float(ds['cost_var'])
                + float(ds['cost_fix'])
                + float(ds['cost_newtech'])
                + float(ds['cost_newline'])
                + float(ds['cost_carbon'])
                + float(ds['cost_carbon_offset'])
                + float(ds['cost_uc'])
                + float(ds['cost_lns'])
                - float(ds['income'])
            )
            self.assertAlmostEqual(
                reconstructed, float(ds['cost']), delta=1e-3
            )

    def test_hydro_export_includes_unscaled_storage_reservoir(self):
        """extract_results_hydro exports storage_reservoir in physical m^3."""
        with tempfile.TemporaryDirectory() as tmp:
            sc = Path(tmp) / 'hydro_out'
            shutil.copytree(
                THREE_ZONE_DIR, sc,
                ignore=shutil.ignore_patterns('output', 'log'),
            )
            cfg_path = sc / 'config.json'
            cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
            cfg['general_parameters']['hour'] = 4
            cfg['hydro_parameters']['isinflow'] = True
            cfg['hydro_parameters']['iteration_number'] = 1
            cfg['dc_parameters']['is_dc_flow'] = False
            cfg['uc_parameters']['is_uc'] = False
            cfg['cost_parameters']['is_piecewise_heat_rate'] = False
            cfg['reserve_parameters']['is_reserve'] = False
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

            params['year'] = [2020]
            params['hour'] = [1, 2, 3, 4]
            params['carbon_emission_limit'] = None
            compute_cost_factors(params)
            m = create_model(params)
            self.assertTrue(_solve_status(m, params))
            ds = extract_results_hydro(m)

            self.assertIn('storage_reservoir', ds.data_vars)
            self.assertEqual(ds['storage_reservoir'].attrs['unit'], 'm**3')
            self.assertEqual(
                ds['storage_reservoir'].dims,
                ('station', 'hour', 'month', 'year'),
            )
            # Final hour storage must match physical m^3 terminal boundary
            # (proving internal 1e6 Mm^3 scaling was unscaled properly).
            station0 = m.station[0]
            expected_final = float(
                params['final_reservoir_storage_level'][station0]
            )
            actual_final = float(
                ds['storage_reservoir'].sel(
                    station=station0, hour=4, month=1, year=2020
                )
            )
            self.assertAlmostEqual(
                actual_final,
                expected_final,
                delta=max(1.0, 1e-5 * abs(expected_final)),
            )

    def test_dual_extractor_supports_gurobi_style_poi_and_pi_fallback(self):
        """_make_dual_extractor works when a backend lacks get_constraint_dual."""
        import pyoptinterface as poi
        from prepshot.output_data import _make_dual_extractor

        constraints = {(1, 1, 2025, 'Z1'): 'c0'}

        class GurobiPoi06Model:
            def get_constraint_attribute(self, con, attr):
                if attr == poi.ConstraintAttribute.Dual:
                    return -42.5
                raise AttributeError(attr)

        class GurobiPoi04Model:
            def get_constraint_attribute(self, con, attr):
                raise AttributeError("Quadratric")

            def get_constraint_raw_attribute_double(self, con, name):
                if name == 'Pi':
                    return -17.25
                raise AttributeError(name)

        class LegacyDualOnlyModel:
            def get_constraint_dual(self, con):
                return -9.0

        ex06 = _make_dual_extractor(GurobiPoi06Model(), constraints)
        self.assertIsNotNone(ex06)
        self.assertAlmostEqual(ex06('c0'), -42.5)

        ex04 = _make_dual_extractor(GurobiPoi04Model(), constraints)
        self.assertIsNotNone(ex04)
        self.assertAlmostEqual(ex04('c0'), -17.25)

        ex_legacy = _make_dual_extractor(LegacyDualOnlyModel(), constraints)
        self.assertIsNotNone(ex_legacy)
        self.assertAlmostEqual(ex_legacy('c0'), -9.0)


if __name__ == '__main__':
    unittest.main()

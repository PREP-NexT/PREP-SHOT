#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for Group 2 P1 performance/sparsity optimizations and hydro inf bounds.

Covers:
1. Hydro ``storage_up_bound_rule`` / ``storage_low_bound_rule`` skip infinite
   upper bounds and non-positive lower bounds cleanly (preventing HiGHS 1.15+
   errors on infinite RHS).
2. Zero ``tupledict.select(...)`` scans remain in ``prepshot/_model/``, and
   direct-indexed cost/CO2/finance rules match analytical primal totals
   (including zero-cost/zero-emission fast paths and load-only buses).
3. Sparse ``model.reserve`` and ``model.cap_newtech`` omit inactive/non-eligible
   cells, preserve exact ``output_data.extract_results_non_hydro`` 6-D shape,
   and keep infeasible requirements infeasible when no eligible tech exists.
4. Optional ``general_parameters.save_excel`` flag (default ``True``) skips
   Excel export when ``False`` while still writing the NetCDF output.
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

try:
    import pyoptinterface as poi  # noqa: F401
    from prepshot.load_data import (
        compute_active_zone_tech,
        extract_config_data,
    )
    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.output_data import extract_results_non_hydro, save_result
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


class TestNoSelectScansAndConfig(unittest.TestCase):
    """Static guard against tupledict.select() regressions and save_excel config."""

    def test_no_tupledict_select_in_model_modules(self):
        """Modeling modules must use direct indexing instead of O(N) .select()."""
        model_dir = REPO_ROOT / 'prepshot' / '_model'
        offenders = []
        for py_file in sorted(model_dir.glob('*.py')):
            text = py_file.read_text(encoding='utf-8')
            if '.select(' in text:
                offenders.append(py_file.name)
        self.assertEqual(
            offenders, [],
            f"Found O(N) tupledict.select() calls in: {offenders}",
        )

    def test_extract_config_data_parses_save_excel(self):
        """general_parameters.save_excel defaults to True and validates bool."""
        base_cfg = json.loads(
            (THREE_ZONE_DIR / 'config.json').read_text(encoding='utf-8')
        )
        self.assertTrue(extract_config_data(base_cfg)['save_excel'])

        cfg_false = json.loads(json.dumps(base_cfg))
        cfg_false['general_parameters']['save_excel'] = False
        self.assertFalse(extract_config_data(cfg_false)['save_excel'])

        cfg_bad = json.loads(json.dumps(base_cfg))
        cfg_bad['general_parameters']['save_excel'] = 'false'
        with self.assertRaises(ValueError):
            extract_config_data(cfg_bad)


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestP1PerformanceAndSparsity(unittest.TestCase):
    """Verify hydro inf bounds, sparse reserve/cap_newtech, direct indexing, and save_excel."""

    def test_hydro_storage_skips_inf_upper_and_zero_lower_bounds(self):
        """storage_up_bound_rule skips inf and storage_low_bound_rule skips <= 0."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_scenario(
                Path(tmp) / 'hydro_inf',
                {'hydro_parameters': {'isinflow': True, 'iteration_number': 1}},
                hours=4,
            )
            params['carbon_emission_limit'] = None
            params['allow_load_shedding'] = True
            s0 = params['technologies'].loc[
                params['technologies']['carrier'] == 'hydro', 'tech'
            ].iloc[0]
            # Make hour 1 unbounded above & 0 below; hour 2 finite positive bounds.
            s_init = float(params['initial_reservoir_storage_level'][s0])
            params['reservoir_storage_max'][(s0, 1, 1)] = float('inf')
            params['reservoir_storage_min'][(s0, 1, 1)] = 0.0
            params['reservoir_storage_max'][(s0, 1, 2)] = s_init * 2.0
            params['reservoir_storage_min'][(s0, 1, 2)] = max(1e6, s_init * 0.5)

            m = create_model(params)
            self.assertIsNone(m.storage_up_bound_cons.get((s0, 1, 1, 2020)))
            self.assertIsNone(m.storage_low_bound_cons.get((s0, 1, 1, 2020)))
            self.assertIsNotNone(m.storage_up_bound_cons.get((s0, 2, 1, 2020)))
            self.assertIsNotNone(m.storage_low_bound_cons.get((s0, 2, 1, 2020)))
            self.assertTrue(solve_model(m, params))

    def test_sparse_reserve_extraction_and_unmet_requirement_infeasibility(self):
        """Sparse reserve matches 6-D DataArray output and rejects unmet zones."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Solvable sparse reserve case (Storage only in BA1/BA2, Coal in BA1)
            params = _load_scenario(
                Path(tmp) / 'res_ok',
                {'reserve_parameters': {'is_reserve': True}},
                hours=4,
            )
            y = 2020
            params['carbon_emission_limit'] = None
            params['existing_fleet'] = {
                ('Coal', 'BA1', y): 2000.0,
                ('Coal', 'BA2', y): 2000.0,
                ('Storage', 'BA1', y): 200.0,
            }
            cand = params['expansion_candidates'].copy()
            cand['capacity_max'] = 0.0
            params['expansion_candidates'] = cand
            params['reserve_eligible'] = {
                ('Coal', 'spinning'): 1,
                ('Storage', 'spinning'): 1,
                ('Storage', 'regulation_down'): 1,
            }
            params['reserve_requirement'] = {
                ('BA1', y, 'spinning'): 100.0,
                ('BA1', y, 'regulation_down'): 50.0,
                ('BA2', y, 'spinning'): 80.0,
            }
            # Leave BA3 as a pure load-only bus (zero active techs!)
            for z in params['zone']:
                for h in params['hour']:
                    params['demand'][(z, y, 1, h)] = 200.0
            compute_active_zone_tech(params)
            self.assertEqual(params['zone_techs'].get('BA3', []), [])

            m = create_model(params)
            # Only 3 active (z, te) pairs -> cap_newtech has exactly 3 vars
            self.assertEqual(len(m.cap_newtech), 3)
            # Eligible active (z, te, p):
            # (BA1, Coal, spinning), (BA1, Storage, spinning),
            # (BA1, Storage, regulation_down), (BA2, Coal, spinning) -> 4 * 4h = 16
            self.assertEqual(len(m.reserve), 4 * len(m.hour))
            self.assertEqual(len(m.reserve_non_eligible_cons), 0)

            self.assertTrue(solve_model(m, params))
            ds = extract_results_non_hydro(m)
            res_da = ds['reserve']
            self.assertEqual(
                list(res_da.dims),
                ['hour', 'month', 'year', 'zone', 'tech', 'product'],
            )
            # BA3 (inactive) and non-eligible cells must be 0.0 in DataArray
            self.assertAlmostEqual(
                float(res_da.sel(zone='BA3').sum()), 0.0, places=6
            )
            self.assertAlmostEqual(
                float(res_da.sel(zone='BA2', tech='Coal', product='regulation_down').sum()),
                0.0,
                places=6,
            )
            # BA1 spinning sum across techs >= 100 MW/h
            for h in m.hour:
                spin_ba1 = float(
                    res_da.sel(hour=h, month=1, year=y, zone='BA1', product='spinning').sum()
                )
                self.assertGreaterEqual(spin_ba1, 100.0 - 1e-4)

            # 2. Direct-indexed cost/CO2 expressions match primal sums exactly
            w = params['weight']
            vf = params['var_factor']
            for (yy, z, te), expr in m.cost_fuel_breakdown.items():
                fp = params['fuel_price'][te, yy]
                expected = (fp * vf[yy, z] / w) * sum(
                    float(m.get_value(m.gen[h, 1, yy, z, te])) for h in m.hour
                )
                self.assertAlmostEqual(
                    float(m.get_value(expr)), expected, delta=1e-2
                )
            for (yy, z, te), expr in m.carbon_breakdown.items():
                ef = params['emission_factor'][te, yy]
                expected = (ef / w) * sum(
                    float(m.get_value(m.gen[h, 1, yy, z, te])) for h in m.hour
                )
                self.assertAlmostEqual(
                    float(m.get_value(expr)), expected, delta=1e-4
                )
            # Load-only zone BA3 has 0 raw emissions (no KeyError)
            self.assertAlmostEqual(
                float(m.get_value(m.carbon_capacity[y, 'BA3'])), 0.0, places=6
            )

            # 3. Positive requirement on zone with NO eligible active tech
            #    must remain infeasible on both POI HiGHS and MatrixModel.
            for solver_name in ('highs', 'scipy'):
                p_bad = _load_scenario(
                    Path(tmp) / f'res_bad_{solver_name}',
                    {
                        'reserve_parameters': {'is_reserve': True},
                        'solver_parameters': {'solver': solver_name},
                    },
                    hours=2,
                )
                p_bad['carbon_emission_limit'] = None
                p_bad['existing_fleet'] = {('Coal', 'BA1', y): 2000.0}
                cand_b = p_bad['expansion_candidates'].copy()
                cand_b['capacity_max'] = 0.0
                p_bad['expansion_candidates'] = cand_b
                p_bad['reserve_eligible'] = {('Coal', 'spinning'): 1}
                # BA3 has no active eligible tech -> spinning req > 0 infeasible
                p_bad['reserve_requirement'] = {('BA3', y, 'spinning'): 10.0}
                compute_active_zone_tech(p_bad)
                m_bad = create_model(p_bad)
                self.assertFalse(
                    solve_model(m_bad, p_bad),
                    f"Expected infeasible reserve req on {solver_name}",
                )

    def test_save_result_respects_save_excel_flag(self):
        """save_result skips .xlsx when save_excel=False and writes it when True."""
        with tempfile.TemporaryDirectory() as tmp:
            sc = Path(tmp) / 'save_opt'
            params = _load_scenario(
                sc, {'general_parameters': {'save_excel': False}}, hours=2
            )
            params['carbon_emission_limit'] = None
            params['allow_load_shedding'] = True
            params['command_line_args'] = argparse.Namespace()
            out_base = str(sc / 'output' / 'test_out')
            params['output_filename'] = out_base

            m = create_model(params)
            self.assertTrue(solve_model(m, params))

            # save_excel=False -> .nc written, .xlsx NOT written
            with mock.patch('prepshot.output_data.save_to_excel') as mock_xl:
                save_result(m)
                mock_xl.assert_not_called()
            self.assertTrue(Path(f'{out_base}.nc').exists())
            self.assertFalse(Path(f'{out_base}.xlsx').exists())

            # save_excel=True -> save_to_excel IS called
            params['save_excel'] = True
            out_base2 = str(sc / 'output' / 'test_out_xl')
            params['output_filename'] = out_base2
            with mock.patch('prepshot.output_data.save_to_excel') as mock_xl:
                save_result(m)
                mock_xl.assert_called_once()
            self.assertTrue(Path(f'{out_base2}.nc').exists())


if __name__ == '__main__':
    unittest.main()

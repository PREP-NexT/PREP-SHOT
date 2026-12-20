"""Tests for soft terminal storage targets in PCM rolling windows (Issue #55).

Verifies Option 1 from Issue #55:
1. With ``terminal_storage_penalty = 0``, a ``horizon == step`` PCM run
   drains storage to zero at the end of every window.
2. With ``terminal_storage_penalty`` above the system marginal cost
   (including the default 50 $/MWh on a 30 $/MWh thermal system),
   terminal storage stays at or above the dataset's initial target with
   zero shortfall across consecutive windows.
3. When marginal cost exceeds ``terminal_storage_penalty`` (or during a
   scarcity event with VOLL >> penalty), the soft constraint remains
   feasible, storage draws down below target, the shortfall penalty
   matches the analytical formula, ``_window_objective_excl_penalty``
   excludes it from the reported window cost, and the next window still
   anchors its terminal target to the dataset's original initial level
   rather than the carried-over SOC.
4. CEM mode (``skip_end_storage`` false) is unaffected even when
   ``pcm_parameters.terminal_storage_penalty`` is present in
   ``config.json``.
5. Sparse storage (missing in a zone) builds cleanly without KeyError,
   and negative penalty values raise ``ValueError``.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import pyoptinterface as poi
    from prepshot.load_data import extract_config_data
    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.solver import solve_model
    from prepshot.pcm import (
        DEFAULT_TERMINAL_STORAGE_PENALTY,
        _build_window_params,
        _extract_window_state,
        _lock_no_expansion,
        _window_objective_excl_penalty,
        run_pcm,
    )
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False

try:
    import pyarrow  # noqa: F401
    PARQUET_AVAILABLE = True
except ImportError:
    PARQUET_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
THREE_ZONE_DIR = REPO_ROOT / 'examples' / 'three_zone'


def _load_three_zone_params(scenario_dir: Path, config_overrides=None) -> dict:
    """Copy ``three_zone`` into ``scenario_dir``, patch config, and load."""
    shutil.copytree(
        THREE_ZONE_DIR, scenario_dir,
        ignore=shutil.ignore_patterns('output', 'log'),
    )
    cfg_path = scenario_dir / 'config.json'
    with open(cfg_path, encoding='utf-8') as f:
        cfg = json.load(f)
    cfg['hydro_parameters']['isinflow'] = False
    cfg['hydro_parameters']['iteration_number'] = 1
    cfg['dc_parameters']['is_dc_flow'] = False
    cfg['uc_parameters']['is_uc'] = False
    cfg['cost_parameters']['is_piecewise_heat_rate'] = False
    cfg['reserve_parameters']['is_reserve'] = False
    if config_overrides:
        for section, vals in config_overrides.items():
            cfg.setdefault(section, {}).update(vals)
    with open(cfg_path, 'w', encoding='utf-8') as f:
        json.dump(cfg, f)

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


def _configure_thermal_and_battery(params: dict, coal_mc: float = 30.0):
    """Give a simple dispatchable thermal + 4-hour battery fleet in 2020.

    Sets zero-cost hydro/VRE existing capacity to 0 so ``Coal`` at
    ``coal_mc`` $/MWh is cleanly the marginal generator in every hour,
    and installs 500 MW / 4 h (2 000 MWh, initial SOC = 0.5 -> 1 000 MWh
    per zone) of ``Storage`` in every zone.
    """
    y = 2020
    params['existing_fleet'] = {}
    params['energy_to_power_ratio']['Storage'] = 4.0
    for z in params['zone']:
        params['existing_fleet'][('Coal', z, y)] = 10000.0
        params['existing_fleet'][('Storage', z, y)] = 500.0
        params['initial_energy_storage_level'][('Storage', z)] = 0.5
    # Flat marginal cost = coal_mc $/MWh (split cleanly into var OM).
    params['fuel_price'][('Coal', y)] = 0.0
    params['technology_variable_OM_cost'][('Coal', y)] = coal_mc
    params['technology_variable_OM_cost'][('Storage', y)] = 0.0
    params['fuel_price'][('Storage', y)] = 0.0
    # Flatten demand to 1 000 MW per zone so there is no arbitrage profit
    # from time-varying demand -- any discharge is purely end-effect or
    # penalty comparison.
    for key in list(params['demand'].keys()):
        params['demand'][key] = 1000.0
    # Drop the annual CEM carbon cap (as PCM scenarios do; commit efd461b)
    # so Coal is genuinely the unconstrained marginal generator at coal_mc.
    params['carbon_emission_limit'] = None
    # Recompute sparse active sets against the modified fleet.
    for k in ('active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage'):
        params.pop(k, None)


def _solve_pcm_windows(params: dict, horizon: int = 24, step: int = 24):
    """Run rolling windows directly via ``_build_window_params``."""
    full_hours = list(params['hour'])
    state = {'hydro_storage': {}, 'battery_storage': {}}
    results = []
    t = 0
    while t < len(full_hours):
        wh = full_hours[t:min(t + horizon, len(full_hours))]
        ch = full_hours[t:min(t + step, len(full_hours))]
        wp = _build_window_params(params, 2020, wh, state)
        m = create_model(wp)
        _lock_no_expansion(m)
        for v in m.cap_newline.values():
            m.set_variable_attribute(v, poi.VariableAttribute.UpperBound, 0.0)
        ok = solve_model(m, wp)
        assert ok, f"PCM window {wh[0]}..{wh[-1]} failed to solve"
        obj_excl, pen_cost = _window_objective_excl_penalty(m)
        end_soc_mwh = {
            z: float(m.get_value(m.storage[ch[-1], 1, 2020, z, 'Storage']))
            for (z, te) in m.active_zt_storage if te == 'Storage'
        }
        shortfall_mwh = {
            z: float(m.get_value(m.storage_shortfall[1, 2020, z, 'Storage']))
            for (z, te) in m.active_zt_storage if te == 'Storage'
        } if hasattr(m, 'storage_shortfall') else {}
        results.append({
            'model': m,
            'window_params': wp,
            'end_soc_mwh': end_soc_mwh,
            'shortfall_mwh': shortfall_mwh,
            'obj_total': float(m.get_value(m.cost)),
            'obj_excl_penalty': obj_excl,
            'penalty_cost': pen_cost,
        })
        state = _extract_window_state(m, wp, ch[-1])
        t += step
    return results


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestPcmTerminalStorage(unittest.TestCase):
    """Option 1 soft terminal storage target in PCM rolling windows."""

    def test_extract_config_data_parses_penalty(self):
        """extract_config_data reads pcm_parameters.terminal_storage_penalty."""
        base_cfg = json.loads((THREE_ZONE_DIR / 'config.json').read_text())

        # Omitted -> None (PCM applies DEFAULT_TERMINAL_STORAGE_PENALTY).
        parsed = extract_config_data(base_cfg)
        self.assertIsNone(parsed['terminal_storage_penalty'])

        # Explicit 0 -> 0.0 (not overwritten by default).
        cfg_zero = json.loads(json.dumps(base_cfg))
        cfg_zero['pcm_parameters'] = {'terminal_storage_penalty': 0}
        self.assertEqual(
            extract_config_data(cfg_zero)['terminal_storage_penalty'], 0.0
        )

        # Positive value -> float.
        cfg_pos = json.loads(json.dumps(base_cfg))
        cfg_pos['pcm_parameters'] = {'terminal_storage_penalty': 75}
        self.assertEqual(
            extract_config_data(cfg_pos)['terminal_storage_penalty'], 75.0
        )

        # Negative value -> ValueError.
        cfg_neg = json.loads(json.dumps(base_cfg))
        cfg_neg['pcm_parameters'] = {'terminal_storage_penalty': -1}
        with self.assertRaises(ValueError):
            extract_config_data(cfg_neg)

    def test_zero_penalty_drains_default_penalty_holds_target(self):
        """penalty=0 drains storage at window ends; default 50 holds target."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Disabled (penalty = 0): drains to 0 MWh in both windows.
            p_free = _load_three_zone_params(
                Path(tmp) / 'free',
                {'pcm_parameters': {'terminal_storage_penalty': 0}},
            )
            _configure_thermal_and_battery(p_free, coal_mc=30.0)
            res_free = _solve_pcm_windows(p_free, horizon=24, step=24)
            self.assertEqual(len(res_free), 2)
            for w in res_free:
                self.assertEqual(w['penalty_cost'], 0.0)
                self.assertFalse(hasattr(w['model'], 'storage_shortfall'))
                for z, soc in w['end_soc_mwh'].items():
                    self.assertAlmostEqual(
                        soc, 0.0, delta=1e-3,
                        msg=f"Expected drawdown to 0 in {z} with penalty=0",
                    )

            # 2. Default penalty (50 $/MWh > 30 $/MWh coal MC): holds 1000 MWh.
            p_def = _load_three_zone_params(Path(tmp) / 'default')
            self.assertIsNone(p_def['terminal_storage_penalty'])
            _configure_thermal_and_battery(p_def, coal_mc=30.0)
            res_def = _solve_pcm_windows(p_def, horizon=24, step=24)
            self.assertEqual(len(res_def), 2)
            for w in res_def:
                self.assertEqual(
                    w['window_params']['terminal_storage_penalty'],
                    DEFAULT_TERMINAL_STORAGE_PENALTY,
                )
                self.assertAlmostEqual(w['penalty_cost'], 0.0, delta=1e-4)
                for z, soc in w['end_soc_mwh'].items():
                    self.assertAlmostEqual(
                        soc, 1000.0, delta=1e-2,
                        msg=f"Expected terminal SOC=1000 MWh in {z}",
                    )
                    self.assertAlmostEqual(
                        w['shortfall_mwh'][z], 0.0, delta=1e-2
                    )

    def test_low_penalty_pays_exact_shortfall_and_is_excluded(self):
        """When penalty < MC, storage draws down and cost excludes penalty."""
        with tempfile.TemporaryDirectory() as tmp:
            penalty = 10.0  # < coal MC (30 $/MWh)
            params = _load_three_zone_params(
                Path(tmp) / 'low_pen',
                {'pcm_parameters': {'terminal_storage_penalty': penalty}},
            )
            _configure_thermal_and_battery(params, coal_mc=30.0)
            results = _solve_pcm_windows(params, horizon=24, step=24)

            w1 = results[0]
            m1 = w1['model']
            # Window 1 drains all 3 zones (1000 MWh each -> 3000 MWh shortfall).
            total_shortfall = sum(w1['shortfall_mwh'].values())
            self.assertAlmostEqual(total_shortfall, 3000.0, delta=1e-2)
            for z, soc in w1['end_soc_mwh'].items():
                self.assertAlmostEqual(soc, 0.0, delta=1e-2)

            # Analytical penalty cost: sum_z (penalty / weight * vf[y, z] * short)
            w_val = w1['window_params']['weight']
            vf = w1['window_params']['var_factor']
            expected_pen = sum(
                penalty / w_val * vf[2020, z] * w1['shortfall_mwh'][z]
                for z in m1.zone
            )
            self.assertAlmostEqual(
                w1['penalty_cost'], expected_pen, places=2
            )
            self.assertGreater(w1['penalty_cost'], 0.0)
            self.assertAlmostEqual(
                w1['obj_excl_penalty'],
                w1['obj_total'] - w1['penalty_cost'],
                places=4,
            )

    def test_scarcity_stays_feasible_and_recovers_to_dataset_target(self):
        """Never infeasible during scarcity; next window recharges to initial."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(
                Path(tmp) / 'scarcity',
                {
                    'reliability_parameters': {
                        'allow_load_shedding': True,
                        'voll': 10000.0,
                    },
                    'pcm_parameters': {'terminal_storage_penalty': 50.0},
                },
            )
            _configure_thermal_and_battery(params, coal_mc=30.0)
            # In window 1 (hour 24), set demand above Coal capacity so battery
            # MUST discharge below target to avoid $10 000/MWh load shedding.
            for z in params['zone']:
                params['existing_fleet'][('Coal', z, 2020)] = 1000.0
                params['demand'][(z, 2020, 1, 24)] = 1450.0
            # Keep Coal headroom in window 2 (hours 25..48) so battery can
            # recharge back to the original dataset target (0.5 = 1000 MWh).
            for z in params['zone']:
                for h in range(25, 49):
                    params['demand'][(z, 2020, 1, h)] = 500.0

            results = _solve_pcm_windows(params, horizon=24, step=24)
            w1, w2 = results

            # Window 1 drew down below 1000 MWh without going infeasible.
            for z in w1['end_soc_mwh']:
                self.assertLess(w1['end_soc_mwh'][z], 1000.0 - 1.0)
                self.assertGreater(w1['shortfall_mwh'][z], 1.0)

            # Window 2 started below 0.5, yet its terminal target remained
            # the dataset's initial 0.5 (1000 MWh), so it recharged back up.
            for z in w2['end_soc_mwh']:
                self.assertAlmostEqual(
                    w2['window_params']['terminal_storage_target'][
                        ('Storage', z)
                    ],
                    0.5,
                )
                self.assertAlmostEqual(
                    w2['end_soc_mwh'][z], 1000.0, delta=1e-2
                )
                self.assertAlmostEqual(
                    w2['shortfall_mwh'][z], 0.0, delta=1e-2
                )

    def test_cem_mode_unaffected_by_pcm_penalty_config(self):
        """CEM keeps hard cyclical end_energy_storage_cons and no shortfall."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(
                Path(tmp) / 'cem',
                {'pcm_parameters': {'terminal_storage_penalty': 50.0}},
            )
            _configure_thermal_and_battery(params, coal_mc=30.0)
            m = create_model(params)
            self.assertFalse(hasattr(m, 'storage_shortfall'))
            self.assertEqual(
                len(m.end_energy_storage_cons),
                len(m.month) * len(m.year) * len(m.zone),
            )
            ok = solve_model(m, params)
            self.assertTrue(ok)
            self.assertAlmostEqual(
                float(m.get_value(m.cost_terminal_storage)), 0.0, places=6
            )

    def test_sparse_storage_with_soft_terminal_penalty(self):
        """Soft terminal shortfall stays sparse when storage is absent in a zone."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(Path(tmp) / 'sparse')
            _configure_thermal_and_battery(params, coal_mc=30.0)
            # Remove Storage from BA3 (both fleet and candidates).
            params['existing_fleet'].pop(('Storage', 'BA3', 2020), None)
            cand = params['expansion_candidates']
            params['expansion_candidates'] = cand[
                ~((cand['zone'] == 'BA3') & (cand['tech'] == 'Storage'))
            ].copy()
            for k in ('active_zt', 'tech_zones', 'zone_techs',
                      'active_zt_storage'):
                params.pop(k, None)

            wp = _build_window_params(
                params, 2020, list(range(1, 25)),
                {'hydro_storage': {}, 'battery_storage': {}},
            )
            m = create_model(wp)
            shortfall_zones = {key[-2] for key in m.storage_shortfall}
            self.assertNotIn('BA3', shortfall_zones)
            self.assertEqual(shortfall_zones, {'BA1', 'BA2'})

    def test_negative_penalty_rejected(self):
        """Negative terminal_storage_penalty raises ValueError."""
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_three_zone_params(Path(tmp) / 'neg')
            params['terminal_storage_penalty'] = -5.0
            with self.assertRaises(ValueError):
                _build_window_params(
                    params, 2020, [1, 2],
                    {'hydro_storage': {}, 'battery_storage': {}},
                )

    @unittest.skipUnless(
        PARQUET_AVAILABLE, "pyarrow not available in this env"
    )
    def test_run_pcm_records_cost_summary_excluding_penalty(self):
        """run_pcm writes cost_summary excluding penalty to manifest.json."""
        with tempfile.TemporaryDirectory() as tmp:
            sc = Path(tmp) / 'pcm_run'
            shutil.copytree(
                THREE_ZONE_DIR, sc,
                ignore=shutil.ignore_patterns('output', 'log'),
            )
            cfg_path = sc / 'config.json'
            cfg = json.loads(cfg_path.read_text())
            cfg['hydro_parameters']['isinflow'] = False
            cfg['hydro_parameters']['iteration_number'] = 1
            cfg['dc_parameters']['is_dc_flow'] = False
            cfg['uc_parameters']['is_uc'] = False
            cfg['cost_parameters']['is_piecewise_heat_rate'] = False
            cfg['reserve_parameters']['is_reserve'] = False
            cfg['reliability_parameters'] = {
                'allow_load_shedding': True, 'voll': 10000.0,
            }
            cfg_path.write_text(json.dumps(cfg))

            # Add existing Storage capacity via cap_source CSV so run_pcm
            # exercises the soft terminal penalty end-to-end.
            cap_csv = sc / 'input' / 'capacity_pcm.csv'
            cap_csv.write_text(
                'zone,tech,year,capacity\n'
                'BA1,Coal,2020,10000\n'
                'BA2,Coal,2020,10000\n'
                'BA3,Coal,2020,10000\n'
                'BA1,Storage,2020,500\n'
                'BA2,Storage,2020,500\n'
                'BA3,Storage,2020,500\n'
            )

            cwd_before = os.getcwd()
            os.chdir(sc)
            try:
                run_pcm(
                    sc,
                    year=2020,
                    horizon_h=24,
                    step_h=24,
                    cap_source='input/capacity_pcm.csv',
                    terminal_storage_penalty=10.0,
                )
            finally:
                os.chdir(cwd_before)

            manifest_path = sc / 'output' / 'baseline_pcm' / 'manifest.json'
            self.assertTrue(manifest_path.exists())
            manifest = json.loads(manifest_path.read_text())
            summary = manifest['cost_summary']
            self.assertEqual(summary['terminal_storage_penalty_rate'], 10.0)
            self.assertEqual(len(summary['windows']), 2)
            # Coal MC in three_zone is 198.4 $/MWh >> 10 $/MWh penalty, so
            # storage drains in window 1 and incurs a positive penalty that
            # is tracked separately from total_objective_excl_penalty.
            self.assertGreater(summary['total_terminal_storage_penalty'], 0.0)
            self.assertAlmostEqual(
                summary['total_objective_excl_penalty'],
                sum(w['objective_excl_penalty'] for w in summary['windows']),
                places=4,
            )


if __name__ == '__main__':
    unittest.main()

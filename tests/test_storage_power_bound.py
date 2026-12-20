"""Tests for the combined symmetric storage power bound in ``storage.py``.

Verifies ``charge[h] + gen[h] <= cap_existing * p_max_pu * dt``:
1. Under forced excess must-run generation (negative marginal price),
   simultaneous charge + discharge cannot exceed ``cap_existing * dt``.
2. Time-varying ``max_gen_profile`` (``p_max_pu``) applies symmetrically
   to charging (derating / planned outages prevent full-power charging).
3. The bound scales linearly with ``dt`` for multi-hour timesteps.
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
    from prepshot.set_up import initialize_environment
    from prepshot.model import create_model
    from prepshot.solver import solve_model
    from prepshot.pcm import _build_window_params, _lock_no_expansion
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
THREE_ZONE_DIR = REPO_ROOT / 'examples' / 'three_zone'


def _load_base_params(scenario_dir: Path, dt: int = 1) -> dict:
    """Copy ``three_zone`` with hydro/DC/UC/heat-rate/reserve disabled."""
    shutil.copytree(
        THREE_ZONE_DIR, scenario_dir,
        ignore=shutil.ignore_patterns('output', 'log'),
    )
    cfg_path = scenario_dir / 'config.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    cfg['general_parameters']['dt'] = dt
    cfg['hydro_parameters']['isinflow'] = False
    cfg['hydro_parameters']['iteration_number'] = 1
    cfg['dc_parameters']['is_dc_flow'] = False
    cfg['uc_parameters']['is_uc'] = False
    cfg['cost_parameters']['is_piecewise_heat_rate'] = False
    cfg['reserve_parameters']['is_reserve'] = False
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

    params['carbon_emission_limit'] = None
    return params


def _build_fixed_window(params: dict, hours: list):
    """Build a dispatch-only single-year window with expansion locked."""
    for k in ('active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage'):
        params.pop(k, None)
    wp = _build_window_params(
        params, 2020, hours, {'hydro_storage': {}, 'battery_storage': {}}
    )
    # Keep cyclical end storage so net energy must balance within the window.
    wp['skip_end_storage'] = False
    wp['terminal_storage_penalty'] = 0.0
    m = create_model(wp)
    _lock_no_expansion(m)
    for v in m.cap_newline.values():
        m.set_variable_attribute(v, poi.VariableAttribute.UpperBound, 0.0)
    return m, wp


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestStorageCombinedPowerBound(unittest.TestCase):
    """Verify ``charge + gen <= cap_existing * p_max_pu * dt``."""

    def test_combined_power_caps_simultaneous_charge_discharge(self):
        """Forced excess generation cannot exceed combined inverter rating.

        With 100 MW storage (ce = de = 0.9, rt = 0.81) and cyclical SOC
        over 1 hour, max zero-SOC-change dissipation is:
          - separate bounds (charge <= 100, gen <= 100):
            charge = 100, gen = 81 -> net burn = 19.0 MWh (sum = 181 MW)
          - combined bound (charge + gen <= 100):
            charge = 100 / 1.81 = 55.25, gen = 81 / 1.81 = 44.75
            -> net burn = 19 / 1.81 = 10.497 MWh (sum = 100 MW)

        Forcing 10 MWh excess must-run per zone must solve with
        charge + gen <= 100; forcing 15 MWh must be infeasible.
        """
        y = 2020
        with tempfile.TemporaryDirectory() as tmp:
            # Case A: 10 MWh excess (< 10.497 MWh max) -> feasible, sum <= 100.
            p_ok = _load_base_params(Path(tmp) / 'ok')
            p_ok['existing_fleet'] = {}
            p_ok['energy_to_power_ratio']['Storage'] = 4.0
            p_ok['charge_efficiency'][('Storage', y)] = 0.9
            p_ok['discharge_efficiency'][('Storage', y)] = 0.9
            p_ok['max_gen_profile'] = {}
            p_ok['min_gen_profile'] = {}
            for z in p_ok['zone']:
                p_ok['existing_fleet'][('Coal', z, y)] = 110.0
                p_ok['existing_fleet'][('Storage', z, y)] = 100.0
                p_ok['initial_energy_storage_level'][('Storage', z)] = 0.5
                p_ok['demand'][(z, y, 1, 1)] = 100.0
                # Must-run Coal at 110 MW -> 10 MWh forced surplus per zone.
                p_ok['min_gen_profile'][('Coal', z, y, 1, 1)] = 1.0
                p_ok['max_gen_profile'][('Coal', z, y, 1, 1)] = 1.0

            m_ok, wp_ok = _build_fixed_window(p_ok, [1])
            self.assertTrue(solve_model(m_ok, wp_ok))
            for z in m_ok.zone:
                ch = float(m_ok.get_value(m_ok.charge[1, 1, y, z, 'Storage']))
                gd = float(m_ok.get_value(m_ok.gen[1, 1, y, z, 'Storage']))
                self.assertLessEqual(ch + gd, 100.0 + 1e-6)
                self.assertAlmostEqual(ch - gd, 10.0, delta=1e-3)
                # Analytical solution for 10 MWh net burn at rt=0.81:
                # charge = 10 / 0.19 = 52.63, gen = 10 * 0.81 / 0.19 = 42.63
                # -> charge + gen = 95.26 <= 100.0.
                self.assertAlmostEqual(
                    ch + gd, 10.0 * 1.81 / 0.19, delta=1e-2
                )

            # Case B: 15 MWh excess (> 10.497 MWh, < 19 MWh old uncombined)
            # must be infeasible under the combined bound.
            p_bad = _load_base_params(Path(tmp) / 'bad')
            p_bad['existing_fleet'] = {}
            p_bad['energy_to_power_ratio']['Storage'] = 4.0
            p_bad['charge_efficiency'][('Storage', y)] = 0.9
            p_bad['discharge_efficiency'][('Storage', y)] = 0.9
            p_bad['max_gen_profile'] = {}
            p_bad['min_gen_profile'] = {}
            for z in p_bad['zone']:
                p_bad['existing_fleet'][('Coal', z, y)] = 115.0
                p_bad['existing_fleet'][('Storage', z, y)] = 100.0
                p_bad['initial_energy_storage_level'][('Storage', z)] = 0.5
                p_bad['demand'][(z, y, 1, 1)] = 100.0
                p_bad['min_gen_profile'][('Coal', z, y, 1, 1)] = 1.0
                p_bad['max_gen_profile'][('Coal', z, y, 1, 1)] = 1.0

            m_bad, wp_bad = _build_fixed_window(p_bad, [1])
            # Older pyoptinterface (0.2.x) raises AttributeError('Infeasible')
            # when mapping HiGHS's infeasible status; newer versions return False.
            try:
                solved_bad = solve_model(m_bad, wp_bad)
            except AttributeError:
                solved_bad = False
            self.assertFalse(solved_bad)

    def test_p_max_pu_applies_to_charging_and_scales_with_dt(self):
        """Derated / outaged storage respects ``p_max_pu`` and ``dt`` on charge."""
        y = 2020
        with tempfile.TemporaryDirectory() as tmp:
            params = _load_base_params(Path(tmp) / 'derate', dt=2)
            params['existing_fleet'] = {}
            params['energy_to_power_ratio']['Storage'] = 10.0
            params['charge_efficiency'][('Storage', y)] = 0.9
            params['discharge_efficiency'][('Storage', y)] = 0.9
            params['fuel_price'][('Coal', y)] = 0.0
            params['technology_variable_OM_cost'][('Coal', y)] = 50.0
            params['fuel_price'][('Solar', y)] = 0.0
            params['technology_variable_OM_cost'][('Solar', y)] = 0.0
            params['max_gen_profile'] = {}
            params['min_gen_profile'] = {}

            for z in params['zone']:
                params['existing_fleet'][('Coal', z, y)] = 5000.0
                params['existing_fleet'][('Solar', z, y)] = 5000.0
                params['existing_fleet'][('Storage', z, y)] = 500.0
                params['initial_energy_storage_level'][('Storage', z)] = 0.1
                # Hours 1-2: abundant free Solar, low demand -> strong
                # incentive to charge Storage at maximum allowed power.
                # Hour 3: zero Solar, high demand -> discharge Storage to
                # displace $50/MWh Coal.
                params['demand'][(z, y, 1, 1)] = 100.0
                params['demand'][(z, y, 1, 2)] = 100.0
                params['demand'][(z, y, 1, 3)] = 1000.0
                params['max_gen_profile'][('Solar', z, y, 1, 1)] = 1.0
                params['max_gen_profile'][('Solar', z, y, 1, 2)] = 1.0
                params['max_gen_profile'][('Solar', z, y, 1, 3)] = 0.0
                # Storage derated to 40 % in hour 1, outaged (0 %) in hour 2,
                # fully available in hour 3.
                params['max_gen_profile'][('Storage', z, y, 1, 1)] = 0.4
                params['max_gen_profile'][('Storage', z, y, 1, 2)] = 0.0
                params['max_gen_profile'][('Storage', z, y, 1, 3)] = 1.0

            m, wp = _build_fixed_window(params, [1, 2, 3])
            self.assertTrue(solve_model(m, wp))
            # dt = 2, cap = 500 MW:
            #   hour 1 max charge = 500 * 0.4 * 2 = 400 MWh
            #   hour 2 max charge = 500 * 0.0 * 2 = 0 MWh
            for z in m.zone:
                ch1 = float(m.get_value(m.charge[1, 1, y, z, 'Storage']))
                ch2 = float(m.get_value(m.charge[2, 1, y, z, 'Storage']))
                self.assertAlmostEqual(ch1, 400.0, delta=1e-2)
                self.assertAlmostEqual(ch2, 0.0, delta=1e-6)


if __name__ == '__main__':
    unittest.main()

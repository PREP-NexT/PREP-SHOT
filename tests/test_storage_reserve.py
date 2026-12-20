"""Analytical tests for bidirectional power & SOC-limited storage reserves.

Verifies the four storage reserve constraints in ``prepshot/_model/reserve.py``:
1. Upward power headroom:   ``sum(r_up) + gen - charge <= cap * p_max_pu * dt``
2. Downward power headroom: ``sum(r_down) + charge - gen <= cap * p_max_pu * dt``
3. Upward SOC feasibility:  ``sum(r_up) + gen - charge <= de * storage[h-1]``
4. Downward SOC feasibility:
   ``ce * (sum(r_down) + charge - gen) <= cap * epr - storage[h-1]``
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


def _solve_status(model, params) -> bool:
    """Wrapper handling older pyoptinterface (0.2.x) AttributeError on
    infeasible HiGHS status mapping cleanly alongside newer versions."""
    try:
        return solve_model(model, params)
    except AttributeError:
        return False


def _pin_idle_storage(model):
    """Force storage charge and discharge to 0 so idle SOC bounds are tested
    directly without LP simultaneous charge/discharge dissipation."""
    for v in model.charge.values():
        model.set_variable_attribute(v, poi.VariableAttribute.UpperBound, 0.0)
    for (h, m, y, z, te), v in model.gen.items():
        if te in model.storage_tech:
            model.set_variable_attribute(
                v, poi.VariableAttribute.UpperBound, 0.0
            )


def _build_storage_reserve_model(
    tmp_dir: Path,
    *,
    hours: list,
    init_soc: float,
    epr: float = 4.0,
    cap_mw: float = 100.0,
    ce: float = 0.9,
    de: float = 0.9,
    req_up: float = 0.0,
    req_reg_up: float = 0.0,
    req_down: float = 0.0,
    p_max_pu: float = None,
    skip_end_storage: bool = False,
    remove_storage_zone: str = None,
):
    """Build a single-year scenario where ONLY Storage is reserve-eligible."""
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
    cfg['cost_parameters']['is_piecewise_heat_rate'] = False
    cfg['reserve_parameters']['is_reserve'] = True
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

    y = 2020
    params['carbon_emission_limit'] = None
    params['existing_fleet'] = {}
    params['energy_to_power_ratio']['Storage'] = epr
    params['charge_efficiency'][('Storage', y)] = ce
    params['discharge_efficiency'][('Storage', y)] = de
    params['fuel_price'][('Coal', y)] = 0.0
    params['technology_variable_OM_cost'][('Coal', y)] = 30.0
    params['fuel_price'][('Storage', y)] = 0.0
    params['technology_variable_OM_cost'][('Storage', y)] = 0.0
    params['max_gen_profile'] = {}
    params['min_gen_profile'] = {}

    if remove_storage_zone is not None:
        cand = params['expansion_candidates']
        params['expansion_candidates'] = cand[
            ~((cand['zone'] == remove_storage_zone) & (cand['tech'] == 'Storage'))
        ].copy()

    # Only Storage is eligible for spinning / regulation_up (up) and
    # regulation_down (down).
    params['reserve_eligible'] = {
        ('Storage', 'spinning'): 1,
        ('Storage', 'regulation_up'): 1,
        ('Storage', 'regulation_down'): 1,
    }
    params['reserve_requirement'] = {}

    for z in params['zone']:
        params['existing_fleet'][('Coal', z, y)] = 2000.0
        if z != remove_storage_zone:
            params['existing_fleet'][('Storage', z, y)] = cap_mw
            params['initial_energy_storage_level'][('Storage', z)] = init_soc
            if req_up > 0:
                params['reserve_requirement'][(z, y, 'spinning')] = req_up
            if req_reg_up > 0:
                params['reserve_requirement'][
                    (z, y, 'regulation_up')
                ] = req_reg_up
            if req_down > 0:
                params['reserve_requirement'][(z, y, 'regulation_down')] = req_down
        for h in hours:
            params['demand'][(z, y, 1, h)] = 500.0
            if p_max_pu is not None and z != remove_storage_zone:
                params['max_gen_profile'][('Storage', z, y, 1, h)] = p_max_pu

    for k in ('active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage'):
        params.pop(k, None)

    wp = _build_window_params(
        params, y, hours, {'hydro_storage': {}, 'battery_storage': {}}
    )
    wp['skip_end_storage'] = skip_end_storage
    wp['terminal_storage_penalty'] = 0.0
    m = create_model(wp)
    _lock_no_expansion(m)
    for v in m.cap_newline.values():
        m.set_variable_attribute(v, poi.VariableAttribute.UpperBound, 0.0)
    return m, wp


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestStorageReserveConstraints(unittest.TestCase):
    """Bidirectional power headroom and SOC energy bounds for storage reserves."""

    def test_empty_idle_storage_no_up_reserve_full_down_reserve(self):
        """Empty idle battery cannot offer up reserve but can offer down reserve."""
        with tempfile.TemporaryDirectory() as tmp:
            # Up reserve = 10 MW on empty idle battery -> infeasible.
            m_up, wp_up = _build_storage_reserve_model(
                Path(tmp) / 'up', hours=[1], init_soc=0.0, req_up=10.0,
            )
            self.assertFalse(_solve_status(m_up, wp_up))

            # Down reserve = 100 MW (= inverter cap) on empty idle -> feasible.
            m_dn, wp_dn = _build_storage_reserve_model(
                Path(tmp) / 'dn_ok', hours=[1], init_soc=0.0, req_down=100.0,
            )
            self.assertTrue(_solve_status(m_dn, wp_dn))
            for z in m_dn.zone:
                r = float(m_dn.get_value(
                    m_dn.reserve[1, 1, 2020, z, 'Storage', 'regulation_down']
                ))
                self.assertAlmostEqual(r, 100.0, delta=1e-2)

            # Down reserve = 101 MW (> inverter cap) on empty idle -> infeasible.
            m_dn_bad, wp_dn_bad = _build_storage_reserve_model(
                Path(tmp) / 'dn_bad', hours=[1], init_soc=0.0, req_down=101.0,
            )
            self.assertFalse(_solve_status(m_dn_bad, wp_dn_bad))

    def test_full_idle_storage_no_down_reserve_full_up_reserve(self):
        """Full idle battery cannot offer down reserve but can offer up reserve."""
        with tempfile.TemporaryDirectory() as tmp:
            # Down reserve = 10 MW on 100 % full idle battery -> infeasible.
            m_dn, wp_dn = _build_storage_reserve_model(
                Path(tmp) / 'dn', hours=[1], init_soc=1.0, req_down=10.0,
            )
            self.assertFalse(_solve_status(m_dn, wp_dn))

            # Up reserve = 100 MW on 100 % full idle battery -> feasible.
            m_up, wp_up = _build_storage_reserve_model(
                Path(tmp) / 'up', hours=[1], init_soc=1.0, req_up=100.0,
            )
            self.assertTrue(_solve_status(m_up, wp_up))

    def test_partial_soc_caps_up_and_down_reserves_analytically(self):
        """Idle 1-hour battery at 30 % SOC (ce=de=0.9): up <= 27 MWh, down <= 77.78 MWh."""
        with tempfile.TemporaryDirectory() as tmp:
            # Upward SOC limit = 0.9 * 30 = 27.0 MWh when idle.
            m1, wp1 = _build_storage_reserve_model(
                Path(tmp) / 'up_ok', hours=[1], init_soc=0.3, epr=1.0,
                req_up=27.0,
            )
            _pin_idle_storage(m1)
            self.assertTrue(_solve_status(m1, wp1))

            m2, wp2 = _build_storage_reserve_model(
                Path(tmp) / 'up_bad', hours=[1], init_soc=0.3, epr=1.0,
                req_up=28.0,
            )
            _pin_idle_storage(m2)
            self.assertFalse(_solve_status(m2, wp2))

            # Downward SOC limit = (100 - 30) / 0.9 = 77.778 MWh when idle.
            m3, wp3 = _build_storage_reserve_model(
                Path(tmp) / 'dn_ok', hours=[1], init_soc=0.3, epr=1.0,
                req_down=77.0,
            )
            _pin_idle_storage(m3)
            self.assertTrue(_solve_status(m3, wp3))

            m4, wp4 = _build_storage_reserve_model(
                Path(tmp) / 'dn_bad', hours=[1], init_soc=0.3, epr=1.0,
                req_down=78.5,
            )
            _pin_idle_storage(m4)
            self.assertFalse(_solve_status(m4, wp4))

    def test_shared_up_products_and_p_max_pu_derating(self):
        """Upward products share SOC/power headroom; p_max_pu derates both directions."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1-hour battery at 30 % SOC (idle up limit = 27 MWh) split across
            # regulation_up + spinning: 15 + 12 = 27 feasible, 15 + 13 infeasible.
            m_ok, wp_ok = _build_storage_reserve_model(
                Path(tmp) / 'shared_ok', hours=[1], init_soc=0.3, epr=1.0,
                req_up=12.0, req_reg_up=15.0,
            )
            _pin_idle_storage(m_ok)
            self.assertTrue(_solve_status(m_ok, wp_ok))

            m_bad, wp_bad = _build_storage_reserve_model(
                Path(tmp) / 'shared_bad', hours=[1], init_soc=0.3, epr=1.0,
                req_up=13.0, req_reg_up=15.0,
            )
            _pin_idle_storage(m_bad)
            self.assertFalse(_solve_status(m_bad, wp_bad))

            # p_max_pu = 0.6 caps idle 100 MW battery to 60 MW in each direction.
            m_der_ok, wp_der_ok = _build_storage_reserve_model(
                Path(tmp) / 'der_ok', hours=[1], init_soc=0.5, epr=4.0,
                req_up=60.0, req_down=60.0, p_max_pu=0.6,
            )
            _pin_idle_storage(m_der_ok)
            self.assertTrue(_solve_status(m_der_ok, wp_der_ok))

            m_der_bad, wp_der_bad = _build_storage_reserve_model(
                Path(tmp) / 'der_bad', hours=[1], init_soc=0.5, epr=4.0,
                req_down=61.0, p_max_pu=0.6,
            )
            _pin_idle_storage(m_der_bad)
            self.assertFalse(_solve_status(m_der_bad, wp_der_bad))

    def test_charging_storage_provides_bidirectional_upward_reserve(self):
        """Charging enables >1x cap upward swing when SOC allows, and <=charge when empty."""
        with tempfile.TemporaryDirectory() as tmp:
            # Half-full 4h battery (S_0 = 200 MWh, de * S_0 = 180 MWh):
            # 180 MW upward reserve is feasible ONLY by charging >= 80 MW.
            m, wp = _build_storage_reserve_model(
                Path(tmp) / 'half_ch', hours=[1], init_soc=0.5, epr=4.0,
                req_up=180.0, skip_end_storage=True,
            )
            self.assertTrue(_solve_status(m, wp))
            for z in m.zone:
                ch = float(m.get_value(m.charge[1, 1, 2020, z, 'Storage']))
                self.assertGreaterEqual(ch, 80.0 - 1e-2)

            # Empty battery (S_0 = 0) charging up to 100 MW can offer 100 MW
            # upward reserve (stop charging), but NOT 105 MW (cannot discharge).
            m_e_ok, wp_e_ok = _build_storage_reserve_model(
                Path(tmp) / 'empty_ch_ok', hours=[1], init_soc=0.0, epr=4.0,
                req_up=100.0, skip_end_storage=True,
            )
            self.assertTrue(_solve_status(m_e_ok, wp_e_ok))
            for z in m_e_ok.zone:
                ch = float(m_e_ok.get_value(m_e_ok.charge[1, 1, 2020, z, 'Storage']))
                self.assertAlmostEqual(ch, 100.0, delta=1e-2)

            m_e_bad, wp_e_bad = _build_storage_reserve_model(
                Path(tmp) / 'empty_ch_bad', hours=[1], init_soc=0.0, epr=4.0,
                req_up=105.0, skip_end_storage=True,
            )
            self.assertFalse(_solve_status(m_e_bad, wp_e_bad))

    def test_discharging_storage_provides_bidirectional_downward_reserve(self):
        """Discharging enables >1x cap downward swing when room allows, and <=gen when full."""
        with tempfile.TemporaryDirectory() as tmp:
            # Half-full 4h battery (room = 200 MWh, room/ce = 222.2 MWh):
            # 180 MW downward reserve is feasible ONLY by discharging >= 80 MW.
            m, wp = _build_storage_reserve_model(
                Path(tmp) / 'half_dis', hours=[1], init_soc=0.5, epr=4.0,
                req_down=180.0, skip_end_storage=True,
            )
            self.assertTrue(_solve_status(m, wp))
            for z in m.zone:
                gd = float(m.get_value(m.gen[1, 1, 2020, z, 'Storage']))
                self.assertGreaterEqual(gd, 80.0 - 1e-2)

            # Full battery (S_0 = 400 MWh) discharging 100 MW can offer 100 MW
            # downward reserve (stop discharging), but NOT 105 MW (no SOC room).
            m_f_ok, wp_f_ok = _build_storage_reserve_model(
                Path(tmp) / 'full_dis_ok', hours=[1], init_soc=1.0, epr=4.0,
                req_down=100.0, skip_end_storage=True,
            )
            self.assertTrue(_solve_status(m_f_ok, wp_f_ok))
            for z in m_f_ok.zone:
                gd = float(m_f_ok.get_value(m_f_ok.gen[1, 1, 2020, z, 'Storage']))
                self.assertAlmostEqual(gd, 100.0, delta=1e-2)

            m_f_bad, wp_f_bad = _build_storage_reserve_model(
                Path(tmp) / 'full_dis_bad', hours=[1], init_soc=1.0, epr=4.0,
                req_down=105.0, skip_end_storage=True,
            )
            self.assertFalse(_solve_status(m_f_bad, wp_f_bad))

    def test_sparse_storage_reserve_soc_constraints(self):
        """SOC reserve constraints stay sparse when Storage is absent in a zone."""
        with tempfile.TemporaryDirectory() as tmp:
            m, wp = _build_storage_reserve_model(
                Path(tmp) / 'sparse', hours=[1], init_soc=0.5,
                req_up=50.0, req_down=50.0, remove_storage_zone='BA3',
            )
            self.assertEqual(
                {k[-2] for k in m.reserve_storage_soc_up_cons}, {'BA1', 'BA2'}
            )
            self.assertEqual(
                {k[-2] for k in m.reserve_storage_soc_down_cons}, {'BA1', 'BA2'}
            )
            self.assertTrue(_solve_status(m, wp))


if __name__ == '__main__':
    unittest.main()

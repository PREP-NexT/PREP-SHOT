"""Analytical tests for upfront public-debt budgets and ``base_year`` discounting.

Verifies ``prepshot/_model/finance.py`` and ``general_parameters.base_year``:
1. ``public_debt_newtech`` measures undiscounted upfront principal
   ``tic * cap_newtech * public_debt_ratio`` with no horizon-end cutoff,
   time-value-of-money discounting, or WACC interest-premium distortion.
2. Both ``public_debt_max_system`` and ``public_debt_max_zone`` directly cap
   the total upfront public debt incurred for each modeled year/stage (in
   constant real dollars matching ``tech_investment_cost.csv``, with no
   automatic stage-length scaling).
3. Project WACC still enters ``inv_factor`` in the NPV objective while
   leaving upfront ``public_debt_newtech`` unchanged.
4. ``general_parameters.base_year`` shifts the NPV discounting reference year
   ``y_min`` uniformly across ``inv_factor``, ``trans_inv_factor``,
   ``fix_factor``, and ``var_factor`` without altering upfront public-debt
   accounting or (under uniform discount rates) the optimal physical solution.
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

try:
    import pyoptinterface as poi
    from prepshot.load_data import compute_cost_factors, extract_config_data
    from prepshot.model import create_model
    from prepshot.set_up import initialize_environment
    from prepshot.solver import solve_model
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


def _build_finance_model(
    tmp_dir: Path,
    *,
    years: list,
    demand_by_zy: dict,
    tic: float = 2_000_000.0,
    lifetime_yr: int = 40,
    public_debt_ratio: float = 0.5,
    private_debt_ratio: float = 0.2,
    cost_public: float = 0.05,
    cost_private_debt: float = 0.07,
    cost_private_equity: float = 0.12,
    discount_rate: float = 0.07,
    system_caps: dict = None,
    zone_caps: dict = None,
    base_year: int = None,
):
    """Build a minimal multi-stage CEM scenario with only Coal buildable."""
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

    zones = list(params['zone'])
    techs = list(params['technologies']['tech'])
    hours = [1]
    months = [1]

    params['year'] = list(years)
    params['month'] = months
    params['hour'] = hours
    params['dt'] = 1
    params['weight'] = 1.0 / 8760.0
    params['carbon_emission_limit'] = None
    params['existing_fleet'] = {}
    params['existing_lines'] = {}
    params['max_gen_profile'] = {}
    params['min_gen_profile'] = {}

    # Zero out transmission expansion so zones cannot borrow capacity across lines.
    params['transmission_candidates'] = pd.DataFrame(
        columns=['zone1', 'zone2', 'year', 'capacity_min', 'capacity_max']
    )

    # Allow only Coal expansion across modeled years.
    cand_rows = [
        {'zone': z, 'tech': 'Coal', 'year': y,
         'capacity_min': 0.0, 'capacity_max': np.inf}
        for z in zones for y in years
    ]
    params['expansion_candidates'] = pd.DataFrame(cand_rows)

    params['discount_factor'] = {
        (z, y): discount_rate for z in zones for y in years
    }
    params['lifetime'] = {
        (te, y): lifetime_yr for te in techs for y in years
    }
    params['technology_investment_cost'] = {
        (te, y): tic for te in techs for y in years
    }
    params['technology_fixed_OM_cost'] = {
        (te, y): 0.0 for te in techs for y in years
    }
    params['technology_variable_OM_cost'] = {
        (te, y): 10.0 for te in techs for y in years
    }
    params['fuel_price'] = {
        (te, y): 0.0 for te in techs for y in years
    }
    params['emission_factor'] = {
        (te, y): 0.0 for te in techs for y in years
    }
    params['carbon_tax'] = {(z, y): 0.0 for z in zones for y in years}
    params['carbon_offset_price'] = {(z, y): 0.0 for z in zones for y in years}
    params['carbon_offset_limit'] = {(z, y): 0.0 for z in zones for y in years}
    params['technology_capacity_max'] = {
        (z, te, y): np.inf for z in zones for te in techs for y in years
    }
    params['technology_capacity_min'] = {
        (z, te, y): 0.0 for z in zones for te in techs for y in years
    }
    params['demand'] = {
        (z, y, 1, 1): float(demand_by_zy.get((z, y), 0.0))
        for z in zones for y in years
    }

    # Finance parameters.
    params['public_debt_ratio'] = {te: public_debt_ratio for te in techs}
    params['private_debt_ratio'] = {te: private_debt_ratio for te in techs}
    params['cost_of_public_debt'] = {
        (te, z): cost_public for te in techs for z in zones
    }
    params['cost_of_private_debt'] = {
        (te, z): cost_private_debt for te in techs for z in zones
    }
    params['cost_of_private_equity'] = {
        (te, z): cost_private_equity for te in techs for z in zones
    }
    params['public_debt_max_system'] = dict(system_caps or {})
    params['public_debt_max_zone'] = dict(zone_caps or {})

    # Recompute cost factors and sparse active sets for the synthetic years.
    params['base_year'] = base_year
    compute_cost_factors(params)
    for k in (
        'active_zt', 'tech_zones', 'zone_techs', 'active_zt_storage',
        'active_lines', 'out_neighbours', 'in_neighbours',
    ):
        params.pop(k, None)

    m = create_model(params)
    return m, params


@unittest.skipUnless(
    SOLVER_AVAILABLE, "pyoptinterface / HiGHS not available in this env"
)
class TestFinancePublicDebt(unittest.TestCase):
    """Upfront public-debt accounting and non-uniform stage-length caps."""

    def test_upfront_principal_not_truncated_or_discounted_at_final_year(self):
        """Final-year build counts 100 % upfront public debt, not ivf-truncated."""
        # Non-uniform / multi-year gap: 2020 -> 2030 (delta_y: 2020=10, 2030=1).
        # 100 MW Coal in 2030 has upfront public debt = 100 * 2e6 * 0.5 = 1e8,
        # whereas ivf in 2030 is ~0.045 (only 1 year inside horizon, 10 yr disc).
        with tempfile.TemporaryDirectory() as tmp:
            # Demand only in 2030; block 2020 build with cap=0 so build MUST occur in 2030.
            demand = {('BA1', 2020): 0.0, ('BA1', 2030): 100.0}

            m_ok, p_ok = _build_finance_model(
                Path(tmp) / 'ok',
                years=[2020, 2030],
                demand_by_zy=demand,
                zone_caps={('BA1', 2020): 0.0, ('BA1', 2030): 100e6},
            )
            self.assertTrue(_solve_status(m_ok, p_ok))
            debt = float(m_ok.get_value(
                m_ok.public_debt_newtech[2030, 'BA1', 'Coal']
            ))
            self.assertAlmostEqual(debt, 100e6, delta=1e2)

            # Just below 100e6 -> infeasible (old ivf formula gave ~4.5e6 and
            # would wrongly accept a 99e6 cap).
            m_bad, p_bad = _build_finance_model(
                Path(tmp) / 'bad',
                years=[2020, 2030],
                demand_by_zy=demand,
                zone_caps={('BA1', 2020): 0.0, ('BA1', 2030): 99e6},
            )
            self.assertFalse(_solve_status(m_bad, p_bad))

    def test_zone_caps_apply_direct_stage_total_budgets(self):
        """Zone caps directly constrain total upfront debt per modeled year."""
        # Non-uniform years [2020, 2022, 2025, 2030]; upfront debt = 1e6 USD/MW.
        # User supplies each modeled stage's total budget directly (no delta_y
        # multiplication/division):
        #   2020: 100e6 -> 100 MW (cum 100 MW)
        #   2022: 150e6 -> 150 MW (cum 250 MW)
        #   2025: 250e6 -> 250 MW (cum 500 MW)
        #   2030:  50e6 ->  50 MW (cum 550 MW)
        years = [2020, 2022, 2025, 2030]
        zone_caps = {
            ('BA1', 2020): 100e6,
            ('BA1', 2022): 150e6,
            ('BA1', 2025): 250e6,
            ('BA1', 2030): 50e6,
        }
        base_demand = {
            ('BA1', 2020): 100.0,
            ('BA1', 2022): 250.0,
            ('BA1', 2025): 500.0,
            ('BA1', 2030): 550.0,
        }
        with tempfile.TemporaryDirectory() as tmp:
            m_ok, p_ok = _build_finance_model(
                Path(tmp) / 'exact',
                years=years,
                demand_by_zy=base_demand,
                zone_caps=zone_caps,
            )
            self.assertTrue(_solve_status(m_ok, p_ok))
            for y, expected_mw in [(2020, 100.0), (2022, 150.0),
                                   (2025, 250.0), (2030, 50.0)]:
                debt = float(m_ok.get_value(
                    m_ok.public_debt_newtech[y, 'BA1', 'Coal']
                ))
                self.assertAlmostEqual(debt, expected_mw * 1e6, delta=1e2)

            # Exceeding 2022 stage budget (150e6 -> 150 MW) -> infeasible.
            d_2022 = {**base_demand, ('BA1', 2022): 255.0}
            m_2022, p_2022 = _build_finance_model(
                Path(tmp) / 'over_2022',
                years=years,
                demand_by_zy=d_2022,
                zone_caps=zone_caps,
            )
            self.assertFalse(_solve_status(m_2022, p_2022))

            # Exceeding 2025 stage budget (250e6 -> 250 MW) -> infeasible.
            d_2025 = {**base_demand, ('BA1', 2025): 505.0}
            m_2025, p_2025 = _build_finance_model(
                Path(tmp) / 'over_2025',
                years=years,
                demand_by_zy=d_2025,
                zone_caps=zone_caps,
            )
            self.assertFalse(_solve_status(m_2025, p_2025))

    def test_system_caps_apply_direct_stage_total_budgets(self):
        """System-wide cap directly constrains total stage debt across zones."""
        # years = [2020, 2023, 2028]; system stage budget in 2023 = 300e6 USD
        # (= 300 MW across BA1 + BA2 + BA3, no delta_y scaling).
        years = [2020, 2023, 2028]
        sys_caps = {2020: 0.0, 2023: 300e6, 2028: 0.0}
        with tempfile.TemporaryDirectory() as tmp:
            demand_ok = {
                (z, 2023): 100.0 for z in ('BA1', 'BA2', 'BA3')
            }
            m_ok, p_ok = _build_finance_model(
                Path(tmp) / 'sys_ok',
                years=years,
                demand_by_zy=demand_ok,
                system_caps=sys_caps,
            )
            self.assertTrue(_solve_status(m_ok, p_ok))
            total_debt = sum(
                float(m_ok.get_value(m_ok.public_debt_newtech[2023, z, 'Coal']))
                for z in ('BA1', 'BA2', 'BA3')
            )
            self.assertAlmostEqual(total_debt, 300e6, delta=1e2)

            demand_bad = {
                (z, 2023): 105.0 for z in ('BA1', 'BA2', 'BA3')
            }
            m_bad, p_bad = _build_finance_model(
                Path(tmp) / 'sys_bad',
                years=years,
                demand_by_zy=demand_bad,
                system_caps=sys_caps,
            )
            self.assertFalse(_solve_status(m_bad, p_bad))

    def test_base_year_scales_npv_uniformly_without_changing_upfront_debt(self):
        """Setting base_year=2025 on [2030, 2040, 2050] scales NPV by (1+d)^-5."""
        d = 0.07
        years = [2030, 2040, 2050]
        demand = {
            ('BA1', 2030): 100.0,
            ('BA1', 2040): 180.0,
            ('BA1', 2050): 250.0,
        }
        zone_caps = {
            ('BA1', 2030): 120e6,
            ('BA1', 2040): 100e6,
            ('BA1', 2050): 100e6,
        }
        with tempfile.TemporaryDirectory() as tmp:
            m_default, p_default = _build_finance_model(
                Path(tmp) / 'default',
                years=years,
                demand_by_zy=demand,
                discount_rate=d,
                zone_caps=zone_caps,
                base_year=None,
            )
            self.assertTrue(_solve_status(m_default, p_default))

            m_base, p_base = _build_finance_model(
                Path(tmp) / 'base_2025',
                years=years,
                demand_by_zy=demand,
                discount_rate=d,
                zone_caps=zone_caps,
                base_year=2025,
            )
            self.assertTrue(_solve_status(m_base, p_base))

            scale = (1.0 + d) ** (-5)
            for y in years:
                for z in p_default['zone']:
                    self.assertAlmostEqual(
                        p_base['var_factor'][y, z],
                        p_default['var_factor'][y, z] * scale,
                        places=10,
                    )
                    self.assertAlmostEqual(
                        p_base['fix_factor'][y, z],
                        p_default['fix_factor'][y, z] * scale,
                        places=10,
                    )
                    self.assertAlmostEqual(
                        p_base['trans_inv_factor'][y, z],
                        p_default['trans_inv_factor'][y, z] * scale,
                        places=10,
                    )
                    self.assertAlmostEqual(
                        p_base['inv_factor']['Coal', y, z],
                        p_default['inv_factor']['Coal', y, z] * scale,
                        places=10,
                    )

            # Under uniform discount rate, physical buildouts and upfront debt
            # are unchanged while the NPV objective scales by exact (1+d)^-5.
            obj_default = float(m_default.get_value(m_default.cost))
            obj_base = float(m_base.get_value(m_base.cost))
            self.assertAlmostEqual(
                obj_base, obj_default * scale, delta=obj_default * 1e-6
            )
            for y in years:
                self.assertAlmostEqual(
                    float(m_base.get_value(m_base.cap_newtech[y, 'BA1', 'Coal'])),
                    float(m_default.get_value(m_default.cap_newtech[y, 'BA1', 'Coal'])),
                    places=5,
                )
                self.assertAlmostEqual(
                    float(m_base.get_value(m_base.public_debt_newtech[y, 'BA1', 'Coal'])),
                    float(m_default.get_value(m_default.public_debt_newtech[y, 'BA1', 'Coal'])),
                    delta=1e2,
                )

    def test_base_year_initialize_environment_and_validation(self):
        """End-to-end config.json loading and invalid base_year rejection."""
        with tempfile.TemporaryDirectory() as tmp:
            sc = Path(tmp) / 'sc'
            shutil.copytree(
                THREE_ZONE_DIR, sc,
                ignore=shutil.ignore_patterns('output', 'log'),
            )
            cfg_path = sc / 'config.json'
            cfg_base = json.loads(cfg_path.read_text(encoding='utf-8'))

            # Invalid base_year values rejected in extract_config_data.
            for bad in (True, False, 2015.5, "2015", 0, -2015):
                bad_cfg = json.loads(json.dumps(cfg_base))
                bad_cfg['general_parameters']['base_year'] = bad
                with self.assertRaises(ValueError):
                    extract_config_data(bad_cfg)

            # Default (no base_year) -> base_year is None.
            argv_before = sys.argv
            cwd_before = os.getcwd()
            sys.argv = [argv_before[0]]
            os.chdir(sc)
            try:
                p_none = initialize_environment({
                    'filepath': str(sc),
                    'config_filename': str(cfg_path),
                    'params_filename': str(sc / 'params.json'),
                })
                self.assertIsNone(p_none['base_year'])

                # base_year = 2015 (< min modeled year 2020) propagates through
                # initialize_environment -> process_data -> compute_cost_factors.
                cfg_2015 = json.loads(json.dumps(cfg_base))
                cfg_2015['general_parameters']['base_year'] = 2015
                cfg_path.write_text(json.dumps(cfg_2015), encoding='utf-8')
                p_2015 = initialize_environment({
                    'filepath': str(sc),
                    'config_filename': str(cfg_path),
                    'params_filename': str(sc / 'params.json'),
                })
                self.assertEqual(p_2015['base_year'], 2015)
                y0 = min(p_2015['year'])
                z0 = p_2015['zone'][0]
                r0 = p_2015['discount_factor'][z0, y0]
                expected_scale = (1.0 + r0) ** (-(y0 - 2015))
                self.assertAlmostEqual(
                    p_2015['var_factor'][y0, z0],
                    p_none['var_factor'][y0, z0] * expected_scale,
                    places=10,
                )

                # base_year > first modeled year raises ValueError.
                cfg_future = json.loads(json.dumps(cfg_base))
                cfg_future['general_parameters']['base_year'] = y0 + 1
                cfg_path.write_text(json.dumps(cfg_future), encoding='utf-8')
                with self.assertRaises(ValueError):
                    initialize_environment({
                        'filepath': str(sc),
                        'config_filename': str(cfg_path),
                        'params_filename': str(sc / 'params.json'),
                    })
            finally:
                sys.argv = argv_before
                os.chdir(cwd_before)

    def test_wacc_affects_npv_objective_without_distorting_public_debt(self):
        """Higher WACC raises NPV investment cost but leaves upfront debt fixed."""
        demand = {('BA1', 2020): 100.0, ('BA1', 2025): 100.0}
        with tempfile.TemporaryDirectory() as tmp:
            m_low, p_low = _build_finance_model(
                Path(tmp) / 'low_wacc',
                years=[2020, 2025],
                demand_by_zy=demand,
                cost_public=0.05,
                cost_private_debt=0.05,
                cost_private_equity=0.05,
            )
            self.assertTrue(_solve_status(m_low, p_low))

            m_high, p_high = _build_finance_model(
                Path(tmp) / 'high_wacc',
                years=[2020, 2025],
                demand_by_zy=demand,
                cost_public=0.05,
                cost_private_debt=0.10,
                cost_private_equity=0.25,
            )
            self.assertTrue(_solve_status(m_high, p_high))

            # NPV objective cost rises under higher WACC...
            cost_low = float(m_low.get_value(
                m_low.cost_newtech_breakdown[2020, 'BA1', 'Coal']
            ))
            cost_high = float(m_high.get_value(
                m_high.cost_newtech_breakdown[2020, 'BA1', 'Coal']
            ))
            self.assertGreater(cost_high, cost_low)

            # ...while upfront public-debt principal stays identical (100e6).
            debt_low = float(m_low.get_value(
                m_low.public_debt_newtech[2020, 'BA1', 'Coal']
            ))
            debt_high = float(m_high.get_value(
                m_high.public_debt_newtech[2020, 'BA1', 'Coal']
            ))
            self.assertAlmostEqual(debt_low, 100e6, delta=1e2)
            self.assertAlmostEqual(debt_high, 100e6, delta=1e2)


if __name__ == '__main__':
    unittest.main()

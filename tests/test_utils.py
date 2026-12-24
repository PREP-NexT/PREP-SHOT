"""This module contains tests for the utils module.
"""

import unittest

import numpy as np
import pandas as pd

from prepshot.utils import calc_cost_factor
from prepshot.utils import calc_inv_cost_factor
from prepshot.utils import calc_period_lengths
from prepshot.utils import check_positive
from prepshot.utils import interpolate_z_by_q_or_s
from prepshot.utils import cartesian_product

class TestUtils(unittest.TestCase):
    """Tests for the utils module.
    """

    def test_calc_cost_factor(self):
        """Test the prepshot.utils.calc_cost_factor function.
        """
        self.assertAlmostEqual(
            calc_cost_factor(0.05, 2025, 2020, 2030),
            3.561871, places=6
        )
        with self.assertRaises(ValueError):
            calc_cost_factor(0.05, 2025, 2020, 2024)
        with self.assertRaises(ValueError):
            calc_cost_factor(0.05, 2025, 2026, 2025)
        with self.assertRaises(ValueError):
            calc_cost_factor(0.05, 2025, 2026, 2030)
        with self.assertRaises(ValueError):
            calc_cost_factor(-0.05, 2025, 2020, 2030)

    def test_calc_inv_cost_factor(self):
        """Test the prepshot.utils.calc_inv_cost_factor function.
        """
        self.assertAlmostEqual(
            calc_inv_cost_factor(20, 0.05, 2025, 0.05, 2020, 2050),
            0.822702, places=6
        )
        self.assertAlmostEqual(
            calc_inv_cost_factor(100, 0.05, 2025, 0.05, 2020, 2050),
            0.595856, places=6
        )
        # Alignment invariant with calc_cost_factor: for any active horizon
        # H = min(dep_period, year_max - year_built + 1), inv_factor must
        # equal CRF(i, L) * calc_cost_factor(r, year_built, year_min,
        # year_built + H) so investment annuities and OPEX share the exact
        # same per-year discount weights (and single-year CEM equals CRF).
        for dep, i, r, yb, ymin, ymax in [
            (20, 0.07, 0.07, 2020, 2020, 2020),  # single-year overnight CEM
            (40, 0.10, 0.07, 2030, 2020, 2030),  # final-year truncated, i != r
            (20, 0.08, 0.05, 2025, 2020, 2050),  # full lifetime, i != r
            (70, 0.04, 0.07, 2030, 2030, 2050),  # multi-decade truncated
        ]:
            crf = i / (1 - (1 + i) ** (-dep))
            h = min(dep, ymax - yb + 1)
            expected = crf * calc_cost_factor(r, yb, ymin, yb + h)
            self.assertAlmostEqual(
                calc_inv_cost_factor(dep, i, yb, r, ymin, ymax),
                expected,
                places=12,
            )
        with self.assertRaises(ValueError):
            calc_inv_cost_factor(20, 0.05, 2025, 0.0, 2020, 2050)
        with self.assertRaises(ValueError):
            calc_inv_cost_factor(20, 0.05, 2025, -0.05, 2020, 2050)

    def test_calc_period_lengths(self):
        """Test per-year stage lengths for uniform and non-uniform grids."""
        self.assertEqual(calc_period_lengths([]), {})
        self.assertEqual(calc_period_lengths([2030]), {2030: 1})
        self.assertEqual(
            calc_period_lengths([2020, 2021, 2022]),
            {2020: 1, 2021: 1, 2022: 1},
        )
        self.assertEqual(
            calc_period_lengths([2040, 2020, 2025, 2022, 2030]),
            {2020: 2, 2022: 3, 2025: 5, 2030: 10, 2040: 1},
        )

    def test_check_positive(self):
        """Test the prepshot.utils.check_positive function. 
        """
        with self.assertRaises(ValueError):
            check_positive(-0.01)
        with self.assertRaises(ValueError):
            check_positive(0)

    def test_interpolate_z_by_q_or_s(self):
        """Test the prepshot.utils.interpolate_z_by_q_or_s function.
        """
        name = '001'
        qs_val = 100
        qs_arr = [0, 200, 250]
        qs_beyond_val = 400
        qs_beyoud_arr = [-50, 200, 400]
        zq = pd.DataFrame({
            'tech' : [name] * 3,
            'discharge' : [0, 200, 300],
            'tailrace_level' : [0, 100, 200]
        })
        zs = pd.DataFrame({
            'tech' : [name] * 3,
            'volume' : [0, 200, 300],
            'forebay_level' : [0, 100, 200]
        })
        self.assertAlmostEqual(
            interpolate_z_by_q_or_s(name, qs_val, zq),
            50
        )
        self.assertAlmostEqual(
            interpolate_z_by_q_or_s(name, qs_val, zs),
            50
        )
        np.testing.assert_allclose(
            interpolate_z_by_q_or_s(name, qs_arr, zq),
            np.array([0, 100, 150])
        )
        np.testing.assert_allclose(
            interpolate_z_by_q_or_s(name, qs_arr, zs),
            np.array([0, 100, 150])
        )
        self.assertAlmostEqual(
            interpolate_z_by_q_or_s(name, qs_beyond_val, zq),
            300
        )
        self.assertAlmostEqual(
            interpolate_z_by_q_or_s(name, qs_beyond_val, zs),
            300
        )
        np.testing.assert_allclose(
            interpolate_z_by_q_or_s(name, qs_beyoud_arr, zq),
            np.array([-25, 100, 300])
        )
        np.testing.assert_allclose(
            interpolate_z_by_q_or_s(name, qs_beyoud_arr, zs),
            np.array([-25, 100, 300])
        )
 
    def test_cartestian(self):
        """Test the prepshot.utils.cartestian function.
        """
        self.assertListEqual(
            cartesian_product([1, 2], [3, 4]),
            [(1, 3), (1, 4), (2, 3), (2, 4)]
        )
        self.assertListEqual(
            cartesian_product([1], [3, 4]),
            [(1, 3), (1, 4)]
        )
        self.assertListEqual(
            cartesian_product([1, 2]),
            [(1,), (2,)]
        )

if __name__ == '__main__':
    unittest.main()

"""Unit, contract, and end-to-end tests for pluggable solver backends.

Covers:
1. Backend routing (``auto`` / ``poi`` / ``matrix``), programmatic driver
   registration, and ``importlib.metadata.entry_points`` plugin discovery
   (``group="prepshot.solvers"``).
2. Cross-backend LP & MILP contract equivalence (primal, objective, dual sign &
   magnitude) across ``poi(highs)``, ``matrix(highs_matrix)``, and ``matrix(scipy)``.
3. Post-build mutations required by PREP-SHOT (``set_normalized_coefficient`` for
   waterhead iteration, ``set_variable_attribute`` for PCM locking).
4. Capability guards (LP-only matrix drivers reject MILP cleanly upfront).
5. Mocked unit tests for ``CuOptDriver`` (run in CPU CI without GPU).
6. End-to-end PREP-SHOT solves on ``pjm5`` (DC-OPF + LMPs) and ``three_zone``
   (hydropower waterhead iteration + integer unit commitment).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

try:
    import pyoptinterface as poi
    from prepshot.backends import (
        MatrixModel,
        MatrixSolverFactory,
        SolveResult,
        TerminationStatus,
        get_driver,
        register_driver,
        resolve_backend,
    )
    from prepshot.backends.drivers import (
        ENTRY_POINT_GROUP,
        _DRIVER_FACTORIES,
        refresh_entry_points,
    )
    from prepshot.model import create_model
    from prepshot.output_data import extract_results_non_hydro
    from prepshot.pcm import (
        _build_window_params,
        _extract_window_dispatch,
        _lock_no_expansion,
        _override_existing_fleet,
        load_fixed_capacity,
    )
    from prepshot.set_up import initialize_environment
    from prepshot.solver import get_solver, set_solver_parameters, solve_model

    POI_AVAILABLE = True
except ImportError:
    POI_AVAILABLE = False

try:
    import highspy  # noqa: F401

    HIGHSPY_AVAILABLE = True
except ImportError:
    HIGHSPY_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
PJM5_DIR = REPO_ROOT / "examples" / "pjm5"
THREE_ZONE_DIR = REPO_ROOT / "examples" / "three_zone"


def _build_contract_lp(model, *, active_geq: bool = False, maximize: bool = False):
    """Build a small LP exercising ==, <=, >=, constants, duplicates, and offset."""
    model.set_model_attribute(poi.ModelAttribute.Silent, True)
    x0 = model.add_variable(lb=0.0, name="x0")
    x1 = model.add_variable(lb=0.0, name="x1")
    x2 = model.add_variable(lb=0.0, name="x2")

    # row 0: 5 - x0 - x1 == 0  (PREP-SHOT power-balance sign convention)
    c0 = model.add_linear_constraint(5.0 - x0 - x1, poi.Eq, 0.0)
    # row 1: x1 <= 3.0 (with duplicate term merged via ExprBuilder)
    c1 = model.add_linear_constraint(
        poi.ExprBuilder(2.0 * x1 - x1), poi.Leq, 3.0
    )
    # row 2: x0 + x2 >= rhs
    rhs2 = 2.5 if active_geq else 2.0
    c2 = model.add_linear_constraint(x0 + x2, poi.Geq, rhs2)

    if maximize:
        # max -30 x0 - 10 x1 - 100 x2 - 5  (exact negation of min problem)
        model.set_objective(
            -30.0 * x0 - 10.0 * x1 - 100.0 * x2 - 5.0,
            poi.ObjectiveSense.Maximize,
        )
    else:
        model.set_objective(
            30.0 * x0 + 10.0 * x1 + 100.0 * x2 + 5.0,
            poi.ObjectiveSense.Minimize,
        )
    return (x0, x1, x2), (c0, c1, c2)


@unittest.skipUnless(POI_AVAILABLE, "pyoptinterface not available")
class TestBackendRoutingAndRegistry(unittest.TestCase):
    """Tests for backend resolution, factory creation, and plugin discovery."""

    def test_resolve_backend_auto_poi_matrix(self):
        self.assertEqual(resolve_backend({"solver": "highs"}), "poi")
        self.assertEqual(resolve_backend({"solver": "gurobi"}), "poi")
        self.assertEqual(resolve_backend({"solver": "copt"}), "poi")
        self.assertEqual(resolve_backend({"solver": "mosek"}), "poi")
        self.assertEqual(resolve_backend({"solver": "cuopt"}), "matrix")
        self.assertEqual(resolve_backend({"solver": "scipy"}), "matrix")
        self.assertEqual(resolve_backend({"solver": "highs_matrix"}), "matrix")
        self.assertEqual(
            resolve_backend({"solver": "highs", "backend": "matrix"}), "matrix"
        )
        self.assertEqual(
            resolve_backend({"solver": "highs", "backend": "poi"}), "poi"
        )

    def test_resolve_backend_errors(self):
        with self.assertRaises(ValueError):
            resolve_backend({"solver": "unknown_solver"})
        with self.assertRaises(ValueError):
            resolve_backend({"solver": "highs", "backend": "bogus"})

    def test_get_solver_returns_matrix_factory_and_forwards_options(self):
        params = {
            "solver": {
                "solver": "scipy",
                "backend": "matrix",
                "solver_path": "/ignored/path",
                "tol": 1e-8,
            }
        }
        factory = get_solver(params)
        self.assertIsInstance(factory, MatrixSolverFactory)
        model = factory.Model()
        self.assertIsInstance(model, MatrixModel)
        model.params = params
        set_solver_parameters(model)
        # Meta keys must NOT be forwarded to raw solver options.
        self.assertEqual(model._options, {"tol": 1e-8})

    def test_custom_driver_registration(self):
        class DummyDriver:
            name = "dummy_test_solver"
            capabilities = frozenset({"lp", "duals"})

            def solve(self, problem, options, *, silent=False, warm_start=None):
                return SolveResult(
                    status=TerminationStatus.OPTIMAL,
                    x=np.zeros(problem.n),
                    y=np.zeros(problem.m),
                    objective=problem.obj_offset,
                )

        register_driver("dummy_test_solver", lambda _path=None: DummyDriver())
        self.addCleanup(_DRIVER_FACTORIES.pop, "dummy_test_solver", None)
        self.assertEqual(
            resolve_backend({"solver": "dummy_test_solver"}), "matrix"
        )
        drv = get_driver("dummy_test_solver")
        self.assertEqual(drv.name, "dummy_test_solver")

    def test_entry_point_plugin_discovery(self):
        """Installed ``prepshot.solvers`` entry points are lazily discovered."""
        recorded_paths = []

        class PluginDriver:
            name = "mock_ep_solver"
            capabilities = frozenset({"lp", "duals"})

            def __init__(self, solver_path=None):
                recorded_paths.append(solver_path)

            def solve(self, problem, options, *, silent=False, warm_start=None):
                return SolveResult(
                    status=TerminationStatus.OPTIMAL,
                    x=np.zeros(problem.n),
                    y=np.zeros(problem.m),
                    objective=problem.obj_offset,
                )

        class FakeEntryPoint:
            name = "mock_ep_solver"

            def load(self):
                return lambda solver_path=None: PluginDriver(solver_path)

        def _fake_entry_points(*, group=None):
            if group == ENTRY_POINT_GROUP:
                return [FakeEntryPoint()]
            return []

        self.addCleanup(_DRIVER_FACTORIES.pop, "mock_ep_solver", None)
        self.addCleanup(refresh_entry_points)
        with mock.patch(
            "prepshot.backends.drivers.importlib_metadata.entry_points",
            side_effect=_fake_entry_points,
        ):
            refresh_entry_points()
            self.assertEqual(
                resolve_backend({"solver": "mock_ep_solver"}), "matrix"
            )
            factory = get_solver({
                "solver": {
                    "solver": "mock_ep_solver",
                    "solver_path": "/opt/custom/libsolver.so",
                }
            })
            model = factory.Model()
            self.assertEqual(recorded_paths, ["/opt/custom/libsolver.so"])
            x = model.add_variable(lb=0.0)
            model.add_linear_constraint(x, poi.Geq, 0.0)
            model.set_objective(x + 3.5)
            model.optimize()
            self.assertAlmostEqual(
                model.get_model_attribute(poi.ModelAttribute.ObjectiveValue),
                3.5,
            )


@unittest.skipUnless(POI_AVAILABLE, "pyoptinterface not available")
class TestMatrixModelContract(unittest.TestCase):
    """Cross-backend contract tests verifying exact primal, obj, and dual signs."""

    def _matrix_backends(self):
        names = ["scipy"]
        if HIGHSPY_AVAILABLE:
            names.append("highs_matrix")
        return names

    def test_lp_primal_obj_and_dual_signs_match_poi(self):
        poi_solver = get_solver({"solver": {"solver": "highs"}})
        for active_geq in (False, True):
            for maximize in (False, True):
                m_ref = poi_solver.Model()
                v_ref, c_ref = _build_contract_lp(
                    m_ref, active_geq=active_geq, maximize=maximize
                )
                m_ref.optimize()
                x_ref = np.array([m_ref.get_value(v) for v in v_ref])
                y_ref = np.array([m_ref.get_constraint_dual(c) for c in c_ref])
                obj_ref = float(
                    m_ref.get_model_attribute(poi.ModelAttribute.ObjectiveValue)
                )

                for drv_name in self._matrix_backends():
                    m_mat = MatrixModel(drv_name)
                    v_mat, c_mat = _build_contract_lp(
                        m_mat, active_geq=active_geq, maximize=maximize
                    )
                    m_mat.optimize()
                    self.assertEqual(
                        m_mat.get_model_attribute(
                            poi.ModelAttribute.TerminationStatus
                        ),
                        poi.TerminationStatusCode.OPTIMAL,
                    )
                    x_mat = np.array([m_mat.get_value(v) for v in v_mat])
                    y_mat = np.array(
                        [m_mat.get_constraint_dual(c) for c in c_mat]
                    )
                    obj_mat = float(
                        m_mat.get_model_attribute(
                            poi.ModelAttribute.ObjectiveValue
                        )
                    )
                    np.testing.assert_allclose(
                        x_mat, x_ref, atol=1e-6,
                        err_msg=f"{drv_name} active_geq={active_geq} max={maximize}",
                    )
                    self.assertAlmostEqual(obj_mat, obj_ref, places=6)
                    if active_geq:
                        np.testing.assert_allclose(
                            y_mat, y_ref, atol=1e-6,
                            err_msg=f"{drv_name} dual mismatch (max={maximize})",
                        )
                    self.assertAlmostEqual(
                        m_mat.get_constraint_attribute(
                            c_mat[0], poi.ConstraintAttribute.Dual
                        ),
                        y_mat[0],
                        places=7,
                    )
                    self.assertAlmostEqual(
                        m_mat.get_constraint_raw_attribute_double(c_mat[0], "Pi"),
                        y_mat[0],
                        places=7,
                    )

    def test_ranged_constraint_and_expr_get_value(self):
        for drv_name in self._matrix_backends():
            m = MatrixModel(drv_name)
            m.set_model_attribute(poi.ModelAttribute.Silent, True)
            xs = m.add_variables(["a", "b"], lb=0.0)
            # Raw uncanonicalized ScalarAffineFunction with duplicate var
            c_range = m.add_linear_constraint(
                2.0 * xs["a"] - xs["a"] + xs["b"], (4.0, 10.0)
            )
            m.set_objective(3.0 * xs["a"] + 5.0 * xs["b"] + 2.0)
            m.optimize()
            self.assertAlmostEqual(m.get_value(xs["a"]), 4.0, places=6)
            self.assertAlmostEqual(m.get_value(xs["b"]), 0.0, places=6)
            eb = poi.ExprBuilder(3.0 * xs["a"] + 5.0 * xs["b"] + 2.0)
            self.assertAlmostEqual(m.get_value(eb), 14.0, places=6)
            self.assertAlmostEqual(m.get_value(7.5), 7.5, places=6)
            # Lower bound (4.0) active -> positive dual (+3.0)
            self.assertAlmostEqual(m.get_constraint_dual(c_range), 3.0, places=6)

    def test_set_normalized_coefficient_and_variable_bounds(self):
        for drv_name in self._matrix_backends():
            m = MatrixModel(drv_name)
            m.set_model_attribute(poi.ModelAttribute.Silent, True)
            q = m.add_variable(lb=0.0, ub=100.0)
            p = m.add_variable(lb=0.0, ub=100.0)
            # Initial: p - 2*q == 0, p >= 10 -> q = 5
            con = m.add_linear_constraint(p - 2.0 * q, poi.Eq, 0.0)
            m.add_linear_constraint(p, poi.Geq, 10.0)
            m.set_objective(q)
            m.optimize()
            self.assertAlmostEqual(m.get_value(q), 5.0, places=6)

            # Mutate coefficient like head_iteration.py: p - 4*q == 0 -> q = 2.5
            m.set_normalized_coefficient(con, q, -4.0)
            m.optimize()
            self.assertAlmostEqual(m.get_value(q), 2.5, places=6)

            # Add a brand new constraint AFTER set_normalized_coefficient to
            # verify overrides survive a full CSR rebuild.
            z = m.add_variable(lb=0.0, ub=10.0)
            m.add_linear_constraint(z, poi.Eq, 1.0)
            m.optimize()
            self.assertAlmostEqual(m.get_value(q), 2.5, places=6)
            self.assertAlmostEqual(m.get_value(z), 1.0, places=6)

            # Mutate upper bound like pcm._lock_no_expansion
            m.set_variable_attribute(q, poi.VariableAttribute.UpperBound, 2.0)
            m.optimize()
            self.assertEqual(
                m.get_model_attribute(poi.ModelAttribute.TerminationStatus),
                poi.TerminationStatusCode.INFEASIBLE,
            )

    def test_milp_and_capability_guard(self):
        for drv_name in self._matrix_backends():
            m = MatrixModel(drv_name)
            m.set_model_attribute(poi.ModelAttribute.Silent, True)
            x0 = m.add_variable(lb=0.0, domain=poi.VariableDomain.Integer)
            x1 = m.add_variable(lb=0.0)
            b = m.add_variable(domain=poi.VariableDomain.Binary)
            c0 = m.add_linear_constraint(x0 + x1, poi.Eq, 5.5)
            m.add_linear_constraint(x1, poi.Leq, 3.0)
            m.add_linear_constraint(b, poi.Geq, 0.2)
            m.set_objective(30.0 * x0 + 10.0 * x1 + 5.0 * b)
            m.optimize()
            self.assertEqual(
                m.get_model_attribute(poi.ModelAttribute.TerminationStatus),
                poi.TerminationStatusCode.OPTIMAL,
            )
            self.assertAlmostEqual(m.get_value(x0), 3.0, places=5)
            self.assertAlmostEqual(m.get_value(x1), 2.5, places=5)
            self.assertAlmostEqual(m.get_value(b), 1.0, places=5)
            self.assertAlmostEqual(
                m.get_model_attribute(poi.ModelAttribute.ObjectiveValue),
                120.0,
                places=5,
            )
            with self.assertRaises(RuntimeError):
                m.get_constraint_dual(c0)

        # LP-only matrix drivers must reject MILP before calling solve()
        class LPOnlyDriver:
            name = "lp_only_mock"
            capabilities = frozenset({"lp", "duals"})

            def solve(self, problem, options, *, silent=False, warm_start=None):
                raise AssertionError("solve() must not be invoked for MILP")

        m_lp_only = MatrixModel(LPOnlyDriver())
        v = m_lp_only.add_variable(lb=0.0, domain=poi.VariableDomain.Integer)
        m_lp_only.add_linear_constraint(v, poi.Geq, 1.0)
        m_lp_only.set_objective(v)
        with self.assertRaises(ValueError) as ctx:
            m_lp_only.optimize()
        self.assertIn("lp_only_mock", str(ctx.exception))

    def test_warm_start_forwarded_across_repeated_solves(self):
        seen_warm_starts = []

        class WarmStartSpyDriver:
            name = "ws_spy"
            capabilities = frozenset({"lp", "duals", "warm_start"})

            def solve(self, problem, options, *, silent=False, warm_start=None):
                seen_warm_starts.append(warm_start)
                return SolveResult(
                    status=TerminationStatus.OPTIMAL,
                    x=np.array([1.5, 2.5], dtype=np.float64),
                    y=np.array([-10.0], dtype=np.float64),
                    objective=4.0,
                )

        m = MatrixModel(WarmStartSpyDriver())
        x0 = m.add_variable(lb=0.0)
        x1 = m.add_variable(lb=0.0)
        m.add_linear_constraint(x0 + x1, poi.Eq, 4.0)
        m.set_objective(x0 + x1)
        m.optimize()
        m.optimize()
        self.assertIsNone(seen_warm_starts[0])
        self.assertIsNotNone(seen_warm_starts[1])
        np.testing.assert_allclose(seen_warm_starts[1][0], [1.5, 2.5])
        np.testing.assert_allclose(seen_warm_starts[1][1], [-10.0])

    def test_quadratic_expression_rejected(self):
        m = MatrixModel("scipy")
        x = m.add_variable(lb=0.0)
        with self.assertRaises(ValueError):
            m.set_objective(poi.ExprBuilder(x * x))


@unittest.skipUnless(POI_AVAILABLE, "pyoptinterface not available")
class TestCuOptDriverUnitMocks(unittest.TestCase):
    """CPU-runnable unit tests for CuOptDriver using mocked cuopt modules."""

    def test_cuopt_driver_lp_and_milp_marshaling(self):
        recorded = {}

        class FakeDataModel:
            def __init__(self):
                self.calls = {}

            def set_csr_constraint_matrix(self, vals, idx, ptr):
                self.calls["csr"] = (vals.copy(), idx.copy(), ptr.copy())

            def set_constraint_lower_bounds(self, cl):
                self.calls["cl"] = cl.copy()

            def set_constraint_upper_bounds(self, cu):
                self.calls["cu"] = cu.copy()

            def set_objective_coefficients(self, c):
                self.calls["c"] = c.copy()

            def set_objective_offset(self, off):
                self.calls["offset"] = off

            def set_variable_lower_bounds(self, lb):
                self.calls["lb"] = lb.copy()

            def set_variable_upper_bounds(self, ub):
                self.calls["ub"] = ub.copy()

            def set_maximize(self, flag):
                self.calls["maximize"] = flag

            def set_variable_types(self, vtypes):
                self.calls["vtypes"] = vtypes.copy()

        class FakeSolverMethod:
            PDLP = 1
            Barrier = 3
            Concurrent = 0
            DualSimplex = 2

        class FakeSolverSettings:
            def __init__(self):
                self.params = {}
                self.opt_tol = None

            def set_parameter(self, k, v):
                self.params[k] = v

            def set_optimality_tolerance(self, tol):
                self.opt_tol = tol

        class FakeSolution:
            def __init__(self, is_mip):
                self._is_mip = is_mip

            def get_termination_reason(self):
                return "Optimal"

            def get_primal_solution(self):
                return np.array([2.5, 2.5, 0.0])

            def get_primal_objective(self):
                return 105.0

            def get_dual_solution(self):
                if self._is_mip:
                    raise AttributeError("not supported for milp")
                return np.array([-10.0, 0.0, 20.0])

        def fake_solve(dm, ss):
            recorded["dm"] = dm
            recorded["ss"] = ss
            return FakeSolution("vtypes" in dm.calls)

        fake_cuopt = types.ModuleType("cuopt")
        fake_lp = types.ModuleType("cuopt.linear_programming")
        fake_dm_mod = types.ModuleType("cuopt.linear_programming.data_model")
        fake_ss_mod = types.ModuleType("cuopt.linear_programming.solver_settings")
        fake_sv_mod = types.ModuleType("cuopt.linear_programming.solver")
        fake_dm_mod.DataModel = FakeDataModel
        fake_ss_mod.SolverSettings = FakeSolverSettings
        fake_ss_mod.SolverMethod = FakeSolverMethod
        fake_sv_mod.Solve = fake_solve
        fake_lp.data_model = fake_dm_mod
        fake_lp.solver_settings = fake_ss_mod
        fake_lp.solver = fake_sv_mod
        fake_cuopt.linear_programming = fake_lp

        modules = {
            "cuopt": fake_cuopt,
            "cuopt.linear_programming": fake_lp,
            "cuopt.linear_programming.data_model": fake_dm_mod,
            "cuopt.linear_programming.solver_settings": fake_ss_mod,
            "cuopt.linear_programming.solver": fake_sv_mod,
        }

        with mock.patch.dict(sys.modules, modules):
            # 1. LP call
            m = MatrixModel("cuopt")
            v, c = _build_contract_lp(m, active_geq=True)
            m.set_raw_parameter("method", "pdlp")
            m.set_raw_parameter("tol", 1e-7)
            m.set_raw_parameter("time_limit", 60.0)
            m.optimize()

            self.assertEqual(
                m.get_model_attribute(poi.ModelAttribute.TerminationStatus),
                poi.TerminationStatusCode.OPTIMAL,
            )
            self.assertEqual(recorded["ss"].params["method"], FakeSolverMethod.PDLP)
            self.assertEqual(recorded["ss"].opt_tol, 1e-7)
            self.assertEqual(recorded["ss"].params["time_limit"], 60.0)
            self.assertEqual(recorded["ss"].params["log_to_console"], False)
            self.assertEqual(recorded["dm"].calls["csr"][1].dtype, np.int32)
            self.assertEqual(recorded["dm"].calls["csr"][2].dtype, np.int32)
            self.assertAlmostEqual(m.get_constraint_dual(c[0]), -10.0)
            self.assertAlmostEqual(m.get_constraint_dual(c[2]), 20.0)

            # 2. MILP call -> variable types set, mip_rel_gap mapped, duals unavailable
            m_mip = MatrixModel("cuopt")
            m_mip.set_model_attribute(poi.ModelAttribute.Silent, True)
            m_mip.set_raw_parameter("mip_rel_gap", 1e-4)
            m_mip.set_raw_parameter("threads", 4)
            a = m_mip.add_variable(lb=0.0, domain=poi.VariableDomain.Integer)
            b = m_mip.add_variable(lb=0.0)
            d = m_mip.add_variable(lb=0.0)
            cm = m_mip.add_linear_constraint(a + b + d, poi.Eq, 5.0)
            m_mip.set_objective(a + b + d + 100.0)
            m_mip.optimize()
            self.assertEqual(list(recorded["dm"].calls["vtypes"]), ["I", "C", "C"])
            self.assertEqual(recorded["ss"].params["mip_relative_gap"], 1e-4)
            self.assertEqual(recorded["ss"].params["num_cpu_threads"], 4)
            self.assertAlmostEqual(
                m_mip.get_model_attribute(poi.ModelAttribute.ObjectiveValue),
                105.0,
            )
            with self.assertRaises(RuntimeError):
                m_mip.get_constraint_dual(cm)


@unittest.skipUnless(POI_AVAILABLE, "pyoptinterface not available")
class TestPrepShotEndToEndMatrixBackends(unittest.TestCase):
    """End-to-end PREP-SHOT runs comparing matrix backends against PoI HiGHS."""

    def _matrix_solver_cfgs(self):
        cfgs = [{"solver": "scipy"}]
        if HIGHSPY_AVAILABLE:
            cfgs.append({"solver": "highs", "backend": "matrix"})
        return cfgs

    def test_pjm5_dcopf_and_lmps_across_backends(self):
        """PJM 5-bus DC-OPF total cost, dispatch, and LMPs match MATPOWER."""
        import pandas as pd

        for solver_cfg in self._matrix_solver_cfgs():
            argv_before = sys.argv
            cwd_before = os.getcwd()
            sys.argv = [argv_before[0]]
            os.chdir(PJM5_DIR)
            try:
                full_params = initialize_environment({
                    "filepath": str(PJM5_DIR),
                    "config_filename": str(PJM5_DIR / "config.json"),
                    "params_filename": str(PJM5_DIR / "params.json"),
                })
                window_hours = list(full_params["hour"])
                win = _build_window_params(
                    full_params, 2020, window_hours,
                    state={"hydro_storage": {}, "battery_storage": {}},
                )
                win["solver"] = dict(solver_cfg)
                cap = load_fixed_capacity(
                    Path("input/capacity_pcm.csv"), 2020, PJM5_DIR
                )
                _override_existing_fleet(win, cap)

                m = create_model(win)
                self.assertIsInstance(m, MatrixModel)
                _lock_no_expansion(m)
                self.assertTrue(solve_model(m, win), f"{solver_cfg} failed")

                cost = float(m.get_value(m.cost))
                self.assertAlmostEqual(cost, 17479.89, delta=1.0)

                dispatch = _extract_window_dispatch(m, window_hours, 2020)
                gen_df = pd.DataFrame(dispatch["gen"])
                actual_gen = gen_df.groupby("tech")["value"].sum().to_dict()
                self.assertAlmostEqual(actual_gen["Solitude"], 323.49, delta=0.5)
                self.assertAlmostEqual(actual_gen["Brighton"], 466.51, delta=0.5)
                lmp_df = pd.DataFrame(dispatch["lmp"])
                lmp_bus = lmp_df.groupby("zone")["value"].first().to_dict()
                self.assertAlmostEqual(lmp_bus["bus3"], 30.0, delta=0.1)
                self.assertAlmostEqual(lmp_bus["bus5"], 10.0, delta=0.1)

                ds = extract_results_non_hydro(m)
                sp_bus3 = float(
                    ds["shadow_price_demand"].sel(
                        hour=1, month=1, year=2020, zone="bus3"
                    )
                )
                sp_bus5 = float(
                    ds["shadow_price_demand"].sel(
                        hour=1, month=1, year=2020, zone="bus5"
                    )
                )
                self.assertAlmostEqual(sp_bus3, 30.0, delta=0.1)
                self.assertAlmostEqual(sp_bus5, 10.0, delta=0.1)
            finally:
                sys.argv = argv_before
                os.chdir(cwd_before)

    def test_three_zone_hydro_head_iteration_matches_poi(self):
        """Hydropower head iteration (set_normalized_coefficient) matches PoI."""
        def _run_hydro_slice(
            tmp_dir: Path, solver_cfg: dict, iterations: int = 3
        ) -> float:
            sc = tmp_dir / "sc"
            shutil.copytree(
                THREE_ZONE_DIR, sc,
                ignore=shutil.ignore_patterns("output", "log"),
            )
            cfg_path = sc / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["hydro_parameters"]["isinflow"] = True
            cfg["hydro_parameters"]["iteration_number"] = iterations
            cfg["dc_parameters"]["is_dc_flow"] = False
            cfg["uc_parameters"]["is_uc"] = False
            cfg["cost_parameters"]["is_piecewise_heat_rate"] = False
            cfg["reserve_parameters"]["is_reserve"] = False
            cfg["solver_parameters"] = dict(solver_cfg)
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

            argv_before = sys.argv
            cwd_before = os.getcwd()
            sys.argv = [argv_before[0]]
            os.chdir(sc)
            try:
                params = initialize_environment({
                    "filepath": str(sc),
                    "config_filename": str(cfg_path),
                    "params_filename": str(sc / "params.json"),
                })
                params["year"] = [params["year"][0]]
                params["month"] = [params["month"][0]]
                params["hour"] = list(params["hour"][:4])
                params["carbon_emission_limit"] = None
                m = create_model(params)
                self.assertTrue(
                    solve_model(m, params), f"hydro solve failed for {solver_cfg}"
                )
                return float(m.get_value(m.cost))
            finally:
                sys.argv = argv_before
                os.chdir(cwd_before)

        with tempfile.TemporaryDirectory() as tmp:
            # Iteration 1 (fixed head): LP optimum is unique; every backend
            # must match PoI to tight tolerance.
            ref_iter1 = _run_hydro_slice(
                Path(tmp) / "poi_i1", {"solver": "highs"}, iterations=1
            )
            ref_cost = _run_hydro_slice(
                Path(tmp) / "poi_i3", {"solver": "highs"}, iterations=3
            )
            self.assertGreater(abs(ref_cost - ref_iter1) / abs(ref_iter1), 1e-2)

            for idx, solver_cfg in enumerate(self._matrix_solver_cfgs()):
                mat_iter1 = _run_hydro_slice(
                    Path(tmp) / f"mat_{idx}_i1", solver_cfg, iterations=1
                )
                rel1 = abs(mat_iter1 - ref_iter1) / max(1.0, abs(ref_iter1))
                self.assertLess(
                    rel1, 1e-5,
                    f"{solver_cfg} iter-1 hydro cost {mat_iter1} != PoI {ref_iter1}",
                )

                mat_cost = _run_hydro_slice(
                    Path(tmp) / f"mat_{idx}_i3", solver_cfg, iterations=3
                )
                # Confirm head iteration actively updated coefficients.
                self.assertGreater(
                    abs(mat_cost - mat_iter1) / max(1.0, abs(mat_iter1)), 1e-2
                )
                rel = abs(mat_cost - ref_cost) / max(1.0, abs(ref_cost))
                # On the short 4-hour slice with 3 unconverged head iterations,
                # iter-1 hydro outflow has degenerate alternate optimal bases;
                # different HiGHS minor versions or row-reordered scipy LP
                # forms can pick different iter-1 vertices (identical iter-1
                # objective to ~1e-13) that diverge slightly on iter-3 nonlinear
                # heads. Use the same 1% head-iteration tolerance as
                # test_regression.py (iter-1 itself was verified to <1e-5 above).
                self.assertLess(
                    rel, 1e-2,
                    f"{solver_cfg} hydro cost {mat_cost} != PoI {ref_cost}",
                )

    def test_three_zone_integer_uc_matches_poi(self):
        """Integer unit commitment MILP matches PoI across matrix backends."""
        def _run_uc_slice(tmp_dir: Path, solver_cfg: dict) -> float:
            sc = tmp_dir / "sc"
            shutil.copytree(
                THREE_ZONE_DIR, sc,
                ignore=shutil.ignore_patterns("output", "log"),
            )
            cfg_path = sc / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["hydro_parameters"]["isinflow"] = False
            cfg["hydro_parameters"]["iteration_number"] = 1
            cfg["dc_parameters"]["is_dc_flow"] = False
            cfg["uc_parameters"]["is_uc"] = True
            cfg["uc_parameters"]["uc_relaxation"] = "integer"
            cfg["cost_parameters"]["is_piecewise_heat_rate"] = False
            cfg["reserve_parameters"]["is_reserve"] = False
            cfg["solver_parameters"] = dict(solver_cfg)
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

            argv_before = sys.argv
            cwd_before = os.getcwd()
            sys.argv = [argv_before[0]]
            os.chdir(sc)
            try:
                params = initialize_environment({
                    "filepath": str(sc),
                    "config_filename": str(cfg_path),
                    "params_filename": str(sc / "params.json"),
                })
                params["year"] = [params["year"][0]]
                params["month"] = [params["month"][0]]
                params["hour"] = list(params["hour"][:6])
                params["carbon_emission_limit"] = None
                m = create_model(params)
                self.assertTrue(
                    solve_model(m, params), f"UC MILP solve failed for {solver_cfg}"
                )
                return float(m.get_value(m.cost))
            finally:
                sys.argv = argv_before
                os.chdir(cwd_before)

        with tempfile.TemporaryDirectory() as tmp:
            ref_cost = _run_uc_slice(Path(tmp) / "poi", {"solver": "highs"})
            for idx, solver_cfg in enumerate(self._matrix_solver_cfgs()):
                mat_cost = _run_uc_slice(Path(tmp) / f"mat_{idx}", solver_cfg)
                rel = abs(mat_cost - ref_cost) / max(1.0, abs(ref_cost))
                self.assertLess(
                    rel, 1e-4,
                    f"{solver_cfg} UC cost {mat_cost} != PoI {ref_cost}",
                )


if __name__ == "__main__":
    unittest.main()

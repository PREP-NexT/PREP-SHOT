#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for top-level public API exports, CLI subcommands, and scenario scaffold."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import xarray as xr

import prepshot

try:
    import pyoptinterface  # noqa: F401
    SOLVER_AVAILABLE = True
except ImportError:
    SOLVER_AVAILABLE = False

try:
    import pyarrow  # noqa: F401
    PARQUET_AVAILABLE = True
except ImportError:
    PARQUET_AVAILABLE = False


class TestTopLevelPublicAPI(unittest.TestCase):
    """Verify lazy top-level exports in prepshot/__init__.py."""

    def test_expected_exports_present_and_callable(self):
        expected = [
            "initialize_environment",
            "create_model",
            "solve_model",
            "save_result",
            "extract_results_non_hydro",
            "extract_results_hydro",
            "run_cem",
            "run_pcm",
            "init_scenario",
        ]
        for name in expected:
            self.assertIn(name, prepshot.__all__)
            obj = getattr(prepshot, name)
            self.assertTrue(callable(obj), f"prepshot.{name} must be callable")

    def test_unknown_attribute_raises_attribute_error(self):
        with self.assertRaises(AttributeError):
            _ = prepshot.does_not_exist_attr


class TestScenarioScaffoldAndCLI(unittest.TestCase):
    """Verify `prepshot init`, `--version`, and end-to-end CEM/PCM solves."""

    def test_init_scenario_creates_valid_schema_v2_and_guards_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "my_case"
            created = prepshot.init_scenario(target)
            self.assertEqual(created, target.resolve())
            self.assertTrue((target / "config.json").is_file())
            self.assertTrue((target / "params.json").is_file())
            self.assertTrue((target / "input" / "demand.csv").is_file())

            params_json = json.loads(
                (target / "params.json").read_text(encoding="utf-8")
            )
            self.assertEqual(params_json.get("_schema_version"), 2)

            # Non-empty target must fail unless force=True.
            with self.assertRaises(FileExistsError):
                prepshot.init_scenario(target, force=False)
            prepshot.init_scenario(target, force=True)

    def test_cli_version_and_init_subcommand(self):
        from prepshot.cli import main

        argv_before = sys.argv
        try:
            buf = io.StringIO()
            sys.argv = ["prepshot", "--version"]
            with redirect_stdout(buf):
                ok = main()
            self.assertTrue(ok)
            self.assertIn(prepshot.__version__, buf.getvalue())

            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "cli_case"
                buf = io.StringIO()
                sys.argv = ["prepshot", "init", str(dest)]
                with redirect_stdout(buf):
                    ok = main()
                self.assertTrue(ok)
                self.assertTrue((dest / "config.json").is_file())
                self.assertTrue((dest / "input" / "tech_registry.csv").is_file())
        finally:
            sys.argv = argv_before

        # Subprocess exit codes must follow POSIX convention (0 on success).
        ver_proc = subprocess.run(
            [sys.executable, "-m", "prepshot", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ver_proc.returncode, 0, ver_proc.stderr)
        self.assertIn(prepshot.__version__, ver_proc.stdout)

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface / HiGHS unavailable")
    def test_scaffold_solves_end_to_end_cem_and_pcm(self):
        with tempfile.TemporaryDirectory() as tmp:
            sc = prepshot.init_scenario(Path(tmp) / "run_case")

            # Disable Excel write to keep unit test fast and verify NetCDF.
            cfg_path = sc / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["general_parameters"]["save_excel"] = False
            cfg_path.write_text(json.dumps(cfg, indent=4), encoding="utf-8")

            argv_before = sys.argv
            cwd_before = os.getcwd()
            sys.argv = ["prepshot"]
            os.chdir(sc)
            try:
                solved = prepshot.run_cem(root_dir=str(sc))
            finally:
                sys.argv = argv_before
                os.chdir(cwd_before)

            self.assertTrue(solved)
            nc_path = sc / "output" / "baseline.nc"
            self.assertTrue(nc_path.is_file())
            try:
                ds_ctx = xr.open_dataset(nc_path)
            except ImportError:
                ds_ctx = xr.open_dataset(nc_path, engine="scipy")
            with ds_ctx as ds:
                self.assertGreater(float(ds["cost"]), 0.0)
                # Verify cost closure on the scaffold output.
                reconstructed = (
                    float(ds["cost_var"])
                    + float(ds["cost_fix"])
                    + float(ds["cost_newtech"])
                    + float(ds["cost_newline"])
                    + float(ds["cost_carbon"])
                    + float(ds["cost_carbon_offset"])
                    + float(ds["cost_uc"])
                    + float(ds["cost_lns"])
                    - float(ds["income"])
                )
                self.assertAlmostEqual(
                    reconstructed,
                    float(ds["cost"]),
                    delta=max(1.0, 1e-6 * abs(float(ds["cost"]))),
                )

            # Rolling PCM mode also solves cleanly out of the box.
            if PARQUET_AVAILABLE:
                prepshot.run_pcm(str(sc), year=2025, horizon_h=24, step_h=24)
                pcm_dir = sc / "output" / "baseline_pcm"
                self.assertTrue((pcm_dir / "gen.parquet").is_file())
                self.assertTrue((pcm_dir / "manifest.json").is_file())

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface / HiGHS unavailable")
    def test_library_api_jupyter_argv_cwd_isolation_and_partial_carbon_dicts(self):
        """Library API works with Path shortcut, Jupyter argv, other CWD, and partial dicts."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            caller_cwd = tmp_path / "caller_cwd"
            caller_cwd.mkdir()
            sc = prepshot.init_scenario(tmp_path / "my_case")

            cfg_path = sc / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["general_parameters"]["save_excel"] = False
            cfg_path.write_text(json.dumps(cfg, indent=4), encoding="utf-8")

            argv_before = sys.argv
            cwd_before = os.getcwd()
            # Simulate Jupyter/IPython kernel flags in sys.argv and a different CWD.
            sys.argv = ["ipykernel_launcher.py", "-f", "/tmp/kernel-1234.json"]
            os.chdir(caller_cwd)
            try:
                # 1) Path shortcut + unknown sys.argv flags must succeed.
                params = prepshot.initialize_environment(sc)
                self.assertEqual(params["zone"], ["North", "South"])

                # 2) Partial / empty dict overrides for optional carbon prices must not KeyError.
                params["carbon_tax"] = {("North", 2030): 50.0}
                params["carbon_offset_price"] = {}
                m = prepshot.create_model(params)
                self.assertTrue(prepshot.solve_model(m, params))
                ds = prepshot.extract_results_non_hydro(m)
                self.assertGreater(float(ds["cost_carbon"]), 0.0)

                # 3) run_cem(root_dir=sc) writes output/ and log/ inside sc, never caller_cwd.
                self.assertTrue(prepshot.run_cem(root_dir=str(sc)))
                self.assertEqual(list(caller_cwd.iterdir()), [])
                self.assertTrue((sc / "output" / "baseline.nc").is_file())
                self.assertTrue((sc / "log").is_dir())

                # 4) run_pcm(sc) also leaves caller_cwd spotless.
                if PARQUET_AVAILABLE:
                    prepshot.run_pcm(str(sc), year=2025, horizon_h=24, step_h=24)
                    self.assertEqual(list(caller_cwd.iterdir()), [])
                    self.assertTrue(
                        (sc / "output" / "baseline_pcm" / "gen.parquet").is_file()
                    )
            finally:
                sys.argv = argv_before
                os.chdir(cwd_before)

    @unittest.skipUnless(SOLVER_AVAILABLE, "pyoptinterface / HiGHS unavailable")
    def test_save_result_falls_back_to_scipy_netcdf_on_import_error(self):
        """save_result falls back cleanly to engine='scipy' when default NetCDF backend errors."""
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            sc = prepshot.init_scenario(Path(tmp) / "nc_fallback")
            cfg_path = sc / "config.json"
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg["general_parameters"]["save_excel"] = False
            cfg_path.write_text(json.dumps(cfg, indent=4), encoding="utf-8")

            params = prepshot.initialize_environment(sc, cli_args=[])
            m = prepshot.create_model(params)
            self.assertTrue(prepshot.solve_model(m, params))

            orig_to_netcdf = xr.Dataset.to_netcdf

            def flaky_to_netcdf(self_ds, path, *args, **kwargs):
                if kwargs.get("engine") is None:
                    raise ImportError("No module named 'h5py'")
                return orig_to_netcdf(self_ds, path, *args, **kwargs)

            with mock.patch.object(xr.Dataset, "to_netcdf", flaky_to_netcdf):
                prepshot.save_result(m)

            self.assertTrue((sc / "output" / "baseline.nc").is_file())


if __name__ == "__main__":
    unittest.main()

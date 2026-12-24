"""Tests for the optional-input mechanism added in v1.3.0.

A params.json entry may declare ``"required": false`` and a ``"default"``
value. When the corresponding Excel file is missing on disk, the loader
substitutes the default rather than terminating the process.
"""
import logging
import os
import tempfile
import unittest

from prepshot.load_data import load_excel_data


class TestLoadExcelDataOptional(unittest.TestCase):
    """Behavior of load_excel_data with required vs optional entries."""

    def setUp(self):
        # All test inputs reference files that do not exist on disk; we
        # control file existence by writing fixtures to a temp directory.
        self._tmp = tempfile.TemporaryDirectory()
        self.input_folder = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_required_terminates(self):
        """Missing file for a required parameter calls sys.exit(1)."""
        params_info = {
            "demand": {
                "file_name": "demand",  # not on disk
                "index_cols": [0],
                "header_rows": [0],
                "unstack_levels": None,
                "first_col_only": True,
                "drop_na": True,
                # No "required" key -> defaults to True.
            }
        }
        data_store = {}
        with self.assertRaises(SystemExit) as ctx:
            load_excel_data(self.input_folder, params_info, data_store)
        self.assertEqual(ctx.exception.code, 1)

    def test_missing_optional_uses_scalar_default(self):
        """Missing file for an optional parameter substitutes a default
        wrapped in a defaultdict so tuple-key lookups still work."""
        params_info = {
            "carbon_tax": {
                "file_name": "carbon_tax",  # not on disk
                "index_cols": [0],
                "header_rows": [0],
                "unstack_levels": [0],
                "first_col_only": False,
                "drop_na": True,
                "required": False,
                "default": 0,
            }
        }
        data_store = {}
        # Suppress the debug log during the test for clean output.
        logging.disable(logging.DEBUG)
        try:
            load_excel_data(self.input_folder, params_info, data_store)
        finally:
            logging.disable(logging.NOTSET)

        self.assertIn("carbon_tax", data_store)
        # The wrapper behaves like a dict for any tuple-key lookup.
        loaded = data_store["carbon_tax"]
        self.assertEqual(loaded[("BA1", 2025)], 0)
        self.assertEqual(loaded[("Singapore", 2050)], 0)

    def test_missing_optional_no_default_is_empty_dict(self):
        """An optional entry without an explicit default uses an empty dict."""
        params_info = {
            "foo": {
                "file_name": "foo",  # not on disk
                "index_cols": [0],
                "header_rows": [0],
                "unstack_levels": [0],
                "first_col_only": False,
                "drop_na": True,
                "required": False,
                # no "default"
            }
        }
        data_store = {}
        logging.disable(logging.DEBUG)
        try:
            load_excel_data(self.input_folder, params_info, data_store)
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual(data_store["foo"], {})

    def test_multiple_missing_optionals_keep_distinct_scalar_defaults(self):
        """Multiple missing optional files with distinct scalar defaults must
        not alias the last loop variable via Python closure late binding."""
        params_info = {
            "max_gen_profile": {
                "file_name": "tech_max_gen_profile",
                "format": "long",
                "required": False,
                "default": 1,
            },
            "min_gen_profile": {
                "file_name": "tech_min_gen_profile",
                "format": "long",
                "required": False,
                "default": 0,
            },
            "custom_factor": {
                "file_name": "custom_factor",
                "format": "long",
                "required": False,
                "default": 42.5,
            },
            "dict_default": {
                "file_name": "dict_default",
                "format": "long",
                "required": False,
                "default": {},
            },
        }
        data_store = {}
        logging.disable(logging.DEBUG)
        try:
            load_excel_data(self.input_folder, params_info, data_store)
        finally:
            logging.disable(logging.NOTSET)

        self.assertEqual(
            data_store["max_gen_profile"][("Solar", "BA1", 2020, 1, 1)], 1
        )
        self.assertEqual(
            data_store["min_gen_profile"][("Solar", "BA1", 2020, 1, 1)], 0
        )
        self.assertEqual(data_store["custom_factor"][("any",)], 42.5)
        # Mutating the returned dict default must not mutate params_info.
        data_store["dict_default"]["k"] = 99
        self.assertEqual(params_info["dict_default"]["default"], {})


if __name__ == "__main__":
    unittest.main()

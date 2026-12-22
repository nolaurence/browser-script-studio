"""Config API must never leak the stored API key to the browser."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import storage


class ConfigApiTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.multiple(
                storage,
                DATA_DIR=self.data,
                SCRIPTS_DIR=self.data / "scripts",
                RUNS_DIR=self.data / "runs",
                CONFIG_FILE=self.data / "config.json",
            )
        )
        storage.init_storage()

    def test_public_config_hides_api_key(self):
        storage.save_config({"provider": "openai", "api_key": "sk-secret"})

        public = storage.public_config(storage.load_config())

        self.assertEqual(public["api_key"], "")

    def test_public_config_hides_jev_api_key(self):
        storage.save_config({"jev_api_key": "ts-secret"})

        public = storage.public_config(storage.load_config())

        self.assertEqual(public["jev_api_key"], "")

    def test_default_config_includes_jev_settings(self):
        self.assertEqual(storage.DEFAULT_CONFIG["engine"], "browser_use")
        self.assertEqual(storage.DEFAULT_CONFIG["jev_model"], "jev-latest")
        self.assertEqual(storage.DEFAULT_CONFIG["jev_max_actions"], 20)

    def test_empty_key_preserves_stored_key(self):
        storage.save_config({"provider": "openai", "model_name": "old", "api_key": "sk-secret"})

        saved = storage.update_config({"provider": "openai", "model_name": "new", "api_key": ""})

        self.assertEqual(saved["api_key"], "sk-secret")
        self.assertEqual(saved["model_name"], "new")

    def test_new_key_replaces_stored_key(self):
        storage.save_config({"api_key": "sk-old"})

        saved = storage.update_config({"api_key": "  sk-new  "})

        self.assertEqual(saved["api_key"], "sk-new")

    def test_clear_flag_removes_stored_key(self):
        storage.save_config({"api_key": "sk-secret"})

        saved = storage.update_config({"api_key": "", "clear_api_key": True})

        self.assertEqual(saved["api_key"], "")

    def test_empty_jev_key_preserves_stored_key(self):
        storage.save_config({"jev_api_key": "ts-secret", "jev_model": "old"})

        saved = storage.update_config({"jev_api_key": "", "jev_model": "jev-latest"})

        self.assertEqual(saved["jev_api_key"], "ts-secret")
        self.assertEqual(saved["jev_model"], "jev-latest")

    def test_clear_jev_flag_removes_stored_key(self):
        storage.save_config({"jev_api_key": "ts-secret"})

        saved = storage.update_config({"jev_api_key": "", "clear_jev_api_key": True})

        self.assertEqual(saved["jev_api_key"], "")

    def test_partial_update_preserves_unspecified_fields(self):
        storage.save_config({"provider": "anthropic", "model_name": "claude", "jev_model": "custom"})

        saved = storage.update_config({"engine": "jev"})

        self.assertEqual(saved["engine"], "jev")
        self.assertEqual(saved["provider"], "anthropic")
        self.assertEqual(saved["model_name"], "claude")
        self.assertEqual(saved["jev_model"], "custom")


if __name__ == "__main__":
    unittest.main()

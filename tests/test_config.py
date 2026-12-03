import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.config import Settings, save_model_to_dotenv, validate_model_id


class ConfigTests(unittest.TestCase):
    def test_model_id_validation_blocks_dotenv_injection(self):
        with self.assertRaises(ValueError):
            validate_model_id("model\nDARWIN_PROVIDER=evil")
        with self.assertRaises(ValueError):
            validate_model_id("provider/../evil")
        self.assertEqual(validate_model_id("provider/model"), "provider/model")
        self.assertEqual(validate_model_id("models/gemini-2.5-flash"), "models/gemini-2.5-flash")

    def test_saved_model_file_is_user_only_on_posix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            save_model_to_dotenv(path, "gemini-test")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertIn("DARWIN_MODEL=gemini-test", path.read_text(encoding="utf-8"))

    def test_non_gemini_model_uses_provider_specific_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            save_model_to_dotenv(path, "local-test", "openai-compatible")
            self.assertIn("DARWIN_MODEL_OPENAI_COMPATIBLE=local-test", path.read_text(encoding="utf-8"))

    def test_environment_limits_runtime_values(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ",
            {
                "DARWIN_PROVIDER": "openai-compatible",
                "DARWIN_PROVIDER_API_KEY": "",
                "DARWIN_MAX_STEPS": "9999",
                "DARWIN_MAX_HISTORY_MESSAGES": "1",
                "DARWIN_REQUEST_TIMEOUT": "0",
                "DARWIN_RETRY_ATTEMPTS": "-2",
                "DARWIN_BROWSER_MAX_STEPS": "9999",
            },
            clear=False,
        ):
            settings = Settings.from_environment(Path(directory))
            self.assertEqual(settings.max_steps, 100)
            self.assertEqual(settings.max_history_messages, 4)
            self.assertEqual(settings.request_timeout, 1)
            self.assertEqual(settings.retry_attempts, 0)
            self.assertEqual(settings.browser_max_steps, 100)

    def test_malformed_environment_values_use_defaults(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ",
            {
                "DARWIN_PROVIDER": "openai-compatible",
                "DARWIN_PROVIDER_API_KEY": "",
                "DARWIN_MAX_STEPS": "many",
                "DARWIN_REQUEST_TIMEOUT": "",
            },
            clear=False,
        ):
            settings = Settings.from_environment(Path(directory))
            self.assertEqual(settings.max_steps, 8)
            self.assertEqual(settings.request_timeout, 90)

    def test_malformed_saved_model_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ",
            {"DARWIN_PROVIDER": "openai-compatible", "DARWIN_PROVIDER_API_KEY": "", "DARWIN_MODEL_OPENAI_COMPATIBLE": "bad model"},
            clear=False,
        ):
            settings = Settings.from_environment(Path(directory))
            self.assertIsNone(settings.model)

    def test_unknown_provider_is_reported_before_api_key_validation(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"DARWIN_PROVIDER": "unknown-provider", "GEMINI_API_KEY": ""}, clear=False
        ):
            with self.assertRaisesRegex(RuntimeError, "Desteklenmeyen sağlayıcı"):
                Settings.from_environment(Path(directory))

    def test_model_routes_load_from_stable_environment_names(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ",
            {
                "DARWIN_PROVIDER": "openai-compatible",
                "DARWIN_PROVIDER_API_KEY": "",
                "DARWIN_MODEL_ROUTE_CODING": "coding-model",
                "DARWIN_MODEL_ROUTE_RESEARCH": "research-model",
            },
            clear=False,
        ):
            settings = Settings.from_environment(Path(directory))
            self.assertEqual(settings.model_routes["kodlama"], "coding-model")
            self.assertEqual(settings.model_routes["araştırma"], "research-model")

    def test_memory_mode_is_bounded_and_defaults_to_full(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"DARWIN_PROVIDER": "openai-compatible", "DARWIN_PROVIDER_API_KEY": "", "DARWIN_MEMORY_MODE": "temporary"}, clear=False
        ):
            self.assertEqual(Settings.from_environment(Path(directory)).memory_mode, "temporary")
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"DARWIN_PROVIDER": "openai-compatible", "DARWIN_PROVIDER_API_KEY": "", "DARWIN_MEMORY_MODE": "invalid"}, clear=False
        ):
            self.assertEqual(Settings.from_environment(Path(directory)).memory_mode, "full")

    def test_provider_memory_curator_flag_loads_from_environment(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"DARWIN_PROVIDER": "openai-compatible", "DARWIN_PROVIDER_API_KEY": "", "DARWIN_MEMORY_CURATOR": "1"}, clear=False
        ):
            self.assertTrue(Settings.from_environment(Path(directory)).memory_curator)

    def test_loaded_dotenv_is_restricted_on_posix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("DARWIN_PROVIDER=openai-compatible\n", encoding="utf-8")
            path.chmod(0o644)
            from core.config import load_dotenv
            load_dotenv(path)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_global_config_is_loaded_for_installed_command(self):
        with tempfile.TemporaryDirectory() as workspace, tempfile.TemporaryDirectory() as config_dir, patch.dict(
            "os.environ",
            {
                "DARWIN_CONFIG_DIR": config_dir,
                "DARWIN_PROVIDER": "openai-compatible",
                "DARWIN_PROVIDER_API_KEY": "",
            },
            clear=True,
        ):
            global_env = Path(config_dir) / ".env"
            global_env.write_text(
                "DARWIN_PROVIDER_BASE_URL=http://localhost:11434/v1\n"
                "DARWIN_MODEL_OPENAI_COMPATIBLE=global-model\n",
                encoding="utf-8",
            )
            settings = Settings.from_environment(Path(workspace))
            self.assertEqual(settings.provider_base_url, "http://localhost:11434/v1")
            self.assertEqual(settings.model, "global-model")
            self.assertEqual(settings.config_path, Path(config_dir) / ".env")


if __name__ == "__main__":
    unittest.main()

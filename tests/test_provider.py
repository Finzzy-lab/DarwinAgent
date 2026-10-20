import unittest

from core.gemini import GeminiClient
from core.provider import Provider


class ProviderContractTests(unittest.TestCase):
    def test_gemini_adapter_matches_provider_contract(self):
        self.assertIsInstance(GeminiClient("test-key"), Provider)


if __name__ == "__main__":
    unittest.main()

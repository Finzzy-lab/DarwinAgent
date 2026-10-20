import tempfile
import unittest
from pathlib import Path

from core.api_catalog import PublicApiCatalog


class ApiCatalogTests(unittest.TestCase):
    def test_indexes_and_searches_without_network_access(self):
        with tempfile.TemporaryDirectory() as directory:
            readme = Path(directory) / "README.md"
            readme.write_text("### Science\n- [Example API](https://example.test) - Scientific data\n", encoding="utf-8")
            catalog = PublicApiCatalog(readme)
            self.assertEqual(catalog.load(), 1)
            self.assertEqual(catalog.search("scientific data")[0].name, "Example API")


if __name__ == "__main__":
    unittest.main()

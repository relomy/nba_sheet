import json
import logging
import os
import tempfile
import unittest

from services.player_name_resolver import resolve_flabs_names


class PlayerNameResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.logger = logging.getLogger("player_name_resolver_test")

    def test_alias_map_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            alias_path = os.path.join(tmpdir, "aliases.json")
            unmatched_path = os.path.join(tmpdir, "unmatched.json")
            with open(alias_path, "w", encoding="utf-8") as file:
                json.dump({"Nic Claxton": "Nicolas Claxton"}, file)

            etr = {
                "Nicolas Claxton": {
                    "Team": "BKN",
                    "DK Position": "C",
                    "DK Points": "30.0",
                }
            }
            flabs = {
                "Nic Claxton": {
                    "Team": "BKN",
                    "DK Position": "C",
                    "DK Points": 28.0,
                }
            }

            resolved = resolve_flabs_names(
                flabs, etr, alias_path, unmatched_path, logger=self.logger
            )
            self.assertIn("Nicolas Claxton", resolved)
            self.assertEqual(resolved["Nicolas Claxton"]["Alias"], "Nic Claxton")
            self.assertEqual(resolved["Nicolas Claxton"]["Name"], "Nicolas Claxton")
            self.assertFalse(os.path.exists(unmatched_path))

    def test_normalized_name_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            alias_path = os.path.join(tmpdir, "aliases.json")
            unmatched_path = os.path.join(tmpdir, "unmatched.json")
            with open(alias_path, "w", encoding="utf-8") as file:
                json.dump({}, file)

            etr = {
                "Jalen Brunson": {
                    "Team": "NYK",
                    "DK Position": "PG",
                    "DK Points": "40.0",
                }
            }
            flabs = {
                "Jalen Brunson Jr.": {
                    "Team": "NYK",
                    "DK Position": "PG",
                    "DK Points": 39.0,
                }
            }

            resolved = resolve_flabs_names(
                flabs, etr, alias_path, unmatched_path, logger=self.logger
            )
            self.assertIn("Jalen Brunson", resolved)
            self.assertEqual(resolved["Jalen Brunson"]["Alias"], "Jalen Brunson Jr.")
            self.assertEqual(resolved["Jalen Brunson"]["Name"], "Jalen Brunson")
            self.assertFalse(os.path.exists(unmatched_path))

    def test_fuzzy_match_with_position_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            alias_path = os.path.join(tmpdir, "aliases.json")
            unmatched_path = os.path.join(tmpdir, "unmatched.json")
            with open(alias_path, "w", encoding="utf-8") as file:
                json.dump({}, file)

            etr = {
                "Klay Thompson": {
                    "Team": "GSW",
                    "DK Position": "SG",
                    "DK Points": "28.0",
                }
            }
            flabs = {
                "Klay Thompsn": {
                    "Team": "GSW",
                    "DK Position": "SG",
                    "DK Points": 27.0,
                }
            }

            resolved = resolve_flabs_names(
                flabs, etr, alias_path, unmatched_path, logger=self.logger
            )
            self.assertIn("Klay Thompson", resolved)
            self.assertEqual(resolved["Klay Thompson"]["Alias"], "Klay Thompsn")
            self.assertEqual(resolved["Klay Thompson"]["Name"], "Klay Thompson")
            self.assertFalse(os.path.exists(unmatched_path))

    def test_fuzzy_rejected_when_positions_incompatible(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            alias_path = os.path.join(tmpdir, "aliases.json")
            unmatched_path = os.path.join(tmpdir, "unmatched.json")
            with open(alias_path, "w", encoding="utf-8") as file:
                json.dump({}, file)

            etr = {
                "Klay Thompson": {
                    "Team": "GSW",
                    "DK Position": "SG",
                    "DK Points": "28.0",
                }
            }
            flabs = {
                "Klay Thompsn": {
                    "Team": "GSW",
                    "DK Position": "C",
                    "DK Points": 27.0,
                }
            }

            resolved = resolve_flabs_names(
                flabs, etr, alias_path, unmatched_path, logger=self.logger
            )
            self.assertIn("Klay Thompsn", resolved)
            self.assertTrue(os.path.exists(unmatched_path))

    def test_duplicate_resolution_keeps_higher_points(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            alias_path = os.path.join(tmpdir, "aliases.json")
            unmatched_path = os.path.join(tmpdir, "unmatched.json")
            with open(alias_path, "w", encoding="utf-8") as file:
                json.dump({}, file)

            etr = {
                "Klay Thompson": {
                    "Team": "GSW",
                    "DK Position": "SG",
                    "DK Points": "28.0",
                }
            }
            flabs = {
                "Klay Thompson": {
                    "Team": "GSW",
                    "DK Position": "SG",
                    "DK Points": 25.0,
                },
                "Klay Thompsn": {
                    "Team": "GSW",
                    "DK Position": "SG",
                    "DK Points": 29.0,
                },
            }

            resolved = resolve_flabs_names(
                flabs, etr, alias_path, unmatched_path, logger=self.logger
            )
            self.assertIn("Klay Thompson", resolved)
            self.assertEqual(resolved["Klay Thompson"]["DK Points"], 29.0)


if __name__ == "__main__":
    unittest.main()

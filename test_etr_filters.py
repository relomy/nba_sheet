import unittest

from services.implementations.etr.filters import filter_and_collapse


class EtrFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.header = [
            "Name",
            "Team",
            "Slate",
            "site",
            "isDefault",
            "DK Points",
            "DK Salary",
        ]
        self.main_row = ["Player A", "AAA", "MAIN", "DK", "True", "30", "5000"]
        self.other_row = ["Player B", "BBB", "OTHER", "DK", "True", "28", "4800"]

    def test_filter_slates_true_excludes_other(self) -> None:
        rows = filter_and_collapse(self.header, [self.main_row, self.other_row])
        names = {r[0] for r in rows[1:]}
        self.assertIn("Player A", names)
        self.assertNotIn("Player B", names)

    def test_filter_slates_false_includes_other(self) -> None:
        rows = filter_and_collapse(
            self.header, [self.main_row, self.other_row], filter_slates=False
        )
        names = {r[0] for r in rows[1:]}
        self.assertIn("Player A", names)
        self.assertIn("Player B", names)


if __name__ == "__main__":
    unittest.main()

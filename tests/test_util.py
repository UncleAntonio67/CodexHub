import unittest

from codexhub.util import normalize_tags, parse_time


class TestUtil(unittest.TestCase):
    def test_normalize_tags(self) -> None:
        self.assertEqual(normalize_tags(None), "")
        self.assertEqual(normalize_tags(""), "")
        self.assertEqual(normalize_tags("a,b,a"), "a,b")
        self.assertEqual(normalize_tags("  a ; b ,c "), "a,b,c")

    def test_parse_time_now(self) -> None:
        t = parse_time("now")
        self.assertIn("T", t)

    def test_parse_time_date_only(self) -> None:
        t = parse_time("2026-03-16")
        self.assertTrue(t.startswith("2026-03-16T00:00:00"))


if __name__ == "__main__":
    unittest.main()
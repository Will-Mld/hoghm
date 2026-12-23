import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import roman


class RomanTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual([roman.to_roman(n) for n in (1, 4, 9, 14, 40, 2026, 3999)], ["I", "IV", "IX", "XIV", "XL", "MMXXVI", "MMMCMXCIX"])

    def test_too_small_and_too_big(self):
        for n in (0, -1, 4000):
            with self.assertRaises(ValueError):
                roman.to_roman(n)


if __name__ == "__main__":
    unittest.main()

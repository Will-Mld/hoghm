import unittest

from puzzle import EXAMPLE, solve


class PuzzleTest(unittest.TestCase):
    def test_one_queen_in_each_column(self):
        self.assertEqual(sorted(solve(EXAMPLE)), list(range(8)))

    def test_one_queen(self):
        self.assertEqual(solve(1), [0])


if __name__ == "__main__":
    unittest.main()

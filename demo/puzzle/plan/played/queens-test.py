import unittest

from puzzle import EXAMPLE, solve


class PuzzleTest(unittest.TestCase):
    def test_no_queen_attacks_another(self):
        q = solve(EXAMPLE)
        self.assertEqual((len(set(q)), len({c + r for r, c in enumerate(q)}), len({c - r for r, c in enumerate(q)})), (8, 8, 8))

    def test_one_queen(self):
        self.assertEqual(solve(1), [0])

    def test_three_queens_have_no_place(self):
        self.assertIsNone(solve(3))


if __name__ == "__main__":
    unittest.main()

import unittest

from puzzle import EXAMPLE, solve


class PuzzleTest(unittest.TestCase):
    def test_one_hole(self):
        self.assertEqual(solve([3, 0, 3]), 3)

    def test_a_wide_hole(self):
        self.assertEqual(solve([3, 0, 0, 3]), 6)

    def test_stairs_keep_nothing(self):
        self.assertEqual(solve([1, 2, 3]), 0)

    def test_no_walls(self):
        self.assertEqual(solve([]), 0)

    def test_example(self):
        self.assertEqual(solve(EXAMPLE), 17)


if __name__ == "__main__":
    unittest.main()

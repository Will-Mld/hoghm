import unittest

from puzzle import EXAMPLE, solve


class PuzzleTest(unittest.TestCase):
    def test_one_hole(self):
        self.assertEqual(solve([3, 0, 3]), 3)

    def test_no_walls(self):
        self.assertEqual(solve([]), 0)


if __name__ == "__main__":
    unittest.main()

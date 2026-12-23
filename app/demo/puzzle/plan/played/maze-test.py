import unittest

from puzzle import EXAMPLE, solve


class PuzzleTest(unittest.TestCase):
    def test_the_way_arrives(self):
        way = solve(EXAMPLE)
        self.assertEqual((way[0], way[-1]), ((1, 1), (7, 9)))

    def test_it_is_the_shortest(self):
        self.assertEqual(len(solve(EXAMPLE)) - 1, 18)

    def test_no_way(self):
        self.assertEqual(solve(["#####", "#S#E#", "#####"]), [])


if __name__ == "__main__":
    unittest.main()

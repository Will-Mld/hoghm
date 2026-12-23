"""The way out: find the shortest way through a maze from S to E.
All ways grow by one step at the same time, so the first one that arrives is the shortest."""
from collections import deque

EXAMPLE = ["###########",
           "#S....#...#",
           "#.###.#.#.#",
           "#.#.....#.#",
           "#.#.###.#.#",
           "#...#...#.#",
           "###.#.###.#",
           "#.....#..E#",
           "###########"]


def solve(maze):
    """The squares (row, column) of the way, or [] when there is none."""
    start = next((r, line.index("S")) for r, line in enumerate(maze) if "S" in line)
    ways, seen = deque([[start]]), {start}
    while ways:
        way = ways.popleft()
        r, c = way[-1]
        if maze[r][c] == "E":
            return way
        for square in ((r, c + 1), (r + 1, c), (r, c - 1), (r - 1, c)):
            if maze[square[0]][square[1]] != "#" and square not in seen:
                seen.add(square)
                ways.append(way + [square])
    return []

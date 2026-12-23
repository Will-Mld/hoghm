"""Rain between the walls: walls of different heights stand side by side. How much water stays between them after the rain?
Above each wall the water rises to the lower one of the two highest walls to its left and to its right."""

EXAMPLE = [2, 0, 4, 1, 0, 2, 5, 0, 1, 3, 1, 2]


def water(walls):
    """The water above each wall."""
    return [min(max(walls[:i + 1]), max(walls[i:])) - h for i, h in enumerate(walls)]


def solve(walls):
    return sum(water(walls))

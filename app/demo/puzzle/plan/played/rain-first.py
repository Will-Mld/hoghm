"""Rain between the walls: walls of different heights stand side by side. How much water stays between them after the rain?
Water stands on a wall when both neighbours are higher."""

EXAMPLE = [2, 0, 4, 1, 0, 2, 5, 0, 1, 3, 1, 2]


def water(walls):
    """The water above each wall."""
    return [max(0, min(walls[i - 1], walls[i + 1]) - h) if 0 < i < len(walls) - 1 else 0 for i, h in enumerate(walls)]


def solve(walls):
    return sum(water(walls))

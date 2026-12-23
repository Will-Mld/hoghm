"""Eight queens: put eight queens on a chessboard so that none of them attacks another one.
Row by row: take the first free place, and go back one row when there is none."""

EXAMPLE = 8


def solve(n):
    """The column of the queen in each row, or None when there is no way."""
    def place(queens):
        row = len(queens)
        if row == n:
            return queens
        for column in range(n):
            if all(column != c and abs(column - c) != row - r for r, c in enumerate(queens)):
                found = place(queens + [column])
                if found:
                    return found
        return None
    return place([])

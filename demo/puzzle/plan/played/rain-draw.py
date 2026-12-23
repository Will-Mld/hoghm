"""The picture of the answer, once with characters and once as SVG. Both ask the solution itself."""
from puzzle import EXAMPLE, solve, water

S = 44  # the size of a square


def box(x, y, colour):
    return '<rect x="%d" y="%d" width="%d" height="%d" fill="%s" stroke="#d5d9e0"/>' % (x * S + 20, y * S + 20, S, S, colour)


def page(columns, rows, parts, words):
    w, h = columns * S + 40, rows * S + 80
    return '\n'.join(['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (w, h, w, h), '<rect width="100%" height="100%" fill="#ffffff"/>', *parts,
                      '<text x="20" y="%d" font-family="sans-serif" font-size="18" fill="#202430">%s</text>' % (h - 24, words), '</svg>'])


def squares():
    """The rows from the top: # = wall, ~ = water."""
    wet = water(EXAMPLE)
    return ["".join("#" if y < h else "~" if y < h + v else " " for h, v in zip(EXAMPLE, wet)) for y in reversed(range(max(EXAMPLE)))]


def words():
    return "Water between the walls: %d" % solve(EXAMPLE)


def text():
    return "\n".join(squares() + ["", words()])


def svg():
    colour = {"#": "#6b7280", "~": "#5aa9e6", " ": "#f7f8fa"}
    return page(len(EXAMPLE), max(EXAMPLE), [box(x, y, colour[k]) for y, row in enumerate(squares()) for x, k in enumerate(row)], words())

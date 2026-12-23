"""The picture of the answer, once with characters and once as SVG. Both ask the solution itself."""
from puzzle import EXAMPLE, solve

S = 44  # the size of a square


def box(x, y, colour):
    return '<rect x="%d" y="%d" width="%d" height="%d" fill="%s" stroke="#d5d9e0"/>' % (x * S + 20, y * S + 20, S, S, colour)


def page(columns, rows, parts, words):
    w, h = columns * S + 40, rows * S + 80
    return '\n'.join(['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (w, h, w, h), '<rect width="100%" height="100%" fill="#ffffff"/>', *parts,
                      '<text x="20" y="%d" font-family="sans-serif" font-size="18" fill="#202430">%s</text>' % (h - 24, words), '</svg>'])


def words():
    return "The shortest way has %d steps." % (len(solve(EXAMPLE)) - 1)


def text():
    way = set(solve(EXAMPLE))
    return "\n".join(["".join("*" if (r, c) in way and k == "." else k for c, k in enumerate(line)) for r, line in enumerate(EXAMPLE)] + ["", words()])


def svg():
    parts = [box(c, r, {"#": "#4b5563", "S": "#8fd19e", "E": "#f4a259"}.get(k, "#f7f8fa")) for r, line in enumerate(EXAMPLE) for c, k in enumerate(line)]
    parts.append('<polyline points="%s" fill="none" stroke="#d1495b" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"/>' % " ".join("%d,%d" % (c * S + 42, r * S + 42) for r, c in solve(EXAMPLE)))
    return page(len(EXAMPLE[0]), len(EXAMPLE), parts, words())

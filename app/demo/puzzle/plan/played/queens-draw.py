"""The picture of the answer, once with characters and once as SVG. Both ask the solution itself."""
from puzzle import EXAMPLE, solve

S = 44  # the size of a square


def box(x, y, colour):
    return '<rect x="%d" y="%d" width="%d" height="%d" fill="%s" stroke="#d5d9e0"/>' % (x * S + 20, y * S + 20, S, S, colour)


def page(columns, rows, parts, words):
    w, h = columns * S + 40, rows * S + 80
    return '\n'.join(['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (w, h, w, h), '<rect width="100%" height="100%" fill="#ffffff"/>', *parts,
                      '<text x="20" y="%d" font-family="sans-serif" font-size="18" fill="#202430">%s</text>' % (h - 24, words), '</svg>'])


WORDS = "No queen attacks another one."


def text():
    return "\n".join([" ".join("Q" if c == q else "." for c in range(EXAMPLE)) for q in solve(EXAMPLE)] + ["", WORDS])


def svg():
    parts = [box(c, r, "#b98d63" if (r + c) % 2 else "#f3e2c7") for r in range(EXAMPLE) for c in range(EXAMPLE)]
    parts += ['<text x="%d" y="%d" font-family="sans-serif" font-size="34" text-anchor="middle" fill="#202430">&#9819;</text>' % (q * S + 42, r * S + 54) for r, q in enumerate(solve(EXAMPLE))]
    return page(EXAMPLE, EXAMPLE, parts, WORDS)

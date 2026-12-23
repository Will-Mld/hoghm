"""Roman numerals: a number as the Romans wrote it."""

SIGNS = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


def to_roman(number):
    """The Roman numeral of a whole number from 1 to 3999."""
    if not 1 <= number <= 3999:
        raise ValueError("Only numbers from 1 to 3999 can be written, not %s." % number)
    out = ""
    for value, sign in SIGNS:
        out += sign * (number // value)
        number %= value
    return out

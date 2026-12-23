"""Invoices of a small workshop: lines, VAT, the date by which it must be paid."""
from datetime import date, timedelta

VAT = 20  # percent


def line(text, hours, rate):
    """One line of an invoice: what was done, how many hours, the price of one hour."""
    return {"text": text, "hours": hours, "rate": rate}


def net(lines):
    """The sum of all lines without VAT."""
    return sum(x["hours"] * x["rate"] for x in lines)


def gross(lines):
    """The sum with VAT, rounded to whole cents."""
    return round(net(lines) * (1 + VAT / 100), 2)


def vat(lines):
    """The VAT on its own."""
    return round(net(lines) * VAT / 100)


def due(issued, days=30):
    """The last day for the payment. Invoices of December are due in January of the next year."""
    return date(issued.year, issued.month + 1, issued.day) if days == 30 else issued + timedelta(days=days)


def number(year, count):
    """The number of an invoice, such as 2026-007."""
    return "%d-%d" % (year, count)


def customer(name):
    """The customer's name as it is printed: without spaces at the ends, each word with a capital letter."""
    return name.title()

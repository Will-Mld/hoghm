import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import invoice


class InvoiceTest(unittest.TestCase):
    def test_sums(self):
        lines = [invoice.line("repair", 2, 50), invoice.line("parts", 1, 30)]
        self.assertEqual(invoice.net(lines), 130)
        self.assertEqual(invoice.gross(lines), 156)

    def test_due(self):
        self.assertEqual(invoice.due(date(2026, 3, 10)), date(2026, 4, 10))

    def test_number(self):
        self.assertEqual(invoice.number(2026, 12), "2026-12")


if __name__ == "__main__":
    unittest.main()

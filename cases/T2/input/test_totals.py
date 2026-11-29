import unittest

from totals import net_cents


class TestNetCents(unittest.TestCase):
    def test_charge(self):
        self.assertEqual(net_cents([900, 100]), 1000)

    def test_refund(self):
        self.assertEqual(net_cents([900, -125]), 775)

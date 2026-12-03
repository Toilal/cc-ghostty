import unittest

from brewly_api import orders


class PlaceOrderTest(unittest.TestCase):
    def test_single_drink(self) -> None:
        self.assertEqual(orders.place({"espresso": 1}).total_cents, 250)

    def test_unknown_drink_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            orders.place({"mocha-frappe": 1})


if __name__ == "__main__":
    unittest.main()

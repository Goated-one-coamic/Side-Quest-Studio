import unittest

from core.math import calculate


class UtilityTests(unittest.TestCase):
    def test_math(self):
        self.assertEqual(calculate("2*(3+4)**2"), 98)
        for invalid in ["().__class__", "open('x')", "2**99999999", "1/0", "True", "(-3)**0.5"]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                calculate(invalid)

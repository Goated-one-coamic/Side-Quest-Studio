import unittest

from cogs.filters import prohibited
from cogs.security import Evidence


class SecurityTests(unittest.TestCase):
    def test_evidence(self):
        e = Evidence()
        key = (3, 1, "ban")
        self.assertFalse(e.add(key, 10, 90, 100, 15, 2))
        self.assertFalse(e.add(key, 10, 90, 100, 15, 2))
        self.assertFalse(e.add(key, 11, 70, 100, 15, 2))
        self.assertFalse(e.add((4, 1, "ban"), 12, 99, 100, 15, 2))
        self.assertTrue(e.add(key, 13, 98, 100, 15, 2))

    def test_word_boundaries(self):
        self.assertFalse(prohibited("classical", ["class"]))
        self.assertTrue(prohibited("A CLASS!", ["class"]))
        self.assertFalse(prohibited("hello", [".*"]))

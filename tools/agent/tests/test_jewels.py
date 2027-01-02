"""Rings and lockets are small, and worth more than most of what is carried home."""
import unittest

from .fake import Game, pilot


class Jewels(unittest.TestCase):
    def test_they_are_taken_and_what_only_sounds_alike_is_not(self):
        looting = pilot(Game()).looting
        for name in ("engagement ring", "silver locket", "signet ring", "garnet and gold bracelet", "gold watch (filthy)", "diamond and silver ring"):
            self.assertEqual(3, looting.worth(name), name)
        for name in ("key ring", "silverware", "set of ring stand clamps", "golden retriever corpse", "gold paint"):
            self.assertNotEqual(3, looting.worth(name), name)


if __name__ == "__main__":
    unittest.main()

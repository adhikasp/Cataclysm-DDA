"""The aiming window as the game draws it since the merge: into the whole screen, with frame and all. Nothing of it was read."""
import unittest

from .fake import ZOMBIE, Game, pilot

SCREEN = """\
                                             +-< Firing M4 carbine+1 >-----------------------------+
                                             |Range: 1/36 Elevation: 0 Targets: 4                  |
                                             |Firing mode: auto (4)                                |
                                             |Ammo: 5.56x45mm NATO M855 (30/30)                    |
                                             |Recoil: High                                         |
                                             |-----CREATURE-----                                   |
                                             |||||| zombie Grabbing                                |
                                             |Hostile!                                             |
                                             |Mildly dangerous                                     |
                                             |Can see to your current location                     |
                                             |It is about as fast as you.                          |
                                             |Steadiness: 0%                                       |
                                             |Symbols: * = Great + = Normal | = Graze              |
                                             |[f] Current Aim | Moves to fire:  30                 |
                                             |Great:   9%, Normal:  29%, Graze:  10%, Miss:  52%   |
                                             |[a] Regular Aim | Moves to fire: 492                 |
                                             |Great:  53%, Normal:  47%, Graze:   0%, Miss:   0%   |
                                             |[c] Careful Aim | Moves to fire: 717                 |
                                             |Great:  81%, Normal:  19%, Graze:   0%, Miss:   0%   |
                                             |[p] Precise Aim | Moves to fire: 1029                |
                                             |Great:  99%, Normal:   1%, Graze:   0%, Miss:   0%   |
                                             |Mouse: LMB: Target, Wheel: Cycle, RMB: Fire          |
                                             |[TAB] Cycle targets; [f] to fire.                    |
                                             |[0] target self; [*] toggle snap-to-target           |
                                             |[.] to steady your aim.  (10 moves)                  |
                                             |[,] to stop aiming.                                  |
                                             |[a] [c] [p] to aim and fire.                         |
                                             |[s] to switch firing modes.                          |
                                             |[o] to reload/switch ammo.                           |
                                             +----------------------------< [?] show all controls >+
                                                         Your feet are no longer bloody.
                                                         The zombie grabs your right arm!
                                                         You're crushed against the walls!
""".splitlines()


class Sights(unittest.TestCase):
    def setUp(self):
        self.p = pilot(Game())
        self.asked = []
        self.screen = {"windows": [], "text": ["~~~~|..#  " + line for line in SCREEN]}
        self.p.game.ask = self.ask

    def ask(self, line):
        self.asked.append(line)
        if line == "screen":
            return self.screen
        return {"ok": True, "category": "TARGET", "creatures": [{**ZOMBIE, "name": n, "dist": 1} for n in ("zombie", "zombie child")]}

    def test_reads_what_every_way_to_aim_costs_and_hits(self):
        aims, aimed_at = self.p.guns.aims()
        self.assertEqual({"Current": (30, 48), "Regular": (492, 100), "Careful": (717, 100), "Precise": (1029, 100)},
                         {mode: a[:2] for mode, a in aims.items()})
        self.assertEqual("zombie", aimed_at)
        self.assertIn("act QUIT", self.asked)

    def test_reads_how_far_it_is(self):
        self.assertEqual(1, self.p.guns.window()[1])

    def test_without_a_line_of_fire_there_is_nothing_to_choose_and_the_log_says_so(self):
        self.screen["text"] = []
        said = []
        self.p.game.say = said.append
        self.assertEqual({}, self.p.guns.aims()[0])
        self.assertIn("no line of fire", said[0])

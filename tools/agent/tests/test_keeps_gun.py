"""Aug 5: for one weak child he put the loaded rifle away and took a cleaver about to break; the soldiers were at the wall."""
from .test_fight import AFight as Turns

CHILD = {"name": "zombie child", "dist": 1, "dx": 1, "health": "|"}


class KeepsGun(Turns):
    """Not the tests of the other one again, only its helpers."""

    def child(self, weapon="crowbar", heard=False, met=(), said=()):
        self.p.foes.odds = lambda _s, foes, *_a, **_k: .1 + .9 * any("soldier" in c["name"] for c in foes)
        self.p.foes.heard = lambda _s: heard
        self.p.gear.for_blows = lambda: weapon
        fight, t = self.with_rifle(60, CHILD, rounds=18)
        fight.weapon, fight.moves = weapon, ["shoot_current"]
        fight.met.update(met)
        self.p.game.messages.extend(said)
        fight.weigh(t)
        from pilot.moves import MOVES
        t.options = {key: text for possible in MOVES for key, text, _call in possible(fight, t)}
        return fight, t

    def test_a_weak_one_alone_is_still_left_to_the_crowbar(self):
        fight, t = self.child()
        self.assertEqual("take_weapon", self.rule(fight, t))

    def test_the_loaded_rifle_stays_in_hand(self):
        soldier = {"zombie soldier": (0, 103, 100, .9)}
        for case in ({"weapon": "|. meat cleaver"}, {"heard": True}, {"met": soldier}):
            with self.subTest(**case):
                fight, t = self.child(**case)
                self.assertNotIn("take_weapon", t.options)
                self.assertRegex(self.rule(fight, t), "^shoot")
                self.assertNotIn("blows are enough", fight.tell(t))
                self.assertIn("stays in his hands", fight.tell(t))

    def test_a_soldier_that_died_does_not_count(self):
        _fight, t = self.child(met={"zombie soldier": (0, 103, 100, .9)}, said=["The zombie soldier dies!"])
        self.assertIn("take_weapon", t.options)


for name in [n for n in dir(Turns) if n.startswith("test_")]:  # those run where they stand
    setattr(KeepsGun, name, None)
del Turns

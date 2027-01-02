"""Loading: the store's gun, its magazines and its rounds."""
import unittest

from .fake import Game, pilot


class Loading(unittest.TestCase):
    def setUp(self):
        self.p = pilot(Game())
        self.asked = []
        self.p.game.say = lambda *_a: None

    def test_the_fullest_magazine_goes_in(self):
        rows = ["| Reload M4 carbine+1 (0/30 .223)", "| magazine (30/30 .223)", "| magazine (12/30 .223)", "| .223 Remington (15)"]
        shown = iter([["magazine (12/30 .223)"], ["magazine (30/30 .223)"]])
        self.p.game.ask = lambda line: self.asked.append(line) or (
            {"ok": True, "category": "INVENTORY", "text": ["Choose ammo", *rows], "highlighted": [".223 Remington (15)"]} if line.startswith("reload")
            else {"ok": True, "category": "INVENTORY", "highlighted": next(shown)})
        self.p.work.activity = lambda line, *_a: self.asked.append(line) or True
        self.assertTrue(self.p.guns.reload("M4 carbine"))
        self.assertEqual(["reload M4 carbine", "act UP", "act UP", "act CONFIRM"], self.asked)

    def test_magazines_come_along_with_a_gun_already_in_the_pack(self):
        self.p.guns.at_hand = lambda: [(30, "M4 carbine+1")]
        self.p.guns.feeds = lambda gun: [".223 Remington", "STANAG 30-round magazine"]
        self.p.guns.reload = lambda name: False
        self.p.game.state = lambda: {"wielding": "nothing"}
        self.p.game.ask = lambda line: self.asked.append(line) or {
            "ok": True, "items": [{"names": ["20 x .223 Remington", "STANAG 30-round magazine (30 x .223 Remington)"]}]}
        self.p.guns.arm()
        self.assertEqual(["take STANAG 30-round magazine", "take .223 Remington"], [a for a in self.asked if a.startswith("take")])

    def test_a_lighter_is_no_gun(self):
        """Aug 8: "with the lighter, 64 rounds loaded", he was to stand and fight a tough zombie."""
        told = {"M4 carbine+2": "Category: Guns\nRanged damage: 36\nSkill used: rifles", "lighter": "Category: Tools\nCharges: 64"}
        lines = ["|\\ firefighter belt > 2 tools: lighter [64/100 rounds], hammer", "++ vest > M4 carbine+2 [7/30 rounds]"]
        self.p.game.ask = lambda line: self.asked.append(line) or (
            {"ok": True, "inventory": lines} if line.startswith("inv") else {"ok": True, "info": told.get(line[5:], "")})
        self.assertEqual([(7, "M4 carbine+2")], self.p.guns.at_hand())
        self.p.guns.at_hand()
        self.assertEqual(2, sum(a.startswith("info") for a in self.asked))  # asked once of each

    def test_a_loaded_rifle_keeps_its_magazine_when_the_spare_one_is_empty(self):
        """Aug 7: seven rounds came out of the M4 for an empty magazine, and nothing said so until the next fight."""
        self.p.guns.feeds = lambda gun: ["5.56x45mm NATO M855", "STANAG 30-round magazine"]
        self.p.guns.fill = lambda: None
        self.p.game.state = lambda: {"wielding": "nothing"}
        for spare, loads in (("[0 rounds]", []), ("[7/30 rounds]", []), ("[22/30 rounds]", ["M4 carbine+1"])):
            tried = []
            self.p.guns.reload = lambda name: tried.append(name) or True
            self.p.game.ask = lambda line, n=spare: {"ok": True, "items": [], "inventory": [
                "wielding M4 carbine+1 [7/30 rounds]: STANAG 30-round magazine [7/30 rounds]", f"vest > 2 items: STANAG 30-round magazine {n}, whistle"]}
            self.p.guns.arm()
            self.assertEqual(loads, tried, spare)

    def test_loose_rounds_come_from_the_biggest_pile(self):
        shown = iter([[".223 Remington (15)"], ["5.56x45mm NATO M855 (87)"]])
        self.p.game.ask = lambda line: self.asked.append(line) or {"ok": True, "highlighted": next(shown)}
        self.p.guns.fullest({"text": ["Reload STANAG (0/30)", ".223 Remington (15)", "5.56x45mm NATO M855 (87)"], "highlighted": [".223 Remington (5)"]})
        self.assertEqual(["act UP", "act UP"], self.asked)

    def test_every_magazine_by_its_own_name(self):
        self.p.guns.at_hand = lambda: [(30, "M4 carbine+1"), (2, "Glock carry pistol")]
        self.p.guns.feeds = lambda gun: [".223 Remington", "STANAG 30-round magazine"] if "M4" in gun else ["Glock 9x19mm 10-round magazine"]
        left = {"STANAG 30-round magazine": 2}

        def reload(name):
            self.asked.append(name)
            left[name] = left.get(name, 0) - 1
            return left[name] >= 0
        self.p.guns.reload = reload
        self.p.guns.loose_rounds = lambda _gun: True
        self.p.guns.fill()
        self.assertEqual(["STANAG 30-round magazine"] * 3 + ["Glock 9x19mm 10-round magazine"], self.asked)

    def test_the_bag_that_came_into_the_hands_with_a_magazine_goes_back_on(self):
        mag, spear = "H&K USC 45 Carbine 10-round magazine", "fire-hardened wooden spear"
        hand, did = [spear], []
        self.p.guns.at_hand = lambda: [(10, "H&K USC 45 carbine+1")]
        self.p.guns.feeds = lambda _gun: [mag]
        self.p.game.state = lambda: {"wielding": hand[0]}

        def reload(_name):
            hand[0] = f"++ makeshift sling > 2 {mag}s"
            return False
        self.p.guns.reload = reload
        self.p.guns.loose_rounds = lambda _gun: True
        self.p.gear.put_on = lambda name: did.append(("on", name)) or True
        self.p.gear.wield = lambda name: did.append(("hand", name)) or True
        self.p.guns.fill()
        self.assertEqual([("on", "makeshift sling"), ("hand", spear)], did)

    def test_without_loose_rounds_no_magazine_is_taken_in_hand(self):
        mag = "H&K USC 45 Carbine 10-round magazine"
        self.p.guns.at_hand = lambda: [(10, "H&K USC 45 carbine+1")]
        self.p.guns.feeds = lambda _gun: [".45 ACP JHP", mag]
        self.p.guns.reload = lambda name: self.asked.append(name) or False
        self.p.game.state = lambda: {"wielding": "nothing"}
        for carried, lying, tried in (([f"makeshift sling > 2 {mag}s: 2 x {mag}"], [f"{mag} (3/10 .45 ACP JHP)", f"{mag} (3 x .45 ACP JHP)"], []),
                                      (["jumpsuit > 2 items: lighter, 12 x .45 ACP JHP"], [], [mag]), ([], ["7 x .45 ACP JHP"], [mag])):
            self.asked.clear()
            self.p.game.ask = lambda line, c=carried, f=lying: {"inventory": c} if line.startswith("inv") else {"items": [{"names": f}]}
            self.p.guns.fill()
            self.assertEqual(tried, self.asked)


class Window:
    """The aiming window over a few of them that come nearer with every look down the sights."""

    def __init__(self, *far, mode="semi-auto"):
        self.far, self.at, self.mode, self.open, self.asked = list(far), 0, mode, False, []
        self.stray = 10  # per cent that go by for every metre: less for a practised hand or a better weapon

    def __call__(self, line):
        self.asked.append(line)
        if line == "act fire":
            self.open = True
        elif line in ("act QUIT", "act FIRE"):
            self.open = False
        elif line == "act NEXT_TARGET":
            self.at = (self.at + 1) % len(self.far)
        elif line == "act AIM":
            self.far = [max(1, d - 2) for d in self.far]
        elif line == "act SWITCH_MODE":
            return {"ok": True, "category": "UILIST", "text": ["1 Immediate", "6 semi-auto", "7 auto"]}
        elif line.startswith("pick"):
            self.mode = {"pick 6": "semi-auto", "pick 7": "auto"}[line]
        elif line == "screen":
            d = self.far[self.at]
            return {"windows": [{"lines": [f"Range: {d}/60", f"Targets: {len(self.far)}", f"Firing mode: {self.mode} (1)", f"Miss: {int(min(99, d * self.stray))}%"]}]}
        return {"ok": True, "category": "TARGET" if self.open else "DEFAULTMODE", "creatures": [
            {"name": "zombie", "attitude": "hostile", "dist": d, "dx": d, "dy": 0, "health": "|||||"} for d in self.far]}


class Holding(unittest.TestCase):
    def setUp(self):
        self.p = pilot(Game())

    def hold(self, window, burst, pace=1):
        self.p.game.ask = window
        return self.p.guns.hold(burst, pace)

    def test_fires_once_when_the_nearest_is_there(self):
        w = Window(14, 9)
        self.assertTrue(self.hold(w, True))
        self.assertEqual((1, "auto", False), (w.at, w.mode, w.open))
        self.assertEqual(1, w.asked.count("act FIRE"))
        self.assertLessEqual(w.far[1], 2)

    def far_at_the_shot(self, burst=False, pace=1, stray=10):
        w = Window(16)
        w.stray = stray
        self.assertTrue(self.hold(w, burst, pace))
        return w.far[0]

    def test_the_distance_follows_skill_and_weapon(self):
        self.assertEqual(4, self.far_at_the_shot())
        self.assertEqual(12, self.far_at_the_shot(stray=3))  # a practised hand, or a better sight
        self.assertEqual(2, self.far_at_the_shot(burst=True))  # the later rounds of a burst stray
        self.assertEqual(2, self.far_at_the_shot(stray=25))

    def test_a_quick_one_is_shot_at_earlier(self):
        self.assertEqual(6, self.far_at_the_shot(stray=10, pace=3))

    def test_one_shot_for_a_weak_one(self):
        w = Window(5, mode="auto")
        self.assertTrue(self.hold(w, False))
        self.assertEqual("semi-auto", w.mode)

    def test_the_trigger_is_pulled_until_the_stuck_round_is_out(self):
        tries = iter(["DEFAULTMODE"] * 4 + ["TARGET"])

        def ask(line):
            self.p.game.asked = [*getattr(self.p.game, "asked", []), line]
            if line != "act fire":
                return {"ok": True, "category": "DEFAULTMODE"}
            return {"ok": True, "category": next(tries), "messages": ["Your M4 carbine malfunctions!"]}
        self.p.game.ask, self.p.game.state = ask, dict
        self.p.foes.hostiles = lambda *_a: []
        self.assertTrue(self.p.guns.unjam("M4 carbine"))
        self.assertEqual(5, self.p.game.asked.count("act fire"))

    def test_who_never_comes_is_not_shot_at(self):
        w = Window(12)
        answer = w.__call__
        self.p.game.ask = lambda line: answer("screen" if line == "act AIM" else line)
        self.assertFalse(self.p.guns.hold(False))
        self.assertFalse(w.open)


if __name__ == "__main__":
    unittest.main()

"""The den has its own food and water before he is shut in there, and nobody carries them off again."""
import re
import unittest

from pilot.days import day

from .fake import Game, pilot

MENU = ["| Name            CALORIES  QUENCH  JOY/MAX  SHELF LIFE"]


class House(Game):
    """Things lie on tiles here: @p lots is {(x, y): {name: [count, kcal]}}; fruit quenches."""

    def __init__(self, lots, **state):
        super().__init__(**state)
        self.lots, self.pack = lots, {}

    def near(self):
        return [(at, lot) for at, lot in self.lots.items() if max(abs(at[i] - self.s["pos"][i]) for i in (0, 1)) <= 1]

    def __call__(self, line):
        r = super().__call__(line)
        if line.startswith("look"):
            px, py, _z = self.s["pos"]
            far = int((re.match(r"look (\d+)", line) or [0, 6])[1])
            return {**r, "items": [{"dx": x - px, "dy": y - py, "names": [f"{n} x {name}" if n > 1 else name for name, (n, _k) in lot.items()]}
                                   for (x, y), lot in self.lots.items() if lot and max(abs(x - px), abs(y - py)) <= far]}
        if line == "act eat":
            return self.reply(category="INVENTORY", text=MENU + [f"| {name:<15} {k:+8}  {40 if 'fruit' in name else 0:+6}  {1:+7}  2 months" for _at, lot in self.near()
                                                                  for name, (_n, k) in lot.items() if k])
        if m := re.match(r"(take|drop) (\d+) (.*)", line):
            for lot in [lot for _at, lot in self.near()] if m[1] == "take" else [self.pack]:
                for name in [n for n in lot if m[3] in n]:
                    some = min(int(m[2]), lot[name][0])
                    to = self.pack if m[1] == "take" else self.lots.setdefault(tuple(self.s["pos"][:2]), {})
                    to[name] = [to.get(name, [0])[0] + some, lot[name][1]]
                    lot[name][0] -= some
                    if not lot[name][0]:
                        del lot[name]
                    return self.reply()
            return self.reply(ok=False, error="not there")
        return r


class Provisions(unittest.TestCase):
    DEN = (100, 90)

    def start(self, portions=5, stock=4., **lots):
        store = {"granola bar": [9, 220], "raw flour": [5, 0], "plastic canteen > 1L clean water": [4, 0], "plastic bottle": [3, 0], "water purification tablet": [7, 0], "aspirin": [20, 0], **lots}
        self.g = House({(100, 100): store})
        self.p = p = pilot(self.g)
        p.notes.den_file.write_text("[100, 90, 0]")
        p.notes.trips.update(portions=portions, stock=stock)
        p.foes.stalked = p.foes.heard = lambda *_a: False
        self.state = next(s for s in p.machine.made(day()) if s.name == "Provisions")
        return p

    def go(self):
        if wants := self.state.wanted(self.p.machine.now()):
            self.state.act(self.p.machine.now())
        return wants

    def den(self):
        return {name: n for name, (n, _k) in self.g.lots.get(self.DEN, {}).items()}

    def test_what_was_drunk_in_the_den_is_not_counted_on(self):
        """Aug 10: the three bottles drunk there on Aug 8 were "1.5 L of water left" while he grew very thirsty."""
        p = self.start()
        self.go()
        self.assertEqual(2., p.refuge.laid_by()[1])
        self.g.s.update(pos=[*self.DEN, 0], thirst="Very thirsty")
        self.g.lots[self.DEN] = {"plastic bottle": [3, 0]}
        p.water.drunk()
        self.assertEqual(0, p.refuge.laid_by()[1])
        self.assertEqual(4., p.notes.trips["stock"])  # what stands at the store he does not see from there
        p.notes.seen["100,90,0"] = ["plastic canteen > 1L clean water"]
        p.foes.stalked = lambda *_a: True
        p.mind.judge = lambda *_a, **_k: "wait"
        p.body.meet_needs()
        self.assertEqual(0, p.refuge.laid_by()[1], "looked for a drink and found none")

    def test_food_water_a_bottle_and_pills_are_laid_by(self):
        p = self.start()
        self.assertEqual("no food and no water in the den", self.go())
        self.assertEqual({"granola bar": 4, "plastic canteen > 1L clean water": 2, "plastic bottle": 1, "aspirin": 6, "water purification tablet": 3}, self.den())
        self.assertEqual((880, 2.), p.refuge.laid_by())
        p.notes.trips.update(portions=5, stock=4.)
        self.state.tried = -99
        self.assertIsNone(self.go(), "once is enough")

    def test_of_the_last_nothing_is_carried_about(self):
        self.start(portions=2, stock=2.)
        self.assertIsNone(self.go())

    def test_not_with_one_of_them_about_unless_he_was_let_out_for_it(self):
        p = self.start()
        p.foes.stalked = lambda *_a: True
        self.assertIsNone(self.go())
        p.refuge.errand = p.machine.now().hours
        self.assertTrue(self.go())
        self.assertIn("granola bar", self.den())

    def test_what_lies_there_stays_there_and_counts(self):
        p = self.start()
        self.go()
        p.notes.trips.update(portions=3, stock=2.)
        p.work.undisturbed = lambda line, *_a, **_k: self.g(line)
        self.g.asked.clear()
        p.water.bring_water()
        gathered = []
        p.wilds.gather = gathered.extend
        p.looting.clear_larders()
        self.assertEqual([], gathered + [a for a in self.g.asked if a.startswith("take")])
        p.notes.trips["counted"] = p.machine.now().hours
        self.assertEqual(5, p.kitchen.food_left())

    def test_rotten_food_counts_for_nothing(self):
        p = self.start()
        p.notes.trips["provisions"] = {"apple": 90}
        p.notes.seen["100,90,0"] = ["3 x apple (rotten)", "2 x apple"]
        self.assertEqual(180, p.refuge.laid_by()[0])

    def test_a_den_beside_the_store_needs_none(self):
        p = self.start()
        p.notes.den_file.write_text("[101, 100, 0]")
        self.assertIsNone(self.go())

    def test_without_water_for_the_den_something_juicy_goes_in(self):
        """Aug 10: hard cheese and no water in there; he slept till he was parched, with twenty cans of fruit at the store."""
        fruit = {"canned fruit": [6, 60], "hard cheese": [9, 220]}
        for stock, there, taken in ((0, {"hard cheese": [5, 220]}, True), (4., {"hard cheese": [5, 220]}, False),
                                    (0, {"hard cheese": [5, 220], "canned fruit": [2, 60]}, False)):
            with self.subTest((stock, there)):
                p = self.start(stock=stock, portions=15, **fruit)
                p.notes.trips["juicy"] = ["canned fruit"]
                p.notes.trips["provisions"] = {"hard cheese": 220, "canned fruit": 60}
                self.g.lots[self.DEN] = {k: list(v) for k, v in there.items()}
                p.notes.seen["100,90,0"] = [f"{n} x {name}" for name, (n, _k) in there.items()]
                before = self.den().get("canned fruit", 0)
                self.go()
                self.assertEqual(taken, self.den().get("canned fruit", 0) > before)


class Drawing(unittest.TestCase):
    def test_beside_the_toilet_he_draws_from_it_and_not_from_his_own_tile(self):
        g = House({(101, 100): {"water [2.75 L]": [1, 0]}})
        p = pilot(g)
        asked = p.game.ask
        p.game.ask = lambda line: {**asked(line), **({"windows": ["Examine terrain"]} if line == "act examine" else {})}
        try:
            p.water.draw()
        except Exception:
            pass
        self.assertIn("act " + p.combat.STEPS[1, 0], g.asked)

    def test_reading_the_messages_is_no_circle(self):
        p = pilot(Game())
        for _ in range(p.game.CIRCLES + 5):
            p.game.ask("messages 90")

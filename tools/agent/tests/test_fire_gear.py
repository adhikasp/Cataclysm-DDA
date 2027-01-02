"""What is made at the fire outside, and what stays in the woods."""
import unittest

from .fake import Game, pilot

SPEAR = "fire-hardened wooden spear"
NO_FIRE = "These tools are missing: nearby fire or torch"


class AtTheFire(unittest.TestCase):
    def setUp(self):
        self.game = Game(pos=[500, 500, 0])
        self.p = pilot(self.game)
        self.p.notes.trips["hearth"] = [501, 500, 0]
        self.p.gear.to_fire = lambda _at: True
        self.p.notes.at_base = lambda: True
        self.p.fire.fuel = lambda *_a, **_k: {(500, 500): {"long stick": 9}}

    def offered(self, missing):
        gear = {SPEAR: {"what": "a weapon, damage per second 8.6", "missing": missing}}
        self.p.game.ask = lambda _line: {"gear": gear}
        return list(self.p.gear.by_fire({"weather": "Clear"}, gear))

    def test_only_the_fire_is_missing(self):
        self.assertEqual([SPEAR], self.offered(NO_FIRE))

    def test_something_else_is_missing_too(self):
        self.assertEqual([], self.offered(NO_FIRE + " These components are missing: 1 long stick"))

    def test_the_fire_burns_already(self):
        """Aug 9: embers of the morning still glowed, nothing was missing beside them, and the spear was not offered."""
        known = {SPEAR: {"what": "a weapon", "missing": NO_FIRE}}
        self.p.game.ask = lambda _line: {"gear": {SPEAR: {"what": "a weapon", "pieces": ["long pointy stick", "nearby fire"]}, "bone shiv": {"what": "a weapon", "pieces": ["bone"]}}}
        self.assertEqual([SPEAR], list(self.p.gear.by_fire({"weather": "Clear"}, known)))

    def test_wood_first_when_little_is_left(self):
        done = []
        self.p.body.needs = lambda *_a: None
        self.p.fire.stock_wood = lambda _n: done.append("wood")
        self.p.kitchen.roast = lambda _tile, name: done.append(name)
        self.p.gear.make_by_fire(SPEAR, "a weapon")
        self.p.fire.fuel = lambda *_a, **_k: {(500, 500): {"stick": 3}}
        self.p.gear.make_by_fire(SPEAR, "a weapon")
        self.assertEqual([SPEAR, "wood", SPEAR], done)

    def test_thirsty_at_the_fire_she_goes_in_for_a_drink(self):
        """Aug 9: dehydrated beside the fire, five litres stood in the store, and "nothing at home against it"."""
        store, side, drunk = [480, 500, 0], [500, 500, 0], []
        self.p.notes.store_tile = lambda: store
        self.p.fire.fire_side = side
        self.p.notes.at_base = lambda: self.p.game.do("goto @{},{}".format(*self.p.notes.base_tile()))["ok"]
        self.p.body.treat = self.p.people.nurse = self.p.guns.fill = lambda *_a: None
        self.p.body.lean = lambda _s: False
        self.game.s["thirst"] = "Dehydrated"
        self.p.mind.handback = lambda *_a: self.fail("asked though there is water")

        def consume(_drink):
            if self.game.s["pos"] != store:
                return None
            drunk.append("clean water")
            self.game.s["thirst"] = ""
            return "clean water"
        self.p.kitchen.consume = consume
        self.p.body.meet_needs()
        self.assertEqual((["clean water"], side, side), (drunk, self.game.s["pos"], self.p.fire.fire_side))

    def test_raw_water_in_the_den_waits_for_the_morning_if_it_can_be_boiled_then(self):
        """Aug 23: two and a half litres drunk raw in one night, with the fire ring and its wood before the door."""
        b = self.p.body
        b.treat = self.p.people.nurse = self.p.guns.fill = self.p.notes.at_base = lambda *_a: None
        b.lean = lambda _s: False
        self.p.refuge.kept_in = lambda _s: "badly hurt"
        self.p.house.in_den = self.p.house.shut_in = lambda _s: True
        self.p.water.glasses = lambda clean: 0 if clean else 5
        self.p.mind.handback = lambda *_a, **_k: ["wait", 1]
        for thirst, steps, raw in (("Very thirsty", 12, False), ("Parched", 12, True), ("Very thirsty", None, True)):
            drunk = []
            self.p.refuge.boils = lambda _s, by_day=False, steps=steps: steps if by_day else None
            self.p.water.from_den = lambda _s, drunk=drunk: drunk.append("raw") or self.game.s.update(thirst="") or True
            self.game.s["thirst"] = thirst
            b.meet_needs()
            self.assertEqual(["raw"] if raw else [], drunk, (thirst, steps))

    def test_a_pill_comes_before_an_hour_of_work_on_the_water(self):
        """Aug 11: he sat over the tablets in unmanageable pain, next to eighteen aspirins."""
        b, did = self.p.body, []
        b.treat = self.p.people.nurse = self.p.guns.fill = self.p.notes.at_base = lambda *_a: None
        b.lean = lambda _s: False
        self.p.refuge.kept_in = lambda _s: None
        self.p.house.in_den = self.p.house.shut_in = lambda _s: True
        self.p.water.from_den = lambda _s: did.append("water") or self.game.s.update(thirst="") or True

        def activity(line, **_k):
            if line == "eat aspirin":
                did.append("pill")
                self.p.game.messages.append("You take some aspirin.")
                return True
            return False
        self.p.work.activity = activity
        self.game.s.update(thirst="Very thirsty", pain="Unmanageable pain")
        b.meet_needs()
        self.assertEqual(["pill", "water"], did)

    def test_back_to_the_fire_when_a_meal_led_away_from_it(self):
        """Counting the water left took her down to the store; she drank there, and the spear waited at the fire."""
        side = [500, 500, 0]
        self.p.fire.fire_side = side
        self.p.refuge.kept_in = lambda _s: False
        self.p.notes.at_base = lambda: self.p.game.do("goto @{},{}".format(*self.p.notes.base_tile()))["ok"]
        self.p.body.meet_needs = lambda: self.game.s.update(pos=[480, 500, 0])
        self.p.body.needs()
        self.assertEqual(side, self.game.s["pos"])

    def test_not_in_the_rain_and_not_without_wood(self):
        gear = {SPEAR: {"what": "a weapon", "missing": NO_FIRE}}
        self.assertEqual({}, self.p.gear.by_fire({"weather": "Light rain"}, gear))
        self.p.fire.fuel = lambda *_a, **_k: {}
        self.assertEqual({}, self.p.gear.by_fire({"weather": "Clear"}, gear))

    def fetched(self, seen, weapons=()):
        """@return what was asked of the game to have a long stick beside the fire"""
        lines, reply = [], self.game.reply
        self.p.notes.seen = seen
        self.p.walking.to_floor = lambda _at: True
        self.p.notes.note_items = lambda _r: None

        def call(line):
            lines.append(line)
            return {**reply(), "weapons": list(weapons)}
        self.p.game.ask = self.p.game.do = call
        self.p.work.undisturbed = lambda line: lines.append(line) or True
        self.p.gear.shaft([501, 500, 0])
        return [line for line in lines if line.startswith("haul ")]

    def test_a_long_stick_is_fetched_for_a_new_spear(self):
        """Aug 9: a rock in hand, and the sharpened long stick lay in the next room."""
        far = {"470,500,0": ["5 x long stick"], "490,500,0": ["|\\ long pointy stick"], "495,500,-1": ["long stick"], "505,500,0": ["2 x burnt long stick"]}
        self.assertEqual(["haul long pointy stick"], self.fetched(far))
        self.assertEqual(["haul long stick"], self.fetched({"470,500,0": ["5 x long stick"]}))
        self.assertEqual([], self.fetched({"400,500,0": ["5 x long stick"]}))  # not half a day's walk for it
        self.assertEqual([], self.fetched({**far, "502,500,0": ["long stick"]}))  # one lies there
        self.assertEqual([], self.fetched(far, ["fire-hardened wooden spear (wielded): damage"]))


class Acorns(unittest.TestCase):
    def left(self, level, home):
        game = Game(pos=[500, 500, 0])
        game.s["skills"] = {"food handling": level}
        p = pilot(game)
        p.inventory.at_home = lambda _what: home
        return p.wilds.worth_taking(["3 x handfuls of acorns", "handful of huckleberries"])

    def test_no_poisonous_berries_and_a_pot_before_all_else_while_there_is_none(self):
        """Jul 31: 76 elderberries lay at home, toxic raw, and there was nothing to cook them in."""
        p = pilot(Game())
        for pots in (0, 1):
            p.inventory.at_home = lambda pattern: pots if pattern == p.kitchen.COOKS else 0
            took = p.wilds.worth_taking(["2 x handfuls of elderberries", "handful of huckleberries"])
            self.assertEqual(2 if pots else 1, len(took))
            self.assertEqual(not pots, p.inventory.worth("cast-iron frying pan") >= p.inventory.FINE)
            self.assertLess(p.inventory.worth("flower pot"), p.inventory.FINE)

    def test_they_stay_where_they_lie(self):
        self.assertEqual(["handful of huckleberries"], self.left(2, 300))

    def test_unless_he_can_cook_them_or_has_few(self):
        self.assertEqual(2, len(self.left(3, 300)))
        self.assertEqual(2, len(self.left(2, 0)))


class Picked(unittest.TestCase):
    def test_what_lies_there_in_numbers_is_asked_for_by_its_bare_name(self):
        """Aug 16: "take 20 x wild herbs" was "not there: x wild herbs", and so were eggs and mushrooms, five hundred times."""
        p, asked = pilot(Game()), []
        p.game.ask = lambda _cmd, *_a: {"category": "DEFAULTMODE", "messages": ["You harvest: wild herbs."]}
        p.game.do = lambda cmd: asked.append(cmd) or {"items": [{"names": ["200 x wild herbs", "20 x wild garlic (fresh)", "3 x painted turtle egg (fresh)"]}]}
        p.game.state = lambda: {"pos": [500, 500, 0]}
        p.gear.heed_room = lambda _r: None
        p.wilds.worth_taking = lambda names: names
        self.assertTrue(p.wilds.pick_plant([501, 500]))
        self.assertEqual(["take wild garlic", "take painted turtle egg"], asked[1:])  # herbs feed nobody, and 200 of them took the room of four handfuls of berries


class Bags(unittest.TestCase):
    """Jul 31: the first stalk of a cattail, 60 cm long, fitted in no bag, and he went home from a bank full of roots."""

    def full(self, free):
        p = pilot(Game())
        p.inventory.things = lambda: ([], 0, free)
        p.gear.full_bags = True
        return p.wilds.bags_full()

    def test_one_long_thing_does_not_fill_them(self):
        self.assertFalse(self.full(8.5))
        self.assertTrue(self.full(.2))

    def test_the_stalks_stay_and_the_roots_come_along(self):
        self.assertEqual(["cattail rhizome"], pilot(Game()).wilds.worth_taking(["3 x cattail stalk", "cattail rhizome"]))


if __name__ == "__main__":
    unittest.main()

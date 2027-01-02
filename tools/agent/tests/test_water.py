"""Water: a trip that starts out there goes straight to the tap next door."""
import unittest

from pilot.errands import OFFERS, Task
from pilot.part import Stop

from .fake import Game, pilot


class Water(unittest.TestCase):
    def setUp(self):
        self.p = pilot(Game(pos=[1496, 921, 0], thirst="Very thirsty"))
        self.p.notes.base_tile = lambda: [1473, 1047, 0]
        self.p.notes.trips["water"] = [[1541, 1066, 0], [1494, 916, 0]]  # a pond near home, a tap next door

    def test_he_counts_the_store_from_afar(self):
        self.p.house.home = lambda *_a: self.fail("walked home to count bottles")
        self.assertEqual(self.p.water.litres(), 0)
        self.p.notes.trips["stock"] = 3.5
        self.assertEqual(self.p.water.litres(), 3.5)

    def test_a_short_menu_stands_in_two_columns(self):
        """At the fire the tin can stood in the second column of the unload menu, and the pot was never emptied."""
        columns, at = [["flag jumpsuit", "flashlight"], ["tupperware > shiv"], ["jerrycan > water", "medium tin can > clean water"]], [0, 0]

        def ask(line):
            if line == "act RIGHT":
                at[:] = [(at[0] + 1) % 3, 0]
            elif line == "act DOWN":
                at[1] = (at[1] + 1) % len(columns[at[0]])
            return {"category": "INVENTORY", "highlighted": [columns[at[0]][at[1]]]}

        game, asked = self.p.game, []
        game.ask = lambda line: asked.append(line) or ask(line)
        self.assertTrue(game.choose(r"\btin can > ", ask("")))
        self.assertEqual("act CONFIRM", asked[-1])
        at[:] = [0, 0]
        self.assertFalse(game.choose("kettle", ask("")))

    def test_a_report_walks_nowhere(self):
        """Aug 11: one step beside the store the morning report wanted to walk there, was not allowed to, and all stood still."""
        self.p = pilot(Game(pos=[1473, 1046, 0]))
        self.p.notes.base_tile = lambda: [1473, 1047, 0]
        self.p.machine.refused = lambda line: "report may not go there: no walks" if line.startswith("goto") else None
        self.p.house.home = lambda *_a: self.fail("walked")
        self.p.water.drunk = lambda: setattr(self.p.water, "stock", 2.5)
        self.assertEqual(self.p.water.litres(), 2.5)

    def test_what_he_drank_at_the_store_is_gone(self):
        """He emptied the last two bags, was shut in the den, and 1.0 L were counted on for hours."""
        for pos, lying, left in (([1473, 1048, 0], [], 0), ([1473, 1048, 0], ["plastic bag > 500 mL clean water"], .5),
                                 ([1480, 1047, 0], [], 1)):
            p = pilot(Game(pos=pos, thirst="Thirsty", hunger=""))
            p.notes.base_tile = lambda: [1473, 1047, 0]
            p.notes.trips["stock"] = p.water.stock = 1
            p.kitchen.pantry = lambda: ([("clean water (500mL)", 0, 50, 0, False)], 0, {"category": "INVENTORY"})
            p.game.choose = lambda *_a, p=p, **_k: p.game.messages.append("You drink your clean water.") or True
            p.work.activity = lambda *_a, **_k: True
            usual = p.game.ask
            p.game.ask = lambda line, *a, usual=usual, pos=pos, lying=lying, **k: {
                "ok": True, "center": pos, "features": [], "items": [{"dx": -1, "dy": 0, "names": lying}] if lying else []
            } if line.startswith("look") else usual(line, *a, **k)
            self.assertTrue(p.kitchen.consume(True))
            p.walking.away = lambda _s: True  # in the den, or out: what is remembered counts
            self.assertEqual(p.water.litres(), left, (pos, lying))

    def test_no_trip_into_those_at_the_house(self):
        """Very thirsty at nine in the morning, blows at the wall a while before: the trip opened the fences by itself."""
        four = [{"name": "tough zombie", "attitude": "hostile", "health": "|||||", "dist": 9, "dx": 9, "dy": 0}]
        for case, goes in (({}, True), ({"heard": True}, False), ({"creatures": four}, False), ({"stalked": 1}, False), ({"stalked": 3}, True),
                           ({"heard": True, "thirst": "Dehydrated"}, True), ({"heard": True, "let_out": True}, True),
                           ({"heard": True, "pos": [1496, 921, 0]}, True)):
            with self.subTest(case):
                p, went = pilot(Game(**{"pos": [1473, 1047, 0], "thirst": "Very thirsty", "creatures": case.get("creatures", []),
                                        **{k: v for k, v in case.items() if k in ("thirst", "pos")}})), []
                p.notes.base_tile = lambda: [1473, 1047, 0]
                p.foes.heard = lambda _s, case=case: case.get("heard", False)
                now = p.sky.hours(p.game.state())
                p.notes.trips["stalked"] = now - case.get("stalked", 99)
                p.notes.trips["let_out"] = now if case.get("let_out") else -99
                p.water.water_left = lambda: 0
                p.notes.trips["water"] = [[1541, 1066, 0]]
                p.water.fetch_water = lambda went=went: went.append(1)
                offer = next(o for o in OFFERS if o.name == "water")  # picked from the day's list it was refused, and the pilot stood still
                self.assertEqual(goes, bool(offer.of(p)))
                try:
                    p.water.provide(True)
                except Stop as why:
                    self.assertIn("no trip for water yet", str(why))
                self.assertEqual(goes, bool(went))

    def test_no_trip_when_they_are_seen_while_he_shuts_the_doors(self):
        """Aug 6: he hid from a runner 16 m off, and the next thing was the question where to fetch water."""
        for thirst, asks in (("Very thirsty", False), ("Dehydrated", True)):
            with self.subTest(thirst):
                p, asked = pilot(Game(pos=[1473, 1047, 0], thirst=thirst)), []
                p.notes.base_tile = lambda: [1473, 1047, 0]
                p.notes.trips["water"] = [[1541, 1066, 0]]
                p.house.home = p.house.to_den = p.water.big_bag = p.notes.keep_save = p.body.needs = p.gear.stash = lambda *_a: None
                p.work.undisturbed = lambda *_a, **_k: True
                p.water.empties, p.water.water_left = lambda *_a: ["glass jar"] * 3, lambda: 0
                p.places.way_facts = lambda x, y: "a short way"
                p.house.left_open = lambda _s: [[1470, 1052]]
                p.house.lock_up = lambda p=p: setattr(p.house, "put_off", "the zombie runner is 16 m off")
                p.mind.judge = lambda _k, told, *_a, asked=asked, **_m: asked.append(told) or "wait"
                if asks:
                    p.water.fetch_water()
                    self.assertIn("the zombie runner is 16 m off", asked[0])
                else:
                    with self.assertRaisesRegex(Stop, "no trip for water yet.*runner is 16 m off"):
                        p.water.fetch_water()
                    self.assertEqual([], asked)

    def test_full_bottles_seen_are_a_place_to_get_water(self):
        """Aug 10: toilets and ponds were named to the thirsty, and not the three sealed bottles noted next door."""
        sealed = "plastic bottle⁺ (sealed) > 500mL mineral water"
        for seen, at, offered in (([f"3 x {sealed}"], "1480,1020,0", True), (["plastic bottle > 500mL water", "plastic bottle"], "1480,1020,0", False),
                                  ([sealed], "1180,1020,0", False)):
            with self.subTest((seen, at)):
                p, asked, went = pilot(Game(pos=[1473, 1047, 0], thirst="Dehydrated")), [], []
                p.notes.base_tile = lambda: [1473, 1047, 0]
                p.notes.trips["water"] = [[1541, 1066, 0]]
                p.notes.seen = {at: seen}
                p.house.home = p.house.to_den = p.water.big_bag = p.notes.keep_save = p.body.needs = p.gear.stash = lambda *_a: None
                p.water.empties, p.water.water_left = lambda *_a: ["glass jar"] * 3, lambda: 0
                p.places.way_facts, p.places.avoided = lambda x, y: "a short way", lambda *_a: False
                p.looting.fetch_from = lambda x, y, _lots, went=went: went.append((x, y))
                p.mind.judge = lambda _k, _t, _q, options, rule, asked=asked, **_m: asked.append((options, rule)) or (rule if offered else "wait")
                p.water.fetch_water()
                self.assertEqual(offered, "1.5 L in all" in asked[0][0].get("bottles_1", ""))
                self.assertEqual("bottles_1" if offered else "water_1", asked[0][1])
                self.assertEqual([(1480 // 24, 1020 // 24)] * offered, went)

    def test_empty_bottles_seen_are_fetched_while_few_are_at_home(self):
        """Sep 1: a can of raw water and one jar: half of every litre that was boiled went onto the ground."""
        for lying, offered in ((["plastic jerrycan > 4.75L water", "0.5 L glass jar > clean water"], 1), (["gallon jug", "plastic jerrycan"], 1),
                               (["2 x gallon jug", "plastic jerrycan"], 0), (["3 x gallon jug > clean water"], 0)):
            with self.subTest(lying):
                p = pilot(Game(pos=[3973, 2392, -1]))
                p.notes.base_tile = lambda: [3973, 2392, -1]
                ask = p.game.ask
                p.game.ask = lambda line, lying=lying, ask=ask: {"items": [{"names": lying}]} if line == "look 1" else \
                    {"inventory": []} if line.startswith("inv") else ask(line)
                p.places.way_facts, p.places.avoided = lambda *_a: "a short way", lambda *_a: False
                p.notes.trips["owned"] = {"150,101": "a commune"}
                p.notes.seen = {"3946,2345,0": ["glass bottle", "rock"], "3952,2341,0": ["very small plastic bottle"], "3603,2431,0": ["plastic canteen"],
                                "4024,2370,1": ["glass bottle"], "3974,2391,0": ["plastic bottle"], "3613,2465,0": ["plastic bottle > 1L ammonia"]}
                trips = p.water.vessel_trips()
                self.assertEqual(offered, len(trips))
                self.assertTrue(all("the empty glass bottle seen there" in what for what, _go in trips))

    def test_the_day_is_told_of_blows_at_the_house(self):
        """Aug 6: five blows outside, an empty larder, and picking berries was the default, without a word of the blows."""
        for noise, default in ((["10:00:00 AM From the north you hear whump!"], "stay"), ([], "forage_1")):
            with self.subTest(default):
                p, asked = pilot(Game(pos=[1473, 1047, 0], thirst="")), []
                p.notes.base_tile = lambda: [1473, 1047, 0]
                p.house.breach = p.notes.keep_save = lambda *_a: None
                p.kitchen.food_left, p.looting.clear_larders = lambda: 0, lambda: None
                p.foes.recent = lambda _s, _m, noise=noise: [line.partition("M ")[2] for line in noise]
                p.water.water_left, p.errands.houses = lambda: 0, lambda *_a, **_k: {}
                p.errands.tasks = lambda _s: {"forage_1": Task("pick berries, nothing dangerous is known there", lambda: None)}
                p.mind.judge = lambda _k, told, _q, _o, rule, asked=asked, **_m: asked.append((told, rule)) or "stay"
                p.errands.errand(p.game.state())
                told, rule = asked[0]
                self.assertEqual(default, rule)
                self.assertEqual(bool(noise), "NOT QUIET OUTSIDE: groans or blows" in told)

    def test_a_lone_groan_does_not_keep_the_dry_from_water(self):
        """Aug 6: a groan every ten minutes from somewhere in town, and water was not offered from nine till noon."""
        groan, blow = "From the west you hear growling.", "From the north you hear whump!"
        for noise, thirst, stock, kept in (([groan], "Very thirsty", 0, False), ([groan], "Very thirsty", 2, True), ([groan], "Thirsty", 0, True),
                                           ([groan] * 3, "Very thirsty", 0, True), ([blow], "Very thirsty", 0, True), ([], "Thirsty", 2, False)):
            with self.subTest((noise, thirst, stock)):
                p = pilot(Game(pos=[1473, 1047, 0], thirst=thirst))
                p.notes.base_tile = lambda: [1473, 1047, 0]
                p.notes.trips["stock"] = stock  # a pilot only just started has counted nothing yet
                p.foes.recent = lambda _s, _m, noise=noise: noise
                self.assertEqual(kept, bool(p.water.kept_from(p.game.state())))

    def test_a_spare_bag_makes_room_for_the_jugs(self):
        """Aug 23: a second sling with a lantern in it filled half of the worn one."""
        p, done = self.p, []
        sling = ["makeshift sling > 2 items [6.5 of 10.0 L]: |\\ makeshift sling > electric lantern (off), plastic tupperware > bone shiv"]
        p.game.ask = lambda _line: {"items": [{"names": ["gallon jug"]}], "inventory": sling}
        p.work.undisturbed = lambda line, **_k: done.append(line) or True
        p.water.large_first()
        self.assertEqual(["drop electric lantern"], done)

    def test_small_bottles_make_room_for_the_jugs(self):
        """Aug 22: a sling of 10 L full of small bottles, and 7.5 L of jugs stayed at home."""
        sling = ["makeshift sling > 7 items [9.1 of 10.0 L]: 2 x H&K magazine, glass bottle > water, plastic tupperware > 750mL water, "
                 "2 x plastic bottle, glass jar > clean water"]
        for lying, dropped in ((["2 x half gallon jug"], ["drop 1 glass bottle, 1 plastic tupperware, 2 plastic bottle"]), (["glass jar"], []),
                               (["plastic jerrycan"], ["drop 1 glass bottle, 1 plastic tupperware, 2 plastic bottle"])):
            with self.subTest(lying):
                p, done = self.p, []
                p.game.ask = lambda line, lying=lying: {"items": [{"names": lying}], "inventory": sling}
                p.work.undisturbed = lambda line, done=done, **_k: done.append(line) or True
                p.water.large_first()
                self.assertEqual(dropped, done)

    def test_he_goes_to_the_near_one(self):
        p, went = self.p, []
        p.house.home = p.house.to_den = lambda *_a: went.append("home")
        p.walking.go = lambda where: None
        p.walking.walk_to = lambda at: went.append(at)
        p.water.fill = lambda: went.append("fill")
        p.places.way_facts = lambda x, y: "a short way"
        p.mind.judge = lambda _k, _s, _q, options, default, **_more: default
        p.notes.keep_save = p.body.needs = p.gear.stash = lambda *_a: None
        p.water.fetch_water()
        self.assertEqual(went, [[1494, 916, 0], "fill", "home"])

    def test_a_can_that_fits_no_bag_is_dragged(self):
        """Aug 29: the can of ten litres did not fit the sling of ten, and the walk brought home one litre and a quarter."""
        for lying, carried, tow in ((["plastic jerrycan", "glass jar"], "glass jar", "plastic jerrycan"), (["plastic jerrycan"], "steel jerrycan", None),
                                    (["glass jar"], "plastic tupperware", None), (["plastic jerrycan > 10L water"], "glass jar", None)):
            with self.subTest(lying=lying, carried=carried):
                p, did = pilot(Game(pos=[1473, 1047, 0], thirst="Thirsty")), []
                p.notes.base_tile = p.notes.store_tile = lambda: [1473, 1047, 0]
                p.notes.trips["water"] = [[1541, 1066, 0]]
                usual = p.game.ask

                def ask(line, *a, lying=lying, carried=carried, did=did, usual=usual, **k):
                    if line.startswith("haul"):
                        did.append(line)
                        return {"ok": True}
                    if line.startswith("look 1"):
                        return {"ok": True, "center": [1473, 1047, 0], "features": [], "items": [{"dx": 0, "dy": 0, "names": lying}]}
                    return {"inventory": ["sling > 1 item: " + carried]} if line.startswith("inv") else usual(line, *a, **k)
                p.game.ask = ask
                p.house.home = lambda did=did: did.append("home")
                p.house.to_den = p.notes.keep_save = p.body.needs = p.gear.stash = p.water.large_first = p.water.big_bag = lambda *_a: None
                p.work.undisturbed = lambda *_a, **_k: True
                p.walking.go = lambda _where, did=did: did.append("go")
                p.walking.walk_to = lambda _at, *_a: None
                p.water.fill = lambda did=did: did.append("fill")
                p.water.water_left = lambda: 0
                p.places.way_facts = lambda x, y: "a short way"
                p.mind.judge = lambda _k, _s, _q, options, default, **_more: default
                p.water.fetch_water()
                while did[0] == "home":
                    did.pop(0)
                self.assertEqual(did, ["haul " + tow, "go", "haul", "fill", "haul " + tow, "home", "haul"] if tow else ["go", "fill"])

    def test_no_waiting_beside_a_shelf(self):
        p, asked = self.p, []
        usual = p.game.do

        def do(line, *a, **k):
            asked.append(line)
            return {"ok": False, "error": "You can't travel there."} if line.startswith("goto @1495,923") else usual(line, *a, **k)
        p.game.do = do
        with self.assertRaises(Stop):
            p.walking.walk_to([1495, 923, 0])
        self.assertNotIn("act pause 60", asked)

    def test_stopped_at_deep_water_he_goes_only_the_rest_of_the_way(self):
        for stopped_at, rest in (([1545, 1065, 0], []), ([1510, 1065, 0], ["travel 2 0"])):
            g, asked = Game(pos=[1496, 980, 0]), []
            p = pilot(g)

            def do(line, *a, usual=p.game.do, **k):
                if not line.startswith("travel"):
                    return usual(line, *a, **k)
                asked.append(line)
                if len(asked) > 1:
                    return {"ok": True}
                g.s["pos"] = stopped_at
                return {"ok": True, "stopped": "deep water ahead"}
            p.walking.ashore = lambda _s: None
            s = p.game.state()
            p.game.do = do
            self.assertTrue(p.walking.travel("2 4", s)["ok"])
            self.assertEqual(asked[1:], rest)


if __name__ == "__main__":
    unittest.main()


class Bottled(unittest.TestCase):
    """Aug 8: with thirteen empty bottles and not a drop at home he left three full ones of mineral water in a kitchen next door."""
    FULL = "3 x plastic bottle⁺ (sealed) > 500mL mineral water"

    def setUp(self):
        self.p = pilot(Game(thirst="", hunger=""))
        x, y, z = self.p.game.state()["pos"]
        self.p.notes.base_tile = lambda: [x - 60, y, z]
        self.p.notes.seen.clear()
        self.p.notes.seen[f"{x - 60},{y},{z}"] = ["13 x plastic bottle"]

    def test_a_full_bottle_is_not_one_more_empty(self):
        worth = self.p.inventory.worth
        self.p.inventory.at_home = lambda _what: 13
        self.p.notes.trips["stock"] = 0
        dry = worth(self.FULL)
        self.assertGreater(dry, 5 * worth("plastic bottle"))
        self.p.notes.trips["stock"] = 30
        self.assertLess(worth(self.FULL), dry)

    def test_what_was_left_is_fetched(self):
        x, y, z = self.p.game.state()["pos"]
        self.p.notes.seen[f"{x},{y},{z}"] = [self.FULL]
        self.assertEqual([[(x, y, [self.FULL])]], list(self.p.looting.food_seen().values()))

    def test_it_is_gone_back_for_when_the_house_is_dry(self):
        x, y, z = self.p.game.state()["pos"]
        self.p.notes.seen[f"{x},{y},{z}"] = [self.FULL]
        self.p.notes.trips["fetched"] = {f"{x // 24},{y // 24}": self.p.sky.hours(self.p.game.state()) - 48}
        self.p.notes.trips["stock"] = 6
        self.assertFalse(self.p.looting.food_seen())  # been there two days ago, and there is enough at home
        self.p.notes.trips["stock"] = 0
        self.assertTrue(self.p.looting.food_seen())

    def test_it_counts_as_water_that_needs_no_fire(self):
        self.assertEqual(1.5, self.p.water.counted([{"names": [self.FULL]}]))
        self.assertNotRegex("500mL mineral water", self.p.water.RAW_WATER)
        self.p.water.glasses = lambda kind: 6 if kind == "mineral" else 0
        self.assertEqual(6, self.p.water.drinkable())

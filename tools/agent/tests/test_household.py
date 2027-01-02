"""Wood, water and meals at home."""
import re
import unittest

from pilot.part import Stop

from .fake import ZOMBIE, Game, pilot

MAKING = "in progress clean water"


class Household(unittest.TestCase):
    def setUp(self):
        self.game = Game(outside=True)
        self.pilot = pilot(self.game)
        self.take_starter, self.pilot.fire.take_starter = self.pilot.fire.take_starter, lambda: True

    def trees(self, *at):
        """Young trees, listed only when they are asked for by name; what smashing does to them, the test says."""
        self.standing = set(at)
        answer = Game.__call__

        def call(line):
            r = answer(self.game, line)
            if line.startswith("look") and line.endswith("young tree"):
                x, y = self.game.s["pos"][:2]
                far = int(line.split()[1])
                r["features"] = [{"dx": a - x, "dy": b - y, "name": "young tree"} for a, b in self.standing if max(abs(a - x), abs(b - y)) <= far]
            return r
        self.pilot.game.ask = self.pilot.game.do = call
        self.pilot.work.undisturbed = lambda line, **_more: call(line)

    def test_a_young_tree_is_cut_first(self):
        self.trees((105, 100), (110, 100))
        self.pilot.crafts.smash_on = lambda tile, name: self.standing.discard(tuple(map(int, tile[1:].split(","))))
        self.assertTrue(self.pilot.fire.firewood())
        self.assertEqual({(110, 100)}, self.standing)

    def test_wood_is_stocked_by_day_beside_the_fire_place(self):
        fire, (x, y, z) = self.pilot.fire, self.game.s["pos"]
        self.trees((x + 5, y), (x + 40, y))  # the near ones are soon used up
        fire.notes.trips["hearth"] = [x + 1, y, z]
        fire.walking.to_floor = lambda _at: True
        fire.house.home = lambda: None
        offered = [do for text, do in fire.wood_rounds() if "young trees" in text]
        self.assertEqual([fire.stock_wood], offered)
        fire.water.glasses = lambda clean: 0 if clean else 8
        self.assertIn("8 glasses of raw water", fire.wood_rounds()[0][0])

        def smash(tile, _name):
            at = tuple(map(int, tile[1:].split(",")))
            self.standing.discard(at)
            fire.notes.seen["{},{},{}".format(*at, z)] = ["2 x long stick", "3 x splintered wood"]
        self.pilot.crafts.smash_on = smash
        fire.game.do("state")
        fire.notes.trips["cook_later"] = 1  # put off: there was no wood
        offered[0]()
        self.assertEqual(set(), self.standing)
        self.assertNotIn("cook_later", fire.notes.trips)
        self.standing.add((x - 60, y))  # not seen from the fire place, only from the west side of the house
        fire.stock_wood()
        self.assertEqual(set(), self.standing)
        self.assertNotIn("treeless", fire.notes.trips)
        fire.stock_wood()  # no tree is left
        self.assertEqual([], [1 for text, _do in fire.wood_rounds() if "young trees" in text])

    def test_trees_are_broken_with_the_club_and_tried_again_when_too_weak(self):
        fire, (x, y, z) = self.pilot.fire, self.game.s["pos"]
        self.trees((x + 5, y))
        fire.notes.trips["hearth"] = [x + 1, y, z]
        self.game.s["wielding"] = "fire-hardened wooden spear"
        hands, struck = [], []
        crafts = self.pilot.crafts
        crafts.fetch_heavy = lambda: re.search(crafts.HEAVY, "cudgel")
        crafts.gear.wield = lambda w: self.game.s.update(wielding=w) or hands.append(w) or True
        crafts.gear.recover = crafts.gear.wield
        crafts.smash_on = lambda _tile, _name: struck.append(self.game.s["wielding"])
        fire.walking.to_floor = lambda _at: True
        fire.house.home = lambda: None
        fire.stock_wood()
        self.assertEqual({"cudgel"}, set(struck))
        self.assertEqual(["cudgel", "fire-hardened wooden spear"], hands)
        self.assertEqual(set(), fire.combat.holds)  # it may break once he is stronger
        self.assertEqual(36, fire.sky.hours(self.game("state")) - fire.notes.trips["treeless"])

    def test_loose_wood_on_the_floor_above_is_dragged_to_the_fire_place(self):
        """Aug 26: twenty heaps lay around the trees broken before, the store was a floor below, and nothing was boiled for want of wood."""
        fire, (x, y, z) = self.pilot.fire, self.game.s["pos"]
        self.trees()
        fire.notes.trips["hearth"] = [x + 1, y, z]
        fire.notes.trips["treeless"] = fire.sky.hours(self.game("state"))
        fire.notes.base_tile = lambda: [x, y, z - 1]
        fire.notes.seen.update({f"{x + 20},{y},{z}": ["3 x long stick", "2 x splintered wood"], f"{x},{y + 25},{z}": ["stick"],
                                f"{x + 80},{y},{z}": ["5 x long stick"]})
        fire.house.home = lambda: None
        (text, do), = fire.wood_rounds()
        self.assertIn("about 11 pieces lie loose", text)
        places, grabbed = [], []
        here = self.game.s

        def go(line, **_more):
            if line.startswith("goto"):
                here["pos"] = [*map(int, re.findall(r"-?[0-9]+", line)[:2]), z]
                places.append(here["pos"][:2])
        fire.work.undisturbed = go
        fire.cut_around = lambda _side: False
        fire.walking.grab = lambda names, _to=None: grabbed.append((here["pos"][:2], names)) or {"ok": True}
        do()
        self.assertEqual([([x + 20, y], "long stick, splintered wood")], grabbed)
        self.assertEqual([x + 1, y], places[-1])
        self.assertEqual([], fire.wood_rounds())

    def test_nothing_is_carried_to_a_fire_place_without_wood(self):
        kitchen, (x, y, z) = self.pilot.kitchen, self.game.s["pos"]
        kitchen.notes.seen.clear()
        kitchen.notes.wooden = lambda _z: []
        kitchen.sky.dark = lambda *_a: False
        asked = []
        kitchen.fire.stock_wood = asked.append
        self.assertFalse(kitchen.wood_first([x + 1, y, z + 1]))
        self.assertEqual([2], asked)
        self.assertIn("woodless", kitchen.notes.trips)
        kitchen.fire.stock_wood = lambda _n: kitchen.notes.seen.update({f"{x + 2},{y},{z + 1}": ["2 x long stick"]})
        self.assertTrue(kitchen.wood_first([x + 1, y, z + 1]))

    def test_an_enemy_near_is_no_lack_of_trees(self):
        """Aug 22: a tough zombie stood by the house, and for two days there were "no young trees"."""
        fire, (x, y, z) = self.pilot.fire, self.game.s["pos"]
        self.trees((x + 5, y))
        fire.notes.trips["hearth"] = [x + 1, y, z]
        fire.walking.to_floor = lambda _at: True
        fire.house.home = lambda: None
        fire.cut_around = lambda _side: False
        self.game.s["creatures"] = [{**ZOMBIE, "dist": 12, "dx": 12}]
        fire.stock_wood()
        self.assertEqual(47, fire.sky.hours(self.game("state")) - fire.notes.trips["treeless"])

    def test_a_little_raw_water_is_boiled_when_nothing_else_is_there(self):
        water = self.pilot.water
        for raw, clean, worth in (3, 0, True), (3, 2, False), (4, 9, True), (0, 0, False):
            water.glasses = lambda c, raw=raw, clean=clean: clean if c else raw
            self.assertEqual(worth, water.worth_boiling(), (raw, clean))

    def test_a_puddle_is_no_water_to_drink(self):
        kitchen = self.pilot.kitchen
        names = ["clean water (dirty) [6.50 L]", "clean water (dirty) [2.75 L]", "0.5 L glass jar > 500mL clean water"]
        kitchen.game.ask = lambda _c: {"items": [{"dx": 0, "dy": 0, "names": names}]}
        self.assertEqual(2, kitchen.at_hand("clean water"))

    def test_small_eggs_of_many_kinds_are_no_meal(self):
        kitchen = self.pilot.kitchen
        raw = next(raw for raw, dish, _own in kitchen.DISHES if dish == "boiled egg")
        few = ["14 x sparrow egg", "4 x American robin egg (rotten)", "3 x American robin egg", "5 x five-lined skink egg (fresh)",
               "4 x worm snake egg (fresh)", "7 x worm snake egg", "2 x ruby-throated hummingbird egg", "7 x boiled egg", "raven egg"]
        for more, wanted in ([], 0), (["6 x worm snake egg"], 1), (["3 x sparrow egg", "2 x chicken egg"], 3), (["painted turtle egg"] * 4, 1):
            kitchen.game.ask = lambda _c, names=few + more: {"items": [{"dx": 0, "dy": 0, "names": names}]}
            self.assertEqual(wanted, kitchen.helpings(raw, "boiled egg"), more)

    def test_nobody_walks_to_the_fire_for_nuts_by_day(self):
        kitchen = self.pilot.kitchen
        kitchen.at_hand = lambda what: 22 if "nut" in str(what) else 0
        kitchen.too_few = lambda *_a: False
        for hour, food, wanted in (12, 8, False), (12, 0, True), (18, 4, True), (18, 61, False):
            kitchen.sky.clock = lambda _s, hour=hour: hour
            kitchen.food_left = lambda food=food: food
            self.assertEqual(wanted, bool(kitchen.to_cook()), (hour, food))

    def test_water_is_boiled_before_the_last_wood_goes_for_nuts(self):
        kitchen, water, did = self.pilot.kitchen, self.pilot.water, []
        have = {True: 0, False: 12}
        water.glasses = lambda clean: have[clean]
        water.half_boiled = lambda: False
        water.pour_out = water.free_pot = lambda *_a: True
        water.sip = lambda *_a: None
        kitchen.at_hand = lambda raw: 3 if "hickory" in raw or "nuts" in raw else 0
        self.pilot.gear.arm = lambda *_a: None

        def boil(_tile, _portions):
            did.append("water")
            have.update({True: 12, False: 0})
            return True
        water.boil = boil
        kitchen.roast = lambda _tile, dish: did.append(dish) or True
        kitchen.cook_on("@1,1")
        self.assertEqual("water", did[0])
        self.assertTrue(any("nuts" in d for d in did[1:]), did)
        self.assertEqual(1, did.count("water"))

    def test_nothing_is_carried_to_the_fire_in_the_dark_without_wood(self):
        kitchen = self.pilot.kitchen
        kitchen.notes.trips["hearth"] = self.game.s["pos"]
        kitchen.to_cook = lambda: [(9, "raw", "dish", True)]
        kitchen.sky.dark = lambda *_a: True
        kitchen.walking.grab = lambda *_a: self.fail("carried")
        self.assertFalse(kitchen.cook_apart(True))

    def test_with_little_ready_to_eat_what_is_raw_is_cooked(self):
        kitchen, asked = self.pilot.kitchen, []
        kitchen.notes.trips["hearth"] = self.game.s["pos"]
        kitchen.to_cook = lambda: [(38, "handfuls? of elderberries", "cooked elderberries", True)]
        kitchen.sky.dark = lambda *_a: False
        kitchen.people.mouths = lambda: 2
        kitchen.mind.judge = lambda _topic, _facts, _ask, _options, rule, **_k: asked.append(rule) or "later"
        for left in (11, 40):
            kitchen.food_left = lambda left=left: left
            kitchen.notes.trips.pop("cook_later", None)
            self.assertFalse(kitchen.cook_apart())
        self.assertEqual(["cook", "later"], asked)

    def test_food_that_can_wait_does_not_keep_raw_water_from_the_fire(self):
        kitchen = self.pilot.kitchen
        raw, kitchen.notes.trips["hearth"] = [0], self.game.s["pos"]
        kitchen.to_cook = lambda: [(2, "egg", "boiled egg", True)]
        kitchen.sky.dark = lambda *_a: False
        kitchen.food_left = lambda: 40
        kitchen.fire.woodless = lambda: False
        kitchen.water.glasses = lambda clean: 0 if clean else raw[0]
        kitchen.mind.judge = lambda *_a, **_k: "later"
        tried = []
        kitchen.fire.take_starter = lambda: tried.append(1)
        self.assertFalse(kitchen.cook_apart())
        self.assertEqual([], tried)
        raw[0] = 24  # fetched meanwhile
        kitchen.cook_apart()
        self.assertEqual([1], tried)
        kitchen.cook_apart()  # with nothing to light it, it is not tried over and over
        self.assertEqual([1], tried)

    def test_one_that_holds_is_left_for_the_next(self):
        self.trees((105, 100), (110, 100))
        self.pilot.crafts.smash_on = lambda tile, name: tile == "@110,100" and self.standing.discard((110, 100))
        self.assertTrue(self.pilot.fire.cut_tree())
        self.assertEqual({(105, 100)}, self.standing)
        self.assertIn((105, 100), self.pilot.combat.holds)

    def test_without_wood_cooking_rests_until_some_comes_or_half_a_day(self):
        fire, clock = self.pilot.fire, [100.0]
        fire.sky.hours = lambda _s: clock[0]
        fire.feed = fire.wood_on = lambda *_a: False
        fire.firewood = lambda: False
        x, y, z = fire.notes.base_tile()
        self.assertFalse(fire.woodless())
        with self.assertRaises(Stop):
            fire.light("@100,101")
        self.assertTrue(fire.woodless())
        fire.notes.seen[f"{x + 2},{y},{z + 1}"] = ["3 x splintered wood"]  # upstairs counts as well
        self.assertFalse(fire.woodless())
        fire.notes.seen.clear()
        clock[0] += 12
        self.assertFalse(fire.woodless())

    def test_with_an_empty_lighter_the_matches_come_along(self):
        fire, mine, lying, done = self.pilot.fire, ["lighter"], ["matchbox"], []

        def ask(line):
            done.append(line)
            word, _, name = line.partition(" ")
            if word == "take":
                mine.append(name)
            return {"inventory": mine, "items": [n for n in lying if n in line],
                    "windows": [{"lines": ["Light where?"]}] if word == "use" and name != "lighter" else []}
        fire.game.ask, fire.crafts.make = ask, lambda what: mine.append(what)
        self.assertIsNone(fire.starter())
        self.assertTrue(self.take_starter())
        self.assertEqual("act QUIT", done[-1])
        self.assertEqual("matchbox", fire.starter(0, 1))
        self.assertEqual("act DOWN", done[-1])
        mine[:], lying[:] = ["lighter"], []
        self.assertTrue(self.take_starter())
        self.assertEqual(["lighter", fire.DRILL], mine)

    def test_a_spark_gets_tinder_along(self):
        fire, mine, lying = self.pilot.fire, ["flint and steel"], ["52 x handful of leaves", "20 x twig"]

        def ask(line):
            word, _, name = line.partition(" ")
            if word == "take":
                mine.append(name)
            find = name.removeprefix("1 ")
            return {"ok": True, "inventory": [m for m in mine if name in m], "items": [n for n in lying if find in n],
                    "windows": [{"lines": ["Light where?"]}] if word == "use" else []}
        fire.game.ask = ask
        self.assertTrue(self.take_starter())
        self.assertEqual(["flint and steel", "4 handful of leaves"], mine)
        self.assertTrue(self.take_starter())  # what is left in the pocket does
        self.assertEqual(2, len(mine))
        mine[:] = ["matchbox"]
        self.assertTrue(self.take_starter())
        self.assertEqual(["matchbox"], mine)

    def test_what_was_carried_to_a_fire_without_wood_comes_home(self):
        kitchen, x = self.pilot.kitchen, self.game.s["pos"]
        kitchen.notes.trips["hearth"] = [x[0] + 1, x[1], x[2]]
        kitchen.to_cook = lambda: [(9, "raw", "dish", True)]
        kitchen.walking.grab = kitchen.walking.let_go = lambda *_a, **_k: None
        kitchen.walking.to_floor = lambda _at: None
        kitchen.work.undisturbed = lambda *_a, **_k: True
        kitchen.fire.HEARTH = ["pan"]
        answer = self.pilot.game.ask
        self.pilot.game.ask = lambda line: {"features": [{"dx": 1, "dy": 0}]} if line == "look 1 pan" else answer(line)
        home = []
        kitchen.from_fire = lambda: home.append(kitchen.notes.trips.get("at_fire"))

        def no_wood(_tile):
            raise Stop("no wood in the house")
        kitchen.cook_on = no_wood
        with self.assertRaisesRegex(Stop, "no wood"):
            kitchen.cook_apart(True)
        self.assertEqual(2, len(home))  # once before, and once after it broke off
        self.assertTrue(home[1])
        self.assertIsNone(kitchen.fire.fire_side)

    def test_empty_bottles_go_along_to_a_pot_that_is_half_boiled(self):
        """On Jul 21 the pot was finished without them, and 2.75 of its 4 litres went on the ground."""
        kitchen, grabbed = self.pilot.kitchen, []
        x, y, z = self.game.s["pos"]
        self.ground([(x, y), [f"{MAKING} (45%)", "2 x half gallon jug", "gallon jug", "4 x very small plastic bottle", "wallet"]])
        kitchen.notes.trips["hearth"] = [x + 1, y, z]
        kitchen.from_fire = lambda: None
        kitchen.to_cook = list
        kitchen.walking.grab = lambda names, _to: grabbed.extend(names.split(", "))
        kitchen.walking.let_go = kitchen.walking.to_floor = lambda *_a, **_k: None
        kitchen.cook_apart(True)
        self.assertEqual([MAKING + " (45%)", "half gallon jug", "gallon jug"], grabbed)

    def test_water_comes_along_to_the_fire(self):
        """On Jul 31 the eggs were carried up and stayed raw: a single glass is told without its amount, and was left behind."""
        kitchen = self.pilot.kitchen
        x, y, z = self.game.s["pos"]
        kitchen.from_fire = lambda: None
        kitchen.to_cook = lambda: [(4, "egg", "boiled egg", True)]
        kitchen.walking.let_go = kitchen.walking.to_floor = lambda *_a, **_k: None
        for glasses, wanted in (1, ["half gallon jug"]), (0, ["gallon jug"]):
            grabbed, kitchen.notes.trips["hearth"] = [], [x + 1, y, z]  # the fake one is gone after the first round
            self.game.s["pos"] = [x, y, z]
            self.ground([(x, y), ["4 x chicken egg", "gallon jug > 2 L clean water"] + ["half gallon jug > water"] * glasses])
            self.pilot.water.glasses = lambda clean, glasses=glasses: 8 if clean else glasses
            kitchen.walking.grab = lambda names, _to, grabbed=grabbed: grabbed.extend(names.split(", "))
            kitchen.cook_apart(True)
            self.assertEqual(wanted, [n for n in grabbed if "jug" in n])

    def test_what_was_let_go_on_the_way_from_the_fire_is_fetched(self):
        """On Aug 3 the heat of the fire made him let go of the load at the second step: it was called brought home, and he
        went to the pond without a bottle, and slept for eleven hours with nothing to drink."""
        kitchen, (x, y, z) = self.pilot.kitchen, self.game.s["pos"]
        fire, store, said = [x, y, z], [x - 5, y, z], []
        self.pilot.sky.hours = lambda _s: 500.0
        for slips, kept in (1, False), (9, True):
            lies = {tuple(fire): ["gallon jug > 3.25L clean water (hot)", "2 x boiled egg (hot)", "4 x long stick"], tuple(store): []}
            slip, load = [slips], []
            self.pilot.game.ask = lambda line, lies=lies: {"items": [{"dx": 0, "dy": 0, "names": lies[tuple(self.game.s["pos"])]}]}
            kitchen.foes.hostiles = lambda *_a: []
            kitchen.game.state = lambda: self.game.s
            kitchen.game.say = said.append
            kitchen.notes.store_tile = lambda: store
            kitchen.walking.to_floor = lambda at: self.game.s.update(pos=list(at))
            kitchen.work.undisturbed = lambda line: True
            kitchen.notes.at_base = lambda: True
            kitchen.walking.grab = lambda names, _to, load=load: load.append(names.split(", "))

            def let_go(slip=slip, lies=lies, load=load):
                slip[0] -= 1
                if slip[0] < 0:
                    gone = [n for n in lies[tuple(fire)] if "stick" not in n]
                    lies[tuple(store)] += gone
                    lies[tuple(fire)] = ["4 x long stick"]
            kitchen.walking.let_go = let_go
            kitchen.notes.trips["at_fire"] = fire
            said.clear()
            kitchen.from_fire()
            self.assertEqual(kept, "at_fire" in kitchen.notes.trips)
            self.assertEqual(not kept, any("brought home" in n and "gallon jug" in n for n in said))
            self.assertIn("did not come along from the fire place: gallon jug, boiled egg (hot)", said)

    def test_clean_water_in_the_doorway_comes_to_the_store(self):
        """On Aug 25 a fight made her drop the jerrycan two steps from the fire: until the next afternoon she drank from the pond."""
        kitchen, (x, y, z), said = self.pilot.kitchen, self.game.s["pos"], []
        trips, glasses = kitchen.notes.trips, [0]
        kitchen.notes.store_tile = lambda: [x, y, z - 1]
        kitchen.water.glasses = lambda clean: glasses[0] if clean else 20
        kitchen.game.say = said.append
        kitchen.from_fire = lambda: said.append(trips.pop("at_fire"))
        kitchen.notes.seen = {f"{x + 9},{y},{z}": ["gallon jug > 3.25L water"], f"{x},{y},{z - 1}": ["glass jar > 250mL clean water"],
                              f"{x + 60},{y},{z}": ["canteen > 1L clean water"]}
        kitchen.stray_water()
        self.assertEqual([], said)
        kitchen.notes.seen[f"{x + 8},{y},{z}"] = ["medium tin can", "plastic jerrycan > 3.75L clean water (hot)"]
        kitchen.stray_water()
        self.assertEqual([x + 8, y, z], said[-1])
        glasses[0], n = 8, len(said)
        kitchen.stray_water()
        self.assertEqual(n, len(said))

    def test_raw_water_at_the_stairs_comes_to_the_store_when_there_is_none(self):
        """Aug 26: six litres of it at the top of the stairs, and "too little raw water to make clean" below."""
        kitchen, (x, y, z), said, raw = self.pilot.kitchen, self.game.s["pos"], [], [8]
        kitchen.notes.store_tile = lambda: [x, y, z - 1]
        kitchen.water.glasses = lambda clean: 0 if clean else raw[0]
        kitchen.from_fire = lambda: said.append(kitchen.notes.trips.pop("at_fire"))
        kitchen.notes.seen = {f"{x + 7},{y},{z}": ["water (dirty) [6.50 L]", "bottle > 1L water (dirty)"], f"{x + 9},{y},{z}": ["gallon jug > 3.25L water"]}
        kitchen.stray_water()
        self.assertEqual([], said)
        raw[0] = 0
        kitchen.stray_water()
        self.assertEqual([x + 9, y, z], said[-1])

    def test_what_fell_two_steps_from_the_fire_is_found_there(self):
        kitchen = self.pilot.kitchen
        fell = {"items": [{"dx": 0, "dy": 0, "names": ["4 x long stick"]}, {"dx": -3, "dy": 0, "names": ["half gallon jug > 1L clean water", "13 x acorns (fresh)"]},
                          {"dx": 1, "dy": 1, "names": ["glass bottle"]}]}
        self.pilot.game.ask = lambda line: fell
        kitchen.game.state = lambda: self.game.s
        x, y, _z = self.game.s["pos"]
        self.assertEqual([x - 3, y], kitchen.fell_on_the_way(["half gallon jug", "acorns (fresh)", "glass bottle"]))
        self.assertIsNone(kitchen.fell_on_the_way(["survival kit box"]))
        self.assertIsNone(kitchen.fell_on_the_way(["long stick"]))

    def test_he_fetches_the_rest_of_his_load_though_something_was_about(self):
        """On Aug 16 a stalker of five hours ago kept her from going back for the jugs she had let go a minute before, and
        "no stairs up are known here" stopped everything. Without need it stays there, and the day goes on."""
        kitchen, (x, y, z) = self.pilot.kitchen, self.game.s["pos"]
        trips, refuge, said, tried = kitchen.notes.trips, self.pilot.refuge, [], []
        kitchen.foes.hostiles = lambda *_a: []
        kitchen.game.state = lambda: self.game.s
        kitchen.game.say = said.append
        self.pilot.sky.hours = lambda _s: 500.0

        def to_floor(_at):
            tried.append(trips.get("let_out", -99) > 0)
            if not tried[-1]:
                refuge.refused = "stays behind the door: Danger"
                raise Stop("did not get to the stairs up")
        kitchen.walking.to_floor, kitchen.work.undisturbed = to_floor, lambda *_a, **_k: True
        for glasses, leaves in (20, False), (1, True):
            self.pilot.water.glasses = lambda _clean, glasses=glasses: glasses
            trips["at_fire"] = [x + 5, y, z]
            tried.clear()
            kitchen.from_fire()
            self.assertEqual([leaves], tried)
            self.assertIn("at_fire", trips)
        self.assertEqual(["what is at the fire place stays there for now: stays behind the door: Danger"], said)

    def test_stairs_he_may_not_take_are_not_called_unknown(self):
        walking, (x, y, z) = self.pilot.walking, self.game.s["pos"]
        walking.note_stairs = lambda _s: {f"{x + 3},{y},{z}": 1}
        walking.game.do = lambda _line: {"ok": False, "error": "a wall"}
        walking.game.state = lambda: self.game.s
        for refused, told in ("stays behind the door: Danger", "stairs up: stays behind the door"), (None, "stairs up: a wall"):
            self.pilot.refuge.refused = refused
            with self.assertRaisesRegex(Stop, told):
                walking.climb(self.game.s, z + 1)

    def test_neither_heat_nor_thirst_ends_a_haul(self):
        for dragged, answer, why in (("jug", None), "act IGNORE", "You are overheating!"), (None, "act YES", "You are overheating!"), (
                ("jug", None), "act IGNORE", "You should drink before going on."), (("jug", None), "act YES", "You see a wolf!"):
            asked = []

            def ask(line, asked=asked, why=why):
                asked.append(line)
                return {"ok": True, "category": "DEFAULTMODE"} if line.startswith("act") or line == "state" else {
                    "ok": True, "category": "CANCEL_ACTIVITY_OR_IGNORE_QUERY", "menu": f"asks: {why} Stop moving items?"}
            self.pilot.game.ask, self.pilot.walking.dragged = ask, dragged
            self.pilot.walking.gait = lambda: None
            self.pilot.game.question = lambda _r: ""
            self.pilot.guard.settle = lambda _line, r: r
            self.pilot.game.do("goto @1,1")
            self.assertIn(answer, asked)

    def test_a_slow_enemy_far_off_ends_no_haul(self):
        for threats, answer in (([], "act NO"), ([{"name": "wolf"}], "act YES")):
            asked = []

            def ask(line, asked=asked):
                asked.append(line)
                return {"ok": True, "category": "DEFAULTMODE"} if line in ("act YES", "state") or asked.count("act NO") > 25 else {
                    "ok": True, "category": "CANCEL_ACTIVITY_OR_IGNORE_QUERY", "menu": "asks"}
            self.pilot.game.ask, self.pilot.walking.dragged = ask, ("jerrycan", None)
            self.pilot.walking.gait = lambda: None
            self.pilot.game.question = lambda _r: "zombie sheep spotted! Stop moving items?"
            self.pilot.guard.threats = lambda _s, threats=threats: threats
            self.pilot.guard.settle = lambda _line, r: r
            self.pilot.game.do("goto @1,1")
            self.assertIn(answer, asked)
            if not threats:  # it comes in sight again and again on one way home
                self.assertGreater(asked.count("act NO"), 20)

    def test_no_trip_for_water_while_it_stands_at_the_fire(self):
        water = self.pilot.water
        water.notes.trips["at_fire"] = water.notes.base_tile()
        water.walking.away = lambda _s: False
        water.house.home = lambda: None
        brought = []
        water.kitchen.from_fire = lambda: brought.append(1)
        water.water_left = lambda: 4.0
        water.mind.judge = lambda *_a, **_k: self.fail("asked where to fetch water")
        water.provide(True)
        self.assertEqual([1], brought)

    def test_plain_thirst_waits_for_the_hours_he_goes_out_in(self):
        water, pond = self.pilot.water, {"300,300,0": ["water [5 L]"]}
        water.walking.away = lambda _s: False
        water.water_left = lambda: 0.0
        water.empties = lambda *_a: ["plastic bottle"]
        for clock, thirst, seen, goes in ((17.7, "Very thirsty", pond, False), (22, "Very thirsty", pond, True),
                                          (17.7, "Dehydrated", pond, True), (17.7, "Very thirsty", {"101,101,0": ["water [5 L]"]}, True)):
            with self.subTest(clock=clock, thirst=thirst, seen=seen):
                went = []
                water.provide = lambda: went.append(1)
                water.notes.trips.pop("water_waits", None)
                water.notes.seen = seen
                self.game.minutes, self.game.s["thirst"] = clock * 60, thirst
                water.water_low()
                self.assertEqual(goes, bool(went))

    def test_with_nothing_left_to_drink_the_dark_will_do(self):
        water = self.pilot.water
        water.notes.trips["no_lamp"] = 1  # his hours are then the last and the first light
        water.notes.seen = {"300,300,0": ["water [5 L]"]}
        water.walking.away = lambda _s: False
        water.empties = lambda *_a: ["plastic bottle"]
        for clock, left, thirst, goes in ((.4, 0.0, "Very thirsty", True), (.4, 1.0, "Very thirsty", False), (.4, 0.0, "", False),
                                          (12, 0.0, "Very thirsty", False)):
            with self.subTest(clock=clock, left=left, thirst=thirst):
                went = []
                water.provide, water.water_left = lambda: went.append(1), lambda: left
                water.notes.trips.pop("water_waits", None)
                self.game.minutes, self.game.s["thirst"] = clock * 60, thirst
                water.water_low()
                self.assertEqual(goes, bool(went))

    def test_settled_for_the_night_the_water_is_asked_about_at_first_light(self):
        water, offered, went = self.pilot.water, [], []
        water.notes.seen = {"300,300,0": ["water [5 L]"]}
        water.walking.away = lambda _s: False
        water.water_left = lambda: 0.0
        water.empties = lambda *_a: ["plastic bottle"]
        water.house.home = lambda: None
        water.mind.judge = lambda _k, _t, _q, options, *_a, **_kw: offered.append(options) or "light"
        water.places.way_facts = lambda *_a: "9 minutes on foot"
        self.game.minutes, self.game.s["thirst"] = 60, "Dehydrated"
        water.desperate = True
        water.fetch_water()
        self.assertIn("until it gets light, in", offered[0]["light"])
        water.provide = lambda: went.append(self.game.minutes)
        for clock, thirst, goes in ((2.5, "Dehydrated", False), (3, "Dehydrated", False), (3, "Parched", True), (8, "Dehydrated", True)):
            with self.subTest(clock=clock, thirst=thirst):
                went.clear()
                self.game.minutes, self.game.s["thirst"] = clock * 60, thirst
                water.water_low()
                self.assertEqual(goes, bool(went))

    def test_by_day_nothing_is_said_of_first_light(self):
        water = self.pilot.water
        for clock, there in ((12, False), (5, False), (22, True), (1, True)):
            with self.subTest(clock=clock):
                self.game.minutes = clock * 60
                self.assertEqual(there, bool(water.light_wait(water.game.state())))

    def test_no_trip_for_water_without_a_bottle_on_him(self):
        water = self.pilot.water
        water.walking.away = lambda _s: False
        water.house.home = lambda: None
        water.water_left = lambda: 1.0
        water.mind.judge = lambda *_a, **_k: self.fail("asked where to fetch water")
        with self.assertRaisesRegex(Stop, "a bag is wanted"):
            water.fetch_water()
        self.assertIn("water_waits", water.notes.trips)

    def test_a_bag_is_tied_from_a_sheet(self):
        made = []
        lying = {"ok": True, "center": [100, 100, 0], "features": [], "items": [{"dx": 0, "dy": 0, "names": ["6 x small mild steel sheet", "++ sheet"]}]}
        for name in ("ask", "do"):
            setattr(self.pilot.game, name, lambda line, *a, _was=getattr(self.pilot.game, name), **k: lying if line.startswith("look") else _was(line, *a, **k))
        self.pilot.crafts.make = made.append
        self.pilot.gear.wear_bag()
        self.assertEqual(["makeshift sling"], made)
        self.assertIsNotNone(self.pilot.gear.bag_on())
        self.pilot.gear.wear_bag()
        self.assertEqual(1, len(made))

    def test_a_backpack_goes_on_over_a_sling(self):
        gear, on, worn = self.pilot.gear, [], ["makeshift sling"]
        gear.armour, gear.put_on = lambda: None, lambda name: on.append(name) or True
        lying = {"ok": True, "items": [{"dx": 1, "dy": 0, "names": ["in progress wicker backpack", "wicker backpack > stick", "makeshift sling"]}]}
        gear.game.do = lambda _line: lying
        gear.game.ask = lambda _line: {"worn": worn}
        gear.wear_bag()
        self.assertEqual(["wicker backpack"], on)
        worn.append("wicker backpack")
        gear.wear_bag()
        self.assertEqual(1, len(on))

    def test_he_goes_foraging_with_a_bag_on(self):
        did = []
        self.pilot.gear.wear_bag = lambda: did.append("bag")
        self.pilot.wilds.forage = lambda way, hours: did.append((way, hours))
        self.pilot.wilds.forage_skill("0", "20", 2)
        self.assertEqual(["bag", ("0 20", 2)], did)

    def test_the_sheet_may_lie_in_another_room(self):
        gear, made, walked = self.pilot.gear, [], []
        here = self.game.s["pos"]
        gear.armour, gear.bag_on = lambda: None, lambda: None
        gear.notes.store_tile = lambda: here
        gear.walking.to_floor = lambda tile: walked.append(tile) or True
        gear.crafts.make, gear.put_on = made.append, lambda _name: True
        for dx, goes in ((40, False), (4, True)):  # the far one lies in somebody else's house
            gear.notes.seen = {f"{here[0] + dx},{here[1]},0": ["2 x rock", "++ sheet"], f"{here[0]},{here[1]},0": ["small mild steel sheet"]}
            gear.wear_bag()
            self.assertEqual(["makeshift sling"] * goes, made)
        self.assertEqual([[here[0] + 4, here[1], 0], here], walked)

    def test_no_tree_with_somebody_about_or_in_the_dark(self):
        self.trees((105, 100))
        self.game.enemy(dx=15, dy=0, dist=15)
        self.assertFalse(self.pilot.fire.cut_tree())
        self.game.quiet()
        self.game.s["light"] = "dark"
        self.assertFalse(self.pilot.fire.cut_tree())

    def test_wood_far_out_in_the_dark_is_for_the_model_to_judge(self):
        asked = []
        self.pilot.mind.judge = lambda kind, *_a, **_k: asked.append(kind) or "stay"
        self.pilot.sky.dark = lambda *_a: False
        self.assertTrue(self.pilot.fire.far_wood((12, 112, 100, "stick")))
        self.assertEqual([], asked)
        self.pilot.sky.dark = lambda *_a: True
        self.assertFalse(self.pilot.fire.far_wood((12, 112, 100, "stick")))
        self.assertEqual(["wood_in_the_dark"], asked)
        self.game.s["outside"] = False
        self.assertTrue(self.pilot.fire.far_wood((12, 112, 100, "stick")))

    def crafting(self, lying, after):
        """A floor with that many half done ones, and how many after the first work on it."""
        self.lying, lines = lying, []

        def ask(line):
            lines.append(line)
            if line.startswith("make"):
                self.lying = after
            things = [{"dx": 0, "dy": 0, "names": [MAKING] * self.lying}] if line.startswith("look") else []
            return self.game.reply(items=things)
        self.pilot.game.ask = self.pilot.game.do = self.pilot.game.state = lambda line="state": ask(line)
        self.pilot.work.undisturbed = lambda line, **_more: lines.append(line)
        return lines

    def test_half_boiled_water_is_not_taken_up_without_a_fire(self):
        lines = self.crafting(1, 1)
        self.assertTrue(self.pilot.crafts.make("1 clean water", fresh=True))
        self.assertIn("make 1 clean water", lines)
        self.assertNotIn(f"use {MAKING}", lines)

    def test_anything_else_half_done_is_gone_on_with(self):
        lines = self.crafting(1, 1)
        self.assertFalse(self.pilot.crafts.make("1 clean water"))
        self.assertIn(f"use {MAKING}", lines)
        self.assertNotIn("make 1 clean water", lines)

    def test_what_was_begun_in_another_room_is_fetched_first(self):
        x, y = self.game.s["pos"][:2]
        half, lines, lies = "in progress bandage", [], [(x - 4, y - 4)]

        def ask(line):
            lines.append(line)
            if line.startswith("take"):
                lies[:] = [(x, y)]
            return self.game.reply(center=[x, y, 0], items=[{"dx": a - x, "dy": b - y, "names": [half]} for a, b in lies] if line.startswith("look") else [])
        self.pilot.game.ask = self.pilot.game.do = self.pilot.game.state = lambda line="state": ask(line)

        def work(line, **_more):
            lines.append(line)
            if lies == [(x, y)]:
                lies.clear()
        self.pilot.work.undisturbed = work
        self.assertTrue(self.pilot.crafts.make("bandage"))
        self.assertLess(lines.index(f"take @{x - 4},{y - 4} {half}"), lines.index(f"use {half}"))

    def test_after_a_meal_in_the_store_the_work_goes_on_upstairs(self):
        x, y, z = self.game.s["pos"]
        self.crafting(1, 1)
        climbed = []
        self.pilot.walking.to_floor = lambda at: climbed.append(at) or self.game.s.update(pos=list(at))
        self.pilot.work.undisturbed = lambda line, **_more: self.game.s.update(pos=[x, y, z - 1])
        self.pilot.crafts.make("1 clean water")
        self.assertIn([x, y, z], climbed)

    def test_a_thing_out_of_sight_from_the_store_is_not_taken_for_made(self):
        """A spear at 13 % lay beside the fire outside; seen from the cellar, where the water is, nothing was half done any more."""
        x, y, z = self.game.s["pos"]
        half = "in progress spear"

        def ask(line):
            seen = [{"dx": 0, "dy": 0, "names": [half]}] if self.game.s["pos"][2] == z and line.startswith("look") else []
            return self.game.reply(center=[x, y, z], items=seen)
        self.pilot.game.ask = self.pilot.game.do = ask
        self.pilot.walking.to_floor = lambda at: self.game.s.update(pos=list(at))
        self.pilot.work.undisturbed = lambda line, **_more: self.game.s.update(pos=[x, y, z - 1])
        self.assertFalse(self.pilot.crafts.make("spear"))

    def ground(self, *things):
        """What lies about: [(x, y), [names]]; taking, dropping and finishing a batch change it."""
        self.things, self.held, lines = {at: list(names) for at, names in things}, [], []

        def call(line):
            lines.append(line)
            x, y = self.game.s["pos"][:2]
            word, _, rest = line.partition(" ")
            if word == "goto":
                x, y = map(int, rest.split()[0].lstrip("@").split(","))
                self.game.s["pos"] = [x, y, self.game.s["pos"][2]]
            elif word == "take":
                self.held += self.things.pop(tuple(map(int, rest.split()[0].lstrip("@").split(","))), [])
            elif word == "wield":
                at, kind = tuple(map(int, rest.split()[0].lstrip("@").split(","))), rest.split(" ", 1)[1]
                self.things[at].remove(kind)
                self.held.append(kind)
            elif word == "drop":
                at = tuple(map(int, rest.split()[0][1:].split(","))) if rest.startswith("@") else (x, y)
                self.things.setdefault(at, []).extend(self.held)
                self.held = []
            elif word == "use":
                self.things[x, y].remove(rest)
            reach = int(rest.split()[0]) if word == "look" else 0
            return self.game.reply(center=self.game.s["pos"], inventory=list(self.held), items=[
                {"dx": a - x, "dy": b - y, "names": list(n)} for (a, b), n in self.things.items() if n and max(abs(a - x), abs(b - y)) <= reach])
        self.pilot.game.ask = self.pilot.game.do = call
        self.pilot.work.undisturbed = lambda line, *_a, **_more: call(line) and True
        return lines

    def test_what_is_boiled_through_is_poured_out_without_a_fire(self):
        x, y = self.game.s["pos"][:2]
        lines = self.ground([(x, y), [f"{MAKING} (100%)", f"{MAKING} (30%)", f"{MAKING} (100%)", "gallon jug"]])
        self.pilot.water.pour_out()
        self.assertEqual(2, lines.count(f"use {MAKING} (100%)"))
        self.assertEqual(1, self.pilot.water.half_boiled())

    def test_hurt_in_the_den_he_finishes_what_a_fight_broke_off(self):
        """A litre was through on the counter for eleven hours, and he was asked whether he should go out for water."""
        x, y = self.game.s["pos"][:2]
        water, cleaned = self.pilot.water, []
        water.purify = lambda: cleaned.append(1)
        lines = self.ground([(x, y), [f"{MAKING} (100%)", "plastic bottle", "gallon jug > 1.25L water"]])
        water.left_half_done()
        self.assertIn(f"use {MAKING} (100%)", lines)
        self.assertEqual([], cleaned)  # nothing in reach that would do it
        self.ground([(x, y), ["gallon jug > 1.25L water", f"12 x {water.TABLET}"]])
        water.left_half_done()
        self.assertEqual([1], cleaned)

    def test_it_waits_while_there_is_no_empty_bottle(self):
        x, y = self.game.s["pos"][:2]
        lines = self.ground([(x, y), [f"{MAKING} (100%)", "gallon jug > 1.75L water"]])
        self.pilot.water.pour_out()
        self.assertNotIn(f"use {MAKING} (100%)", lines)

    def test_a_pot_that_holds_clean_water_is_emptied_before_it_boils(self):
        x, y = self.game.s["pos"][:2]
        self.ground([(x, y), ["medium tin can > 500mL clean water (hot)", "gallon jug > 1.75L water"]])
        chosen = []
        self.pilot.game.choose = lambda text, _r: chosen.append(text) or True
        self.pilot.work.activity = lambda line: True
        self.assertTrue(self.pilot.water.free_pot())
        self.assertRegex("1 medium tin can > 500mL clean water (hot)", chosen[0])

    def test_a_fire_that_goes_out_ends_the_craft_at_once(self):
        """On Jul 20 a notice that takes only QUIT was given any key some hundred times, and the pot stayed half boiled."""
        reply, lines = self.game.reply, []
        notice = reply(category="POPUP_WAIT", windows=[{"lines": ["You don't have the necessary tools to", "continue crafting!"]}])

        def call(line):
            lines.append(line)
            if line == "act ANY_INPUT":
                return {**notice, "ok": False}
            return notice if line.startswith("use ") else reply()
        self.pilot.game.ask = self.pilot.game.do = call
        self.assertFalse(self.pilot.work.undisturbed("use the pot"))
        self.assertEqual(["use the pot", "act QUIT"], [n for n in lines if n.startswith(("use", "act"))])

    def test_the_fire_is_lit_again_until_the_water_is_boiled(self):
        water, x, y = self.pilot.water, *self.game.s["pos"][:2]
        self.ground([(x, y), ["medium tin can", "gallon jug > 3.75L water", "2 x plastic bottle"]])
        water.fire.light = lambda *_a: lit.append(1)
        water.crafts.make = lambda what: made.append(what) or len(made) == 3
        lit, made = [], []
        self.assertTrue(water.boil("@1,1", 16))
        self.assertEqual((3, ["4 clean water"] * 3), (len(lit), made))  # two bottles of half a litre take no more

    def test_with_every_bottle_full_the_rest_goes_on_the_ground(self):
        reply, lines = self.game.reply, []
        answers = [reply(category="UILIST", menu="What to do with clean water?"), reply(category="POPUP_WAIT", windows=[
            {"lines": ["You don't have a suitable container"]}]), reply(category="UILIST", menu="What to do with clean water?"),
            reply(category="DIRECTION"), reply()]
        steps = {"use it": 0, "pick Pour into a container": 1, "act ANY_INPUT": 2, "pick Pour on the ground": 3, "act pause": 4}

        def call(line):
            lines.append(line)
            return answers[steps[line]] if line in steps else {**reply(), "ok": False}
        self.pilot.game.ask = self.pilot.game.do = call
        self.assertTrue(self.pilot.work.long_work("use it", "stop", "DEFAULTMODE"))
        self.assertEqual("act pause", lines[-1])

    def test_a_flint_and_steel_asks_for_tinder_once_begun(self):
        reply, lines = self.game.reply, []
        says = {"state": reply(category="INVENTORY"), "screen": {"ok": True, "text": ["Select tinder to use for lighting a fire"]}}
        self.pilot.game.ask = lambda line: lines.append(line) or says.get(line, reply())
        self.assertTrue(self.pilot.work.long_work("state", "stop", "DEFAULTMODE"))
        self.assertEqual("act CONFIRM", lines[-1])

    def test_from_the_store_he_goes_back_up_to_a_tree_too_far_to_be_his_floor(self):
        """The firewood round of Aug 25 ended in the cellar, where the heavy club had been looked for."""
        crafts, floors, pos = self.pilot.crafts, [], self.game.s["pos"]
        crafts.walking.to_floor = lambda tile: floors.append(tile[2]) or max(abs(tile[0] - pos[0]), abs(tile[1] - pos[1])) <= 25 and (
            pos.__setitem__(2, tile[2]) or True)
        crafts.fetch_heavy = lambda: crafts.walking.to_floor([pos[0], pos[1], -1]) and None
        self.game.s["wielding"] = "spear"
        with crafts.heavy_in_hand([150, 100, 0]):
            self.assertEqual(0, pos[2])

    def test_a_noise_while_catching_breath(self):
        """"Heard thump!" begins with a capital letter, and the one who watched was asked what to do about it."""
        reply, lines = self.game.reply, []
        says = {"travel 0 -1": reply(category="UILIST", menu={"title": "You struggle to continue.", "entries": []}),
                "pick Continue after a break": reply(category="CANCEL_ACTIVITY_OR_IGNORE_QUERY",
                                                     windows=[{"name": "QUERY_POPUP", "lines": ["Heard thump! Stop catching breath? (Case Sensitive)"]}])}
        self.pilot.game.ask = lambda line: lines.append(line) or says.get(line, reply())
        self.assertIn("heard", self.pilot.game.do("travel 0 -1")["stopped"])
        self.assertIn("act YES", lines)

    def breaths(self, needed, minutes):
        """A way with @p needed breaks for breath, each of @p minutes. @return how it ended, and what was asked"""
        reply, lines, left, now = self.game.reply, [], [needed], [1000]

        def call(line):
            lines.append(line)
            if line.startswith("pick"):
                left[0] -= 1
                now[0] += 60 * minutes
            elif line == "act QUIT":
                left[0] = 0
            if left[0] > 0:
                return reply(category="UILIST", menu={"title": "You struggle to continue.", "entries": []}, since_start=now[0])
            return reply(since_start=now[0])
        self.pilot.game.ask = call
        return self.pilot.game.do("travel -17 11"), lines

    def test_as_many_breaks_as_the_way_takes(self):
        """Aug 9, at a run from a bear: after the fifth break of a long way home the menu stayed open and the pilot stood still."""
        r, lines = self.breaths(9, 5)
        self.assertEqual("DEFAULTMODE", r.get("category", "DEFAULTMODE"))
        self.assertEqual((9, 0), (lines.count("pick Continue after a break"), lines.count("act QUIT")))
        r, lines = self.breaths(99, 0)  # no time passes: given up at once
        self.assertEqual((1, 1), (lines.count("pick Continue after a break"), lines.count("act QUIT")))

    def broken_off(self, line, question, foes=()):
        """Whether long work that the game asks about once is broken off."""
        reply, lines = self.game.reply, []
        self.game.s["creatures"] = [{"name": n, "dx": d, "dy": 0, "dist": d, "attitude": "hostile", "health": "|||||"} for n, d in foes]
        asks = reply(category="CANCEL_ACTIVITY_OR_IGNORE_QUERY", windows=[{"lines": [question + " Stop using item? (Case Sensitive)"]}])

        def call(said):
            lines.append(said)
            return asks if said == line else reply()
        self.pilot.game.ask = self.pilot.game.do = call
        self.pilot.guard.settle = lambda *_a: None
        self.pilot.work.long_work(line, "stop", "DEFAULTMODE")
        return "act YES" in lines

    def test_a_bleeding_wound_is_bandaged_to_the_end(self):
        """He bled to death on Aug 1 with 31 bandages: each of six treatments was broken off by his own pain."""
        for question, foes in (("Ouch, something hurts!", ()), ("You were hurt!", ()), ("You should drink before going on.", ()),
                               ("slavering biter spotted!", [("slavering biter", 20)])):
            self.assertFalse(self.broken_off("pick Staunch the blood", question, foes), question)
        self.assertTrue(self.broken_off("pick Staunch the blood", "You were attacked by something you can't see!"))
        self.assertTrue(self.broken_off("pick Staunch the blood", "Ouch, something hurts!", [("zombie", 2)]))

    def wounded(self, part, carried, entries):
        """Treat one bleeding wound that the first thing picked stops. @return what was asked of the game"""
        game, lines, worn = self.game, [], []
        game.s["wounds"] = [{"part": part, "name": "bleeding stab", "bleeding": True, "can_treat": True}]

        def call(line):
            lines.append(line)
            if line == "inv":
                return game.reply(inventory=carried)
            if line == "gear":
                return game.reply(worn=[f"tourniquet ({p})" for p in worn])
            if line == "wear tourniquet":
                worn.append(part)
            elif line == "takeoff tourniquet":
                worn.clear()
            elif line == f"treat {part}":
                return game.reply(menu={"entries": entries})
            elif line.startswith("pick "):
                game.s["wounds"] = []
            return game.reply()
        self.pilot.game.ask = self.pilot.game.do = call
        self.pilot.body.disinfect = lambda: None
        self.pilot.body.treat()
        return [line for line in lines if re.match("wear|treat|pick|takeoff", line)]

    def test_a_tourniquet_comes_before_the_bandage_and_off_after_it(self):
        """Aug 1: two bandages took 18 minutes, and the blood was gone in less."""
        slow = ["1: Staunch bleeding stab (only bandages) (x1)", "3: Apply hand pressure to stab (x1)"]
        self.assertEqual(["wear tourniquet", "treat left leg", "pick Staunch bleeding stab (only bandages)", "takeoff tourniquet"],
                         self.wounded("left leg", ["tourniquet"], slow))
        self.assertEqual(["treat torso", "pick Staunch bleeding stab (only bandages)"], self.wounded("torso", ["tourniquet"], slow))
        self.assertEqual(["treat left leg", "pick Staunch bleeding stab (only bandages)"], self.wounded("left leg", [], slow))

    def test_the_last_clean_water_is_not_for_scratches(self):
        """Aug 23: she drank a glass at the fire, was not thirsty for the moment, and two scratches took the other three."""
        for clean, raw, treated in (3, 0, False), (3, 12, True), (8, 0, True):
            self.game.s["thirst"] = ""
            self.game.s["wounds"] = [{"part": "head", "name": "scratch", "bleeding": False, "can_treat": True}]
            self.pilot.water.glasses = lambda fit, clean=clean, raw=raw: clean if fit else raw
            lines = []

            def call(line, lines=lines):
                lines.append(line)
                if line == "treat head":
                    return self.game.reply(menu={"entries": ["1: Clean and bandage scratch (x1)"]})
                if line.startswith("pick "):
                    self.game.s["wounds"] = []
                return self.game.reply()
            self.pilot.game.ask = self.pilot.game.do = call
            self.pilot.body.disinfect = lambda: None
            self.pilot.body.treat()
            self.assertEqual(treated, "treat head" in lines, (clean, raw))

    def test_the_bandage_that_takes_seconds_comes_first(self):
        entries = ["1: Staunch bleeding stab (only bandages) (x1)", "4: Apply emergency bandage to stab (x1)"]
        self.assertIn("pick Apply emergency bandage to stab", self.wounded("torso", [], entries))
        entries[1] += " (disabled)"
        self.assertIn("pick Staunch bleeding stab (only bandages)", self.wounded("torso", [], entries))

    def test_the_menu_over_a_treatment_is_shut_and_the_work_seen_through(self):
        """The wounds are listed again right after one is picked, and what the game asked behind that went unanswered."""
        reply, lines = self.game.reply, []
        answers = {"pick Staunch the blood": reply(category="UILIST", menu={"title": "Treat which wound?", "entries": ["1: Clean scratch"]}),
                   "act QUIT": reply(category="CANCEL_ACTIVITY_OR_IGNORE_QUERY", windows=[{"lines": ["You were hurt! Stop using item?"]}])}
        self.pilot.game.ask = self.pilot.game.do = lambda line: lines.append(line) or answers.get(line, reply())
        self.assertTrue(self.pilot.work.long_work("pick Staunch the blood", "stop", "DEFAULTMODE"))
        self.assertEqual(["pick Staunch the blood", "act QUIT", "act NO"], [line for line in lines if line != "state"])

    def test_practice_may_be_broken_off(self):
        self.assertTrue(self.broken_off("make staunching bleeding (beginner)", "You were hurt!"))

    def test_a_biter_far_off_is_no_bite(self):
        self.assertFalse(self.broken_off("craft", "slavering biter spotted!", [("slavering biter", 20)]))
        self.assertTrue(self.broken_off("craft", "You were hurt!"))

    def test_wood_is_heaped_up_before_it_goes_into_the_flames(self):
        """A stick at a time burns away before the next one is there."""
        x, y, z = self.game.s["pos"]
        self.pilot.fire.fire_side = [x, y, z]
        self.pilot.gear.lamp_check = self.pilot.gear.recover = lambda *_a: None
        lines = self.ground([(x, y), ["digging stick"]], *[[(x - 2, y + n), ["stick"]] for n in range(-2, 3)])
        call = self.pilot.game.ask
        self.pilot.game.ask = self.pilot.game.do = lambda line: {"ok": True, "messages": ["Some items were not picked up!"]} if line.startswith("take") else call(line)
        self.assertTrue(self.pilot.fire.feed(f"@{x + 1},{y}", 4))
        self.assertEqual(["stick"] * 4, self.things[x + 1, y])
        self.assertEqual(["digging stick"], self.things[x, y])
        first = next(i for i, line in enumerate(lines) if line.startswith("drop @"))
        self.assertFalse([line for line in lines[first:] if line.startswith("goto") and not line.startswith(f"goto @{x},{y}")])

    def test_the_search_for_wood_does_not_lead_away_from_the_fire(self):
        """Each stick was dropped where it lay, and the next was the nearest from there: 330 steps from home at last."""
        x, y, z = self.game.s["pos"]
        self.pilot.fire.fire_side = [x, y + 20, z]  # he had been out for something when the wood ran short
        self.pilot.gear.lamp_check = self.pilot.gear.recover = lambda *_a: None
        self.pilot.fire.far_wood = lambda nearest: True
        lines = self.ground(*[[(x, y - 20 * n), ["stick"]] for n in range(1, 6)])
        self.assertFalse(self.pilot.fire.feed(f"@{x + 1},{y + 20}", 4))
        self.assertFalse([line for line in lines if line.startswith("goto") and f",{y + 20}" not in line])

    def test_the_club_is_looked_for_at_the_store_when_none_is_known(self):
        x, y, z = self.game.s["pos"]
        self.pilot.notes.store_tile = lambda: [x + 4, y, z]
        self.pilot.notes.seen = {}
        self.ground([(x + 4, y), ["twig", "cudgel"]])
        self.assertEqual("cudgel", self.pilot.crafts.fetch_heavy()[0])
        self.things[x + 4, y] = ["twig"]
        self.pilot.notes.seen = {}
        self.assertIsNone(self.pilot.crafts.fetch_heavy())

    def test_the_pot_is_fetched_to_the_fire(self):
        x, y, z = self.game.s["pos"]
        self.ground([(x - 3, y), ["medium tin can"]])
        self.pilot.notes.seen = {f"{x - 3},{y},{z}": ["medium tin can"]}
        self.pilot.kitchen.bring_pot()
        self.assertEqual([x, y, z], list(self.game.s["pos"]))
        self.assertEqual(["medium tin can"], self.things[x, y])

    def test_who_ate_little_eats_without_hunger(self):
        self.pilot.kitchen.food_left = lambda: 5
        self.pilot.notes.trips["kcal"] = {"9": 2500, "10": 300, "11": 200}
        self.assertTrue(self.pilot.body.lean(self.game.reply()))
        self.pilot.kitchen.food_left = lambda: 2
        self.assertFalse(self.pilot.body.lean(self.game.reply()))
        self.pilot.kitchen.food_left = lambda: 5
        self.pilot.notes.trips["kcal"] = {"10": 2500, "11": 2300}
        self.assertFalse(self.pilot.body.lean(self.game.reply()))

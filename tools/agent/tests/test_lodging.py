"""Who has no home yet finds one: a house is chosen, its rooms are walked through, and what each is for comes from what was seen."""
import json
import unittest

from pilot.days import Homeless, day
from pilot.errands import OFFERS
from pilot.guard import Interrupted
from pilot.part import Died, Stop
from .fake import Game, pilot

# west a porch, two rooms and a hall; the small one in the north has one door and no window
HOUSE = ["...................",
         "...#########.......",
         "...#...#...#.......",
         "...#...+...#.......",
         "...#...#...#.......",
         "...#####.###.......",
         '...#......."......',
         "...+.......#.......",
         "...#.......#.......",
         "...#########.......",
         "..................."]
LEFT, TOP = 100, 100


class World(Game):
    """Only what can be seen from where he has stood is on the map: his room, its walls and its doors."""

    def __init__(self, rows, at, high=20, **state):
        super().__init__(**state)
        self.high, self.empty, self.named = high, [], []
        self.inner = range(TOP + 2, TOP + len(rows) - 2)
        self.drawn = {(LEFT + x, TOP + y): c for y, row in enumerate(rows) for x, c in enumerate(row)}
        self.known, self.hearth, self.places = {}, None, []
        self.s["pos"] = [*at, 0]

    def real(self, t):
        return self.drawn.get(t, ".")

    def see(self):
        me = tuple(self.s["pos"][:2])
        todo = [me]
        for x, y in todo:
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    n = x + a, y + b
                    if max(abs(n[0] - me[0]), abs(n[1] - me[1])) <= 20:
                        self.known[n] = self.real(n)
                        if n not in todo and self.real(n) in ".F":
                            todo.append(n)
        self.s["map"] = ["".join(self.known.get((me[0] + x, me[1] + y), " ") for x in range(-20, 21)) for y in range(-self.high, self.high + 1)]
        self.s["map_radius"] = [20, self.high]
        self.s["outside"] = not (LEFT + 3 < me[0] < LEFT + 11 and me[1] in self.inner)

    def __call__(self, line):
        if line.startswith("goto @") and self.real(tuple(int(n) for n in line.split()[1][1:].split(",")[:2])) == "#":
            return {"ok": False, "error": "no way there that you know of"}
        r = super().__call__(line)
        self.see()
        if line.startswith("overmap"):
            return {"ok": True, "places": self.places}
        if line.startswith("route"):
            return {"ok": True, "route": [[1, 0]]}
        if line.startswith("look") and line.endswith("window"):
            me = self.s["pos"]
            return {**r, "features": [{"name": "empty window", "dx": x - me[0], "dy": y - me[1]} for x, y in self.empty]}
        if line.startswith("look") and line.endswith("door"):
            me = self.s["pos"]
            return {**r, "features": [{"name": name, "dx": x - me[0], "dy": y - me[1]} for name, x, y in self.named]}
        if line.startswith("look") and self.hearth and line.split()[-1] in self.hearth[0]:
            (name, (x, y)), me = self.hearth, self.s["pos"]
            return {**r, "features": [{"name": name, "dx": x - me[0], "dy": y - me[1]}]}
        return {**r, **self.s, "pos": list(self.s["pos"])}


def newcomer(rows=HOUSE, at=(LEFT + 6, TOP + 7), **state):
    g = World(rows, at, **state)
    p = pilot(g)
    p.notes.base_file.unlink()
    p.house.to_den = p.house.secure = lambda: None
    p.house.block = lambda x, y: ", nothing to block it with"
    return g, p


class Settles(unittest.TestCase):
    def test_the_house_he_stands_in(self):
        g, p = newcomer()
        p.lodging.find_home()
        den = json.loads(p.notes.den_file.read_text())
        self.assertIn(tuple(den[:2]), {(LEFT + x, TOP + y) for x in (4, 5, 6) for y in (2, 3, 4)})
        self.assertEqual([[LEFT + 3, TOP + 7]], [d[:2] for d in p.notes.trips["doors"]])
        self.assertIsNotNone(p.notes.store_tile())

    def test_the_store_is_beside_the_fire(self):
        g, p = newcomer([r.replace("#.......#", "#......F#") if i == 8 else r for i, r in enumerate(HOUSE)])
        g.hearth = "fireplace", (LEFT + 10, TOP + 8)
        p.lodging.find_home()
        x, y = p.notes.store_tile()[:2]
        self.assertEqual(1, max(abs(x - LEFT - 10), abs(y - TOP - 8)))

    def test_a_wall_broken_open_is_no_home(self):
        g, p = newcomer([r.replace("...+...", ".......") if i == 7 else r for i, r in enumerate(HOUSE)])
        house, _rooms = p.lodging.walk_through((LEFT + 6, TOP + 7))
        self.assertEqual([], house)

    def test_a_house_higher_than_the_map(self):
        """In the trial the room in the south reached the rim of what is shown, passed for open air, and the house was given up."""
        tall = HOUSE[:7] + [HOUSE[8]] * 14 + HOUSE[7:]
        g, p = newcomer(tall, at=(LEFT + 6, TOP + 22), high=8)
        self.assertIsNone(p.lodging.move_in((LEFT + 6, TOP + 22)))
        self.assertLess(p.notes.den_tile()[1], TOP + 5)

    def test_an_unarmed_newcomer(self):
        """In the trial he was sent back for want of a weapon, with no place to go back to, and walked past the kitchen knives."""
        g, p = newcomer(wielding="nothing")
        p.gear.arm = lambda *_: False
        self.assertIsNone(p.body.unfit(p.game.state()))
        p.gear.arm = lambda *_: g.s.update(wielding="combat knife") or True
        p.lodging.find_home()
        self.assertEqual("combat knife", g.s["wielding"])
        g.s["wielding"], p.gear.arm = "nothing", lambda *_: False
        self.assertEqual("no weapon", p.body.unfit(p.game.state()))  # now there is a place to turn back to

    def test_a_window_without_glass(self):
        """He climbed in by one: a room that has one is no bedroom, and any other is to be blocked."""
        rows = [r.replace('#...+', '"...+') if i == 3 else r for i, r in enumerate(HOUSE)]
        g, p = newcomer(rows)
        g.empty = [(LEFT + 3, TOP + 3)]
        self.assertIn("1 windows are broken", p.lodging.move_in((LEFT + 6, TOP + 7)))
        g, p = newcomer()
        g.empty = [(LEFT + 11, TOP + 6)]
        self.assertIsNone(p.lodging.move_in((LEFT + 6, TOP + 7)))
        self.assertEqual({(LEFT + 11, TOP + 6)}, p.house.gaps)

    def test_a_door_drawn_as_a_wall(self):
        """A locked or a damaged one looks like a wall on the map: a house full of doors was "one room" without any."""
        rows = [r.replace("#...+...#", "#...#...#") if i == 3 else r for i, r in enumerate(HOUSE)]
        for name, lives in ("closed wood door", True), ("damaged wood door", False), ("empty door frame", False):
            g, p = newcomer(rows, at=(LEFT + 5, TOP + 3))
            g.named = [(name, LEFT + 7, TOP + 3)]
            with self.subTest(name):
                self.assertEqual(lives, p.lodging.move_in((LEFT + 5, TOP + 3)) is None)

    def test_a_store_behind_a_locked_door(self):
        """The night he moved in, the room next to the den counted as his. Its door was locked, and he could not go home for it."""
        rows = [r.replace("#...+...#", "#...#...#") if i == 3 else r for i, r in enumerate(HOUSE)]
        rows = [r.replace("#####.###", "###+#+###") if i == 5 else r for i, r in enumerate(rows)]
        east = {(LEFT + x, TOP + y) for x in (8, 9, 10) for y in (2, 3, 4)}
        g, p = newcomer(rows)
        g.drawn[LEFT + 8, TOP + 5] = "#"
        g.named = [("closed wood door", LEFT + 8, TOP + 5)]
        g.known.update({t: "`" for t in east})  # seen through its window
        self.assertIsNone(p.lodging.move_in((LEFT + 6, TOP + 7)))
        self.assertNotIn(tuple(p.notes.store_tile()[:2]), east)
        # one who was given such a store before this was known chooses anew
        p.notes.settle_at([LEFT + 8, TOP + 3, 0], p.notes.den_tile(), p.notes.trips["doors"])
        went = []

        def walk_to(t):
            went.append(tuple(t[:2]))
            if tuple(t[:2]) in east:
                raise Stop("no way there: no way there that you know of")
        p.walking.walk_to = walk_to
        g(f"goto @{LEFT + 6},{TOP + 7}")
        p.house.home()
        self.assertEqual(2, len(went))
        self.assertEqual(tuple(p.notes.store_tile()[:2]), went[-1])

    def test_inside_already(self):
        g, p = newcomer()
        g("state")
        self.assertEqual((LEFT + 6, TOP + 7), p.lodging.way_in((LEFT + 6) // 24, (TOP + 7) // 24))

    def test_what_was_found_wanting_is_written_down(self):
        """A walk reads the notes anew, and what was put into the old ones was lost."""
        g, p = newcomer()
        p.lodging.unfit()
        p.notes.keep_notes()
        p.notes.load_notes()
        p.lodging.reject(4, 5, "it", "no door")
        p.notes.load_notes()
        self.assertEqual({"4,5": "no door"}, p.notes.trips["unfit"])

    def test_no_room_with_one_door(self):
        g, p = newcomer([r.replace("#...+", "#....") if i == 3 else r for i, r in enumerate(HOUSE)])
        self.assertIn("one door only", p.lodging.move_in((LEFT + 6, TOP + 7)))
        self.assertIsNone(p.notes.store_tile())

    def test_the_next_house_when_the_first_is_unfit(self):
        g, p = newcomer(at=(LEFT, TOP), place="field")
        g.places = [["house", 0, 0], ["house", 1, 0], ["funeral home", 0, 1]]
        seen, whys = [], iter(["it stands open", None])
        p.walking.go = lambda to: seen.append(to)
        p.lodging.way_in = lambda x, y: (x, y)
        p.mind.judge = lambda kind, text, ask, options, rule, **more: rule
        p.lodging.move_in = lambda at: next(whys)
        p.lodging.find_home()
        self.assertEqual(["0 0", "1 0"], seen)
        self.assertEqual(["it stands open"], list(p.notes.trips["unfit"].values()))

    def test_a_quiet_house_far_out_comes_before_the_near_ones_in_the_town_that_kills(self):
        g, p = newcomer(at=(LEFT, TOP), place="field")
        x, y = LEFT // 24, TOP // 24
        g.places = [["house", dx, dy] for dx in range(-3, 4) for dy in (-4, -3, -2)] + [["evac shelter A-23", -5, 8]]
        p.notes.trips["hazards"] += [[x + dx, y - 3, 25, p.sky.hours(p.game.state()), "died here"] for dx in (-2, 0, 2)]
        found = p.lodging.houses()
        text, *at = found["house1"]
        self.assertEqual([x - 5, y + 8], at)
        self.assertIn("alone, no other building within 3 map tiles", text)
        self.assertEqual(6, len(found))
        self.assertIn("right around it", found["house2"][0] + found["house6"][0])

    def test_a_house_behind_a_crowd_comes_after_one_the_other_way(self):
        g, p = newcomer(at=(LEFT, TOP), place="field")
        x, y = LEFT // 24, TOP // 24
        g.places = [["house", 4, 0], ["house", -6, 0]]
        do = p.game.do

        def route(line, *a, **k):
            if not line.startswith("route "):
                return do(line, *a, **k)
            far = int(line.split()[1])
            return {"route": [[i if far > 0 else -i, 0] for i in range(1, abs(far) + 1)]}
        p.game.do = route
        self.assertEqual([x + 4, y], [*p.lodging.houses()["house1"][1:]])
        p.notes.trips["hazards"] += [[x + 1, y, 27, p.sky.hours(p.game.state()), "feral human"]]
        found = p.lodging.houses()
        self.assertEqual([x - 6, y], [*found["house1"][1:]])
        self.assertIn("feral human", found["house2"][0])

    def test_the_next_house_when_the_way_to_the_first_is_barred(self):
        g, p = newcomer(at=(LEFT, TOP), place="field")
        g.places = [["house", 0, 0], ["house", 1, 0]]
        ways = iter([Stop("too many on the way: 5 zombies"), None])

        def go(_to):
            if trouble := next(ways):
                raise trouble
        p.walking.go = go
        p.lodging.way_in = lambda x, y: (x, y)
        p.lodging.move_in = lambda at: None
        p.mind.judge = lambda kind, text, ask, options, rule, **more: rule
        p.lodging.find_home()
        self.assertEqual({}, p.lodging.unfit())  # nothing is wrong with the house itself
        self.assertEqual(1, len(p.notes.trips["barred"]))
        self.assertEqual(1, len(p.lodging.houses()))
        p.notes.trips["barred"] = {at: -1 for at in p.notes.trips["barred"]}
        self.assertEqual(2, len(p.lodging.houses()))
        p.notes.base_file.unlink(missing_ok=True)
        ways = iter([Died("dead")])
        with self.assertRaises(Died):
            p.lodging.find_home()

    def test_turning_back_without_a_home(self):
        """He was told to walk the 0 tiles home, and of the food there."""
        g, p = newcomer(at=(LEFT, TOP), place="field")
        foes = [{"name": "zombie", "dx": 8, "dy": 0, "dist": 8, "health": "|||||", "attitude": "hostile", "sees_you": True}] * 6
        asked = []
        p.foes.odds = lambda s, foes: 3
        p.foes.describe = lambda s, foes: "six zombies."
        p.refuge.plight = lambda s: "hurt"  # then nobody is asked who has a home
        p.mind.judge = lambda kind, text, ask, options, rule, **more: asked.append(" ".join([text, ask, *options.values()])) or "turn_back"
        with self.assertRaises(Stop):
            p.combat.turn_back_from(g("state"), foes)
        self.assertIn("no home yet", asked[0])
        self.assertNotRegex(asked[0], "tiles home|come home|Food at home")

    def test_who_has_no_home_is_away_from_it(self):
        g, p = newcomer()
        self.assertTrue(p.walking.away(g("state")))
        p.lodging.find_home()
        self.assertFalse(p.walking.away(g("state")))

    def test_only_who_has_none(self):
        g, p = newcomer()
        state = Homeless()
        state.me = p
        self.assertTrue(p.machine.made([state])[0].wanted(g("state")))
        p.lodging.find_home()
        self.assertFalse(p.machine.made([state])[0].wanted(g("state")))



class Moves(unittest.TestCase):
    """Aug 6: two windows without glass and an empty doorway, and no plank to close them: the house was given up by nobody."""

    def setUp(self):
        self.g, self.p = newcomer()
        self.p.lodging.find_home()
        self.old = self.p.notes.base_file.read_text(), self.p.notes.den_file.read_text()
        self.p.places.pack = lambda **_k: None
        self.p.wilds.wild_places = self.p.hunting.egg_rounds = lambda: []
        self.p.notes.trips.update(hearth=[1, 2, 0], stock=9)

    def test_offered_only_while_it_stands_open(self):
        self.assertEqual([], self.p.lodging.moves())
        self.p.house.gaps.add((103, 104))
        (text, do), = self.p.lodging.moves()
        self.assertIn("@103,104", text)
        self.assertEqual(self.p.lodging.another_home, do)
        self.assertIn("move", [offer.name for offer in OFFERS if offer.of(self.p.errands)])

    def test_the_next_house_is_home(self):
        self.p.notes.trips["breach"] = [103, 104]
        self.p.lodging.houses = lambda: {"house1": ("house", 9, 9)}
        self.p.walking.go = lambda _to: None
        self.p.lodging.way_in = lambda _x, _y: (1, 1)
        self.p.lodging.move_in = lambda at: self.assertEqual((1, 1), at) or self.p.notes.settle_at([220, 220, 0], [221, 220, 0], [])
        self.p.lodging.another_home()
        trips = self.p.notes.trips
        self.assertEqual([220, 220, 0], self.p.notes.store_tile())
        self.assertFalse({"hearth", "stock", "breach"} & set(trips))
        at, = trips["old_homes"]
        self.assertIn("@103,104", trips["unfit"][at])
        self.assertEqual([], self.p.lodging.moves())
        gone = []
        self.p.errands.visit = lambda *a: gone.append(a)
        for _ in range(3):
            self.p.lodging.left_homes()[0][1]()
        self.assertEqual(3, len(gone))
        self.assertEqual([], self.p.lodging.left_homes())

    def test_none_found_and_the_old_one_stays(self):
        self.p.house.gaps.add((103, 104))
        with self.assertRaises(Stop):
            self.p.lodging.another_home()  # the map knows no other house
        self.assertEqual(self.old, (self.p.notes.base_file.read_text(), self.p.notes.den_file.read_text()))
        self.assertEqual(([1, 2, 0], 9), (self.p.notes.trips["hearth"], self.p.notes.trips["stock"]))
        self.assertEqual(({}, {}), (self.p.notes.trips["unfit"], self.p.notes.trips["old_homes"]))
        self.assertTrue(self.p.lodging.moves())


    def test_a_fight_on_the_way_does_not_lead_back(self):
        """What cuts a walk short is no Stop: the wreck that he had just left was made his home again, with him out on the street."""
        self.p.house.gaps.add((103, 104))
        self.p.lodging.houses = lambda: {"house1": ("house", 9, 9)}

        def fought(_to):
            raise Interrupted("after a fight")
        self.p.walking.go = fought
        with self.assertRaises(Interrupted):
            self.p.lodging.another_home()
        self.assertIsNone(self.p.notes.store_tile())
        now = self.p.machine.now()
        self.assertIn("Homeless", [s.name for s in self.p.machine.made(day()) if s.__class__.__name__ != "Chore" and s.wanted(now)])
        self.p.lodging.houses = lambda: {}
        with self.assertRaises(Stop):  # nothing else far and wide: then the old one after all
            self.p.lodging.find_home()
        self.assertEqual(self.old, (self.p.notes.base_file.read_text(), self.p.notes.den_file.read_text()))
        self.assertNotIn("given_up", self.p.notes.trips)


class CannotBeHeld(unittest.TestCase):
    """Aug 6: fifteen lost fights in and around a house that was open on four sides. To move out was an errand, errands are for
    who is well, and he was hurt every time, as they came in through the holes."""

    def home(self, clock=1.0, holes=((103, 104),), storms=(), **state):
        g = Game(**{"pain": "Distressing pain", "light": "very dark", **state})
        p = pilot(g)
        p.sky.clock = lambda _s: clock
        p.sky.out_hours = lambda _s, _margin=0: not 5 < clock < 20
        p.house.gaps |= set(holes)
        now = p.sky.hours(p.game.state())
        p.notes.trips["stormed"] = [now - h for h in storms]
        p.places.unready = lambda _s: None
        return g, p

    def first(self, p):
        now = p.machine.now()
        return next((s.name for s in p.machine.made(day()) if s.__class__.__name__ != "Chore" and s.wanted(now)), None)

    def test_hurt_in_an_open_house_at_night(self):
        self.assertEqual("Untenable", self.first(self.home()[1]))
        self.assertEqual("Recovering", self.first(self.home(holes=())[1]))

    def test_whatever_hours_he_keeps(self):
        """This one goes out by day only, so the first time it mattered nobody asked."""
        g, p = self.home()
        del p.sky.out_hours
        p.sky.HOURS = "day"
        self.assertEqual("Untenable", self.first(p))
        p.body.rest = p.body.bandages = p.gear.arm = p.gear.wear_bag = p.guns.arm = p.gear.quick_draw = p.inventory.pack = \
            p.gear.ready_lamp = lambda *_a: None
        p.places.pack(moving=True)
        with self.assertRaises(Stop):
            p.places.pack()

    def test_shut_doors_that_they_come_through_all_the_same(self):
        self.assertEqual("Untenable", self.first(self.home(holes=(), storms=(3, 20, 50))[1]))
        self.assertEqual("Recovering", self.first(self.home(holes=(), storms=(3, 20, 90))[1]))  # one of them long ago

    def test_not_when_he_would_not_get_there(self):
        for why, home in {"by day": self.home(clock=12.0), "at the end of the night": self.home(clock=4.0),
                          "pain": self.home(pain="Severe pain"), "bleeding": self.home(wounds=[{"part": "torso", "bleeding": 1}]),
                          "somebody there": self.home(creatures=[{"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 9,
                                                                  "dx": 9, "dy": 0}])}.items():
            self.assertNotEqual("Untenable", self.first(home[1]), why)

    def test_once_in_a_while(self):
        g, p = self.home(storms=(3,))
        asked = []
        p.mind.judge = lambda kind, text, ask, options, rule, **more: asked.append((text, rule, more)) or "stay"
        p.lodging.another_home = lambda: self.fail("he stays")
        state, = [s for s in p.machine.made(day()) if s.name == "Untenable"]
        state.act(p.machine.now())
        (text, rule, more), = asked
        self.assertIn("@103,104", text)
        self.assertEqual(("move", {"up": "either way"}), (rule, more))
        self.assertEqual("Recovering", self.first(p))

    def test_boards_that_lie_about(self):
        """Aug 12: he was to give the house up because nothing at hand closed the window; six planks and sixteen nails lay beside it."""
        for nails, light, rule in (("16 x nail", "bright", "board"), ("7 x nail", "bright", "move"), ("16 x nail", "very dark", "move")):
            g, p = self.home(storms=(3,), light=light)
            p.sky.dark = lambda _s, *_a: light != "bright"
            base = p.notes.base_tile() or [100, 100, 0]
            p.notes.seen = {f"{base[0]},{base[1]},{base[2]}": ["4 x plank", nails], f"104,104,{base[2]}": ["plank", "wooden panel"]}
            asked, done = [], []
            p.mind.judge = lambda kind, text, ask, options, rule, **more: asked.append((text, list(options), rule)) or rule
            p.house.mend = lambda: done.append("mend")
            p.lodging.another_home = lambda: done.append("move")
            state, = [s for s in p.machine.made(day()) if s.name == "Untenable"]
            state.act(p.machine.now())
            (text, options, told), = asked
            self.assertEqual(rule, told)
            self.assertEqual("board" in options, rule == "board")
            self.assertEqual("5 planks and 16 nails" in text, nails == "16 x nail")
            self.assertEqual("nothing at hand closes that" in text, nails != "16 x nail")
            self.assertEqual(["mend" if rule == "board" else "move"], done)

    def test_he_goes_hurt_as_he_is(self):
        g, p = self.home()
        p.mind.judge = lambda *_a, **_k: "move"
        gone = []
        p.lodging.another_home = lambda: gone.append(p.errands.chosen)
        state, = [s for s in p.machine.made(day()) if s.name == "Untenable"]
        state.act(p.machine.now())
        self.assertEqual(1, len(gone))
        self.assertTrue(gone[0])

    def test_what_counts_as_a_storm(self):
        g, p = self.home(holes=())
        for _ in range(3):  # one and the same
            p.lodging.storm(g.s | p.game.state())
        self.assertEqual(1, p.lodging.storms(p.game.state()))


if __name__ == "__main__":
    unittest.main()

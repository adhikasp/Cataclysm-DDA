"""Who has no home yet finds one: a house is chosen, its rooms are walked through, and what each is for comes from what was seen."""
import json
import unittest

from pilot.days import Homeless
from pilot.errands import OFFERS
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
        self.p.places.pack = lambda: None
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


if __name__ == "__main__":
    unittest.main()

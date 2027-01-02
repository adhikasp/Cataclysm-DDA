"""A companion who falls behind is waited for, looked for and fetched."""
import unittest

from pilot.errands import Task
from pilot.part import Stop

from .fake import Game, pilot

NAME = "Francisco Guerrero"
FRIEND = {"name": NAME, "person": True, "follows": True, "attitude": "friendly", "mood": "Following", "health": "|||||",
          "dist": 20, "dx": -20, "dy": 0, "wields": "cudgel"}


class LeftBehind(unittest.TestCase):
    def setUp(self):
        self.game = Game(creatures=[dict(FRIEND)])
        self.pilot = pilot(self.game)
        self.people, self.asked, answer = self.pilot.people, [], self.game.__call__

        def call(line):
            self.asked.append(line)
            self.hears(line)
            return answer(line)
        self.hears = lambda line: None
        self.pilot.game.ask = self.pilot.game.do = call
        self.people.welcome(self.pilot.game.state())
        self.known = self.pilot.notes.trips["people"][NAME]
        self.here = list(self.game.s["pos"])

    def friend(self, **more):
        self.game.s["creatures"] = [FRIEND | more]

    def test_where_they_were_seen_last_is_noted(self):
        self.assertEqual([self.here[0] - 20, self.here[1], self.here[2]], self.known["last"])

    def test_he_walks_back_to_one_who_does_not_come(self):
        def hears(line):
            if line == f"goto @{self.here[0] - 20},{self.here[1]} 2":
                self.friend(dist=2, dx=-2)
        self.hears = hears
        self.people.regroup([NAME])
        self.assertIn(f"goto @{self.here[0] - 20},{self.here[1]} 2", self.asked)
        self.assertNotIn("lost", self.known)

    def test_who_does_not_come_even_then_is_noted_as_lost_and_eats_nothing(self):
        self.assertEqual(2, self.people.mouths())
        self.people.regroup([NAME])
        self.assertIn("lost", self.known)
        self.assertEqual(1, self.people.mouths())

    def walk(self, goal="2 22"):
        """Sep 5: twelve minutes through a wood in one go, and she was five map tiles from home when he looked round at the end."""
        x, y = self.here[:2]

        def hears(line):
            if line.startswith("travel") and self.game.s["creatures"]:
                self.friend(dist=16, dx=-16)
            if line == "act pause 10":
                self.friend(dist=2, dx=-2)
        self.hears, answer = hears, self.pilot.game.do

        def do(line):
            r = answer(line)
            return {**r, "ok": True, "stopped": f"{NAME} falls behind, 16 m away at @{x - 16},{y},{self.here[2]}"} if line.startswith("travel") else r
        self.pilot.game.do = do
        return self.pilot.walking.travel(goal, self.pilot.game.state())

    def test_who_drops_back_on_the_way_is_waited_for_there(self):
        self.walk()
        self.assertEqual(1, self.asked.count("act pause 10"))
        self.assertNotIn("lost", self.known)

    def test_who_was_lost_and_found_again_is_waited_for_on_the_way_home(self):
        """Sep 6: fetched from a wood nineteen map tiles off, and left behind again on the way home: still noted as lost."""
        self.known["lost"] = 1
        self.friend(dist=6, dx=-6)
        self.walk()
        self.assertEqual(1, self.asked.count("act pause 10"))

    def out_of_the_cellar(self):
        """Sep 6: up from the store and off to the wood in one go, with them still at the foot of the stairs."""
        self.game.s["pos"][2] = -1
        self.friend(dist=3, dx=-3)

        def climb(_s, z):
            self.game.s["pos"][2] = z
            self.friend(dist=3, dx=-3, dz=-1)
        self.pilot.walking.climb = climb

        def hears(line):
            if line == "act pause 10":
                self.friend(dist=2, dx=-2)
        self.hears = hears
        self.pilot.walking.travel("2 22", self.pilot.game.state())

    def test_who_is_still_in_the_cellar_is_waited_for_at_the_top_of_the_stairs(self):
        self.out_of_the_cellar()
        steps = [a for a in self.asked if a.split()[0] in ("goto", "travel") or a == "act pause 10"]
        self.assertEqual(["goto", "act pause 10", "travel"], [a if "pause" in a else a.split()[0] for a in steps])

    def test_he_looks_round_at_each_stretch_of_the_way_to_a_far_tile(self):
        x, y, z = self.here
        self.friend(dist=2, dx=-2)
        waited = []
        self.people.regroup = lambda names: waited.append((self.game.s["pos"][0] - x, names))

        answer = self.pilot.game.do

        def do(line):
            if not line.startswith("goto"):
                return answer(line)
            self.game.s["pos"] = [min(self.game.s["pos"][0] + 60, x + 130), y, z]
            return {"ok": True}
        self.pilot.game.do = do
        self.pilot.walking.on_and_on(f"@{x + 130},{y}")
        self.assertEqual([(60, [NAME]), (120, [NAME])], waited)

    def test_who_was_waited_for_in_vain_is_not_waited_for_again_at_the_end(self):
        self.people.regroup([NAME])
        self.asked.clear()
        self.people.regroup([NAME])
        self.assertEqual([], [a for a in self.asked if "pause" in a])

    def asleep(self, **more):
        """Sep 5: she lay beside the store and still "followed": he went up the stairs and out of the house without her."""
        self.friend(asleep=True, **more)
        self.orders = []

        def order(text, name):
            self.orders.append(text)
            if "wake" in text:
                self.friend(**more)
            return True
        self.people.order = order

    def test_who_sleeps_is_woken_before_a_trip_together(self):
        self.asleep(dist=2, dx=-2)
        self.pilot.mind.judge = lambda *_a, **_k: "along"
        self.people.company("pick berries")
        self.assertEqual(["Tell .* to wake up"], self.orders)

    def test_who_guards_the_house_may_sleep_on(self):
        self.asleep(dist=2, dx=-2, mood="Ignoring")
        self.pilot.mind.judge = lambda *_a, **_k: "guard"
        self.people.company("pick berries")
        self.assertEqual([], self.orders)

    def test_who_sleeps_at_home_is_not_waited_for_on_the_way_to_the_fire(self):
        self.asleep(dist=9, dx=-9)
        self.pilot.walking.away = lambda _s: False
        self.assertEqual([], self.people.party(self.pilot.game.state()))
        self.assertEqual([], self.orders)

    def test_who_fell_asleep_on_the_road_is_woken_and_comes(self):
        self.asleep(dist=9, dx=-9)
        self.pilot.walking.away = lambda _s: True
        self.assertEqual([NAME], self.people.party(self.pilot.game.state()))
        self.assertEqual(["Tell .* to wake up"], self.orders)

    def test_nobody_is_shouted_awake_with_an_enemy_near(self):
        self.asleep(dist=2, dx=-2)
        self.game.s["creatures"].append(self.game.enemy(dist=9, dx=9, dy=0))
        self.people.wake(self.pilot.game.state())
        self.assertEqual([], self.orders)

    def test_nobody_is_waited_for_with_an_enemy_about(self):
        self.game.s["creatures"].append(self.game.enemy(dist=9, dx=9, dy=0))
        self.people.regroup([NAME])
        self.assertNotIn("act pause 10", self.asked)

    def test_the_lost_one_is_a_trip_of_its_own(self):
        self.assertEqual([], self.people.left_behind())
        self.game.s["creatures"], self.known["lost"] = [], 0
        self.known["last"] = [self.here[0] - 200, self.here[1], 0]
        self.pilot.places.way_facts = lambda *_at: "8 map tiles west from home"
        (text, fetch), = self.people.left_behind()
        self.assertIn(NAME, text)
        went = []
        self.pilot.house.home = lambda: went.append("home")

        def go(target):
            went.append(target)
            self.friend(dist=2, dx=-2)
        self.pilot.walking.go = go
        fetch()
        self.assertEqual([f"@{self.here[0] - 200},{self.here[1]}", "home"], went)
        self.assertNotIn("lost", self.known)
        self.assertEqual([], self.people.left_behind())

    def test_the_wire_around_them_is_broken(self):
        """Aug 25: he stood on the very tile he was seen on last, in a field fenced with barbed wire: "You can't travel there"."""
        g, went = self.game, []
        rx, ry = g.s["map_radius"]
        rows = [["." for _ in row] for row in g.s["map"]]
        for row in rows:
            row[rx + 3] = "^"
        g.s["map"] = ["".join(r) for r in rows]
        self.friend(dist=5, dx=5)
        self.known["lost"] = 0
        self.pilot.house.home = lambda: went.append("home")

        def go(target):
            raise Stop(f"cannot get to {target}: You can't travel there.")
        self.pilot.walking.go = go

        def hears(line):
            if line.startswith(f"goto @{self.here[0] + 2},"):
                g.s["pos"] = [self.here[0] + 2, int(line.split(",")[1].split()[0]), self.here[2]]
                self.friend(dist=3, dx=3)
            if line == "act RIGHT":
                rows[ry][rx + 1] = "."
                g.s["map"] = ["".join(r) for r in rows]
                self.friend(dist=1, dx=1)
        self.hears = hears
        g.s["map"] = ["".join(r) for r in rows]
        self.people.fetch_back(NAME)
        self.assertIn("act smash", self.asked)
        self.assertEqual(["home"], went)
        self.assertNotIn("lost", self.known)

    def test_another_reason_to_stop_is_still_one(self):
        def go(_target):
            raise Stop("turning back, bleeding")
        self.pilot.walking.go = go
        self.assertRaises(Stop, self.people.fetch_back, NAME)

    def test_who_was_never_gone_to_is_not_called_gone(self):
        """He stood in the cellar with no way past an old mark of danger, and said that the companion was not there any more."""
        self.known["last"], chosen = [self.here[0] + 60, self.here[1] - 330, 0], []

        def go(target):
            chosen.append(self.pilot.errands.chosen)
            raise Stop(f"cannot get to {target}: no known way there that keeps clear of the places marked as dangerous")
        self.pilot.walking.go = go
        self.assertRaises(Stop, self.people.fetch_back, NAME)
        self.assertEqual([True], chosen)

    def followers(self, *places):
        """The game's list of followers, where she is on the next of those map tiles each time it is opened."""
        places, tab, answer = list(places), [], self.pilot.game.ask
        head = {"name": "Faction", "lines": ["  Faction", "  Your Faction  Your Followers  Other Factions Creatures"]}

        def call(line):
            if line == "act factions":
                tab[:] = ["Your Faction"]
                return {"ok": True, "category": "default", "windows": [head, {"name": "Faction", "lines": ["  You have no camps"]}]}
            if line in ("act NEXT_TAB", "act DOWN") and tab:
                tab.append(line)
                x, y = (places.pop(0) if len(places) > 1 else places[0]) if line == "act DOWN" else (1, 1)
                names = ["  Somebody Else", f"> {NAME}"] if line == "act DOWN" else ["> Somebody Else", f"  {NAME}"]
                return {"ok": True, "category": "default", "windows": [head, {"name": "Faction", "lines": names}, {"name": "Faction", "lines": [
                    f"  Location: ({x},{y},0)", "  Status: Following", "  Condition: She is moderately injured."]}]}
            return answer(line)
        self.pilot.game.ask = call

    def test_the_game_tells_where_they_are_now(self):
        """Sep 3: gone to where she was seen last, two days before; the game's own list had her five map tiles nearer home."""
        self.game.s["creatures"], self.known["lost"] = [], 0
        self.known["last"] = [self.here[0] - 400, self.here[1], 0]
        tile = [(self.here[0] - 200) // 24, self.here[1] // 24]
        self.followers(tile)
        self.pilot.places.way_facts = lambda *at: str(at)
        (text, _fetch), = self.people.left_behind()
        self.assertEqual([t * 24 + 12 for t in tile] + [0], self.known["last"])
        self.assertIn("moderately injured now", text)
        self.assertIn(str(tuple(tile)), text)

    def test_who_walked_on_meanwhile_is_followed(self):
        self.game.s["creatures"], self.known["lost"], went = [], 0, []
        x, y = (self.here[0] - 200) // 24, self.here[1] // 24
        self.followers((x, y), (x + 3, y))
        self.pilot.house.home = lambda: went.append("home")

        def go(target):
            went.append(target)
            if len(went) == 2:
                self.friend(dist=2, dx=-2)
        self.pilot.walking.go = go
        self.people.fetch_back(NAME)
        self.assertEqual([f"@{x * 24 + 12},{y * 24 + 12}", f"@{x * 24 + 84},{y * 24 + 12}", "home"], went)
        self.assertNotIn("lost", self.known)

    def test_in_fog_they_are_waited_for(self):
        """Sep 3, fog: she stood on the middle of that map tile, saw nobody, turned home and bumped into her friend six steps on."""
        self.game.s["creatures"], self.known["lost"], waited = [], 0, []
        self.followers(((self.here[0] - 200) // 24, self.here[1] // 24))
        self.pilot.walking.go, self.pilot.house.home = lambda _at: None, lambda: None

        def hears(line):
            if line == "act pause 10":
                waited.append(line)
                if len(waited) == 5:
                    self.friend(dist=2, dx=-2)
        self.hears = hears
        self.people.fetch_back(NAME)
        self.assertEqual(5, len(waited))
        self.assertNotIn("lost", self.known)

    def test_who_came_nearer_home_is_gone_for_again(self):
        self.game.s["creatures"], self.known["lost"], self.known["sought"] = [], 0, 3
        self.pilot.notes.base_tile = lambda: self.here
        self.known["last"] = [self.here[0] - 400, self.here[1], 0]
        self.followers(((self.here[0] - 100) // 24, self.here[1] // 24))
        self.pilot.places.way_facts = lambda *_at: "4 map tiles"
        self.assertEqual(1, len(self.people.left_behind()))
        self.assertNotIn("sought", self.known)

    def test_at_home_nobody_is_lost_even_behind_a_wall(self):
        self.known["lost"], self.known["sought"] = 0, 1
        self.pilot.notes.base_tile = lambda: self.here
        self.friend(dist=9, dx=-9)
        self.people.welcome(self.pilot.game.state())
        self.assertNotIn("lost", self.known)
        self.assertNotIn("sought", self.known)

    def test_three_times_in_vain_is_enough(self):
        self.game.s["creatures"], self.known["lost"], self.known["sought"] = [], 0, 3
        self.known["last"] = [self.here[0] - 200, self.here[1], 0]
        self.assertEqual([], self.people.left_behind())

    def test_by_day_a_hale_survivor_goes_for_them_rather_than_sit_at_home(self):
        """Aug 25: the lost companion was offered all afternoon, and "stay" was the default nobody was asked about."""
        p, rules = self.pilot, []
        p.notes.base_tile, p.notes.keep_save = lambda: self.here, lambda *_a: None
        p.looting.clear_larders, p.kitchen.food_left = lambda: None, lambda: 30
        p.errands.houses, p.errands.tasks = lambda *_a, **_k: {}, lambda _s: {"friend": Task("fetch them", lambda: None)}
        p.mind.judge = lambda _k, _about, _q, _o, rule, **_m: rules.append(rule) or "stay"
        for bars in (5, 2):
            p.body.worst_hp = lambda _s, bars=bars: bars
            p.errands.errand(p.game.state())
        self.assertEqual(["friend", "stay"], rules)


if __name__ == "__main__":
    unittest.main()

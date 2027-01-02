"""Aug 6: two empty holders in the pack, the pistol deep in the trousers and the bayonet in the vest: neither was out in time."""
import unittest

from .fake import Game, pilot


class QuickDraw(unittest.TestCase):
    def setUp(self):
        self.p = pilot(Game(wielding="M4 carbine"))
        self.holds = {"nylon holster": None, "sheath": None}
        self.worn = {"nylon holster", "sheath"}
        self.fits = {("Glock 17", "nylon holster"), ("bayonet", "sheath")}
        self.tried, ask = [], self.p.game.ask
        self.p.guns.at_hand = lambda: [(7, "M4 carbine"), (13, "Glock 17")]
        self.p.gear.weapons = lambda *_a: [(3, "hatchet", "carried", 1), (2, "bayonet", "carried", 1), (1, "cleaver", "nearby", 1)]

        def told(line, *a, **k):
            if line == "inv":
                on = [f"++ {h} > {x} [0.5 of 1.0 L]: {x}" if x else f"++ {h} [0.0 of 1.0 L]" for h, x in self.holds.items() if h in self.worn]
                bag = ", ".join(f"++ {h}" for h in self.holds if h not in self.worn)
                return {"ok": True, "inventory": ["wielding M4 carbine [7/30 rounds]: magazine", f"|\\ pack > 3 items [3.0 of 9.0 L]: hatchet, {bag}", *on]}
            if line.startswith("wear "):
                self.worn.add(line[5:])
                return {"ok": True}
            return ask(line, *a, **k)
        self.p.game.ask = told
        self.p.gear.put_into = self.put

    def put(self, thing, holder):
        self.tried.append((thing, holder))
        if (thing, holder) in self.fits:
            self.holds[holder] = thing
            return True
        return False

    def test_the_pistol_and_the_blade_go_where_they_draw_fast(self):
        self.p.gear.quick_draw()
        self.assertEqual({"nylon holster": "Glock 17", "sheath": "bayonet"}, self.holds)

    def test_a_holder_from_the_pack_is_put_on_first(self):
        self.worn.clear()
        self.p.gear.quick_draw()
        self.assertEqual({"nylon holster": "Glock 17", "sheath": "bayonet"}, self.holds)

    def test_what_does_not_fit_is_asked_once(self):
        self.fits.clear()
        self.p.gear.quick_draw()
        first = len(self.tried)
        self.p.gear.quick_draw()
        self.assertEqual(first, len(self.tried))
        self.assertNotIn("cleaver", str(self.tried))  # on the floor, not his to pack here

    def test_a_full_one_is_left_alone(self):
        self.holds = {"nylon holster": "Glock 17", "sheath": "bayonet"}
        self.p.gear.quick_draw()
        self.assertEqual([], self.tried)

    def test_before_every_trip(self):
        done = []
        for part, name in ((self.p.body, "rest"), (self.p.body, "bandages"), (self.p.gear, "arm"), (self.p.gear, "wear_bag"), (self.p.guns, "arm"),
                           (self.p.inventory, "pack"), (self.p.gear, "ready_lamp")):
            setattr(part, name, lambda *_a, n=name: done.append(n))
        self.p.gear.quick_draw = lambda: done.append("quick_draw")
        self.p.sky.out_hours = lambda *_a: True
        self.p.places.pack()
        self.assertLess(done.index("quick_draw"), done.index("pack"))

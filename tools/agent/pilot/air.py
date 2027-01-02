"""Gas on the tile he stands on: out of it before anything else, and no work, search or rest in the middle of it.

He sprayed tear gas in his own den, two tiles wide, and won; then he searched the dead in it, caught his breath in it, told the
game eight times to go on in it, and coughed until the next one had eaten him.
"""
import re

from .machine import State
from .may import STEPS
from .part import Part


class Air(Part):
    # what the game shows of it: the weakest of each gas has the same name. Thin smoke is that of his own cooking
    GAS = re.compile(r"DANGER: (.*\bgas\b|hazy cloud|hallucinogenic cloud|thick smoke|fungal haze|triffid pollen|.*icidal (mist|haze)|foul-smelling air)")
    AILING = re.compile(r"Tear Gas|\bBlind|Smoke Inhalation|Relax|Spores|Poisoned")
    CLEAR, FAR = 4, 14  # steps between him and the gas that will do; how far he goes for that at most

    def clouds(self, radius):
        """The gas around, as offsets; the game tells of no more than the three nearest tiles of each kind."""
        return [(f["dx"], f["dy"]) for f in self.game.ask(f"look {radius}").get("features", []) if self.GAS.match(f["name"])]

    def foul(self, s, near=1, sure=False):
        """Whether he stands in gas, or right beside it. Asked for only when it has done something to him, or when @p sure."""
        if not sure and not self.AILING.search(str(s["effects"])):
            return False
        return any(max(abs(x), abs(y)) <= near for x, y in self.clouds(1))

    def blind(self, s):
        return bool(re.search(r"\bBlind", str(s["effects"])))

    def way_out(self, s, blocked=()):
        """The steps to a tile with clean air, as offsets one after the other; through his doors, which a walk takes for walls."""
        house, gas = {**s, "map": [row.replace("+", "'") for row in s["map"]]}, self.clouds(8) or [(0, 0)]
        foes = [(c["dx"], c["dy"]) for c in self.foes.hostiles(s, 15) if not c.get("dz")]
        steps = self.house.spread(house, [(0, 0)], *foes, *blocked)
        px, py, z = s["pos"]
        home = next((t for t in (self.notes.store_tile(), self.notes.base_tile()) if t and t[2] == z and max(abs(t[0] - px), abs(t[1] - py)) <= 30), None)
        off = lambda a, others: min((max(abs(a[0] - x), abs(a[1] - y)) for x, y in others), default=99)

        def cost(a):  # clean air first, then not into their arms, then the shortest way that does not lead out into the night
            return (max(0, self.CLEAR - off(a, gas)), max(0, 3 - off(a, foes)),
                    steps[a] + (2 * off(a, [(home[0] - px, home[1] - py)]) if home else 0))
        goal = min((a for a, n in steps.items() if 0 < n <= self.FAR), key=cost, default=None)
        way = []
        while goal and steps[goal]:
            way.append(goal)
            x, y = goal
            goal = min(((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (x + dx, y + dy) in steps), key=lambda a: (steps[a], abs(a[0] - x) + abs(a[1] - y)))
        return way[::-1]

    def step(self, dx, dy):
        """One step without a route, for no route leads through gas. @return whether he got there."""
        before = self.game.ask("state")["pos"]
        for _ in range(2):  # the first one may only open a door
            r = self.game.ask("act " + self.combat.STEPS[dx, dy])
            if "Really step into" in self.game.question(r):
                r = self.game.ask("act YES" if self.GAS.match("DANGER: " + self.game.question(r).split("step into ")[1]) else "act NO")
            self.game.messages += r.get("messages", [])
            if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
                self.game.ask("act NO")
            if (at := self.game.ask("state")["pos"]) != before:
                return at[:2] == [before[0] + dx, before[1] + dy]
        return False

    def leave(self, steps=99):
        """So many steps toward clean air. @return whether he moved at all."""
        began, blocked = self.game.ask("state")["pos"], set()
        for _ in range(4):
            s = self.game.ask("state")
            x, y, _z = at = s["pos"]
            here, stuck = (0, 0), False
            for a in self.way_out(s, [(bx - x, by - y) for bx, by in blocked])[:steps]:
                if stuck := not self.step(a[0] - here[0], a[1] - here[1]):
                    blocked.add((x + a[0], y + a[1]))
                    break
                here = a
            if not stuck or self.game.ask("state")["pos"] != at:
                break
        return self.game.ask("state")["pos"] != began

    def clear_out(self, sure=False):
        """Out of the gas, and the door shut on it. @return whether the air is clean where he ends up."""
        if not self.foul(s := self.game.ask("state"), sure=sure):
            return True
        self.game.say(f"stands in gas at @{s['pos'][0]},{s['pos'][1]}: out of it first")
        for _ in range(4):
            s = self.game.ask("state")
            way = self.way_out(s)
            if not self.leave():
                break
            now = self.game.ask("state")
            self.shut_in(s, now, way)
            if not self.foul(self.game.ask("state"), sure=True):
                return True
        self.game.say("found no way out of the gas")
        return False

    def shut_in(self, s, now, way):
        """The last door he came through, if he is past it and nothing is upon him."""
        rx, ry = s["map_radius"]
        doors = [(s["pos"][0] + x, s["pos"][1] + y) for x, y in way if s["map"][y + ry][x + rx] in "+'"]
        if doors and now["pos"][:2] != [*doors[-1]] and not self.foes.hostiles(now, 3):
            why = self.house.shut(*doors[-1], "open")
            self.game.say("the door on the gas: " + (why or "shut"))

    def see_again(self):
        """Keep still until the eyes are clear: blind he finds nothing, and takes the one who is down for dead."""
        for _ in range(30):
            s = self.game.state()
            if not self.blind(s) or self.foes.hostiles(s, 5) or self.foul(s):
                return
            self.game.do("act pause 10")


class BadAir(State):
    """He stands in gas, or it has blinded him. Nothing below goes on before that is over: every breath of it makes it worse."""
    may = STEPS
    vital = True

    def wanted(self, now):
        return "stands in gas" if self.air.foul(now.s) else "blinded" if self.air.blind(now.s) and not self.foes.hostiles(now.s, 5) else None

    def act(self, now):
        self.air.clear_out()
        self.air.see_again()

"""Gas on the tile he stands on: out of it before anything else, and no work, search or rest in the middle of it.

He sprayed tear gas in his own den, two tiles wide, and won; then he searched the dead in it, caught his breath in it, told the
game eight times to go on in it, and coughed until the next one had eaten him. Led out of it, he was out of breath, went to
sit down in his den, and that is where the gas was: each cough costs a turn, and he coughed there for 38 minutes.
"""
import re

from .machine import State
from .may import STEPS
from .part import Part


class Air(Part):
    # what the game shows of it: the weakest of each gas has the same name. Thin smoke is that of his own cooking
    GAS = re.compile(r"DANGER: (.*\bgas\b|hazy cloud|hallucinogenic cloud|thick smoke|fungal haze|triffid pollen|.*icidal (mist|haze)|foul-smelling air)")
    SMOKE = re.compile(r"DANGER: thick smoke")  # not to be stood in, but it poisons nobody who walks through it, and is soon gone
    AILING = re.compile(r"Tear Gas|\bBlind|Smoke Inhalation|Relax|Spores|Poisoned")
    GASP = re.compile(r"\binhal(e|ing)\b|got into your eyes")
    BURNS = re.compile(r"DANGER: .*(\bacid\b|\bfire\b|\bflames?\b)")
    SCORCHED = re.compile(r"\bacid\b|\bburn|in a fire|\bflames?\b", re.I)
    LINGERS, NEAR = 0.5, 2  # hours until he looks again whether it is gone; steps from it that are as bad as in it
    CLEAR, FAR = 4, 14  # steps between him and the gas that will do; how far he goes for that at most

    def start(self):
        self.seen = {}  # the map tiles with gas on them -> the hour that was seen
        self.leaving = False  # while he is on his way out of it

    def clouds(self, radius):
        """The gas around, as offsets; the game tells of no more than the three nearest tiles of each kind."""
        bad = [(f["dx"], f["dy"], f["name"]) for f in self.game.ask(f"look {radius}").get("features", []) if self.GAS.match(f["name"])]
        found = [(x, y) for x, y, _name in bad]
        if lasting := [(x, y) for x, y, name in bad if not self.SMOKE.match(name)]:
            s = self.game.ask("state")
            (px, py, z), now = s["pos"], self.sky.hours(s)
            self.seen |= {(px + x, py + y, z): now for x, y in lasting}
        return found

    def fouled(self, tile, s=None):
        """Whether gas was seen there so lately that it still hangs about. Costs nothing as long as he has met none."""
        if not self.seen or not tile:
            return False
        now = self.sky.hours(s or self.game.ask("state"))
        self.seen = {t: hour for t, hour in self.seen.items() if 0 <= now - hour < self.LINGERS}
        return any(z == tile[2] and max(abs(x - tile[0]), abs(y - tile[1])) <= self.NEAR for x, y, z in self.seen)

    def no_way(self, line):
        """For each command: why it is not to be done, if it is a walk into gas. The game asks only who comes from clean air."""
        to = re.match(r"goto @(-?\d+),(-?\d+)", line)
        if not self.seen or not to or self.leaving:
            return ""
        s = self.game.ask("state")
        tile = [int(to[1]), int(to[2]), s["pos"][2]]
        if tile == s["pos"] or not self.fouled(tile, s):
            return ""
        # with them at his heels a whiff of it is the lesser evil: barred from the way to his door by it, he ran into the crowd
        return "" if tuple(tile) not in self.seen and self.foes.hostiles(s, 8) else "gas there"

    def met(self, r, why=""):
        """After each command: gas in the way, or a breath of it, whatever he was about to do. @return what goes for its answer then."""
        if self.leaving or not (self.GAS.match(f"DANGER: {why}") or self.GASP.search(" ".join(map(str, r.get("messages", []))))):
            return r
        s = self.game.ask("state")
        if self.foes.hostiles(s, 5):  # the fight has its own rule for it
            return r
        self.clouds(3)
        if not self.foul(s, sure=True):
            return r
        self.clear_out(sure=True)
        return {**self.game.ask("state"), "stopped": "gas in the way"}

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

    def burns(self, s):
        """What he stands in, if it is acid or fire. The map shows himself on his own tile, so the game has to be asked; that is done
        only after it spoke of such a thing. He fought for a minute in what a spitter had left there, told of it at every turn."""
        if not any(self.SCORCHED.search(m) for m in [*self.game.messages[-8:], *map(str, s.get("messages", []))]):
            return ""
        return next((f["name"].removeprefix("DANGER: ") for f in self.game.ask("look 1").get("features", [])
                     if (f["dx"], f["dy"]) == (0, 0) and self.BURNS.match(f["name"])), "")

    def step_out(self, s, foes=()):
        """One step toward the nearest tile without it, rather away from @p foes than to them. @return whether he moved."""
        rx, ry = s["map_radius"]
        taken = {(c["dx"], c["dy"]) for c in s.get("creatures", [])}
        steps = self.house.spread(s, [(0, 0)])
        near = lambda a: min((max(abs(a[0] - c["dx"]), abs(a[1] - c["dy"])) for c in foes), default=9)
        clear = [a for a, n in steps.items() if 0 < n <= 8 and a not in taken and s["map"][a[1] + ry][a[0] + rx] not in "^~"]
        for x, y in sorted(clear, key=lambda a: (steps[a], -min(3, near(a)), abs(a[0]) + abs(a[1])))[:3]:
            dx, dy = self.house.first_steps(steps, x, y, 1)
            if (dx, dy) not in taken and self.step(dx, dy):
                return True
        return False

    def off_the_fire(self):
        """Out of acid or fire, as far as it takes. @return whether he stands in none of it now."""
        for i in range(8):
            s = self.game.state()
            if not (what := self.burns(s)):
                return True
            if not i:
                self.game.say(f"stands in {what} at @{s['pos'][0]},{s['pos'][1]}: out of it first")
            if not self.step_out(s, self.foes.hostiles(s, 8)):
                break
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
        self.leaving = True
        try:
            return self.get_out()
        finally:
            self.leaving = False

    def get_out(self):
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
        if self.air.foul(now.s):
            return "stands in gas"
        if self.foes.hostiles(now.s, 5):
            return None
        home = [t for t in (self.notes.den_tile(), self.notes.store_tile()) if self.air.fouled(t, now.s)]
        return "blinded" if self.air.blind(now.s) else "gas hangs in his home" if home and not now.away and not self.foes.hostiles(now.s, 15) else None

    def act(self, now):
        self.air.clear_out()
        self.air.see_again()
        if self.wanted(self.machine.now()) == "gas hangs in his home":
            self.work.wait(5)


class Burning(State):
    """He stands in acid or fire. It is out of that first, whatever he was about to do: each turn of it costs him skin."""
    may = STEPS
    vital = True
    AGAIN = 1 / 60  # hours until another try, when there was no way out of it

    def start(self):
        self.tried = -99

    def wanted(self, now):
        what = "" if 0 <= now.hours - self.tried < self.AGAIN else self.air.burns(now.s)
        return f"stands in {what}" if what else None

    def act(self, now):
        if not self.air.off_the_fire():
            self.tried = now.hours

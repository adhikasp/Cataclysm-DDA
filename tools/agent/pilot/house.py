"""Doors, walls and furniture of the place he lives in, and of those he enters."""
import heapq
import itertools
import json
import re

from .around import nearest_on
from .guard import unguarded
from .part import Part, Stop
from .skills import skill


class House(Part):
    """Doors, walls and furniture of the place he lives in, and of those he enters."""

    BLOCKED = "#\"+ TFV$"  # walls, windows, shut doors, never seen, trees, furniture and vehicles nobody walks over
    HEAVY = r"speaker cabinet|glass front cabinet|refrigerator|dresser|wardrobe|bookcase|locker|washing machine|clothes dryer|\bdryer|display rack|utility shelf"
    WOODEN = r"^((coffee|pool|dining) )?table$|^desk|^counter|cupboard"  # taken apart by hand for three planks or more
    PLANKS = 4  # for one window
    NAILS = 8
    NEAR = 14  # windows that far from the base are those of his house
    SHUT_OUT = r"amalgamation|wasp|dermatik|\bbee\b"

    def start(self):
        self.clapped = False  # whether the game said so when the last door was shut: the map still draws it open for a moment
        self.gaps = set()  # frames without a door that nothing could be dragged into
        self.sheltering = False
        self.closed = None  # the door he shut last, as (x, y)
        self.put_off = ""  # what is coming, so that the long work on the house waits

    def way_out(self, s, foes, run=False, past=()):
        """Tiles to walk to where the enemies get last, best first, as (steps gained, x, y);
        toward home if it is the same. None that leads close by one of @p past, be it quick or slow."""
        px, py, _z = s["pos"]
        rx, ry = s["map_radius"]
        home = json.loads(self.notes.base_file.read_text())[:2] if self.notes.base_file.exists() else (px, py)

        def far(ax, ay, bx, by):
            return max(abs(ax - bx), abs(ay - by))
        places, dry = [], self.dry(s)
        for row, line in enumerate(s["map"]):
            for col, ch in enumerate(line):
                x, y = col - rx, row - ry
                if ch not in ".`'" or not 6 <= far(x, y, 0, 0) <= 25 or dry and dry.get((x, y), 99) > far(x, y, 0, 0) + 3:
                    continue
                lead = self.foes.ahead_of(foes, x, y, 2 if run else 1)
                if lead > 0 and not self.leads_by(past, x, y, 2 if run else 1):
                    places.append((lead - .1 * far(px + x, py + y, *home), lead, px + x, py + y))
        places.sort(reverse=True)
        if places and not s["outside"]:
            places = self.around(s, past or foes, places)
        return [p[1:] for p in places[::max(1, len(places) // 40)][:5]]

    def around(self, s, foes, places):
        """Those of @p places (.., x, y) that the walls leave him a way to, past none of @p foes within reach. From a den with one door
        he "ran away" to a spot in the street, twice: into the arms of the two that stood in that door. A shut door is a way."""
        px, py, _z = s["pos"]
        beside = [(c["dx"] + a, c["dy"] + b) for c in foes for a in (-1, 0, 1) for b in (-1, 0, 1)]
        steps = self.spread({**s, "map": [line.replace("+", "'") for line in s["map"]]}, [(0, 0)], *beside)
        return [p for p in places if steps.get((p[-2] - px, p[-1] - py), 99) <= max(abs(p[-2] - px), abs(p[-1] - py)) + 10]

    def not_past(self, s, foe, places):
        """Those of @p places (see `way_out`) that are walked to without passing within reach of that one, by the walls as they
        stand: out of a room whose only door is behind it there is none."""
        px, py, _z = s["pos"]
        beside = [(foe["dx"] + a, foe["dy"] + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]
        steps = self.spread(s, [(0, 0)], *beside)
        return [p for p in places if steps.get((p[1] - px, p[2] - py), 99) <= max(abs(p[1] - px), abs(p[2] - py)) + 4]

    def leads_by(self, foes, x, y, speed):
        """Whether the first steps straight to that offset bring him to one of them, nearer than it is now."""
        n = max(abs(x), abs(y))
        near = [(c["dx"], c["dy"], self.foes.pace(c)) for c in foes]
        return any(nearest_on(near, x * k / n, y * k / n, k / speed) < min(2, nearest_on(near, 0, 0, 0) - 1.5) for k in range(1, min(n, 12) + 1))

    def dry(self, s):
        """Steps to every tile that can be had without a swim and clear of the enemies; {} where there is no deep water. The
        game's own way leads straight through a pond and stops there to ask about what gets wet, with the dead one step behind."""
        if not any("~" in line for line in s["map"]):
            return {}
        (rx, ry), rows = s["map_radius"], [list(line.replace("~", "#")) for line in s["map"]]
        for c in self.foes.hostiles(s, 20):
            reach = 2 if c["dist"] > 3 else 0
            for y in range(c["dy"] - reach, c["dy"] + reach + 1):
                for x in range(c["dx"] - reach, c["dx"] + reach + 1):
                    if abs(x) <= rx and abs(y) <= ry:
                        rows[y + ry][x + rx] = "#"
        return self.spread({**s, "map": ["".join(row) for row in rows]}, [(0, 0)])

    def ashore(self, s, foes):
        """Out of the water and away from it, where none of @p foes that only swim can follow. @return whether he got anywhere."""
        rx, ry = s["map_radius"]
        deep = [(x - rx, y - ry) for y, row in enumerate(s["map"]) for x, ch in enumerate(row) if ch == "~"] + [(c["dx"], c["dy"]) for c in foes]
        steps = self.dry(s) or self.spread(s, [(0, 0)])
        land = {at: min(4, min(max(abs(at[0] - x), abs(at[1] - y)) for x, y in deep)) for at, n in steps.items()
                if 0 < n <= 20 and s["map"][at[1] + ry][at[0] + rx] not in "-~"}
        for x, y in sorted(land, key=lambda at: steps[at] - 6 * land[at])[:3]:
            dx, dy = self.first_steps(steps, x, y)
            r = self.game.do(f"goto @{s['pos'][0] + dx},{s['pos'][1] + dy} 0 6")
            if r["ok"] and r["pos"] != s["pos"]:
                return True
        return False

    @staticmethod
    def first_steps(steps, x, y, n=6):
        """The tile after the first @p n of those steps to that offset, as straight as they go."""
        to = x, y
        while steps[x, y] > n:
            x, y = min(((x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if steps.get((x + a, y + b), 999) < steps[x, y]),
                       key=lambda t: (abs(t[0] * to[1] - t[1] * to[0]), t))
        return x, y

    def spread(self, s, starts, *walls):
        """Steps from the nearest of @p starts to every tile on the map around us that can be walked to."""
        rx, ry = s["map_radius"]
        steps = dict.fromkeys(starts, 0)
        todo = list(steps)
        for x, y in todo:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = x + dx, y + dy
                    if n in steps or n in walls or abs(n[0]) > rx or abs(n[1]) > ry or \
                            s["map"][n[1] + ry][n[0] + rx] in self.BLOCKED:
                        continue
                    steps[n] = steps[x, y] + 1
                    todo.append(n)
        return steps

    @staticmethod
    def sides(steps, x, y):
        """On how many sides of that tile they arrive; those with a long way round come too late to count."""
        near = [steps[x + dx, y + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and (x + dx, y + dy) in steps]
        if not near:
            return 0
        return sum(n <= min(near) + 12 for n in near)

    def walls(self, s):
        """How many tiles beside him give no way. To whoever is held by two the game counts each as one more that presses: in the
        corner behind the door of his den he had no air left within half a minute."""
        rx, ry = s["map_radius"]
        return sum(s["map"][ry + y][rx + x] in self.BLOCKED for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y)

    def behind_opening(self, s, starts, x, y):
        """Straight behind a door or window that is their only way in: each that comes through meets him first and stays to fight."""
        rx, ry = s["map_radius"]
        return any(0 <= y + b + ry < len(s["map"]) and 0 <= x + a + rx < len(s["map"][0]) and s["map"][y + b + ry][x + a + rx] == "'" and
                   (x + a, y + b) not in starts and not self.sides(self.spread(s, starts, (x, y), (x + a, y + b)), x, y)
                   for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)))

    OPENING = "open window|empty window|window frame|broken"

    def with_openings(self, s):
        """This state with a "'" for every window one can climb through: on the map they look like shut ones. He fought two hunters
        in the open, three steps from his own window, where they then came one at a time and died."""
        (px, py), (rx, ry), rows = s["pos"][:2], s["map_radius"], [list(row) for row in s["map"]]
        if not any('"' in row[max(0, rx - 14):rx + 15] for row in rows[max(0, ry - 14):ry + 15]):
            return s
        look = self.game.ask("look 14 window")
        cx, cy = (look.get("center") or s["pos"])[:2]
        for w in look.get("features", []):
            x, y = cx + w["dx"] - px + rx, cy + w["dy"] - py + ry
            if re.search(self.OPENING, w["name"]) and 0 <= y < len(rows) and 0 <= x < len(rows[y]) and rows[y][x] == '"':
                rows[y][x] = "'"
        return {**s, "map": ["".join(row) for row in rows]}

    def narrow(self, s, foes):
        """(on how many sides they can stand next to us here, the nearest tile where that is one, or None)"""
        rx, ry = s["map_radius"]
        starts = [(max(-rx, min(rx, c["dx"])), max(-ry, min(ry, c["dy"]))) for c in foes[:12]]
        here = 1 if self.behind_opening(s, starts, 0, 0) else self.sides(self.spread(s, starts, (0, 0)), 0, 0)
        if here <= 1:
            return here, None
        theirs, best = self.spread(s, starts), None
        # he has to be there first, not by a step more: two steps from the door of his den, with the zombie three from it, he "had
        # no narrow place" and ran out of the house to six others
        pace = max([1, *(self.foes.pace(c) for c in foes if c["dist"] <= 6)])
        for (x, y), n in self.spread(s, [(0, 0)]).items():
            if not 0 < n <= 14 or best and n >= best[0] or (x, y) in starts or \
                    s["map"][y + ry][x + rx] not in ".`',!$" or theirs.get((x, y), 99) <= n * pace:
                continue
            if self.behind_opening(s, starts, x, y) or \
                    self.sides(theirs, x, y) <= 4 and self.sides(self.spread(s, starts, (x, y)), x, y) == 1:
                best = n, x, y
        return here, best and (best[0], s["pos"][0] + best[1], s["pos"][1] + best[2])

    @skill("den")
    def den(self):
        """Make this tile the place to rest and sleep: a small room without windows is best."""
        self.notes.den_file.write_text(json.dumps(self.game.do("state")["pos"]))
        self.game.say("rests and sleeps here from now on")

    def to_den(self):
        """Go to the den if it is near, or else home, and shut the doors, its own last of all."""
        self.go_to_den()
        self.own_door()

    def own_door(self):
        """Whether the den's door is shut is looked at from beside it: from the bed, two steps off, nothing of it is seen in the
        dark. So no door was found open there, and he rested eleven hours behind one that stood wide open."""
        s = self.game.state()
        if not self.in_den(s) or not (door := self.den_door(s)) or self.foes.hostiles(s, 2):
            return
        bed, (x, y, _name) = s["pos"], door
        if max(abs(x - bed[0]), abs(y - bed[1])) > 1:  # to the very tile inside: "within 1" of an open door ends in the doorway
            self.walking.steps_to(s, [x + (bed[0] > x) - (bed[0] < x), y + (bed[1] > y) - (bed[1] < y)], 5)
            s = self.game.state()
        if self.ajar(s, door):
            why = self.shut(x, y, "open")
            if why or self.clapped:  # else there was nothing to shut, and only the map was behind
                self.game.say(f"the door of the den stood open: {why or 'shut'}")
        s = self.game.state()
        if s["pos"] != bed and not self.foes.hostiles(s, 2):
            self.walking.steps_to(s, bed, 5)

    def go_to_den(self):
        if self.air.fouled(self.notes.den_tile()):
            self.game.say("gas in the den: stays out of it")
            return
        self.walking.to_floor(self.notes.den_tile() or self.notes.base_tile())
        s = self.game.state()
        if self.foes.stalked(s):
            self.refuge.take_water_along(s)
        if kept := self.foes.stalked(s) or self.refuge.kept_in(s):  # the round of the other doors would lead to what waits out there
            den = self.notes.den_tile()
            if not self.in_den(s) and den and den[2] == s["pos"][2] and max(abs(den[i] - s["pos"][i]) for i in (0, 1)) <= 30:
                self.walking.steps_to(s, den, 60)
                s = self.game.state()
            if self.in_den(s) or not den and kept:
                self.combat.lay_to_rest(s["pos"])
                self.secure(2)
                return
        den = json.loads(self.notes.den_file.read_text()) if self.notes.den_file.exists() else self.notes.base_tile()
        if den and den[2] == s["pos"][2] and 0 < max(abs(den[0] - s["pos"][0]), abs(den[1] - s["pos"][1])) <= 60:
            self.walking.steps_to(s, den, 200)
        self.combat.lay_to_rest(self.game.state()["pos"])
        if kept and self.in_den(self.game.state()):  # a shambler in view had broken off the first walk, and he went round the doors after all
            self.secure(2)
            return
        self.lock_up()
        self.secure(3 if self.notes.den_file.exists() else 12)
        if den and self.game.do("state")["pos"] != den:
            self.walking.steps_to(self.game.state(), den, 20)
            if self.in_den(self.game.state()):  # its own door, behind him
                self.secure(3)

    @skill("door TILE")
    def door(self, at):
        """Remember that tile as a door of the house to the outside, to be found shut whenever he is in."""
        x, y = at.lstrip("@").split(",")
        doors = self.notes.trips.setdefault("doors", [])
        if [int(x), int(y)] not in doors:
            doors.append([int(x), int(y)])
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))

    def in_time(self, s, dx, dy):
        """Whether the door at that offset can be reached and shut before anything hostile stands in it."""
        foes = self.foes.hostiles(s, 25)
        return not foes or self.foes.ahead_of(foes, dx, dy) > 3

    def come_in(self):
        """Home with something after him: the door he comes in by is shut at once, before he puts anything down. Left open
        behind him, it let a runner follow him to the store."""
        s, home = self.game.state(), self.notes.base_tile()
        if not self.foes.hostiles(s, 25) or not home or home[2] != s["pos"][2] or self.walking.away(s):
            return
        near = lambda d: max(abs(d[0] - s["pos"][0]), abs(d[1] - s["pos"][1]))
        for x, y in sorted(self.notes.trips.get("doors", []), key=near):
            px, py = s["pos"][:2]
            rx, ry = s["map_radius"]
            if abs(x - px) > rx or abs(y - py) > ry or not self.in_time(s, x - px, y - py):
                continue
            if s["outside"]:  # through it, and shut from within
                if self.game.ask(f"goto @{x},{y}").get("pos", [])[:2] != [x, y]:
                    s = self.game.state()
                    continue
            elif s["map"][y - py + ry][x - px + rx] in "+F":
                continue
            self.game.say(f"came in with something after him, door @{x},{y}: {self.shut(x, y, 'open') or 'shut'}")
            s = self.game.state()

    def coming(self, s):
        """Why no long work on the house is begun or gone on with now, or "". Furniture was dragged for minutes after a shot had
        called the whole street, and they came in by the hole he was about to fill."""
        about = self.foes.hostiles(s, 25)
        idle = self.foes.idle(s, about)
        if near := next((c for c in about if self.foes.pace(c) >= .3 and c not in idle), None):
            return f"the {near['name']} is {near['dist']} m off"
        if 0 <= self.sky.hours(s) - self.combat.swarmed < .25:
            return "they came one after another just now"
        # one groan comes from somewhere in a town every ten minutes: for days it put off the boards, and the window stood open
        if self.foes.at_the_house(s, 5):
            return "something groaned or struck at the house just now"
        return "a shot was heard all around" if any("You shoot your" in m for m in self.foes.recent(s, 10)) else ""

    @skill("lock_up")
    def lock_up(self):
        """Shut the doors to the outside, from within; holes are filled while nothing is coming, or else he hides in the den."""
        s = self.game.state()
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]
        shut = [(px + x - rx, py + y - ry) for y, row in enumerate(s["map"]) for x, c in enumerate(row) if c == "+"]
        self.put_off = ""
        self.close_up()
        if not self.put_off:
            for x, y in shut:  # what he looked for stood behind them, and each was left open
                if self.ajar(s := self.game.state(), (x, y)) and self.in_time(s, x - s["pos"][0], y - s["pos"][1]):
                    self.game.say(f"opened on the way @{x},{y}: {self.shut(x, y, 'open') or 'shut again'}")
            return
        self.game.say(f"the rest of the house is closed up later: {self.put_off}")
        s, den = self.game.state(), self.notes.den_tile()
        if den and den[2] == s["pos"][2] and not self.in_den(s) and max(abs(den[i] - s["pos"][i]) for i in (0, 1)) <= 30:
            self.walking.steps_to(s, den, 60)
        if self.in_den(self.game.state()):
            self.secure(2)

    def driven_off(self, before):
        """Whether he ran from somebody since @p before: then the rest of the round waits. He had run from five of them to the back
        of the house, went on to the next door on the list, and the runner stood in it."""
        fled = self.combat.fled
        if fled and fled is not before:
            self.put_off = f"he has just run from {fled['who']}"
            return True
        return False

    def close_up(self):
        before = self.combat.fled
        for x, y in self.notes.trips.get("doors", []):
            if self.driven_off(before):
                return
            s = self.game.state()
            px, py = s["pos"][:2]
            rx, ry = s["map_radius"]
            if max(abs(x - px), abs(y - py)) > min(rx, ry) or not self.in_time(s, x - px, y - py):
                continue
            if s["map"][y - py + ry][x - px + rx] in "+F":  # shut, or something heavy stands in it
                self.gaps.discard((x, y))
                continue
            why = self.shut(x, y, "open")
            if self.driven_off(before):
                return
            if why == "still open" and not self.later() and self.walking.clear_tile(x, y, (px, py)):
                why = self.shut(x, y, "open")
            s = self.game.state()  # an empty frame has nothing open in it, and lets everything in
            px, py = s["pos"][:2]
            there = [f["name"] for f in self.game.ask("look 2").get("features", []) if (px + f["dx"], py + f["dy"]) == (x, y)]
            if any((px + c["dx"], py + c["dy"]) == (x, y) for c in self.people.mates(s, 9)):
                why = "a companion stands in it"  # noted as a hole it was never tried again, and he was to give the house up
                self.gaps.discard((x, y))
            elif not why and not self.clapped and abs(x - px) <= rx and abs(y - py) <= ry and s["map"][y - py + ry][x - px + rx] not in "+F" and \
                    not any("closed" in n for n in there):  # blood and slime on the map hide the door under them
                why = "no door left in the frame" + self.block(x, y)
                (self.gaps.discard if "blocked with" in why else self.gaps.add)((x, y))
            else:
                self.gaps.discard((x, y))
            self.game.say(f"door to the outside @{x},{y}: {why or 'shut'}")
        for x, y in self.breaches():
            if self.driven_off(before):
                return
            if [x, y] in self.notes.trips.get("doors", []):  # those had their turn above
                continue
            if self.ajar(self.game.state(), (x, y)):  # a room with a broken window, and its door left open
                self.game.say(f"door to a room that stands open @{x},{y}: {self.shut(x, y, 'open') or 'shut'}")
                self.notes.trips.setdefault("doors", []).append([x, y])
            else:
                self.game.say(f"hole in the wall @{x},{y}{self.block(x, y)}")
        if hole := self.breach():
            if hole != self.notes.trips.get("breach"):
                self.game.say(f"the house stands open at @{hole[0]},{hole[1]}: they walk in there without a door")
            self.notes.trips["breach"] = hole
        elif not self.put_off:  # behind a shut door in there he does not see that the house is open
            self.notes.trips.pop("breach", None)

    def later(self):
        """Whether the long work has to wait; what for is kept for whoever began it."""
        why = self.coming(self.game.ask("state"))
        self.put_off = why or self.put_off
        return why

    def breach(self):
        """The first hole in the walls, all doors being shut; or None."""
        return next(iter(self.breaches()), None)

    def left_open(self, s):
        """The ways in that a hand can shut. For a question alone nobody walks to a frame known to have no door in it: he stood
        there to "close" it when five of them came by."""
        doors = self.notes.trips.get("doors", [])
        known = self.gaps | {tuple(d) for d in [self.notes.trips.get("breach")] if d and not self.ajar(s, d)}
        return [d for d in self.breaches() if tuple(d) not in known and (self.ajar(s, d) or d in doors)]

    def breaches(self):
        """Every tile where one gets in from outside without a door. Told the far end of the way out, a meadow, nobody could close it:
        it is the narrow place on that way, the last before the open."""
        s, home = self.game.state(), self.notes.base_tile()
        px, py = s["pos"][:2]
        rx, ry = s["map_radius"]
        if not home or home[2] != s["pos"][2] or max(abs(home[0] - px), abs(home[1] - py)) > 6:
            return []

        def solid(x, y):
            return abs(x) <= rx and abs(y) <= ry and s["map"][y + ry][x + rx] in '#"+FV'

        holes = []
        for _ in range(6):
            inside = self.spread(s, [(0, 0)], *holes)
            at = far = next(((x, y) for x, y in inside if max(abs(x), abs(y)) >= min(18, rx, ry) and s["map"][y + ry][x + rx] != " "), None)
            if not far:
                break
            while inside[at] and not (solid(at[0] - 1, at[1]) and solid(at[0] + 1, at[1]) or solid(at[0], at[1] - 1) and solid(at[0], at[1] + 1)):
                at = min(((at[0] + a, at[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (at[0] + a, at[1] + b) in inside), key=inside.get)
            if not inside[at]:  # a whole wall is gone
                holes.append(far)
                break
            holes.append(at)
        self.note_windows(s)
        for wx, wy, wz in self.bare():
            x, y = wx - px, wy - py
            if wz == home[2] and max(abs(wx - home[0]), abs(wy - home[1])) <= self.NEAR and \
                    any((x + a, y + b) in inside for a in (-1, 0, 1) for b in (-1, 0, 1)):
                holes.append((x, y))
        return [[px + x, py + y] for x, y in holes]

    def bare(self):
        """The windows without glass that nothing stands in."""
        return [w for w in self.notes.trips.get("bare", []) if w not in self.notes.trips.get("filled", [])]

    def door_seen_shut(self, s, at):
        """Whether the map has a shut door there, as it was last seen."""
        (px, py), (rx, ry) = s["pos"][:2], s["map_radius"]
        x, y = at[0] - px, at[1] - py
        return abs(x) <= rx and abs(y) <= ry and s["map"][y + ry][x + rx] == "+"

    def note_windows(self, s):
        """Which windows in sight have no glass is kept, for on the map they look like any other; says where there are windows at all."""
        (px, py, z), bare = s["pos"], self.notes.trips.setdefault("bare", [])
        seen = {(px + f["dx"], py + f["dy"]): f["name"] for f in self.game.ask("look 14 window").get("features", [])}
        bare[:] = [w for w in bare if w[2] != z or tuple(w[:2]) not in seen] + \
            [[x, y, z] for (x, y), name in seen.items() if re.search("empty window|window frame|broken", name)]
        if bare:  # the map draws the window there, not the shelf he pushed into it: he came back to that "hole" every half day
            filled = self.notes.trips.setdefault("filled", [])
            stands = [[px + f["dx"], py + f["dy"], z] for f in self.game.ask("look 14").get("features", []) if re.search(self.HEAVY, f["name"], re.I)]
            filled[:] = [w for w in bare if w in stands or w in filled and tuple(w[:2]) not in seen]
        told = self.notes.trips.get("breach")
        if told and self.door_seen_shut(s, told):  # it was shut by hand: "the house stands open" was told beside "the same locked house"
            self.notes.trips.pop("breach")
        elif told and ([*told, z] in self.notes.trips.get("filled", []) or [*told, z] not in bare and
                     "window" in seen.get(tuple(told), "") and "open" not in seen[tuple(told)]):
            # he was to move out for one that is blocked or boarded up, from a den that hides the others
            x, y, _z = self.notes.base_tile() or s["pos"]
            near = [(away, w[:2]) for w in self.bare() if w[2] == z and (away := max(abs(w[0] - x), abs(w[1] - y))) <= self.NEAR]
            self.notes.trips.pop("breach")
            if near:
                self.notes.trips["breach"] = min(near)[1]
        return set(seen)

    def panes(self, s):
        """The windows of the rooms that are open to where he stands: {window: (steps, the tile inside of it)}."""
        (px, py, _z), (rx, ry), home, panes = s["pos"], s["map_radius"], self.notes.base_tile(), {}
        for (x, y), n in self.spread(s, [(0, 0)], *((x - px, y - py) for x, y in self.breaches())).items():
            for w in ((x + a, y + b) for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                at = px + w[0], py + w[1]
                if n < 25 and abs(w[0]) <= rx and abs(w[1]) <= ry and s["map"][w[1] + ry][w[0] + rx] == '"' and \
                        max(abs(at[0] - home[0]), abs(at[1] - home[1])) <= self.NEAR:
                    panes[at] = min(panes.get(at, (99,)), (n, px + x, py + y))
        return panes

    def look_round(self):
        """Walk up to each window of the open rooms that is out of sight from the base. Two without glass in the next room were
        never closed: where he stood to look for holes a wall hid them, and the house passed for whole."""
        s, home = self.game.state(), self.notes.base_tile()
        (px, py, z), (rx, ry) = s["pos"], s["map_radius"]
        seen, panes = self.note_windows(s), self.panes(s)
        for at, (_n, x, y) in sorted(panes.items(), key=lambda pane: pane[1]):
            if at in seen:
                continue
            if self.later():
                break
            self.game.do(f"goto @{x},{y} indoors")
            seen |= self.note_windows(self.game.state())
        else:
            self.notes.trips["round"] = self.sky.hours(s)
        if self.game.state()["pos"] != home:
            self.walking.steps_to(self.game.state(), home, 60)

    def heavy_things(self, s):
        """What nobody climbs over, as (x, y, name): in sight, and if nothing is, in the rooms the map shows furniture in."""
        full = self.notes.trips.get("doors", []) + [w[:2] for w in self.notes.trips.get("filled", [])]

        def here():
            look = self.game.do("look 12")
            cx, cy = look["center"][:2] if look.get("center") else self.game.state()["pos"][:2]
            return [(cx + f["dx"], cy + f["dy"], f["name"]) for f in look["features"] if re.search(self.HEAVY, f["name"], re.I)
                    and [cx + f["dx"], cy + f["dy"]] not in full]  # that one fills a gap already
        if some := here():
            return some
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]
        # a room whose window is gone counts as outside, yet its shelf serves as well: "indoors" keeps the walk from the meadow
        rooms = self.spread({**s, "map": [row.replace("+", "'") for row in s["map"]]}, [(0, 0)], *((x - px, y - py) for x, y in self.breaches()))
        marks = sorted((n, x, y) for (x, y), n in rooms.items() if n < 25 and "F" in {
            s["map"][y + b + ry][x + a + rx] for a in (-1, 0, 1) for b in (-1, 0, 1) if abs(x + a) <= rx and abs(y + b) <= ry})
        been = []
        for _n, x, y in marks:
            if all(max(abs(x - a), abs(y - b)) > 3 for a, b in been):
                if self.later():
                    break
                been.append((x, y))
                self.game.do(f"goto @{px + x},{py + y} indoors")
                if some := here():
                    return some
        return []

    def block(self, x, y):
        """Drag the nearest thing that nobody climbs over into that gap; answers how it went."""
        if self.later():
            return f", left open for now, they are coming: {self.put_off}"
        s = self.game.state()
        px, py = s["pos"][:2]
        tried = self.notes.trips.setdefault("too_heavy", {})  # with an arm that hurts today it may move tomorrow
        now = self.sky.hours(s)
        some = [f for f in self.heavy_things(s) if not 0 <= now - tried.get(f"{f[0]},{f[1]}", -99) < 12]
        if self.later():
            return f", left open for now, they are coming: {self.put_off}"
        if some:  # nothing is dragged onto a heap
            self.walking.clear_tile(x, y, (px, py))
        for fx, fy, name in sorted(some, key=lambda f: ("cabinet" not in f[2], abs(f[0] - x) + abs(f[1] - y)))[:4]:
            try:
                self.push(f"@{fx},{fy}", f"@{x},{y}")
                return f", blocked with the {name}"
            except Stop as e:
                self.game.say(f"could not block it with the {name}: {str(e)[:160]}")
                if self.later():  # that one is not to blame
                    return ", left open: they are coming"
                tried[f"{fx},{fy}"] = now
        return " and nothing to block it with"

    def mend(self):
        """Close the holes in the walls for good, while it is day and quiet. Whoever locks up at night only blocks them with what is
        at hand; with nothing heavy enough in the house two windows without glass stood open for two days, and the planks lay
        in the counter below them."""
        s, home = self.game.state(), self.notes.base_tile()
        if self.sky.dark(s) or self.body.worst_hp(s) < 3 or self.walking.away(s) or not home or self.later():
            return
        if max(abs(home[i] - s["pos"][i]) for i in (0, 1)) > 2:  # from behind the shut door of the den no hole is seen
            now, trips = self.sky.hours(s), self.notes.trips
            if trips.get("whole", -99) >= now - 6 and trips.get("round", -99) >= now - 12 and not self.bare():
                return
            self.walking.steps_to(s, home, 60)
            if max(abs(a - b) for a, b in zip(home, self.game.state()["pos"])) > 2:
                return  # he stays behind that door: what cannot be seen from there is not whole for that
        tried = self.notes.trips.setdefault("unmended", {})
        if not (holes := self.breaches()) and self.notes.trips.get("round", -99) < self.sky.hours(s) - 12:
            self.look_round()
            if self.later():
                return
            holes = self.breaches()
        for x, y in holes:
            now = self.sky.hours(self.game.state())
            if 0 <= now - tried.get(f"{x},{y}", -99) < 12 or [x, y] in self.notes.trips.get("doors", []):
                continue
            how = self.board_over(x, y)
            if self.later():
                return
            if "boarded" not in how:
                tried[f"{x},{y}"] = now
            self.game.say(f"hole in the wall @{x},{y}{how}")
            return  # an hour's work: what else is due comes first
        self.notes.trips["whole"] = self.sky.hours(self.game.state())

    def board_over(self, x, y):
        """Planks over a window without glass; answers how it went. They come from the furniture of the house if none lie near."""
        def feature():
            look = self.game.do("look 14 window")
            cx, cy = look["center"][:2]
            return next((f["name"] for f in look["features"] if (cx + f["dx"], cy + f["dy"]) == (x, y)), "")
        if not feature() and [x, y] in [w[:2] for w in self.notes.trips.get("bare", [])]:
            self.game.do(f"goto @{x},{y} 1 indoors")  # behind a wall from here
            self.note_windows(s := self.game.state())
            if [x, y, s["pos"][2]] in self.notes.trips.get("filled", []):
                return ", blocked already"
        if not re.search("empty window|window frame", feature()):
            return self.block(x, y)
        for reach in (5, 5, 5, 12, 12):
            if reach > 5 and (home := self.notes.base_tile()) != self.game.state()["pos"]:  # none in this room: what stands in the next
                self.walking.steps_to(self.game.state(), home, 60)
            if self.planks_by(x, y, reach) >= self.PLANKS:
                break
            if self.later():
                return f", left open for now, they are coming: {self.put_off}"
            if not (some := self.wooden(x, y, reach)):
                continue
            fx, fy, name = some[0]
            had = self.planks_by(x, y, reach)
            self.game.say(f"takes the {name} @{fx},{fy} apart for its planks")
            self.crafts.build(f"@{fx},{fy}", "deconstruct terrain/furniture")
            if self.planks_by(x, y, reach) <= had:
                break
            self.notes.note_items(self.game.do("look 12"))  # from farther off they are dragged there, if he knows of them
        if self.later():
            return f", left open for now, they are coming: {self.put_off}"
        self.crafts.build(f"@{x},{y}", "board up window")
        if "boarded" not in feature():
            return self.block(x, y)
        self.note_windows(self.game.state())  # from the den he does not see it: two hours later it was told as open again
        return ", boarded up"

    def boards(self, holes):
        """What lies about the house to board these holes up with, in words, or "" if it does not do for all of them. He was asked
        whether to give the house up because nothing at hand closed it, with six planks and sixteen nails beside that window."""
        have = {"plank": 0, "nail": 0}
        for key, names in self.notes.seen.items():
            x, y, z = (int(n) for n in key.split(","))
            if z == (self.notes.base_tile() or [0, 0, 0])[2] and any(max(abs(x - a), abs(y - b)) <= 12 for a, b in holes):
                for m in (re.fullmatch(r"(?:(\d+) x )?(plank|nail)s?", n) for n in names):
                    if m:
                        have[m[2]] += int(m[1] or 1)
        enough = holes and have["plank"] >= self.PLANKS * len(holes) and have["nail"] >= self.NAILS * len(holes)
        return f"{have['plank']} planks and {have['nail']} nails lie in the house" if enough else ""

    def planks_by(self, x, y, reach=5):
        """How many planks lie near enough to work with at that window."""
        look = self.game.do("look 12 plank")
        cx, cy = look["center"][:2]
        return sum(int((re.match(r"(\d+) x ", name) or [0, 1])[1]) for i in look["items"] if max(abs(cx + i["dx"] - x), abs(cy + i["dy"] - y)) <= reach
                   for name in i["names"] if re.fullmatch(r"(\d+ x )?planks?", name))

    def wooden(self, x, y, reach=5):
        """Furniture of this house near that window which comes apart into planks, as (x, y, name), the nearest first."""
        s, look = self.game.state(), self.game.do("look 12")
        px, py = s["pos"][:2]
        inside = self.spread({**s, "map": [row.replace("+", "'") for row in s["map"]]}, [(0, 0)], *((a - px, b - py) for a, b in self.breaches()))
        near = [(px + f["dx"], py + f["dy"], f["name"]) for f in look["features"] if re.search(self.WOODEN, f["name"], re.I)
                and any((f["dx"] + a, f["dy"] + b) in inside for a in (-1, 0, 1) for b in (-1, 0, 1))]
        return sorted((f for f in near if max(abs(f[0] - x), abs(f[1] - y)) <= reach), key=lambda f: abs(f[0] - x) + abs(f[1] - y))

    @unguarded
    def shut_out(self, post):
        """In and the door shut: these are too quick and hard to hit, but no door gives way to them."""
        for _ in range(20):
            s = self.game.state()
            if s["pos"] == post or not self.walking.steps_to(s, post, 15):
                break
            if self.foes.hostiles(s, 1):
                self.combat.fight(2)
        self.secure(6)
        self.game.say("shut the door on them")

    def den_door(self, s, doors=None):
        """The one door of the den, as (x, y, name), or None."""
        den, (px, py, z), (rx, ry) = self.notes.den_tile(), s["pos"], s["map_radius"]
        if not den or den[2] != z:
            return None
        at = den[0] - px, den[1] - py
        doors = self.game.ask("look 9 door").get("features", []) if doors is None else doors
        frame = [f for f in doors if re.search(r"\bdoor(?! frame)", f["name"]) and max(abs(f["dx"] - at[0]), abs(f["dy"] - at[1])) <= 2]
        if not frame:  # round a corner or in the dark the door is not seen, but the map remembers it
            frame = [{"dx": at[0] + x, "dy": at[1] + y, "name": "open"} for x in range(-2, 3) for y in range(-2, 3)
                     if abs(at[0] + x) <= rx and abs(at[1] + y) <= ry and s["map"][at[1] + y + ry][at[0] + x + rx] in "+'"]
        return (px + frame[0]["dx"], py + frame[0]["dy"], frame[0]["name"]) if len(frame) == 1 else None

    def doorless(self, s):
        """The empty frame where the door of his den was, as (x, y), or None. It was smashed while he sat behind it, and for an hour
        on everything went on as if it were shut: he waited behind it, was kept in by it and was asked whether to open it."""
        if not self.in_den(s):
            return None
        den, (px, py, _z), doors = self.notes.den_tile(), s["pos"], self.game.ask("look 9 door").get("features", [])
        frames = {(px + f["dx"], py + f["dy"]) for f in doors if "door frame" in f["name"]
                  and max(abs(px + f["dx"] - den[0]), abs(py + f["dy"] - den[1])) <= 2}
        if self.den_door(s, doors):
            self.gaps -= frames | {d for d in self.gaps if max(abs(d[0] - den[0]), abs(d[1] - den[1])) <= 2}
            return None
        self.gaps |= frames
        return min(frames, default=None)

    @staticmethod
    def ajar(s, door):
        """Whether that door stands open, by the map."""
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]
        x, y = door[0] - px + rx, door[1] - py + ry
        return 0 <= y < len(s["map"]) and 0 <= x < len(s["map"][y]) and s["map"][y][x] == "'"

    def shut_off(self, s, x, y):
        """Whether the way to that tile leads through the door he has just shut behind him."""
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]
        if not self.closed or (px, py) == (x, y) or max(abs(self.closed[0] - px), abs(self.closed[1] - py)) > 3:
            return False
        at = self.closed[0] - px, self.closed[1] - py
        if abs(at[0]) > rx or abs(at[1]) > ry or s["map"][at[1] + ry][at[0] + rx] != "+":
            return False  # open again, or broken
        return (x - px, y - py) not in self.spread(s, [(0, 0)])

    CLEARING = 5  # steps it costs to get a heap out of a doorway before the door shuts

    def clogged(self, s):
        """The doorway of this house in which something lies, so that the door does not shut, as (x, y), or None."""
        den, known, (px, py, z) = self.notes.den_tile(), self.notes.trips.get("clogged"), s["pos"]
        if den and den[2] == z and max(abs(den[0] - px), abs(den[1] - py)) <= 9 and (door := self.den_door(s)) and \
                self.ajar(s, door) and [*door[:2], z] != known:
            look = self.game.ask("look 9 corpse")
            if any((px + i["dx"], py + i["dy"]) == door[:2] for i in look.get("items", [])):
                known = self.notes.trips["clogged"] = [*door[:2], z]
        if not known or known[2] != z or max(abs(known[0] - px), abs(known[1] - py)) > 30:
            return None
        return tuple(known[:2])

    def clear_doorway(self, x, y):
        """Get that doorway free and shut its door, from inside. @return whether it is shut."""
        s, den = self.game.state(), self.notes.den_tile()
        if (door := self.den_door(s)) and door[:2] == (x, y) and not self.in_den(s):  # what lies there is dragged away from where he stands
            self.walking.steps_to(s, den, 60)
        self.shut(x, y, "open")
        return self.clapped

    def shelters(self, s, reach=7):
        """The doors with room behind them, at most @p reach steps off, as (steps, door, the tile behind), the den first and then the nearest."""
        rx, ry = s["map_radius"]
        steps, found = self.spread(s, [(0, 0)]), []
        px, py = s["pos"][:2]
        doors = self.game.ask(f"look {reach + 2} door").get("features", [])
        if door := self.den_door(s, doors):  # a room of its own, without windows
            den = self.notes.den_tile()
            at = den[0] - px, den[1] - py
            # on the very tile it is a shelter only while its door stands open
            if (0 if self.ajar(s, door) else 1) <= steps.get(at, 99) <= 12 and \
                    all(max(abs(c["dx"] - at[0]), abs(c["dy"] - at[1])) > 1 for c in s["creatures"]):
                yield steps[at], door, tuple(den[:2])
        for f in doors:
            x, y = f["dx"], f["dy"]
            if not re.search(r"\bdoor", f["name"], re.I) or re.search("lock|garage|glass|broken|frame", f["name"], re.I):
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                front, behind = (x + dx, y + dy), (x - dx, y - dy)
                if (n := steps.get(front, 99)) <= reach and max(map(abs, behind)) <= min(rx, ry) and \
                        s["map"][behind[1] + ry][behind[0] + rx] in ".`',!$ ":
                    found.append((n + 2, (px + x, py + y, f["name"]), (px + behind[0], py + behind[1])))
        yield from sorted(found, key=lambda d: d[0])

    def shelter(self, s):
        """The first of them, or None. From inside, the doors to the street are none."""
        street = [] if s["outside"] else self.notes.trips.get("doors", [])
        return next((found for found in self.shelters(s) if list(found[1][:2]) not in street), None)

    def stairs_to_den(self, s, foes, run=False):
        """(steps, where, 1 up or -1 down) for the stairs of his own house that lead toward the den on another floor, if he is on
        them before any of @p foes, or None. Who is beside him on the stairs comes along."""
        den, (px, py, z) = self.notes.den_tile(), s["pos"]
        if not den or den[2] == z or s["outside"] or self.walking.away(s) or self.air.fouled(den):
            return None
        up, steps, best = 1 if den[2] > z else -1, self.spread(s, [(0, 0)]), None
        for at, way in self.walking.note_stairs(s).items():
            x, y, level = map(int, at.split(","))
            x, y = x - px, y - py
            n = steps.get((x, y), 99)
            if level == z and way == up and n <= 15 and (not best or n < best[0]) and all(
                    max(abs(x - c["dx"]), abs(y - c["dy"])) - n * self.foes.pace(c) / (2 if run else 1) > (2 if n else 1) for c in foes):
                best = n, (px + x, py + y), up
        return best

    def flee_to_den(self, at, up, steps, run=False):
        """Those stairs, and the den's door shut behind him. Like `go_in`: not tried again soon if it fails."""
        s = self.game.state()
        before, self.combat.sheltered = self.combat.sheltered, self.sky.hours(s)
        if tuple(s["pos"][:2]) != tuple(at):
            with self.walking.hurry(run):
                if not self.walking.press_on(list(at), steps):
                    return False
            if tuple(self.game.state()["pos"][:2]) != tuple(at):  # stopped by the sight of one more: looked at anew from here
                self.combat.sheltered = before
                return True
        self.game.do("act " + ("LEVEL_UP" if up > 0 else "LEVEL_DOWN"))
        now = self.game.state()
        if now["pos"][2] == s["pos"][2]:
            return False
        self.combat.sheltered = before
        self.walking.note_stairs(now)
        self.walking.steps_to(now, self.notes.den_tile(), 20)
        self.own_door()
        self.refuge.hidden()
        return True

    def hideout(self, s, foes, run=False, reach=7):
        """The first of the `shelters` that he is through and has shut before any of @p foes is there, or None. From inside, the
        doors to the street are no shelter. One of them nearer to the first door once meant that no other was looked at, and he
        ran out into the street, to six more."""
        street = [] if s["outside"] else self.notes.trips.get("doors", [])
        pace = .5 if run else 1
        clogged = self.notes.trips.get("clogged")
        for n, door, behind in self.shelters(s, reach):
            x, y = door[0] - s["pos"][0], door[1] - s["pos"][1]
            if clogged == [*door[:2], s["pos"][2]]:
                n += self.CLEARING
            if list(door[:2]) not in street and all(
                    max(abs(x - c["dx"]), abs(y - c["dy"])) - n * self.foes.pace(c) * pace > 1 for c in foes):
                return n, door, behind
        return None

    def haven(self, s, foes, run=False):
        """The nearest door of his own house that he is through and has shut before any of @p foes is there, like `shelter`, or None.
        Away from "them" is no goal: that once led him six steps from his own door all around the house, with the quick ones behind him."""
        home, (px, py, z), (rx, ry) = self.notes.base_tile(), s["pos"], s["map_radius"]
        if not s["outside"] or not home or home[2] != z:
            return None
        steps, best = self.spread(s, [(0, 0)]), None
        for x, y in ((a - px, b - py) for a, b in self.notes.trips.get("doors", [])):
            if abs(x) > rx or abs(y) > ry or s["map"][y + ry][x + rx] not in "+'":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                front, behind = (x + dx, y + dy), (x - dx, y - dy)
                n = steps.get(front, 99) + 2
                if n <= 22 and (not best or n < best[0]) and abs(behind[0]) <= rx and abs(behind[1]) <= ry and \
                        s["map"][behind[1] + ry][behind[0] + rx] in ".`',!$" and \
                        all(max(abs(x - c["dx"]), abs(y - c["dy"])) - n * self.foes.pace(c) / (2 if run else 1) > 1 for c in foes):
                    best = n, (px + x, py + y, "open"), (px + behind[0], py + behind[1])
        return best

    def open_door(self, s, foes):
        """An open door next to us that has all of @p foes on its other side, or None."""
        px, py = s["pos"][:2]
        for f in self.game.ask("look 1 open").get("features", []):
            x, y = f["dx"], f["dy"]
            if re.search(r"\bdoor", f["name"]) and abs(x) + abs(y) == 1 and \
                    all((c["dx"], c["dy"]) != (x, y) and c["dx"] * x + c["dy"] * y > 1 for c in foes):
                return px + x, py + y, f["name"]
        return None

    def cover(self, s, foes):
        """The nearest tile of this room that none of @p foes can look at, as (x, y) from here, or None if there is none."""
        rx, ry = s["map_radius"]
        room = {**s, "map": [row.replace("'", "+") for row in s["map"]]}  # not out through an open door

        def seen(to, c):
            n = max(abs(c["dx"] - to[0]), abs(c["dy"] - to[1]))
            for i in range(1, n):
                x, y = (round(to[k] + (c[d] - to[k]) * i / n) for k, d in ((0, "dx"), (1, "dy")))
                if abs(x) <= rx and abs(y) <= ry and s["map"][y + ry][x + rx] in "#+T":
                    return False
            return True
        steps = self.spread(room, [(0, 0)])
        return min((to for to, n in steps.items() if n <= 8 and not any(seen(to, c) for c in foes)), key=steps.get, default=None)

    def hide(self, fight, turn):
        """Light off, the door next to us shut, out of their sight; then still, for as long as nobody comes. @return whether that holds."""
        fight.hidden += 1
        self.gear.flashlight(False)
        if door := self.open_door(turn.s, turn.foes):
            self.shut(*door)
        s = self.game.state()
        foes = self.foes.hostiles(s, fight.within) or turn.foes
        if to := self.cover(s, foes):
            if to != (0, 0):
                self.walking.steps_to(s, [s["pos"][0] + to[0], s["pos"][1] + to[1]], 8)
        first = min((c["dist"] for c in self.foes.hostiles(self.game.state(), fight.within)), default=99)
        for _ in range(20):  # a minute, looking up every three seconds
            for _ in range(3):
                self.game.do("act pause")
            near = min((c["dist"] for c in self.foes.hostiles(self.game.state(), fight.within)), default=99)
            if near < 7 or near < min(first, 20) - 3:
                return False  # found out, or they come this way by chance
        return True

    def go_in(self, door, behind, steps=12, run=False):
        """Through that door, and shut it at once. Not tried again soon if it fails: what came in with us has to be fought."""
        before, self.combat.sheltered = self.combat.sheltered, self.sky.hours(self.game.state())
        with self.walking.hurry(run):
            if not self.walking.press_on(behind, steps):
                return False
        s = self.game.state()
        if s["pos"][:2] != list(behind):  # stopped on the way by the sight of one more: looked at anew from here
            self.combat.sheltered = before
            return True
        if s["pos"][:2] == list(behind) and not any((s["pos"][0] + c["dx"], s["pos"][1] + c["dy"]) == door[:2]
                                                    for c in self.foes.hostiles(s, 2)):
            if not self.shut(*door):
                self.combat.sheltered = before
                self.refuge.hidden()
                return True
        return False

    BLOWS = re.compile(r"^(?!From your position).*\byou hear (?:clang|crash|smash|whack|wham|whump|bash|crunch|thump|thud|"
                       r"metal screeching|screeching metal|glass breaking)\b[!.]*(?: x (\d+))?", re.I)

    def battered(self, s, foes):
        """Whether one of these is beating its way in. A zombie child "did not come" for half an hour: it stood two metres off
        behind the refrigerator in the doorway and hammered on it until that broke, and the noise had brought four more."""
        if s.get("outside") or self.walking.away(s) or not (near := [c for c in foes if c["dist"] <= 3]):
            return False
        if s.get("map") and (steps := self.spread(s, [(0, 0)])) and all(steps.get((c["dx"], c["dy"]), 99) <= c["dist"] + 1 for c in near):
            return False  # inside already, with nothing between them: whatever beats, it is not these
        return sum(int(m[1] or 1) for m in map(self.BLOWS.search, self.game.messages[-12:]) if m) >= 3

    def pressed(self, foes):
        """Only quick ones are close: they bite at every step of a retreat, so stand and strike them first."""
        close = [c for c in foes if c["dist"] <= 8]
        return any(self.foes.pace(c) >= 1.25 for c in close) and all(self.foes.pace(c) >= 1.25 for c in close)

    def leave(self, s, places, run=False):
        """Six steps toward the first of @p places that can be reached."""
        (px, py, _z), dry = s["pos"], self.dry(s)
        with self.walking.hurry(run):
            for _lead, x, y in places:
                if (x - px, y - py) in dry:
                    dx, dy = self.first_steps(dry, x - px, y - py)
                    x, y = px + dx, py + dy
                r = self.game.do(f"goto @{x},{y} 0 6")
                if r["ok"] and r["pos"] != s["pos"]:
                    return True
            return False

    def storm_at_work(self):
        """Whether to drop the work under the open sky because a portal storm came up; asked once for each storm."""
        if self.sheltering or not self.fire.fire_side:
            return self.sheltering and bool(self.fire.fire_side)
        s = self.game.ask("state")
        now = self.sky.hours(s)
        if not s.get("outside") or "portal storm" not in str(s.get("weather")).lower() or 0 <= now - self.notes.trips.get("storm_asked", -99) < 1:
            return False
        self.notes.trips["storm_asked"] = now
        self.sheltering = self.mind.judge(
            "storm", f"{s['time']}, {s['weather']}. {self.foes.describe(s, self.foes.hostiles(s, 60))} The survivor works at a fire outside the door of the home. A portal storm "
            "passes in an hour or less. While it lasts things out of other worlds appear around whoever is in the open; some daze, some kill. "
            "Nothing appears beside somebody under a roof, least of all in a cellar. Work left half done keeps, and can be finished later.",
            "Go on working out there, or leave everything and go in?",
            {"in": "leave it all and go inside until it is over", "stay": "go on working"}, "in") == "in"
        return self.sheltering

    def map_with(self, spot, goal):
        """The state beside @p spot, its map wide enough for the way to @p goal: what lies beyond the edge is looked at from there."""
        def beside(tile):
            self.game.do(f"goto @{tile[0]},{tile[1]} 1")
            s = self.game.state()
            if (by := self.foes.hostiles(s, 8)) and max(abs(a - b) for a, b in zip(tile, s["pos"])) > 1:
                raise Stop(f"not now: the {by[0]['name']} is {by[0]['dist']} m away")
            return s

        s, more = beside(spot), None
        far = [abs(g - p) + 3 for g, p in zip(goal, s["pos"])]
        if far[0] > s["map_radius"][0] or far[1] > s["map_radius"][1]:
            more = beside(goal)
            s = beside(spot)
        if not more:
            return s
        (px, py, _z), wide = s["pos"], [max(a, b) for a, b in zip(far, s["map_radius"])]

        def glyph(x, y):
            for one in (s, more):  # where we stand now is right in the first
                rx, ry = one["map_radius"]
                cx, cy = px + x - one["pos"][0] + rx, py + y - one["pos"][1] + ry
                if 0 <= cx <= 2 * rx and 0 <= cy <= 2 * ry and one["map"][cy][cx] != " ":
                    return "." if one is more and one["map"][cy][cx] == "@" else one["map"][cy][cx]
            return " "
        return {**s, "map_radius": wide, "map": ["".join(glyph(x, y) for x in range(-wide[0], wide[0] + 1))
                                                 for y in range(-wide[1], wide[1] + 1)]}

    def homeward(self, s, spot, goal):
        """Whether the way home is open to whoever stands at @p us, the heavy thing from @p spot being at @p f. He pulled a fridge
        behind him into the only gap to the den, and when they came by the window at his back he had to go out past them."""
        home = self.notes.den_tile() or self.notes.base_tile()
        if not home or home[2] != s["pos"][2]:
            return lambda _f, _us: True
        (px, py, _z), (rx, ry), known = s["pos"], s["map_radius"], {}
        rows = [row.replace("+", "'") for row in s["map"]]  # a door he opens; the holes in the walls are no way home
        if abs(spot[0] - px) <= rx and abs(spot[1] - py) <= ry:
            row = rows[spot[1] - py + ry]
            rows[spot[1] - py + ry] = row[:spot[0] - px + rx] + "." + row[spot[0] - px + rx + 1:]
        holes = {goal, *(tuple(w[:2]) for w in self.notes.trips.get("bare", []) if w[2] == s["pos"][2]), *map(tuple, self.breaches())}

        def open_way(f, us):
            if f not in known:
                known[f] = self.spread({**s, "map": rows}, [(home[0] - px, home[1] - py)], *((x - px, y - py) for x, y in holes | {f}))
            return (us[0] - px, us[1] - py) in known[f]
        return open_way

    @skill("push TILE TILE")
    @unguarded  # he has to let go of it first
    def push(self, start, end, *full):
        """Drag the furniture on @x,y to another tile, by a way found on the map: to block a gap, or clear one."""
        spot, goal = (tuple(int(n) for n in t.lstrip("@").split(",")) for t in (start, end))
        s = self.map_with(spot, goal)
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]

        # the map shows ourselves where we stand, not the stool below us
        under = any(not f["dx"] and not f["dy"] for f in self.game.do("look 1")["features"])

        def free(x, y, on=".`',"):
            if (x, y) in full:
                return False
            x, y = x - px, y - py
            if not x and not y:
                return "@" in on or not under
            if (x + px, y + py) == spot:
                return True
            return abs(x) <= rx and abs(y) <= ry and s["map"][y + ry][x + rx] in on

        litter = {(px + i["dx"], py + i["dy"]) for i in self.game.do("look 20")["items"]
                  if not any("corpse" in n for n in i["names"])}
        litter |= {(px + x, py + y) for x in range(-rx, rx + 1) for y in range(-ry, ry + 1)
                   if s["map"][y + ry][x + rx] == "!"}  # round a corner, only the map remembers them
        litter -= {(px + f["dx"], py + f["dy"]) for f in self.game.do("look 20")["features"] if not re.search(r"\bdoor", f["name"])}

        litter -= set(full)

        def beside(f, us):
            return f != us and max(abs(f[0] - us[0]), abs(f[1] - us[1])) <= 1

        reach = {(px + x, py + y) for x, y in self.spread(s, [(0, 0)])
                 if s["map"][y + ry][x + rx] != "^"}  # slime, fire: goto keeps off those

        homeward = self.homeward(s, spot, goal)

        def places(f):  # to hold it from
            return [us for us in ((f[0] + x, f[1] + y) for x, y in self.combat.STEPS)
                    if us in reach and us != spot]
        ways, count = {}, itertools.count()
        todo = [(0, next(count), spot, us, None) for us in places(spot)]
        while True:  # the shortest way over (where it stands, where we stand)
            if not todo:
                raise Stop(f"no way to drag it from {start} to {end}")
            cost, _n, f, us, before = heapq.heappop(todo)
            if (f, us) in ways:
                continue
            ways[f, us] = before
            if f == goal:
                break
            for d in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                to = f[0] + d[0], f[1] + d[1]
                if to not in (goal, spot) and not free(*to) and to not in litter:
                    continue
                # it is pushed or pulled along with us, or shoved sideways while we stand still
                along = d in ((f[0] - us[0], f[1] - us[1]), (us[0] - f[0], us[1] - f[1]))
                then = (us[0] + d[0], us[1] + d[1]) if along else us
                if beside(to, then) and (then == f or then in reach):
                    heapq.heappush(todo, (cost + 1 + 8 * (to in litter) + 30 * (not homeward(to, then)), next(count), to, then, (f, us)))
            for side in places(f):
                heapq.heappush(todo, (cost + 4, next(count), f, side, (f, us)))
        path = [(f, us)]
        while ways[path[-1]]:
            path.append(ways[path[-1]])
        path.reverse()
        holding = False

        def standing(at):
            look = self.game.do("look 3")
            return any((look["center"][0] + n["dx"], look["center"][1] + n["dy"]) == at and n["name"] == what
                       for n in look["features"])

        look = self.game.do("look 20")
        what = next((n["name"] for n in look["features"]
                     if (look["center"][0] + n["dx"], look["center"][1] + n["dy"]) == spot), None)
        if not what:
            raise Stop(f"no furniture in sight at {start}")
        for tile in dict.fromkeys(f for f, _us in path if f in litter):  # it does not go over loose things
            self.game.do(f"goto @{tile[0]},{tile[1]} 1")
            for _ in range(20):
                if not self.work.activity(f"take @{tile[0]},{tile[1]} all"):
                    break
            at = self.game.state()["pos"]
            if any((at[0] + i["dx"], at[1] + i["dy"]) == tile for i in self.game.do("look 2")["items"]):  # no room in the bags
                way = {f for f, _us in path}
                aside = min((t for t in reach - way - litter), default=None,
                            key=lambda t: abs(t[0] - tile[0]) + abs(t[1] - tile[1]))
                if aside:
                    self.walking.clear_tile(*tile, aside)
        for (f, us), after in zip(path, path[1:] + [None]):
            if after and after[0] != f:
                if not holding:
                    self.game.do(f"goto @{us[0]},{us[1]}")
                    self.game.ask("act grab")
                    self.game.do(f"act {self.combat.STEPS[f[0] - us[0], f[1] - us[1]]}")
                    holding = True
                first = len(self.game.messages)
                for _ in range(10):  # heavy things take a few tries
                    if standing(after[0]):
                        break
                    if self.foes.hostiles(self.game.state(), 5):
                        self.game.ask("act grab")
                        self.combat.fight(8)
                        return self.push(f"@{f[0]},{f[1]}", end)
                    if why := self.later():  # half a minute for each pull: he lets go while the way to the den is still his
                        self.game.ask("act grab")
                        raise Stop(f"let go of it at @{f[0]},{f[1]}: {why}")
                    self.work.activity(f"act {self.combat.STEPS[after[0][0] - f[0], after[0][1] - f[1]]}")
                    if re.search("collides|in the way", " ".join(self.game.messages[-1:])):
                        self.game.ask("act grab")  # something we did not see from afar: another way then
                        if after[0] == goal or len(full) > 12:
                            raise Stop(f"it stands at @{f[0]},{f[1]} now, and @{after[0][0]},{after[0][1]} is not free")
                        return self.push(f"@{f[0]},{f[1]}", end, *full, after[0])
                else:
                    self.game.ask("act grab")
                    raise Stop(f"it stands at @{f[0]},{f[1]} now, on the way to @{after[0][0]},{after[0][1]}: "
                               + " ".join(dict.fromkeys(self.game.messages[first:])))
            elif holding:
                self.game.ask("act grab")
                holding = False
        self.game.say(f"dragged it to {end}")

    @skill("board [TILES]")
    def board(self, radius=10):
        """Board up every window in sight, as long as the planks within reach last."""
        tried = set()
        while True:  # the next one may come into view on the way
            look = self.game.do(f"look {radius} window")
            cx, cy, _z = look["center"]
            tile = next((t for t in (f"@{cx + f['dx']},{cy + f['dy']}" for f in look["features"]
                                     if "boarded" not in f["name"]) if t not in tried), None)
            if not tile:
                break
            tried.add(tile)
            self.crafts.build(tile, "board up window")
        if not tried:
            self.game.say("no open window in sight")

    def about(self, s):
        """What matters for whether to go out at all."""
        self.put_off = ""
        if self.left_open(s) and not self.shut_in(s):  # perhaps only a door he came in by
            self.lock_up()
        near = self.put_off or self.water.kept_from(s)
        return (f"HE HAS JUST GONE INTO HIDING, out of their sight but not rid of them: {self.put_off}. " if self.put_off else
                f"NOT QUIET OUTSIDE: {near}; whoever opens the door now may walk into them. " if near else
                "Now and then something groans, out of sight. " if self.foes.heard(s) else "") + (
                f"{self.foes.describe(s, [])} {s['date'].split(', ')[-1]} {s['time']}, "
                f"{self.sky.seen_from(s)}"
                f", {s.get('weather')}. "
                + (f"THE HOUSE STANDS OPEN at @{hole[0]},{hole[1]}: enemies walk in there, and that is to be closed first, with heavy "
                   "furniture dragged into it. The house" if (hole := self.breach() or self.notes.trips.get("breach") or next(iter(self.gaps), None))
                   else "The locked house is safe and")
                + f" holds {self.kitchen.larder_told('of food')} "
                f"({self.people.eaten()} are eaten a day) and {self.water.water_left():.0f} L of water. "
                f"The survivor is {s['hunger'] or 'fed'}, {s['thirst'] or 'not thirsty'}. "
                f"Bandages in the pocket: {self.body.carried_bandages()}."
                + (f" Body weight: {s['weight_feeling']}." if s.get("weight_feeling") else ""))

    @skill("home")
    def home(self):
        """Just go there."""
        if not self.notes.base_file.exists():
            raise Stop("no base yet, set it with `auto base`")
        if self.walking.away(s := self.game.state()):  # together, or the others lose sight of him at the first corner
            self.people.regroup(self.people.party(s))
        with self.guard.on_the_way():
            self.come_in()
        try:
            self.walking.walk_to(self.notes.store_tile())
        except Stop as e:
            if "no way there that you know of" not in str(e) or not self.lodging.other_store():
                raise
            self.walking.walk_to(self.notes.store_tile())
        self.come_in()

    @skill("secure")
    def secure(self, radius=12):
        """Shut the open doors and curtains around, so that nothing walks or looks in."""
        shut, failed = set(), set()
        for _ in range(4):  # walking to one door can open another
            look = self.game.do(f"look {radius} open")
            cx, cy, _z = look["center"]
            todo = [(cx + f["dx"], cy + f["dy"], f["name"]) for f in look.get("features", [])
                    if re.search("open.*(door|curtain|window)|(door|curtain|window).*open",
                                 f["name"], re.I)]
            todo = [t for t in todo if t not in failed]
            if not todo:
                break
            for x, y, name in todo:
                why = self.shut(x, y, name)
                if why:
                    failed.add((x, y, name))
                    self.game.say(f"could not shut: {name} @{x},{y}: {why}")
                elif (x, y) not in shut:
                    shut.add((x, y))
                    self.game.say(f"shut: {name} @{x},{y}")
        else:
            self.game.say("some doors may still be open")

    def shut(self, x, y, name):
        """Shut the thing at that tile; answers why not, or nothing if it is shut."""
        self.clapped = False
        r = self.game.ask(f"goto @{x},{y} 1")
        pos = r.get("pos") or self.game.state()["pos"]
        if tuple(pos[:2]) == (x, y):  # in the doorway itself: one step on, to the side where he lives
            s = self.game.state()
            inside = next((t for t in (self.notes.den_tile(), self.notes.base_tile()) if t and t[2] == pos[2] and t[:2] != [x, y] and
                           max(abs(t[0] - x), abs(t[1] - y)) <= 30), None)
            if not inside or not self.walking.steps_to(s, inside, 1):
                return "no place to step aside"
            pos = self.game.state()["pos"]
        dx, dy = x - pos[0], y - pos[1]
        if (dx, dy) not in self.combat.STEPS:
            return r.get("error", "stopped on the way")
        r = self.game.ask("act close")
        if "where?" in self.game.question(r):  # more than one thing to shut here
            r = self.game.ask("act " + self.combat.STEPS[dx, dy])
        if any("is in the way" in m for m in r.get("messages") or []) and self.let_in(x, y):
            if self.walking.steps_to(self.game.state(), pos, 8):
                r = self.game.ask("act close")  # a companion shuts it behind them, more often than not
        if any(self.LITTERED.search(m) for m in r.get("messages") or []) and self.clear_way(x, y, pos):
            r = self.game.ask("act close")
        said = r.get("messages") or []
        self.clapped, door = any("You close " in m for m in said), [x, y, pos[2]]
        if self.clapped:
            self.closed = x, y
        if any(self.LITTERED.search(m) for m in said):
            self.notes.trips["clogged"] = door
        elif self.clapped and self.notes.trips.get("clogged") == door:
            del self.notes.trips["clogged"]
        if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
            self.game.ask("act QUIT")
        look = self.game.do("look 2")
        lx, ly, _z = look["center"]
        if any((lx + f["dx"], ly + f["dy"]) == (x, y) and name in f["name"] for f in look["features"]):
            return "still open"
        return ""

    LITTERED = re.compile("too big to just nudge|too much stuff in the way")

    def clear_way(self, x, y, pos):
        """Drag what lies in that doorway out of it, away from @p pos, and come back. The first one shot at the door of the den
        fell right into it, and the den could not be shut any more. With somebody after him it is dragged in to @p pos instead: that
        takes half the time, and he does not stand outside when they come. @return whether he is back at @p pos with the way clear."""
        s = self.game.state()
        foes = self.foes.hostiles(s, 20)
        if any(c["dist"] <= (self.CLEARING + 1) * max(1, self.foes.pace(c)) for c in foes):
            return False
        hunted = bool(foes) or self.machine.peril or self.foes.stalked(s)
        beyond = [(steps, abs(dx) + abs(dy), [pos[0] + dx, pos[1] + dy]) for (dx, dy), steps in self.spread(s, [(0, 0)]).items()
                  if max(abs(pos[0] + dx - x), abs(pos[1] + dy - y)) == 1 and max(abs(dx), abs(dy)) == 2]
        with self.refuge.leave():
            if not (beyond or hunted) or not self.walking.steps_to(s, [x, y], 2):
                return False
            if moved := self.walking.grab("all")["ok"]:
                self.walking.steps_to(self.game.state(), pos if hunted else min(beyond)[2], 2)
                self.walking.let_go()
                self.game.say("dragged what lay in the doorway " + ("inside" if hunted else "out of it"))
            s = self.game.state()
            return (s["pos"][:2] == list(pos[:2]) or self.walking.steps_to(s, pos, 4)) and moved

    def let_in(self, x, y):
        """A companion stays two steps behind, and that was the doorway: the den stood open all morning. Further in, and they
        come through. @return whether he made room."""
        s = self.game.state()
        px, py = s["pos"][:2]
        there = next((c for c in self.people.mates(s, 2) if (px + c["dx"], py + c["dy"]) == (x, y)), None)
        if not there:
            return False
        self.people.off_guard(there["name"])
        door = x - px, y - py
        far = lambda t: max(abs(t[0] - door[0]), abs(t[1] - door[1]))
        room = [(far(t) < 3, far(t) if far(t) >= 3 else -far(t), steps, t) for t, steps in self.spread(s, [(0, 0)], door).items()
                if 0 < steps <= 6]
        if not room:
            return False
        _near, _far, _steps, (dx, dy) = min(room)
        if not self.walking.steps_to(s, [px + dx, py + dy], 8):
            return False
        self.game.ask("act pause 3")
        return True

    def in_den(self, s):
        den = self.notes.den_tile()
        return bool(den) and den[2] == s["pos"][2] and max(abs(den[i] - s["pos"][i]) for i in (0, 1)) <= 1

    def shut_in(self, s):
        """Whether he sits in the den for a reason: then nothing that only wants to know something leads him out of it.
        Just gone into hiding is such a reason: he went out again to count the water, and came back with the runner behind him."""
        return self.in_den(s) and not self.doorless(s) and (bool(self.put_off) or self.foes.stalked(s) or bool(self.refuge.kept_in(s)))

    def bright_spot(self):
        """Walk to where there is light enough to work at home by day: a room without a window is black even at noon."""
        s, home = self.game.state(), self.notes.base_tile()
        if s.get("light") != "very dark":
            return True
        if not home or self.walking.away(s) or self.sky.dark(s):
            return False
        if s["pos"][2] < 0:  # no window in a cellar: up the stairs, the day is there
            try:
                self.walking.climb(s, s["pos"][2] + 1)
            except Stop:
                return False
            s = self.game.state()
            if s["pos"][2] < 0 or self.foes.hostiles(s, 20):
                self.walking.to_floor(home)
                return False
            if s.get("light") != "very dark" and not s["outside"]:
                return True
        x, y = s["pos"][:2]
        spots = [tuple(self.notes.trips["bright"])] if "bright" in self.notes.trips else []
        for (dx, dy), _far in sorted(self.spread(s, [(0, 0)]).items(), key=lambda a: a[1]):
            at = x + dx, y + dy
            if max(abs(at[0] - home[0]), abs(at[1] - home[1])) <= 12 and all(max(abs(at[0] - a), abs(at[1] - b)) > 3 for a, b in spots):
                spots.append(at)
        for at in spots[:8]:
            if self.work.undisturbed(f"goto @{at[0]},{at[1]}", 2):
                s = self.game.state()
                if s.get("light") != "very dark" and not s["outside"]:
                    self.notes.trips["bright"] = s["pos"][:2]
                    return True
        return False

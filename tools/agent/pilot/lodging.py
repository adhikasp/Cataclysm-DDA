"""A home for whoever has none: a house to choose, its rooms to walk through, and what each of them is for."""
import re
from typing import NamedTuple

from .machine import State
from .may import ALL
from .part import Died, Part, Stop
from .skills import skill
from .tables import PLACES, first_match


class Room(NamedTuple):
    tiles: frozenset  # by their absolute position, the furniture too
    doors: frozenset
    windows: int
    edge: frozenset  # its tiles beside something never seen
    open_air: bool
    glass: frozenset  # where those windows are


class Lodging(Part):
    """A home for whoever has none: a house to choose, its rooms to walk through, and what each of them is for."""

    HOMES = re.compile(r"\b(house|home|cabin|cottage|bungalow|duplex|farmhouse|apartments?|shelter|lodge|trailer|motel|dorm\w*|hut|mansion|ranger station)\b(?! improvement)", re.I)
    NO_HOME = re.compile(r"funeral|nursing|retirement|homeless|\broof\b|parking|garden|\byard\b", re.I)
    OPEN = 250  # tiles without a door between them: no room, but the open air or a hall that nobody can hold
    LOOKS = 40  # walks to see all of a house
    KEPT = 60  # how far around him what was seen is kept in mind: a house is higher than the map that is shown at once
    LOOKED_INTO = 12  # houses, the best by distance and quiet, of which the way is looked at too
    BARRED = 3  # hours until a house is thought of again that something on the way kept him from

    def start(self):
        self.seen_doors, self.outdoors = set(), set()  # a doorway he stands in, and where he was under the open sky
        self.weak = set()  # doors with a hole in them
        self.empty = set()  # windows with nothing in them; on the map they look like any other
        self.drawn, self.floor = {}, None  # all that was seen of this floor, by its absolute position

    # --- what the known map says

    def on_floor(self, z):
        if z != self.floor:
            self.start()
            self.floor = z

    def rooms(self, s):
        """All that he has seen around him, cut at its doors, windows and walls."""
        (px, py, z), (rx, ry), rows = s["pos"], s["map_radius"], s["map"]
        self.on_floor(z)
        if s["outside"] and (px, py) not in self.seen_doors:
            self.outdoors.add((px, py))
        self.drawn.update({(px + x - rx, py + y - ry): c for y, row in enumerate(rows) for x, c in enumerate(row) if c != " "})
        self.drawn = at = {t: c for t, c in self.drawn.items() if max(abs(t[0] - px), abs(t[1] - py)) <= self.KEPT}
        self.seen_doors |= {t for t, c in at.items() if c in "+'"}
        doors = {t for t in self.seen_doors if t in at}
        out, done = [], set()
        for first, c in at.items():
            if first in done or first in doors or c in '#"':
                continue
            todo, tiles, ways, windows, edge = [first], {first}, set(), set(), set()
            for x, y in todo:
                for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    c = at.get(n)
                    if n in doors:
                        ways.add(n)
                    elif c is None:
                        edge.add((x, y))
                    elif c == '"':
                        windows.add(n)
                    elif c != "#" and n not in tiles:
                        tiles.add(n)
                        todo.append(n)
            done |= tiles
            out.append(Room(frozenset(tiles), frozenset(ways), len(windows), frozenset(edge),
                            len(tiles) > self.OPEN or bool(tiles & self.outdoors), frozenset(windows)))
        return out

    def indoors(self, rooms, start):
        """The rooms that can be reached from @p start, a tile or a door, without going outside or through a locked door."""
        gives = lambda doors: any(self.drawn.get(d) != "#" for d in doors)
        house, todo = [], [r for r in rooms if not r.open_air and (start in r.tiles or start in r.doors)]
        while todo:
            room = todo.pop()
            if room not in house:
                house.append(room)
                todo += [r for r in rooms if not r.open_air and gives(r.doors & room.doors)]
        return house

    def by_name(self, here):
        """What the map does not tell: it draws a locked or a damaged door as a wall, and a window without glass as any other."""
        for what, into, pattern in (("door", self.seen_doors, r"\bdoor$"), ("door", self.weak, r"(damaged|broken).*\bdoor$"),
                                    ("window", self.empty, "empty window|window frame|broken")):
            into |= {(here[0] + f["dx"], here[1] + f["dy"]) for f in self.game.ask(f"look 24 {what}").get("features", [])
                     if re.search(pattern, f["name"]) and not f.get("dz")}

    def walk_through(self, start):
        """Look into every room behind that tile or door. @return (the rooms, all rooms of the map)."""
        been = set()
        for _ in range(self.LOOKS):
            s = self.game.state()
            here = tuple(s["pos"][:2])
            if s["wielding"] == "nothing" and self.gear.arm():  # the kitchens of strangers are where a newcomer gets a weapon
                self.game.say("picked up to fight with: " + self.game.state()["wielding"])
            self.on_floor(s["pos"][2])
            self.by_name(here)
            rooms = self.rooms(s)
            house = self.indoors(rooms, start)
            known = {d for d in self.seen_doors if sum(d in r.doors for r in rooms) > 1}
            doors = set().union(*(r.doors for r in house)) if house else {start}
            edges = {t for r in house for t in r.edge if self.drawn[t] not in self.house.BLOCKED}
            todo = ((doors - known) | edges) - been
            if not todo:
                return house, rooms
            goal = min(todo, key=lambda t: (max(abs(t[0] - here[0]), abs(t[1] - here[1])), t))
            been.add(goal)
            if goal != here:
                self.work.undisturbed(f"goto @{goal[0]},{goal[1]}")
        return house, rooms

    # --- what the rooms are for

    def bedroom(self, house, rooms, holes=()):
        """(tile, door, windows) of the room to sleep in: one door, and best no window, which a fist goes through."""
        found = []
        outdoors = set().union(*(r.doors for r in rooms if r.open_air))
        for room in house:
            if len(room.doors) != 1 or room.edge or room.doors & outdoors or room.doors & self.weak or room.glass & set(holes):
                continue
            (dx, dy), = room.doors
            free = [(x, y) for x, y in room.tiles if self.drawn[x, y] not in self.house.BLOCKED]
            near = [t for t in free if max(abs(t[0] - dx), abs(t[1] - dy)) <= 2]  # from there he is at the door in one step
            if len(free) >= 2 and near:
                walls = lambda t: sum((t[0] + a, t[1] + b) not in room.tiles for a in (-1, 0, 1) for b in (-1, 0, 1))
                tile = max(near, key=lambda t: (max(abs(t[0] - dx), abs(t[1] - dy)), -walls(t), t))
                found.append((room.windows, abs(len(free) - 9), tile, (dx, dy)))
        if not found:
            return None
        windows, _size, tile, door = min(found)
        return tile, door, windows

    def storeroom(self, s, house, den):
        """(tile, name of the fireplace or None): beside what holds a fire, else near the bed."""
        px, py = s["pos"][:2]
        tiles = set().union(*(r.tiles for r in house))
        free = {(x, y) for x, y in tiles if self.drawn[x, y] not in self.house.BLOCKED}
        for kind in self.fire.HEARTH:
            for f in self.game.ask(f"look 24 {kind}").get("features", []):
                x, y = px + f["dx"], py + f["dy"]
                beside = [(x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (x + a, y + b) in free and (a or b)]
                if (x, y) in tiles and beside and not f.get("dz"):
                    return min(beside, key=lambda t: (abs(t[0] - x) + abs(t[1] - y), t)), f["name"]
        other = [t for t in free if not any(den in r.tiles and t in r.tiles for r in house)]
        return min(other or free, key=lambda t: (max(abs(t[0] - den[0]), abs(t[1] - den[1])), t)), None

    def move_in(self, start):
        """Look at the house behind that tile or door, and live there. @return why not, or None."""
        house, rooms = self.walk_through(start)
        if not house:
            return "no room there that can be shut"
        s = self.game.state()
        holes = sorted(self.empty & set().union(*(r.glass for r in house)))
        bed = self.bedroom(house, rooms, holes)
        if not bed:
            return f"none of its {len(house)} rooms has one door only that holds, and no broken window" + (
                f"; {len(holes)} windows are broken" if holes else "") + (f"; {len(self.weak)} doors are damaged" if self.weak else "")
        den, door, windows = bed
        store, hearth = self.storeroom(s, house, den)
        outer = sorted(d for d in set().union(*(r.doors for r in house)) if any(d in r.doors for r in rooms if r.open_air))
        z = s["pos"][2]
        self.notes.settle_at([*store, z], [*den, z], outer)
        self.game.say(f"lives here from now on: {len(house)} rooms; the store @{store[0]},{store[1]} " +
                      (f"beside the {hearth}" if hearth else "with NOTHING that holds a fire") +
                      f"; sleeps @{den[0]},{den[1]} behind the door @{door[0]},{door[1]}" + (f" with {windows} windows" if windows else ", no window") +
                      f"; doors to the outside: {', '.join(f'@{x},{y}' for x, y in outer) or 'none found'}")
        self.house.secure()  # the window he climbed in by stands open
        for x, y in holes:
            why = self.house.block(x, y)
            (self.house.gaps.discard if "blocked with" in why else self.house.gaps.add)((x, y))
            self.game.say(f"a window without glass @{x},{y}{why}")
        self.house.to_den()
        return None

    def other_store(self):
        """A store that nobody gets to, in a room that turned out to be locked: another one in the same house. @return whether there is."""
        s, store, den = self.game.state(), self.notes.store_tile(), self.notes.den_tile()
        if s["outside"] or not den or self.walking.away(s) or self.foes.hostiles(s, 25):
            return False
        house, _rooms = self.walk_through(tuple(s["pos"][:2]))
        if not house or any(tuple(store[:2]) in r.tiles for r in house):
            return False
        new, hearth = self.storeroom(self.game.state(), house, tuple(den[:2]))
        self.notes.settle_at([*new, store[2]], den, self.notes.trips.get("doors", []))
        self.game.say(f"no way to the store @{store[0]},{store[1]}: it is @{new[0]},{new[1]} from now on" + (f", beside the {hearth}" if hearth else ""))
        return True

    # --- which house

    def houses(self):
        """{key: (what is known, x, y)} of six that were not found wanting, first those that are near and quiet to live in."""
        s, unfit = self.game.state(), self.unfit()
        barred = self.notes.trips.get("barred", {})
        here = [p // 24 for p in s["pos"][:2]]
        around = [(name, here[0] + dx, here[1] + dy) for name, dx, dy in self.game.do("overmap 15")["places"]]
        self.places.built = [(x, y) for name, x, y in around if first_match(PLACES, name, 3)]
        found = []
        for name, x, y in around:
            if self.HOMES.search(name) and not self.NO_HOME.search(name):
                found.append(((3 + max(abs(x - here[0]), abs(y - here[1]))) * (1 + self.unquiet(x, y)), name, x, y))
        found = [f for f in sorted(found) for at in [f"{f[2]},{f[3]}"] if at not in unfit and self.sky.hours(s) >= barred.get(at, -99)
                 and at not in self.notes.trips.get("owned", {}) and not self.places.avoided(*f[2:])][:self.LOOKED_INTO]
        out = {}
        for _score, name, x, y in sorted((score * (1 + self.in_the_way(here, a, b)), known, a, b) for score, known, a, b in found):
            if facts := self.places.way_facts(x, y):
                wet = min((max(abs(a // 24 - x), abs(b // 24 - y)) for a, b, *_z in self.notes.trips.get("water", [])), default=None)
                out[f"house{len(out) + 1}"] = f"{name}, {facts.replace(' from home', '', 1)}" + (
                    "" if wet is None else f"; {wet} map tiles from the nearest water he knows") + self.neighbours(x, y), x, y
            if len(out) == 6:
                break
        return out

    def in_the_way(self, here, x, y):
        """How bad the way there is: a quiet house behind the crowd he has just turned back from is no quiet house for him."""
        route = self.game.do(f"route {x - here[0]} {y - here[1]}").get("route", [])
        return self.foes.met(here, route, self.sky.hours(self.game.state())) / 9 + (9 if not route and [x, y] != here else 0)

    def unquiet(self, x, y):
        """How bad it is to live there: who was met around it, how often he died there, and how many buildings stand close by."""
        met = sum(n for at, n in self.notes.power(self.sky.hours(self.game.state())).items() if max(abs(at[0] - x), abs(at[1] - y)) <= 2)
        return met / 9 + self.notes.deaths((x, y), [(0, 0)]) / 2 + self.buildings(x, y) / 14

    def buildings(self, x, y):
        return sum(0 < max(abs(x - a), abs(y - b)) <= 3 for a, b in self.places.built)

    def neighbours(self, x, y):
        n, died = self.buildings(x, y), self.notes.deaths((x, y), [(0, 0)])
        return (f"; it stands {'alone, no other building' if not n else f'among {n} other buildings'} within 3 map tiles") + (
            f"; died {died} times right around it" if died else "")

    def unfit(self):
        """{map tile: why nobody can live there}; asked for each time, since a walk may read the notes anew."""
        return self.notes.trips.setdefault("unfit", {})

    def reject(self, x, y, what, why):
        self.unfit()[f"{x},{y}"] = why
        self.notes.keep_notes()
        self.game.say(f"no home to be made of {what}: {why}")

    def way_in(self, x, y):
        """Where he got into what stands on that map tile: his own place, or the nearest door once he is through it; or None."""
        tried = set()
        for _ in range(4):
            s = self.game.state()
            here = s["pos"][:2]
            self.on_floor(s["pos"][2])
            self.by_name(here)
            self.rooms(s)  # notes the doors
            if not s["outside"] and [p // 24 for p in here] == [x, y]:
                return tuple(here)
            doors = [d for d in self.seen_doors - tried if abs(d[0] - x * 24 - 12) <= 16 and abs(d[1] - y * 24 - 12) <= 16]
            if not doors:
                if tried:
                    return None
                self.work.undisturbed(f"goto @{x * 24 + 12},{y * 24 + 12} 4")  # the middle, and with it the walls of whatever stands there
                tried.add(None)
                continue
            door = min(doors, key=lambda d: max(abs(d[0] - here[0]), abs(d[1] - here[1])))
            tried.add(door)
            if self.walking.way_into(*door):
                return door
        return None

    # what the notes hold about the house itself; where its things stand in another one is found out anew
    STORMS = 72  # hours that such a thing is remembered
    OF_A_HOME = ("doors", "breach", "hearth", "hearthless", "washer", "bright", "larders", "too_heavy", "stock", "portions", "cook_later", "at_fire",
                 "stormed", "move_asked", "noises")

    def gone(self):
        """The tiles at which this house stands open."""
        return sorted({tuple(d) for d in [self.notes.trips.get("breach")] if d} | self.house.gaps)

    def open_at(self):
        """What of this house nothing closes, in words, or ""."""
        return ", ".join(f"@{x},{y}" for x, y in self.gone())

    def cure(self):
        """What there is to close it with, in words."""
        boards = self.house.boards(self.gone())
        return f"{boards}, enough to board that up: 20 minutes of hammering for each, by day and with nobody near" if boards else "nothing at hand closes that"

    def moves(self):
        """The offer to live elsewhere, while the house he has cannot be closed."""
        if not (holes := self.open_at()):
            return []
        return [(f"give this house up and find another one to live in: it stands open at {holes}, and {self.cure()}. He takes along "
                 "what he can carry, comes back for the rest later, and has no safe place to sleep until a new one is found", self.another_home)]

    def storm(self, s):
        """They are in the house, or at the door of his den: noted once an hour, for whether this house can be lived in at all."""
        now, known = self.sky.hours(s), self.notes.trips.get("stormed", [])
        if not any(0 <= now - at < 1 for at in known):
            self.notes.trips["stormed"] = [at for at in known if 0 <= now - at < self.STORMS] + [round(now, 2)]
            self.notes.keep_notes()

    def storms(self, s):
        """How often that was of late."""
        return sum(0 <= self.sky.hours(s) - at < self.STORMS for at in self.notes.trips.get("stormed", []))

    def left_homes(self):
        """What lies in the houses he has lived in."""
        out = []
        for at, old in self.notes.trips.get("old_homes", {}).items():
            x, y = map(int, at.split(","))
            if old["fetched"] < 3 and not self.places.avoided(x, y) and (facts := self.places.way_facts(x, y)):
                out.append((f"bring over more of what he owns in the house he lived in before, {facts}", lambda a=x, b=y: self.fetch_over(a, b)))
        return out

    def fetch_over(self, x, y):
        self.notes.trips["old_homes"][f"{x},{y}"]["fetched"] += 1
        self.notes.keep_notes()
        self.errands.visit(x, y, "the old house")

    @skill("move")
    def another_home(self):
        """Give up the house he lives in for a better one; when none is found, it stays his home."""
        notes, house = self.notes, self.house
        if not (store := notes.store_tile()):
            raise Stop("he has no home to move from: `auto settle` finds him one")
        self.places.pack(moving=True)
        files = [f for f in (notes.base_file, notes.den_file, notes.post_file) if f.exists()]
        known = {k: notes.trips.pop(k) for k in self.OF_A_HOME if k in notes.trips}
        gaps, x, y = set(house.gaps), store[0] // 24, store[1] // 24
        holes = ", ".join(f"@{a},{b}" for a, b in sorted(gaps | {tuple(d) for d in [known.get("breach")] if d}))
        why = "he moved out, " + (f"it stood open at {holes}" if holes else "they came in again and again")
        notes.trips["given_up"] = {"at": f"{x},{y}", "files": {f.name: f.read_text() for f in files}, "known": known, "gaps": sorted(gaps)}
        notes.trips.setdefault("old_homes", {})[f"{x},{y}"] = {"store": store, "fetched": 0}
        for f in files:
            f.unlink()
        for part in (self.kitchen, self.water, self.fire, house):  # what each remembers is about the old house
            part.start()
        self.reject(x, y, "the old house", why)
        notes.keep_notes()
        self.find_home()

    def take_back(self):
        """No other home was found: the one he gave up stays his."""
        notes = self.notes
        if notes.store_tile() or not (old := notes.trips.pop("given_up", None)):
            return
        self.game.say("no other home was found: the old one stays his")
        for f in (notes.base_file, notes.den_file, notes.post_file):
            if f.name in old["files"]:
                f.write_text(old["files"][f.name])
        notes.trips.update(old["known"])
        notes.trips.get("old_homes", {}).pop(old["at"], None)
        self.unfit().pop(old["at"], None)
        self.house.gaps |= {tuple(d) for d in old["gaps"]}
        notes.keep_notes()

    @skill("settle")
    def find_home(self):
        """Find a home for who has none: choose a house, walk through it, and set `base`, `den` and `door` by what is there."""
        try:  # a fight on the way is no reason to turn back: `Homeless` goes on from wherever that left him
            self.choose_home()
        except Stop:
            self.take_back()
            raise
        self.notes.trips.pop("given_up", None)
        self.notes.keep_notes()

    def choose_home(self):
        if self.notes.store_tile():
            raise Stop("he has a home already; `auto move` looks for another, and `auto base`, `auto den` and `auto door` change this one")
        s = self.game.state()
        if not s["outside"] and self.HOMES.search(s["place"]) and not self.NO_HOME.search(s["place"]) and \
                "{},{}".format(*(p // 24 for p in s["pos"][:2])) not in self.unfit():
            why = self.move_in(tuple(s["pos"][:2]))
            if not why:
                return
            self.reject(*(p // 24 for p in s["pos"][:2]), f"this {s['place']}", why)
        for _ in range(6):
            found = self.houses()
            if not found:
                raise Stop("knows no house near here to live in: go where there are some, or stand in one and call `auto base`; then `auto den` in a room"
                           " with one door and no window, and `auto door @X,Y` for each door to the outside"
                           + "".join(f"; {at}: {why}" for at, why in self.unfit().items()))
            s = self.game.state()
            choice = self.mind.judge("home", f"{self.foes.describe(s, [])} It is {s['time']}, {s['light']}. The survivor has no home {'any more' if self.notes.trips.get('old_homes') else 'yet'}: no place to sleep, to keep food or to get well.",
                                     "Which house to try as a home? A short and quiet way counts most, but he has to live there for weeks: one that stands alone, where nobody was met, is the safer one.",
                                     {k: text for k, (text, _x, _y) in found.items()}, next(iter(found)))
            if choice not in found:
                raise Stop(f"no house was chosen: {choice}")
            text, x, y = found[choice]
            self.game.say(f"to look for a home: {text}")
            here = [p // 24 for p in s["pos"][:2]]
            try:
                self.walking.go(f"{x - here[0]} {y - here[1]}")
                door = self.way_in(x, y)
                why = self.move_in(door) if door else "no way in was found"
            except Died:
                raise
            except Stop as e:  # no home to turn back to: the next house is where he gets away to
                self.notes.trips.setdefault("barred", {})[f"{x},{y}"] = round(self.sky.hours(self.game.state()) + self.BARRED, 2)
                self.notes.keep_notes()
                self.game.say(f"not this one for now: {e}")
                if self.body.bleeding(self.game.state()):
                    self.body.treat()
                continue
            if not why:
                return
            self.reject(x, y, "it", why)
        raise Stop("six houses looked at and none to live in: " + "; ".join(self.unfit().values()))


class Untenable(State):
    """The house cannot be held. Besieged he was always hurt, hurt he always stayed in, and so he never came to the errand of
    moving out: fifteen times they got him in or around a house that stood open on four sides."""
    may = ALL
    OFTEN = 3  # times they were in, or at his door, within `Lodging.STORMS`: then shut doors do not help either
    AGAIN = 12  # hours until it is asked again
    NIGHT = 3  # hours of dark that the way and the look through a new house need

    def wanted(self, now):
        self.house.doorless(now.s)  # the door of the den itself may be the one that is gone
        s, holes, storms = now.s, self.lodging.open_at(), self.lodging.storms(now.s)
        if now.away or not self.notes.store_tile() or 0 <= now.hours - self.notes.trips.get("move_asked", -99) < self.AGAIN:
            return None
        bad = self.refuge.plight(s)
        if not (holes and (storms or bad) or storms >= self.OFTEN) or self.unable(now, bad):
            return None
        return "the house cannot be held: " + (f"open at {holes}" if holes else f"they came {storms} times in three days")

    def unable(self, now, bad):
        """Why he cannot set out at this moment, or None."""
        s = now.s
        left = (self.sky.daylight(s)[0] - self.sky.clock(s)) % 24
        return ("bleeding, or weak from it" if "blood" in str(bad) or self.body.bleeding(s) else
                "badly hurt" if self.body.worst_hp(s) < 3 else
                "a leg does not carry him" if min((self.body.bars(v) for k, v in s["hp"].items() if "leg" in k), default=5) < 3 else
                "too much pain to walk" if re.search("severe|intense|unmanag", s["pain"], re.I) else
                "too heavy" if self.gear.load(s) > 100 else
                "no time for it" if (left < self.NIGHT if now.dark else bad or not self.sky.out_hours(s, 1)) else
                "somebody is right there" if self.foes.hostiles(s, 15) or sum(self.foes.hammered(s, 10)) else None)

    def act(self, now):
        s, holes, storms = now.s, self.lodging.open_at(), self.lodging.storms(now.s)
        self.notes.trips["move_asked"] = now.hours
        guns = ", ".join(f"{n} in the {name}" for n, name in self.guns.at_hand()[:2]) or f"none, only {s['wielding']}"
        text = (f"{self.foes.describe(s, [])} {now.clock}, {s['light']}. The house he lives in "
                + (f"stands open at {holes}, and {self.lodging.cure()}. " if holes else "can be shut. ")
                + (f"They were in it or at the door of his den in {storms} different hours of the last three days. " if storms else "")
                + f"He is {self.refuge.plight(s) or 'not badly hurt'}; {s['thirst'] or 'not thirsty'}, {s['hunger'] or 'fed'}, load {self.gear.load(s)}% of what he "
                f"can carry. Rounds: {guns}. {self.body.why_shut_in(s) if self.foes.stalked(s) else 'Nothing was heard near the house lately'}. "
                + (f"Dark for {(self.sky.daylight(s)[0] - self.sky.clock(s)) % 24:.0f} more hours: most of them see 40 m by day and 3 m in the dark." if now.dark else ""))
        boards = not now.dark and self.house.boards(self.lodging.gone())
        answer = self.mind.judge("move_out", text, "Can this house still be lived in, or does he move out now?", {
            **({"board": "stay, and nail the planks over the opening now, by daylight: the hammering is heard outside, but after it the house is shut again"}
               if boards else {}),
            "move": "give this house up and look for another one right now, with what he can carry; the rest is fetched later. No safe place to sleep until one is found",
            "stay": "stay in the den and heal first, though its door is smashed and nothing but the empty frame is between him and whoever comes in"
                    if self.house.doorless(s) else
                    "stay in the den behind its one door and heal first: whoever comes through the open house stands at that door, and there is no second way out"},
            "board" if boards else "move" if holes and storms or storms >= self.OFTEN else "stay", up="either way")
        if answer == "board":
            with self.errands.meant():
                self.house.mend()
        elif answer == "move":
            with self.errands.meant():  # the rules that keep a hurt man in the house are about this house
                self.lodging.another_home()

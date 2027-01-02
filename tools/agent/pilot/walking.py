"""Getting from one tile to another."""
import heapq
import json
import math
import re
from contextlib import contextmanager

from .around import legs, nearest_on, stretch
from .days import before_a_step
from .loose import LOAD
from .part import Fenced, Interrupted, Part, Stop
from .skills import skill


class Walking(Part):
    """Getting from one tile to another."""

    WALKS = ("narrow_place", "over_fence", "to_den", "indoors", "go_home", "walk_away", "run_away", "run_then_shoot")
    WAY_IN = re.compile(r"closed .*door|locked|window with(out)? curtains|boarded up (door|window)")
    WIRE = "more likely than not a cut of 1 to 10 points, less what the clothes hold off"
    DAZED = 40  # times 15 turns he waits for a stun to pass before he walks anyway
    LINKS = "chain link fence"

    def start(self):
        self.settling = False  # while he picks up what is his, see unfinished()
        self.climbs = None  # whether he steps over wire, once that was asked
        self.hurried = False  # whether he runs for now, see hurry()
        self.wish = "walk", -1  # run or walk, as asked for last, and when
        self.refused = ""  # why the last walk was not possible
        self.barred = None  # the map tile behind the fence met last
        self.detour = []  # the map tiles of the way around fences he is on, from where it was chosen to its goal
        self.wide = False  # he goes in a wide circle around the enemies in sight
        self.met = []  # (who, x, y, pace, hour) of the enemies seen on this way, also those the dark hides again
        self.dragged = None  # (names, where they belong) of what follows him along the floor

    def clear_tile(self, x, y, toward):
        """Drag everything on that tile three steps inward: a door does not shut on a heap."""
        for _ in range(6):
            if not self.game.do(f"goto @{x},{y}").get("ok"):
                return False
            here = [i for i in self.game.do("look 0")["items"] if (i["dx"], i["dy"]) == (0, 0)]
            if not here:
                return True
            word = re.search(r"\w[\w' -]*", re.sub(r"^\d+ x ", "", here[0]["names"][0])).group(0)
            self.grab(word if len(here[0]["names"]) < 3 else "a")
            self.game.ask(f"goto @{toward[0]},{toward[1]} 0 3")
            self.let_go()
        return False

    def steps_to(self, s, pos, steps):
        r = self.game.do(f"goto @{pos[0]},{pos[1]} 0 {steps}")
        self.refused = r.get("error", "") or r.get("stopped", "")
        return r["ok"] and r["pos"] != s["pos"]

    def press_on(self, pos, steps):
        """Those steps to cover close by, although more of them come into view far off on the way. Two zombies at 22 and 24 m stopped
        him three steps from the door of his den, each was thought about anew, and then the one behind him had caught up."""
        s, moved = self.game.state(), False
        for _ in range(4):
            ok, now = self.steps_to(s, pos, steps), self.game.state()
            moved = moved or ok
            left = max(abs(pos[0] - now["pos"][0]), abs(pos[1] - now["pos"][1]))
            if not left or now["pos"] == s["pos"] or "came into view" not in self.refused or \
                    any(c["dist"] <= 2 * left + 4 for c in self.newcomers(s, now)):
                break
            s = now
        return moved

    def newcomers(self, before, now):
        """The enemies of the state @p now that were not in view in the one @p before."""
        def at(s):
            return [(c["name"], s["pos"][0] + c["dx"], s["pos"][1] + c["dy"], c) for c in self.foes.hostiles(s, 60)]
        old, new = at(before), []
        for name, x, y, c in at(now):
            same = next((o for o in old if o[0] == name and max(abs(o[1] - x), abs(o[2] - y)) <= 6), None)
            old.remove(same) if same else new.append(c)
        return new

    def unfinished(self, s):
        """Before each leg of a walk: nothing of his is left behind here. @return whether that took him anywhere."""
        if self.settling or not self.away(s) or not self.loose.near(s) and self.gear.sees_by_night(s):
            return False
        self.settling = True
        try:
            self.machine.run(self.machine.made(before_a_step()), self.sky.hours(s) + 1)
        finally:
            self.settling = False
        return self.game.state()["pos"] != s["pos"]

    AHEAD = 30  # metres: an enemy this near is walked around, not toward
    REMEMBER = 1 / 6  # of an hour: later they are somewhere else

    def about(self, s, foes):
        """All enemies around here as (dx, dy, pace), with those seen a few minutes ago that are out of sight now."""
        now, (px, py) = self.sky.hours(s), s["pos"][:2]
        here = [(c["name"], px + c["dx"], py + c["dy"], self.foes.pace(c), now) for c in foes]
        left = list(here)
        for old in self.met:
            # the same one again, only further on: each that is seen now stands for one of those before
            same = [c for c in left if c[0] == old[0] and max(abs(c[1] - old[1]), abs(c[2] - old[2])) <= 5 + 90 * (now - old[4])]
            if same:
                left.remove(same[0])
            elif 0 <= now - old[4] <= self.REMEMBER:
                here.append(old)
        self.met = here
        return [(x - px, y - py, pace) for _name, x, y, pace, _hour in here]

    def way_home(self, s, home, foes, run=False):
        """The next ten steps toward the house around every enemy known of: (those steps as offsets, how near one of them gets)."""
        px, py = s["pos"][:2]
        rx, ry = s["map_radius"]
        now, bad = self.sky.hours(s), {}
        for h in self.notes.trips["hazards"]:
            bad[h[0], h[1]] = bad.get((h[0], h[1]), 0) + self.kitchen.left(h, now)
        for free in (px // 24, py // 24), (home[0] // 24, home[1] // 24):
            bad.pop(free, None)
        tiles = {}
        for x, y in self.house.spread(s, [(0, 0)]):
            # not by where something bad was met, if another way is as good; nor over what slows him down
            tiles[x, y] = min(8, bad.get(((px + x) // 24, (py + y) // 24), 0)) / 8 + (s["map"][y + ry][x + rx] not in ".`',!$")
        return stretch(tiles, self.about(s, foes), (home[0] - px, home[1] - py), 2 if run else 1)

    def steps_home(self, s, home, run=False, way=None):
        """Ten steps toward the house, by what is known of the ground from here, around all enemies and not straight at it:
        on that line stood an axe murderer, and he walked up to him."""
        px, py = s["pos"][:2]
        foes = self.foes.hostiles(s)
        if way is None:
            way = self.way_home(s, home, foes, run)[0]
        with self.hurry(run):
            if not foes and not self.met and self.steps_to(s, home, 10):
                return True
            moved = False
            for x, y in legs(way):
                if not self.steps_to(s, (px + x, py + y), 7) or self.refused:
                    return moved or self.game.ask("state")["pos"] != s["pos"]
                s, moved = self.game.ask("state"), True
                if s["pos"][:2] != [px + x, py + y]:
                    break  # held up: look again
            return moved

    @contextmanager
    def hurry(self, run=True):
        """At a run in here: that empties the breath in a hundred steps, so never longer than it takes."""
        before, self.hurried = self.hurried, run or self.hurried
        try:
            self.gait()
            yield
        finally:
            self.hurried = before
            self.gait()

    def gait(self):
        """Run or walk, as it should be now; asked before every walk, as the game keeps what was set last."""
        wanted, s = "run" if self.hurried else "walk", self.game.ask("state")
        # the game only notes the wish and changes with the next step, until then it still names the old mode: asked twice
        # within one second, every "run" was taken back before the first step
        mode, now = self.wish if self.wish[1] == s.get("since_start") else (s.get("move_mode", wanted), None)
        if mode != wanted:
            self.game.ask("act toggle_run")
            self.wish = wanted, s.get("since_start")

    def steady(self):
        """Stunned, each step goes off in a random direction: stand still until that has passed, unless somebody comes."""
        for _ in range(self.DAZED):
            s = self.game.ask("state")
            if "Stunned" not in str(s.get("effects")) or self.foes.hostiles(s, 15):
                break
            r = self.game.ask("act pause 15")
            if not r["ok"] or self.game.ask("state")["since_start"] == s["since_start"]:
                break  # a question is open, or something else holds up the time

    def away(self, s):
        """Whether the house is not right here; who has none is never at home."""
        home = self.notes.base_tile()
        return not home or max(abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) > 20

    def outwalked(self, s):
        """Are those he just left still in sight, and all slower than his walk? Then he goes on: breath comes back on the
        walk too, and who sits down for it is caught up with."""
        after = self.foes.hostiles(s, 40)
        return bool(after and self.combat.leaving(s)) and self.body.bars(s["stamina"]) >= 1 and \
            all(self.foes.pace(c) < .95 and c["dist"] > 6 for c in after)

    def homeward(self, goal):
        """Whether the way to that map tile ends at the house."""
        home = self.notes.base_tile()
        return bool(goal and home) and max(abs(home[i] // 24 - goal[i]) for i in (0, 1)) == 0

    @skill("go PLACE...")
    def go(self, target):
        """See `way`; whoever decides about enemies on the way has to know that he is on one."""
        before, self.combat.aim = self.combat.aim, f"to {target}"
        try:
            self.way(target)
        finally:
            self.combat.aim = before

    def way(self, target):
        """Travel to a place on the overmap by NAME, by DX DY in map tiles, or to a tile @X,Y, dealing with what comes up."""
        with self.guard.on_the_way():
            self.on_and_on(target)

    def on_and_on(self, target):
        # "DX DY" counts from where the walk begins, so an interrupted one does not start over from there
        if target.strip() == "home":  # and not some place on the map with "home" in its name
            self.house.home()
            return
        size, goal, stuck, far, sides, nearing = 24, None, 0, False, set(), False
        self.wide, asides, gaps = False, [], []
        along = self.people.party(self.game.state())
        if re.fullmatch(r"-?\d+ -?\d+", target.strip()):
            goal = [p // size + int(d) for p, d in zip(self.game.state()["pos"], target.split())]
        for _ in range(150):
            s = self.game.state()
            if self.unfinished(s):
                s = self.game.state()
            foes = self.foes.hostiles(s, 20)
            if foes and not self.guard.known(foes):
                if min(c["dist"] for c in foes) > 6:  # there is still time to leave
                    self.combat.turn_back_from(s, self.foes.hostiles(s), nearing)
                x, y = goal or (0, 0)
                self.combat.delayed(s, f"to the map tile {x - s['pos'][0] // size} {y - s['pos'][1] // size} from here" if goal else
                             f"to {target}", goal and tuple(goal))
                how = self.combat.fight()
                self.body.soothe()
                s = self.game.state()
                self.guard.leave_alone(self.foes.hostiles(s) if how == "alone" else ())
                bad = self.body.unfit(s) or self.body.sore_abroad(s)
                # hurt or in pain, one without a home is no better off where he stands: a door to shut lies further on
                if bad and (self.notes.base_tile() or "storm" in bad or "bleeding" in bad):
                    raise Stop(f"turning back, {bad}: {self.foes.describe(s, [])}")
                if self.combat.leaving(s) and not self.away(s) and not self.homeward(goal):  # he ran on past the one he had just blinded
                    raise Stop("staying in: what he just got away from is at the house")
                if not self.outwalked(s):
                    self.body.rest(20, 4, False)  # the noise brings more of them, and they should find us with breath
                s = self.game.state()
            ahead = self.foes.hostiles(s)
            self.combat.turn_back_from(s, ahead, nearing)
            if self.people.meet(s):
                continue
            if goal:
                target = " ".join(str(g - p // size) for g, p in zip(goal, self.game.state()["pos"]))
                if target == "0 0":
                    self.people.regroup(along)
                    self.game.say("arrived")
                    return
                if self.wide and len(asides) < 12 and (to := self.aside(self.game.state(), goal, asides)):
                    asides.append(to)
                    self.game.do(f"goto @{to[0]},{to[1]}")
                    continue
            if target.startswith("@"):  # one tile, maybe rooms away: look again at each edge of sight
                before = self.game.state()["pos"]
                r = self.game.do("goto " + target)
                pos = self.game.state()["pos"]
                if max(abs(pos[i] - before[i]) for i in (0, 1)) > 30:  # as far as he can see in one go: too far to look round only at the end
                    self.people.regroup(along)
                    pos = self.game.state()["pos"]
                if pos[:2] == [int(n) for n in target[1:].split(",")]:
                    self.game.say(f"arrived: {target}")
                    return
                if pos == before:
                    x, y = [int(n) // size - p // size for n, p in zip(target[1:].split(","), pos)]
                    if (x or y) and not far:  # from inside a house: leave the way the map knows
                        far = True
                        if self.travel(f"{x} {y}", self.game.state())["ok"] and self.game.state()["pos"] != before:
                            continue
                    if (x or y) and self.wire(s, [pos[0] // size + x, pos[1] // size + y]) and self.by_gap(f"{x} {y}", gaps):
                        continue
                    raise Stop(f"cannot get to {target}: {r.get('error') or r.get('stopped') or 'no step nearer'}")
                continue
            before = self.game.state()["pos"]
            leg = self.past_fences(goal) if goal else None
            r = self.travel(leg or target, s)
            nearing = "a hostile is now" in r.get("stopped", "")
            now = self.game.state()
            if r["ok"] and stuck < 3 and (now["pos"] == before or "in the way" in " ".join(r.get("messages", []))) and \
                    not self.foes.hostiles(now, 6):
                self.combat.clear_way(now)
            stuck = stuck + 1 if now["pos"] == before else 0  # to change places with a companion is not yet a step nearer
            if goal and stuck > 1 and "cannot reach" in " ".join(r.get("messages", [])) and self.by_gap(leg or target, gaps):
                stuck = 0
                continue
            if goal and stuck > 1 and "cannot reach" in " ".join(r.get("messages", [])) and self.fenced(leg or target):
                stuck = 0
                self.over_wire(now, goal, target)
                continue
            if stuck > 2:
                if goal and self.round_to(goal, sides):  # a fence or wall on this side: in from the next map tile
                    stuck = 0
                    continue
                why = f"no step nearer to {target}: {r.get('stopped') or r.get('error')}"
                if goal and self.blocked(why, now, goal):
                    stuck = 0
                    continue
                raise Stop(why)
            if not r["ok"]:
                if "you are there" in r["error"]:
                    return
                if goal and "'anyway'" in r["error"] and self.wire(now, goal) and (
                        self.by_gap(leg or target, gaps) or self.blocked(r["error"], now, goal)):
                    stuck = 0
                    continue
                raise Stop(r["error"])
            if "stopped" not in r and leg in (None, target):
                self.people.regroup(along)
                self.game.say(f"arrived: {r.get('note', target)}")
                return
        raise Stop("too many interruptions on the way")

    def aside(self, s, goal, been=(), clear=12):
        """The next tile [x, y] of a wide circle around the enemies in sight, on the way to the map tile @p goal; None if the
        straight way there leads past none of them, or nothing in sight leads around. The marks on the map are 24 tiles
        wide: with one beside him on every side they only say that there is no way, and the walk went straight on."""
        (px, py, _z), (rx, ry), rows = s["pos"], s["map_radius"], s["map"]
        foes = [(c["dx"], c["dy"]) for c in self.foes.hostiles(s, 30)]
        end = goal[0] * 24 + 12 - px, goal[1] * 24 + 12 - py

        def gap(to, start=(0, 0)):  # how near the straight way from start to there comes to one of them
            (ax, ay), (bx, by) = start, (to[0] - start[0], to[1] - start[1])
            much = bx * bx + by * by or 1
            along = [(f, min(1, max(0, ((f[0] - ax) * bx + (f[1] - ay) * by) / much))) for f in foes]
            return min(math.hypot(f[0] - ax - t * bx, f[1] - ay - t * by) for f, t in along)
        if not foes or gap(end) >= clear:
            return None
        now, found = min(math.hypot(*f) for f in foes), []
        for y in range(-ry + 1, ry):
            for x in range(-rx + 1, rx):
                if rows[y + ry][x + rx] not in ".`'\"," or math.hypot(x, y) < 6 or \
                        any(max(abs(px + x - a), abs(py + y - b)) < 5 for a, b in been):
                    continue
                if gap((x, y)) >= min(clear, now - 1):  # never nearer than he is
                    found.append((math.hypot(end[0] - x, end[1] - y) + 4 * max(0, clear - gap(end, (x, y))), x, y))
        return [px + min(found)[1], py + min(found)[2]] if found else None

    def by_gap(self, target, tried):
        """Walk tile by tile into the next map tile toward @p target, from here and from further along on both sides: the long way
        knows a field with a fence around it as shut, the short one finds the stretch of it that lies on the ground, but looks
        some forty steps ahead only. False if that leads nowhere, or was @p tried enough."""
        was = self.game.state()["pos"]
        here, way = [p // 24 for p in was[:2]], self.route(target)
        if len(way) < 2 or not any(way[1]) or tried.count(step := (*here, *way[1])) > 2:
            return False
        tried.append(step)
        over = 0 if way[1][0] else 1  # the axis that leads across the fence; the other one leads along it
        edge = (here[over] + 1) * 24 + 2 if way[1][over] > 0 else here[over] * 24 - 3

        def walk(x, y):
            """To the open ground nearest to that tile. Whether an enemy came up."""
            s = self.game.state()
            (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]
            ground = [(math.hypot(px + i - rx - x, py + j - ry - y), px + i - rx, py + j - ry)
                      for j, row in enumerate(s["map"]) for i, ch in enumerate(row) if ch in ".`"]
            if ground and min(ground)[0] < 4:
                return "hostile" in self.game.do(f"goto @{min(ground)[1]},{min(ground)[2]}").get("stopped", "")
            return False
        for along in (0, 12, 24, 12, 0, -12, -24):
            spot = [was[0], was[1]]
            spot[1 - over] += along
            met = along and walk(*spot)
            spot[over] = edge
            met = met or walk(*spot)
            now = self.game.state()["pos"]
            if met or now[over] // 24 == here[over] + way[1][over]:
                self.game.say(f"a way through on foot, now at {now}")
                return True
        return False

    def route(self, target):
        """The map tiles of the game's way to @p target, counted from here. Straight on if none is clear of the marks: Aug 28, with
        the pond next to him, no fence was noted for want of a way, and he walked up and down before the wire until he gave up."""
        way = self.game.do("route " + target).get("route") or []
        if not way and re.fullmatch(r"-?\d+ -?\d+", target):
            way = [[0, 0], [max(-1, min(1, int(d))) for d in target.split()]]
        return way

    def fenced(self, target):
        """Note that the next map tile toward @p target cannot be walked into from this one; False if that is known."""
        s = self.game.state()
        x, y = (p // 24 for p in s["pos"][:2])
        way = self.route(target)
        if len(way) < 2 or not any(way[1]):
            return False
        self.barred = x + way[1][0], y + way[1][1]
        edge, now = sorted([[x, y], [x + way[1][0], y + way[1][1]]]), self.sky.hours(s)
        known = self.notes.trips.setdefault("fences", {"edges": [], "areas": {}})
        if any(e[:2] == edge and now - e[2] < 1 for e in known["edges"]):
            return False
        known["edges"] = [e for e in known["edges"] if e[:2] != edge and now - e[2] < 240] + [[*edge, round(now)]]
        places = self.game.do("overmap 15")["places"]
        name = next((n for n, dx, dy in places if [dx, dy] == way[1]), None)
        if name and name != "house" and sum(n == name for n, _dx, _dy in places) > 3:  # the fence goes all around it
            known["areas"][name] = round(now)
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        self.game.say(f"fenced off from the map tile {way[1][0]} {way[1][1]}" + (f", {name}" if name else "") + ": looking for a way round")
        return True

    def past_fences(self, goal):
        """The next map tile, as "DX DY", of a way to @p goal around the fences met before and around streets full of the dead;
        None if the game's own way is fine: it knows the marks on the map, but not that a town is a town."""
        s, known = self.game.state(), self.notes.trips.get("fences") or {"edges": [], "areas": {}}
        if s["pos"][2]:
            return None
        now, here = self.sky.hours(s), tuple(p // 24 for p in s["pos"][:2])
        shut = {(tuple(a), tuple(b)) for a, b, when in known["edges"] if now - when < 240}
        kept, goal = self.detour, tuple(goal)
        if kept[-1:] == [goal] and here in kept[:-1]:  # keep to it: asked anew on each map tile, the two ways can point at each other
            to = kept[kept.index(here) + 1]
            if tuple(sorted((here, to))) not in shut:
                return f"{to[0] - here[0]} {to[1] - here[1]}"
        self.detour = []
        seen = self.game.do("overmap 15")
        names = {(here[0] + dx, here[1] + dy): name for name, dx, dy in seen["places"]}
        fenced = {at for at, name in names.items() if name != "house" and now - known["areas"].get(name, -999) < 240}
        route = self.game.do(f"route {goal[0] - here[0]} {goal[1] - here[1]}").get("route") or []
        route = [(here[0] + dx, here[1] + dy) for dx, dy in route]
        fence = not route or any(tuple(sorted(leg)) in shut or (leg[0] in fenced) != (leg[1] in fenced) for leg in zip(route, route[1:]))
        rows, power, bad = seen["overmap"], self.notes.power(now), {}
        for (x, y), much in power.items():  # as far around as mark() does, which the game's own way keeps clear of too
            near = range(-2, 3) if much >= 12 else range(-1, 2)
            for i in near:
                for j in near:
                    bad[x + i, y + j] = bad.get((x + i, y + j), 0) + much
        wild = "field|forest|swamp|road|trail|pond|river|stream|lake|bank|cemetery"
        built = [at for at, name in names.items() if not re.search(wild, name)]

        def town(at):  # streets full of houses are full of zombies, seen before or not; a swamp of giant insects that outfly everyone
            return "swamp" in names.get(at, "") or sum(max(abs(at[0] - x), abs(at[1] - y)) < 3 for x, y in built) > 3

        # by night most of them see three metres, by day forty; each map tile more in the dark is one more chance to walk into some
        step, met, streets = (2, 8, 3) if self.sky.dark(s) else (1, 30, 6)

        def price(to):
            return step + (met if bad.get(to, 0) >= 5 else 0) + streets * town(to) + 15 * (to in fenced and to != tuple(goal))
        usual = sum(price(at) for at in route if at != here)
        # the game's own way keeps clear of every mark at any price: 22 map tiles through the unknown for 5, with the door in reach
        astray = len(route) - 1 > 1.5 * max(abs(goal[0] - here[0]), abs(goal[1] - here[1])) + 3
        if not fence and not astray and usual < len(route) + 12:  # clear of them, but for a street or two
            return None
        far, queue = {here: 0}, [(0, here, [])]
        while queue:
            cost, at, way = heapq.heappop(queue)
            if at == tuple(goal):
                if cost > 3 * (abs(goal[0] - here[0]) + abs(goal[1] - here[1])) + 90:
                    return None
                if not fence and cost > (1 if astray else .6) * usual:  # no better
                    return None
                self.detour = [here, *way]
                return f"{way[0][0] - here[0]} {way[0][1] - here[1]}" if way else None
            if cost > far[at]:
                continue
            for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                to = at[0] + i, at[1] + j
                x, y = to[0] - here[0] + 15, to[1] - here[1] + 15
                if not (0 <= y < len(rows) and 0 <= x < len(rows[y])) or rows[y][x] == " " or tuple(sorted((at, to))) in shut:
                    continue
                if names.get(to) in ("river", "lake") and to != tuple(goal):  # deep from side to side, unlike their banks and shores
                    continue
                more = cost + price(to)
                if more < far.get(to, 1e9):
                    far[to] = more
                    heapq.heappush(queue, (more, to, way + [to]))
        return None

    @skill("car TILE")
    def car(self, tile):
        """Walk up to a vehicle and say what it lacks to drive."""
        if self.game.state()["pos"][2]:  # down in a cellar it is never in sight
            self.go(tile)
        for _ in range(12):
            foes = self.foes.hostiles(self.game.state(), 20)
            if foes:
                self.combat.fight()
            r = self.game.do(f"goto {tile} 1")
            v = self.game.do(f"car {tile}")
            if v["ok"]:
                break
            if not r["ok"]:
                raise Stop(f"cannot get to {tile}: {r['error']}")
        else:
            raise Stop(f"cannot get to {tile}")
        lacks = [what for what, bad in (("engine", not v["engines"]), ("wheels", not v["enough_wheels"]),
                                        ("controls", not v["controls"]), ("fuel", not v["fuel"])) if bad]
        self.game.say(f"{v['vehicle']} {tile}: " + (f"lacks {', '.join(lacks)}" if lacks else "MAY DRIVE") +
                 f"; engines {v['engines']}, fuel {v['fuel']}, {v['wheels']} wheels, {v['safe_speed']} mph, "
                 f"{'locked, ' if v['locked'] else ''}controls at {v['controls']}, broken: {', '.join(sorted(set(v['broken'])))}")
        if not lacks:
            self.driving.remember(v["controls"][0])
        return v

    def grab(self, names, to=None):
        """From here on these things, underfoot now, follow each step. @p to is where they belong, if they have to get there."""
        r = self.game.ask("haul " + names)
        if r.get("ok"):
            self.dragged = (names, to)
        return r

    def let_go(self, there=True):
        """@p there: what was dragged is where it should be, or may as well lie here. Else it is fetched later."""
        if self.dragged:
            (names, to), self.dragged = self.dragged, None
            self.game.ask("haul")
            if to and not there:
                self.loose.note(LOAD, [names], to=to)

    @contextmanager
    def hands_free(self):
        """Lay down what is dragged along, for a fight; whoever comes back to that tile takes hold of it again."""
        load, at = self.dragged, self.game.ask("state")["pos"]
        self.let_go()
        try:
            yield
        finally:
            if load:
                if self.game.ask("state")["pos"] == at:
                    self.grab(*load)
                elif load[1]:
                    self.loose.note(LOAD, [load[0]], at=at, to=load[1])

    def unwound(self):
        self.let_go(there=False)

    @skill("haul TILE TILE NAMES...")
    def haul(self, start, end, names):
        """Drag things that fit no bag along the floor from one tile to another, both @x,y."""
        goal = [int(n) for n in end.lstrip("@").split(",")]
        if not self.work.undisturbed(f"goto {start}"):
            raise Stop(f"cannot get to {start}")
        r = self.grab(names, end)
        if not r["ok"]:
            raise Stop(r["error"])
        self.work.undisturbed(f"goto {end}")
        there = self.game.state()["pos"][:2] == goal
        self.let_go(there)
        self.game.say(f"{'hauled' if there else 'did not get there with'} {names}")

    def pry(self, at):
        """Lever a locked door or a window open. True when it stands open."""
        tool = next((n for n in ("Halligan bar", "crowbar") if n in str(self.game.ask("inv")["inventory"]) + self.game.state()["wielding"]), None)
        if not tool or not self.game.do(f"goto @{at[0]},{at[1]} 1")["ok"]:
            return False

        def there():
            look = self.game.do("look 3")
            return next((f["name"] for f in look["features"] if (look["center"][0] + f["dx"], look["center"][1] + f["dy"]) == at), "")

        what = there()
        for _ in range(6):
            x, y, _z = self.game.state()["pos"]
            if (at[0] - x, at[1] - y) not in self.combat.STEPS or self.foes.hostiles(self.game.state(), 12):
                return False
            before = len(self.game.messages)
            r = self.game.ask(f"use {tool}")
            if any("Pry where" in line for w in r.get("windows", []) for line in w["lines"]):
                self.work.activity("act " + self.combat.STEPS[at[0] - x, at[1] - y])
            elif not r["ok"]:
                return False
            if (now := there()) != what or any("pry open" in m for m in self.game.messages[before:]):
                self.game.say(f"pried open: {what} @{at[0]},{at[1]}, now {now or 'gone'}")
                return True
        self.game.say(f"does not give: {what} @{at[0]},{at[1]}")
        return False

    def round_to(self, goal, sides):
        """Step to another map tile beside @p goal, one not yet in @p sides; False if none is left or it is not near."""
        size, s = 24, self.game.state()
        x, y = (p // size for p in s["pos"][:2])
        if max(abs(goal[0] - x), abs(goal[1] - y)) != 1 or self.foes.hostiles(s, 20):
            return False
        sides.add((x, y))
        near = [(goal[0] + i, goal[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
        for nx, ny in sorted(near, key=lambda n: abs(n[0] - x) + abs(n[1] - y)):
            if (nx, ny) in sides or max(abs(nx - x), abs(ny - y)) != 1:
                continue
            sides.add((nx, ny))
            self.travel(f"{nx - x} {ny - y}", self.game.state())
            if [p // size for p in self.game.state()["pos"][:2]] == [nx, ny]:
                self.game.say("no way in on that side: round to the next one")
                return True
        return False

    def blocked(self, why, s, goal):
        """Nothing leads on to the map tile @p goal: whoever watches knows a way, or not. True to try again."""
        if (link := self.link(s, goal)) and self.climb_over(*link):
            return True
        over = self.wire(s, goal)
        answer = self.mind.handback("way", why, {"go": "try again, after a step by hand", "home": "give it up, home"} | (
            {"over": "step over the barbed wire there: " + self.WIRE} if over else {}), self.foes.describe(s, self.foes.hostiles(s, 20)), "home")[0]
        return answer == "go" or answer == "over" and self.step_over(*over)

    def straight_on(self, s, goal):
        """Over open ground as far toward the map tile @p goal as can be seen from here, along the longer side."""
        (rx, ry), (px, py, _z), rows = s["map_radius"], s["pos"], s["map"]
        dx, dy = goal[0] - px // 24, goal[1] - py // 24
        dx, dy = (0, (dy > 0) - (dy < 0)) if abs(dy) > abs(dx) else ((dx > 0) - (dx < 0), 0)
        for far in range(ry if dy else rx, 0, -1):  # two steps, too: in the dark the wire shows from beside it only
            if rows[ry + far * dy][rx + far * dx] in ".`" and self.game.do(f"goto {far * dx} {far * dy}")["ok"] and self.game.state()["pos"] != s["pos"]:
                return

    def over_wire(self, s, goal, target, rule="round"):
        """Step over the wire toward the map tile @p goal, if there is some and that is wanted. Whether he is across."""
        if (link := self.link(s, goal)) and self.climb_over(*link):  # costs seconds and no blood
            return True
        if (over := self.wire(s, goal)) and self.climbs is None:  # thought over once, for every fence on the way
            self.climbs = self.notes.trips.get("climbs") and self.body.worst_hp(s) >= 3 or self.mind.handback("fence", f"barbed wire is in the way to {target}", {
                "over": "step over it, here and wherever it is in the way: " + self.WIRE,
                "round": "look for a way around, which can take long and may not be there"},
                self.foes.describe(s, self.foes.hostiles(s, 20)), rule)[0] == "over"
            self.notes.trips["climbs"] = self.climbs or self.notes.trips.get("climbs", False)  # and on later trips, while he is well
        return bool(over and self.climbs and self.step_over(*over))

    def out_of_field(self, s, goal, target):
        """Over the fence he goes to and fro behind: the one that barred the way last, which can lie on the far side from
        the map tile @p goal, or else one toward it. Whether he is across."""
        here = [p // 24 for p in s["pos"][:2]]
        if self.barred and max(abs(a - b) for a, b in zip(self.barred, here)) == 1 and (self.wire(s, self.barred) or self.link(s, self.barred)):
            goal = self.barred
        elif not self.wire(s, goal) and not self.link(s, goal):
            self.straight_on(s, goal)
            s = self.game.state()
        return self.over_wire(s, goal, target, "over")

    def links(self):
        """The tiles of chain link fence in sight, as offsets: no step leads over them, but hands do."""
        return {(f["dx"], f["dy"]) for f in self.game.ask("look 25 " + self.LINKS).get("features", []) if f["name"] == self.LINKS}

    def climb_over(self, at, way):
        """Over the chain link fence beside the tile @p at: some five seconds up, one step down. Whether he is across."""
        if self.game.state()["pos"][:2] != at and not self.game.do(f"goto @{at[0]},{at[1]}")["ok"] or self.game.state()["pos"][:2] != at:
            return False
        for _ in range(4):  # hands slip, the more so when out of breath
            r = self.game.ask("act examine")
            for answer in ("act " + way, "act YES", "act YES"):  # the second one puts away what takes both hands
                if r.get("category") is None and answer == "act YES":
                    break
                r = self.game.ask(answer)
            if self.game.state()["pos"][:2] != at:
                self.game.do("act " + way)
                self.game.say(f"climbed over the fence, now at {self.game.state()['pos']}")
                return True
            if self.foes.hostiles(self.game.state(), 1):
                break
        return False

    def fence_out(self, s, foes):
        """(steps, where to stand, which way) for the nearest chain link fence that all of @p foes stay behind, if there is
        time to climb it before the first of them is there."""
        if any(self.body.bars(v) < 2 for k, v in s["hp"].items() if "arm" in k) or self.body.bars(s["stamina"]) < 1 or not (links := self.links()):
            return None
        (rx, ry), (px, py, _z), found = s["map_radius"], s["pos"], []
        steps = self.house.spread(s, [(0, 0)])
        for x, y in links:
            for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                n, (bx, by) = steps.get((x - dx, y - dy), 99), (x + dx, y + dy)
                if n > 10 or (x + dy, y + dx) not in links or (x - dy, y - dx) not in links or abs(bx) > rx or abs(by) > ry or \
                        s["map"][by + ry][bx + rx] not in ".`'," or any((c["dx"] - x) * dx + (c["dy"] - y) * dy >= 0 for c in foes):
                    continue
                if min(max(abs(x - dx - c["dx"]), abs(y - dy - c["dy"])) - 1 - (n + 6) * self.foes.pace(c) for c in foes) > 0:
                    found.append((n, [px + x - dx, py + y - dy], self.combat.STEPS[dx, dy]))
        return min(found) if found else None

    def wire(self, s, goal):
        """The nearest place to step over a fence of wire toward the map tile @p goal: where to stand, and which way."""
        return self.across(s, goal, {(x - s["map_radius"][0], y - s["map_radius"][1]) for y, row in enumerate(s["map"])
                                     for x, ch in enumerate(row) if ch == "^"})

    def link(self, s, goal):
        """The same for a chain link fence, which is climbed without harm."""
        return self.across(s, goal, self.links())

    @staticmethod
    def across(s, goal, line):
        """Where to stand, and which way, to get over the nearest part of @p line toward the map tile @p goal: a part
        ahead of him, for one behind him is stepped over from a side he is not on."""
        (rx, ry), (px, py, _z), rows, ground = s["map_radius"], s["pos"], s["map"], ".`',\""
        found = []
        for dx, dy, way in ((0, goal[1] - py // 24, "UP" if goal[1] < py // 24 else "DOWN"),
                            (goal[0] - px // 24, 0, "LEFT" if goal[0] < px // 24 else "RIGHT")):
            dx, dy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
            for x, y in line if dx or dy else ():
                if x * dx + y * dy > 0 and abs(x) < rx and abs(y) < ry and rows[y - dy + ry][x - dx + rx] in ground + "@" and \
                        rows[y + dy + ry][x + dx + rx] in ground and {(x + dy, y + dx), (x - dy, y - dx)} <= line:  # across the way
                    found.append((max(abs(x - dx), abs(y - dy)), [px + x - dx, py + y - dy], way))
        return min(found)[1:] if found else None

    def step_over(self, at, way):
        """Over the wire beside the tile @p at. False if it is something else, or he did not get there."""
        if self.game.state()["pos"][:2] != at and not self.game.do(f"goto @{at[0]},{at[1]}")["ok"] or self.game.state()["pos"][:2] != at:
            return False
        r = self.game.ask("act " + way)
        if r.get("category") == "YESNO":
            fence = re.search(r"Really step into (?:\w+ ){0,3}fence", " ".join(re.findall(r"\w+", self.game.question(r))))
            self.game.ask("act YES" if fence else "act NO")
            if not fence:
                return False
        self.game.do("act " + way)
        now = self.game.state()
        self.game.say(f"over the fence, now at {now['pos']}: " + "; ".join(n for n in r.get("messages", []) + now.get("messages", []) if "cut" in n))
        return now["pos"][:2] != at

    def travel(self, target, s, must=False):
        """Around the places marked as dangerous if there is a way; what is there sees little by night."""
        while s["pos"][2] < 0:  # no way leads anywhere from a basement
            along = self.people.party(s)
            self.climb(s, 0)
            self.people.up_the_stairs(along)
            s = self.game.state()
        s = self.out_of_storm(s)
        self.people.welcome(s)  # who was lost further back and is here again is waited for like anybody
        r = self.game.do("travel " + target)
        if not r["ok"] and "'anyway'" in r["error"] and (must or self.water.desperate or self.errands.chosen or self.sky.dark(s)):
            r = self.game.do(f"travel {target} anyway")
        if "deep water" in r.get("stopped", ""):  # it draws a straight line even across a pond
            self.ashore(s)
            if re.fullmatch(r"-?\d+ -?\d+", target):  # counted from where it began, and he has come some way since
                now = self.game.state()["pos"]
                target = " ".join(str(p // 24 + int(d) - n // 24) for p, d, n in zip(s["pos"], target.split(), now))
                if target == "0 0":
                    return {"ok": True, "note": "at the water there"}
            r = self.game.do("travel " + target)
        self.people.fell_behind(r)
        return r

    def out_of_storm(self, s):
        """Wait under the roof until a portal storm is over: it puts its things beside whoever is in the open. At home the trip is off."""
        for n in range(6):
            if s.get("outside") or not self.places.storm(s) or self.foes.hostiles(s, 20) or re.search("parched|dehydr", s["thirst"], re.I):
                break
            if not self.away(s):
                self.notes.trips["storm"] = self.sky.hours(s)
                raise Stop("a portal storm outside, seen from the door: not now")
            if not n:
                self.game.say(f"{s['weather']}: waiting in the {s.get('place') or 'building'} until it is over")
            if not self.work.wait(30):
                break
            s = self.game.state()
        return s

    def ashore(self, s):
        """Out of the water by the shallow tiles, to the nearest land."""
        rx, ry = s["map_radius"]
        land = sorted((max(abs(x - rx), abs(y - ry)), x - rx, y - ry) for y, line in enumerate(s["map"])
                      for x, ch in enumerate(line) if ch in ".`'," and all(
                          c in ".`'," for row in s["map"][max(0, y - 1):y + 2] for c in row[max(0, x - 1):x + 2]))
        return any(self.game.do(f"goto {x} {y}")["ok"] for _far, x, y in land[:8])

    def note_stairs(self, s):
        """Remember the stairs on the map in @p s: {tile: 1 up, -1 down}."""
        known, (rx, ry), (px, py, pz) = self.notes.trips.setdefault("stairs", {}), s["map_radius"], s["pos"]
        for j, row in enumerate(s["map"]):
            for i, c in enumerate(row):
                if c in "<>":
                    known[f"{px + i - rx},{py + j - ry},{pz}"] = 1 if c == "<" else -1
        return known

    def climb(self, s, z):
        """One floor toward @p z, by the nearest stairs seen so far."""
        px, py, pz = s["pos"]
        way = 1 if z > pz else -1
        found = []
        for at, up in self.note_stairs(s).items():
            x, y, level = map(int, at.split(","))
            if level == pz and up == way:
                found.append((max(abs(x - px), abs(y - py)), x, y))
        why = ""
        for _far, x, y in sorted(found)[:4]:
            if self.game.state()["pos"][:2] != [x, y] and not (r := self.game.do(f"goto @{x},{y}"))["ok"]:
                why = why or self.refuge.refused or r.get("error", "")
                continue
            self.game.do("act " + ("LEVEL_UP" if way > 0 else "LEVEL_DOWN"))
            now = self.game.state()
            if now["pos"][2] != pz:
                self.note_stairs(now)
                self.notes.trips_file.write_text(json.dumps(self.notes.trips))
                return
        side = "up" if way > 0 else "down"
        raise Stop(f"did not get to the stairs {side}: {why}" if why else f"that is on another floor, and no stairs {side} are known here")

    def to_floor(self, tile):
        """In the house, but upstairs or downstairs of @p tile: take the stairs. Whether he is on its floor now."""
        for _ in range(4):
            s = self.game.state()
            if not tile or tile[2] == s["pos"][2]:
                return True
            if max(abs(tile[i] - s["pos"][i]) for i in (0, 1)) > 25:
                return False
            self.climb(s, tile[2])
        return False

    def walk_to(self, pos, beside=0):
        """To a tile by its absolute position, however far, or to within @p beside tiles of it: nobody stands on a tank."""
        with self.guard.on_the_way():
            self.tile_by_tile(pos, beside)

    FADES = re.compile(r"\((.+) at @-?\d+,-?\d+ lies in the way, and fades by itself")
    FADING = 40  # minutes: the blood of one acidic dog lay in the door of the den for fourteen

    def tile_by_tile(self, pos, beside=0):
        x, y, z = pos
        smoke, puddle, been = 0, 0, {}
        for _ in range(60 + self.FADING):
            s = self.game.state()
            if self.unfinished(s):
                s = self.game.state()
            px, py, pz = s["pos"]
            if pz == z and max(abs(x - px), abs(y - py)) <= beside:
                return
            been[px, py] = been.get((px, py), 0) + 1
            if been[px, py] > 20:  # waiting for smoke to clear takes eight of them, a fight or two some more
                raise Stop("no way there from here that was found")
            if been[px, py] in (2, 4) and pz == 0:  # to and fro inside a fence: up to it, straight on, and over
                if self.out_of_field(s, (x // 24, y // 24), f"@{x},{y}"):
                    continue
                s = self.game.state()
            if self.foes.hostiles(s, 15):
                self.combat.delayed(s, f"to @{x},{y}" + (" (home)" if [x, y, z] == list(self.notes.base_tile() or ()) else ""))
                self.house.closed = None
                if self.combat.fight() != "alone":
                    if self.house.shut_off(self.game.state(), x, y):
                        raise Interrupted("got away behind a door, and where he was going lies on its other side")
                    continue
            # the road leads straight up to one seen ahead: around it while it is far off
            if pz == z == 0 and max(abs(x - px), abs(y - py)) > 20 and self.foes.hostiles(s, self.AHEAD) and self.steps_home(s, pos):
                continue
            if pz != z and (pz < 0 or max(abs(x - px), abs(y - py)) <= 24):
                self.climb(s, z)
                continue
            far = (x // 24 - px // 24, y // 24 - py // 24)
            r = None
            if max(abs(x - px), abs(y - py)) <= 55 and pz == z:
                r = self.game.do(f"goto @{x},{y}" + (f" {beside}" if beside else ""))
                if "may not go there" in r.get("error", ""):  # by what he is at, and that does not change while he waits
                    raise Stop("no way there: " + r["error"])
                if (fading := self.FADES.search(r.get("error", ""))) and puddle < self.FADING and not self.away(s):
                    if not puddle:
                        self.game.say(f"waits for the {fading[1]} on the only way to be gone")
                    puddle += 1
                    been[px, py] -= 1
                    self.game.do("act pause 60")
                    continue
                if not r["ok"] and self.refuge.refused:  # no smoke, and no other way either: waiting here clears nothing
                    raise Fenced(self.refuge.refused)
            if (not r or not r["ok"]) and far != (0, 0):
                leg = self.past_fences((x // 24, y // 24)) or f"{far[0]} {far[1]}"
                r = self.travel(leg, s, True)
                if "cannot reach" in " ".join(r.get("messages", [])) and self.game.state()["pos"] == s["pos"] and self.fenced(leg):
                    continue
            if (not r or not r["ok"]) and max(abs(x - px), abs(y - py)) <= 55 and pz == z:
                # smoke of the own oven lies on the tile: beside it will do, or a few minutes until it is gone
                r = self.game.do(f"goto @{x},{y} 1")
                if r["ok"] and self.game.state()["pos"] != s["pos"]:
                    continue
                if smoke < 8 and not self.away(s):  # out there it is a shelf or a wall, and no waiting clears it
                    smoke += 1
                    self.game.do("act pause 60")
                    continue
                if r["ok"]:
                    return
            if not r or not r["ok"]:
                raise Stop("no way there: " + (r["error"] if r else "?"))
            if "deep water" in r.get("stopped", ""):
                self.ashore(s)
            if (now := self.game.state())["pos"] == s["pos"]:
                self.combat.clear_way(now)
        raise Stop("could not get there")

    def walk_rooms(self):
        """Look into the rooms of the house for wooden furniture, once in six hours; whether some is known now."""
        home, now = self.notes.base_tile(), self.sky.hours(self.game.state())
        if not home or self.refuge.kept_in(self.game.state()) or 0 <= now - self.notes.trips.get("rooms", -99) < 6 or self.body.bars(self.game.state()["stamina"]) < 3 or self.foes.hostiles(self.game.state(), 20):
            return False
        self.notes.trips["rooms"] = now
        tiles = [(x, y) for x, y, z in (map(int, k.split(",")) for k in self.notes.seen)
                 if z == home[2] and max(abs(x - home[0]), abs(y - home[1])) <= 9]
        been = [tuple(home[:2])]
        while tiles and len(been) < 6 and not self.notes.wooden(home[2]):
            far = lambda t: min(max(abs(t[0] - a), abs(t[1] - b)) for a, b in been)
            goal = min((t for t in tiles if far(t) >= 6), default=None, key=lambda t: max(abs(t[0] - home[0]), abs(t[1] - home[1])))
            if not goal:
                break
            been.append(goal)
            self.work.undisturbed(f"goto @{goal[0]},{goal[1]} 1")
            if self.game.state()["outside"]:  # this is no room
                self.notes.at_base()
                continue
            self.notes.note_items(self.game.do("look 10"))
        self.notes.keep_notes()
        self.notes.at_base()
        return bool(self.notes.wooden(home[2]))

    def way_into(self, x, y):
        """What he saw through a window has no known way to it: walk round, open or lever what is shut."""
        tried, ring = set(), [(x + a, y + b) for a, b in ((0, 9), (9, 0), (-9, 0), (0, -9))]
        for _ in range(12):
            s = self.game.state()
            if self.foes.hostiles(s, 15):
                self.combat.fight()
            if self.game.do(f"goto @{x},{y} 1")["ok"]:
                return True
            look = self.game.do("look 24")
            cx, cy = look["center"][:2]
            shut = {(cx + f["dx"], cy + f["dy"]): f["name"] for f in look["features"] if not f.get("dz") and
                    (self.WAY_IN.search(f["name"]) or re.search(r"\bdoor", f["name"]) and "open" not in f["name"])}
            # doors before windows, and the near ones first
            ways = sorted((("window" in n) * 4 + max(abs(a - x), abs(b - y)), (a, b), n) for (a, b), n in shut.items()
                          if (a, b) not in tried and max(abs(a - x), abs(b - y)) <= 12)
            if ways:
                _far, at, name = ways[0]
                tried.add(at)
                self.game.say(f"no known way to @{x},{y}: trying the {name} @{at[0]},{at[1]}")
                if not ("locked" not in name and "door" in name and self.game.do(f"goto @{at[0]},{at[1]}")["ok"]):
                    self.pry(at)
            elif ring:
                at = min(ring, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                ring.remove(at)
                self.game.do(f"goto @{at[0]},{at[1]} 3")
            else:
                break
        return False

    @skill("pry TILE")
    def pry_skill(self, tile):
        """Lever a locked door or a window open."""
        self.pry(tuple(int(n) for n in tile.lstrip("@").split(",")))

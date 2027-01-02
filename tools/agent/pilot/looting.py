"""Searching places and bringing home what is worth it."""
import json
import re
from contextlib import nullcontext

from .part import Died, Part, Stop
from .skills import skill
from .tables import BAG, BEARER, CHEAP, CONTAINER, FOOD, PRECIOUS, RUBBISH, WORTH, edible, first_match, plain_name


class Looting(Part):
    """Searching places and bringing home what is worth it."""

    EATABLE = re.compile("|".join(map(re.escape, FOOD)) + r"|tortilla|potato|flour|\bclam|rice\b|pasta|macaroni|spaghetti", re.I)

    def start(self):
        self.flashed = None

    def worth(self, name):
        """What a thing is worth carrying; a wrapper or a dirty box is judged by what is in it."""
        if " > " in name and "corpse" not in name and re.search(RUBBISH, name.split(" > ")[0], re.I):
            name = name.split(" > ", 1)[1]
        value = first_match(WORTH, name, None)
        return (6 if edible(name) else 0) if value is None else value

    @staticmethod
    def precious(name):
        """Whether it is one of the things no survivor leaves behind; the last name counts, a corpse is not the gun on it."""
        names = re.sub(r"\[[^\]]* L\]", "", name).split(" > ")  # 31.45 L is no calibre
        return any(PRECIOUS.search(n) and not CHEAP.search(n) for n in names if not n.lower().startswith("corpse"))

    def treasures(self):
        """The precious things that were seen and not taken, by map tile: {(x, y, z): [(at, [names])]}. What lies at home is ours."""
        store, found = self.notes.store_tile() or self.notes.base_tile(), {}
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            fine = [self.foes.short(re.sub(r"^\d+ x ", "", n)) for n in names if self.precious(n)]
            if fine and not (store and max(abs(store[0] - x), abs(store[1] - y)) <= 14) and \
                    f"{x // 24},{y // 24}" not in self.notes.trips.get("owned", {}):
                found.setdefault((x // 24, y // 24, z), []).append((at, fine))
        return found

    def left_behind(self, why=""):
        """Say aloud what good things had to stay: an M4 and a Desert Eagle lay in the notes for a week and nobody was told."""
        x, y, _z = self.game.state()["pos"]
        told = self.notes.trips.setdefault("treasure_told", {})
        for (tx, ty, _), spots in self.treasures().items():
            fine = ", ".join(n for _at, names in spots for n in names)
            if max(abs(tx - x // 24), abs(ty - y // 24)) <= 2 and told.get(f"{tx},{ty}") != fine:
                told[f"{tx},{ty}"] = fine
                self.game.say(f"LEFT BEHIND @{spots[0][0]}: {fine}" + (f" ({why})" if why else "") + "; it is fetched at the next chance")

    def snatch(self, radius):
        """Take what is precious and nearer to us than any enemy is to it; while it is quiet lesser things are put down for it."""
        x, y, z = self.game.state()["pos"]
        spots = [(max(abs(ax - x), abs(ay - y)), ax, ay, [n for n in names if self.precious(n)]) for at, names in self.notes.seen.items()
                 for ax, ay, az in [map(int, at.split(","))] if az == z and f"{ax // 24},{ay // 24}" not in self.notes.trips.get("owned", {})]
        store = self.notes.store_tile()
        for far, ax, ay, fine in sorted(a for a in spots if a[3] and a[0] <= radius):
            s = self.game.state()
            if store and max(abs(store[0] - ax), abs(store[1] - ay)) <= 14 or any(
                    max(abs(s["pos"][0] + c["dx"] - ax), abs(s["pos"][1] + c["dy"] - ay)) <= far + 3 for c in self.foes.hostiles(s)):
                continue
            if far <= 1 or self.work.undisturbed(f"goto @{ax},{ay} 1"):
                names = [self.foes.short(re.sub(r"^\d+ x ", "", n)) for n in fine]
                r = self.pick_up(ax, ay, names) if self.foes.hostiles(s, 20) else self.inventory.take(ax, ay, names)
                if got := [m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m]:
                    self.game.say("not left behind: " + ", ".join(got))
                    self.notes.note_items(self.game.do("look 1"))

    def pick_up(self, x, y, names):
        """`take`, and what a player does when that fails: break the glass over it, or carry the rifle and bag the crowbar."""
        line = f"take @{x},{y} " + ", ".join(sorted(set(names)))
        r = self.game.do(line)
        if "cannot be reached" in r.get("error", "") and self.break_open(x, y):
            r = self.game.do(line)
        told = f"{r.get('error', '')} {r.get('note', '')}"
        if owner := re.search("belongs to (.+?):", told):
            self.notes.belongs_to(owner[1], x, y)
        if "fits in no bag" in told:
            long = [n for n in names if self.precious(n) and n.lower() in told.split("free your hands", 1)[1].lower()]
            if long and not self.foes.hostiles(self.game.state(), 20):
                self.gear.in_hand_instead(long[0])
        return r

    def break_open(self, x, y):
        """Smash the case that stands on the tile next to us; the noise is paid once, by day or night, for what lies in it."""
        px, py, _z = self.game.state()["pos"]
        if (x - px, y - py) not in self.combat.STEPS or self.foes.hostiles(self.game.state(), 20):
            return False
        case = next((f["name"] for f in self.game.do("look 2")["features"] if (f["dx"], f["dy"]) == (x - px, y - py)), "")
        if not re.search(r"\b(display case|glass|cabinet|vending|locker|safe)\b", case) or "broken" in case:
            return False
        for _ in range(6):
            self.game.ask("act smash")
            r = self.game.ask(f"act {self.combat.STEPS[x - px, y - py]}")
            if r.get("category") not in (None, "DEFAULTMODE"):
                self.game.ask("act QUIT")
            if not any(f["name"] == case and (f["dx"], f["dy"]) == (x - px, y - py) for f in self.game.do("look 2")["features"]):
                self.game.say(f"broke the {case} @{x},{y} for what lies in it")
                return True
        self.game.say(f"LEFT BEHIND @{x},{y}: the {case} does not break")
        return False

    def fetch_treasure(self, tile):
        """Go there for those things alone, and take them before anything else."""
        x, y, z = tile
        key = f"{x},{y}"
        tries = self.notes.trips.setdefault("treasure_tries", {})
        tries[key] = [tries.get(key, [0])[0] + 1, self.sky.hours(self.game.state())]
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        here = self.game.state()["pos"]
        with self.errands.meant():
            self.loot(f"{x - here[0] // 24} {y - here[1] // 24}")
        if tile not in self.treasures():
            tries.pop(key, None)

    def treasure_trips(self):
        """[(what it is, how to do it)], the richest first; given a rest after each try that failed."""
        now, out = self.sky.hours(self.game.state()), []
        floors = {0, self.game.state()["pos"][2]}  # asked in the cellar, he knew of none up there
        for tile, spots in self.treasures().items():
            n, when = self.notes.trips.get("treasure_tries", {}).get(f"{tile[0]},{tile[1]}", [0, -99])
            if tile[2] not in floors or now - when < 12 * n or not (facts := self.places.way_facts(*tile[:2])):
                continue
            names = [n for _at, names in spots for n in names]
            out.append((len(names), f"fetch the {', '.join(names[:6])} seen there: weapons and armor like that decide later fights"
                        + (f"; {n} tries failed" if n else "") + f"; {facts}", lambda tile=tile: self.fetch_treasure(tile)))
        return [a[1:] for a in sorted(out, key=lambda a: -a[0])]

    def glance(self, s, radius):
        """In a dark house a short flash of the light in every new corner, the rest from memory:
        a light that stays on is seen through the windows by the whole street."""
        at = tuple(s["pos"])
        far = not self.flashed or at[2] != self.flashed[2] or \
            max(abs(at[0] - self.flashed[0]), abs(at[1] - self.flashed[1])) >= 3
        if s["outside"] or not self.sky.dark(s, -0.5) or not far or self.foes.hostiles(s, 15):
            return self.game.do(f"look {radius}")
        self.flashed = at
        if self.gear.goggles(True):
            return self.game.do(f"look {radius}")
        self.gear.flashlight(True)
        try:
            return self.game.do(f"look {radius}")
        finally:
            self.gear.flashlight(False)

    def search(self, radius=20, text="", haul=False):
        self.flashed = None
        self.inventory.fresh()
        try:
            self.search_in(radius, text, haul)
            if haul:
                self.snatch(45)  # what was noticed next door, now that we are here and it is quiet
        finally:
            self.gear.flashlight(False)
            if not text:
                self.left_behind()

    def search_in(self, radius, text, haul):
        """Goals are weighed by worth over distance, from all that was noticed so far."""
        done, taken, doors, hidden, walked, bodies = set(), [], set(), set(), set(), set()
        start, inside, ring, shut, tried, missed, refused = None, False, None, set(), 0, [], set()
        bare = set() if text else self.gear.uncovered()
        if self.notes.base_file.exists():
            done.add(tuple(json.loads(self.notes.base_file.read_text())[:2]))
        abroad = self.walking.away(self.game.state())
        for _ in range(150):
            s = self.game.state()
            if self.foes.hostiles(s, 15):
                self.combat.fight()
                self.body.soothe()
                s = self.game.state()
                if bad := self.body.unfit(s):
                    self.snatch(radius)
                    raise Stop(f"leaving, {bad}: {self.foes.describe(s, [])}")
                if abroad and not self.walking.away(s):  # Aug 9: he ran home and went on searching there, through his own store
                    raise Stop("leaving this place: the way from them led home")
                if self.combat.fled:  # three times he went back to the window the crowd stood behind, and the third time it was broken
                    raise Stop(f"leaving this place to those he got away from: {self.combat.fled['who']}")
                self.snatch(8)
                self.combat.turn_back_from(s, self.foes.hostiles(s))
                self.body.rest(20, 4, False)  # the next one comes soon, and meets us with breath
                s = self.game.state()
            look = self.glance(s, radius)
            self.notes.note_items(look)
            cx, cy, z = look["center"]
            start = start or (cx, cy)
            inside = inside or not s["outside"]
            for f in look["features"]:
                at = (cx + f["dx"], cy + f["dy"])
                if f.get("dz"):
                    continue
                if self.walking.WAY_IN.search(f["name"]):
                    shut.add(at)
                if re.search(r"\bdoor", f["name"]) and "open" not in f["name"] and "locked" not in f["name"]:
                    doors.add(at)
                elif CONTAINER.search(f["name"]) and at not in bodies and f"{at[0]},{at[1]},{z}" not in self.notes.seen:
                    hidden.add(at)
            # rooms behind open doors, corners the light did not reach
            gaps = [(cx + g["dx"], cy + g["dy"]) for g in look.get("unexplored", [])]
            gaps = [g for g in gaps if (cx, cy) != g and
                    all(max(abs(g[0] - x), abs(g[1] - y)) > 1 for x, y in walked)]
            goals = [(4, at, None) for at in doors] + [(5, at, []) for at in hidden - bodies]
            goals += [(3, at, None) for at in gaps]
            for key, names in self.notes.seen.items():
                x, y, iz = map(int, key.split(","))
                if iz != z:
                    continue
                if (x, y) not in bodies and not text and any(map(BEARER.search, names)):
                    goals.append((7, (x, y), []))
                names = [re.sub(r"^\d+ x ", "", n) for n in names]
                wanted = [n for n in names if (text.lower() in n.lower() if text else self.inventory.wants((x, y), n))]
                if not text:
                    clothes = [n for n in names if self.gear.dresses(n, bare)]
                    wanted += [n for n in clothes if n not in wanted]
                if not text:  # first of all what is never walked past, from across the house
                    wanted += [n for n in names if self.precious(n) and n not in wanted and not self.inventory.was_put_down((x, y), n)]
                if wanted:
                    goals.append((sum(9 if text else self.inventory.worth(n) or 7 for n in wanted), (x, y), wanted))
            goals = [(value / (3 + max(abs(at[0] - cx), abs(at[1] - cy))), at, wanted)
                     for value, at, wanted in goals if at not in done and not self.combat.lurks_at(s, *at)
                     and max(abs(at[0] - start[0]), abs(at[1] - start[1])) <= radius]
            if not goals:
                if inside or text or tried >= 4:
                    break
                if ring is None:  # still outside: the door may be round the corner
                    x, y = start[0] // 24 * 24, start[1] // 24 * 24
                    ring = [(x + a, y + b) for a, b in ((1, 1), (12, 1), (22, 1), (22, 12), (22, 22), (12, 22), (1, 22), (1, 12))]
                if ring:
                    at = min(ring, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                    ring.remove(at)
                    self.game.do(f"goto @{at[0]},{at[1]} 2")
                    continue
                ways = [a for a in shut if a[0] // 24 == start[0] // 24 and a[1] // 24 == start[1] // 24]
                if not ways:
                    break
                tried += 1
                at = min(ways, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                shut.discard(at)
                if self.walking.pry(at):
                    self.game.do(f"goto @{at[0]},{at[1]}")
                continue
            _value, at, wanted = max(goals, key=lambda g: g[:2])
            done.add(at)
            if wanted is None:
                walked.add(at)
            key = f"{at[0]},{at[1]},{z}"
            if wanted is not None and max(abs(at[0] - cx), abs(at[1] - cy)) <= 1:
                r = {"ok": True}
            else:
                r = self.game.do(f"goto @{at[0]},{at[1]}" + (" 1" if wanted is not None else ""))
            if r["ok"] and "stopped" in r:
                self.game.retries[at] = self.game.retries.get(at, 0) + 1
                if self.game.retries[at] < 4:
                    done.discard(at)
                    walked.discard(at)
                continue
            if not r["ok"] and wanted is not None:
                missed.append(at)
            if not r["ok"] or wanted is None:
                continue
            if not wanted:  # open now: what is in it shows in the next look
                bodies.add(at)
                done.discard(at)
            if wanted:
                short = self.foes.short
                for name in [n for n in wanted if self.gear.dresses(n, bare)]:
                    wanted.remove(name)
                    part = self.gear.dresses(name, bare)
                    if part and self.work.activity(f"wear {short(name)}"):
                        bare.discard(part)
                        taken.append(short(name))
                        self.game.say(f"wearing the {short(name)}")
                if not wanted:
                    self.notes.seen[key] = []
                    continue
                r = self.inventory.take(*at, wanted)
                got = [m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m]
                taken += got
                if f"{at[0] // 24},{at[1] // 24}" in self.notes.trips.get("owned", {}):
                    break
                for bag in filter(BAG.search, wanted):
                    if self.game.do(f"wear {short(bag)}")["ok"] and self.gear.has_on(short(bag)):
                        self.game.say(f"wearing the {short(bag)}")
                left = [m for m in r.get("messages", []) if "not picked up" in m]
                if left and not got and (new := {short(n) for n in wanted} - refused):
                    self.game.say("no room for " + ", ".join(sorted(new)))
                    refused |= new
                if left and not self.inventory.worth_going_home(left):
                    self.inventory.leave(at, [n for n in wanted if any(short(n) in m for m in left)])
                elif left and got:
                    # full: bring it home and come back for the rest, or leave it at that
                    if not haul:
                        self.game.say("pockets full")
                        break
                    here = self.game.do("state")["pos"]
                    self.gear.stash()
                    if not self.loose.unpacked:
                        break  # something came after him: the rest lies there tomorrow as well
                    self.gear.wear_bag()  # it was put down with the loot
                    self.walking.walk_to(here)
                    done.discard(at)
                    continue
                if r["ok"] and at in hidden:
                    done.discard(at)
            self.notes.seen[key] = []  # what is left there shows in the next look
            hidden.discard(at)
        self.game.say("took: " + (", ".join(taken) or "nothing"))
        if missed:
            self.game.say("no way to: " + ", ".join(f"@{x},{y}" for x, y in missed[:8]))
        if not inside and not text:
            self.game.say("cut short: found no way in")

    def food_among(self, names):
        gum = any("chewing gum" in n for n in names)  # its flavours are listed like fruit
        return [n for n in names if (self.EATABLE.search(re.sub(r"^.*> ", "", n)) or edible(n)) and not (gum and "(cold)" in n) and
                not re.search(r"rotten|dirty|poor fit|knife|filthy|board|pills|empty|\bgum\b|\+\+|\||Bruised|masher|grater|"
                              r"Wheel|cookbook|lotus flower|food organ", n)]

    def clear_larders(self):
        """Food in the fridge and the other rooms at home is carried to the store: only there it is counted and eaten."""
        base, now = self.notes.base_tile(), self.sky.hours(self.game.state())
        been, lots = self.notes.trips.setdefault("larders", {}), []
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            far = max(abs(x - base[0]), abs(y - base[1]))
            dens = self.notes.trips.get("provisions", {}) if (stock := self.refuge.of_den(x, y, z)) else {}  # that stays where it is
            if (1 < far <= 14 if z == base[2] else far <= 24) and now - been.get(at, -999) > 48 and \
                    (good := [n for n in self.food_among(names) if plain_name(n) not in dens] or
                     [n for n in names if not stock and re.search(self.water.PURE, n)]):
                lots.append((z, x, y, good))
                been[at] = now
        if not lots:
            return
        self.game.say("bringing food to the store: " + "; ".join(n for *_, g in lots for n in g)[:160])
        try:
            for z, x, y, good in sorted(lots, key=lambda a: a[0] != base[2]):  # the other floors last
                if self.walking.to_floor([x, y, z]):
                    self.wilds.gather([(x, y, good)])
        except Died:
            raise
        except Stop as why:
            self.game.say(f"cut short: {why}")
        self.gear.stash()

    def food_seen(self):
        """What can be eaten where it was seen and left, as (x, y, names), by map tile. On the ground, wherever the store is: with
        that in a cellar he knew of no food out there for a month."""
        base, now = self.notes.base_tile(), self.sky.hours(self.game.state())
        been, spots = self.notes.trips.setdefault("fetched", {}), {}
        dry = self.notes.trips.get("stock", 9) < 1
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            good = self.food_among(names) + [n for n in names if re.search(self.water.PURE, n)]
            far = max(abs(x - base[0]), abs(y - base[1]))
            # with no water at home three full bottles next door were not offered: a trip there two days ago had left them
            rest = 2 if dry and any(re.search(self.water.PURE, n) for n in names) else 72
            if good and z == 0 and 24 < far < 340 and now - been.get(f"{x // 24},{y // 24}", -999) > rest:
                spots.setdefault((x // 24, y // 24), []).append((x, y, good))
        return spots

    def food_beside(self):
        """Out there already: take the food seen and left within three map tiles too, where nothing bad is known."""
        here, now = [p // 24 for p in self.game.state()["pos"][:2]], self.sky.hours(self.game.state())
        for (x, y), lots in sorted(self.food_seen().items(), key=lambda a: max(abs(a[0][0] - here[0]), abs(a[0][1] - here[1]))):
            if max(abs(x - here[0]), abs(y - here[1])) > 3 or self.places.avoided(x, y):
                continue
            route = self.game.do(f"route {x - here[0]} {y - here[1]}").get("route", [])
            if (not route and [x, y] != here) or self.foes.met(here, route, now) >= .5 or self.body.unfit(self.game.state()):
                continue
            self.game.say(f"on the way: food seen at ({x - here[0]:+d},{y - here[1]:+d})")
            self.notes.trips["fetched"][f"{x},{y}"] = now
            if [x, y] != here:
                self.walking.go(f"{x - here[0]} {y - here[1]}")
            self.wilds.gather(lots)
            return

    def pill_trips(self):
        """[(what it is, how to do it)]: painkillers that were seen and left, while few are at home. Pain slows, and the slow are caught."""
        home, now = self.notes.base_tile(), self.sky.hours(self.game.state())
        been, owned, here, spots = self.notes.trips.setdefault("fetched", {}), self.notes.trips.get("owned", {}), 0, {}
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            good = [n for n in names if any(p in n for p in self.body.PILLS)]
            far, tile = max(abs(x - home[0]), abs(y - home[1])), f"{x // 24},{y // 24}"
            if good and far <= 8:
                here += sum(int(m[1]) for n in good if (m := re.search(r"(\d+) (?:%s)" % "|".join(self.body.PILLS), n)))
            elif good and z == 0 and far < 200 and now - been.get(tile, -999) > 72 and tile not in owned:
                spots.setdefault((x // 24, y // 24), []).append((x, y, good))
        out = []
        for (x, y), lots in sorted(spots.items(), key=lambda a: max(abs(a[0][0] - home[0] // 24), abs(a[0][1] - home[1] // 24))) if here < 20 else ():
            if not out and not self.places.avoided(x, y) and (facts := self.places.way_facts(x, y)):
                what = ", ".join(n.split(" > ")[-1] for _x, _y, names in lots for n in names)
                out.append((f"fetch the painkillers seen there ({what[:100]}): {here or 'none'} at home; {facts}",
                            lambda x=x, y=y, lots=lots: self.fetch_from(x, y, lots)))
        return out

    def food_spots(self):
        """Where food was seen and left, as (facts, what to call), nearest first."""
        spots, out, home = self.food_seen(), [], [p // 24 for p in self.notes.base_tile()[:2]]
        for (x, y), lots in sorted(spots.items(), key=lambda a: max(abs(a[0][0] - home[0]), abs(a[0][1] - home[1]))):
            if not self.places.avoided(x, y) and (facts := self.places.way_facts(x, y)):
                what = "; ".join(n for _, _, g in lots for n in g)[:160]
                out.append((f"fetch food seen there: {what}; {facts}", lambda x=x, y=y, lots=lots: self.fetch_from(x, y, lots)))
        return out

    def fetch_food(self):
        """The nearest of them."""
        if spots := self.food_spots():
            spots[0][1]()

    def fetch_from(self, mx, my, lots):
        now, been = self.sky.hours(self.game.state()), self.notes.trips["fetched"]
        here = [p // 24 for p in self.game.state()["pos"][:2]]  # ways are counted from where he stands
        dx, dy = mx - here[0], my - here[1]
        been[f"{mx},{my}"] = now
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        self.notes.keep_save()
        with self.errands.meant():
            try:
                self.gear.wear_bag()
                if dx or dy:
                    self.walking.go(f"{dx} {dy}")
                elif self.game.state()["pos"][2] != 0:  # beside the house, and he stands in its cellar
                    self.walking.to_floor([*lots[0][:2], 0])
                self.wilds.gather(lots)
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
                tries = self.notes.trips.setdefault("tries", {})
                tries[f"{mx},{my}"] = tries.get(f"{mx},{my}", 0) + 1
                been[f"{mx},{my}"] = now - 56 if tries[f"{mx},{my}"] < 3 else now  # again in 16 hours, or in three days
                if self.sky.hours(self.game.state()) - now < .25:  # hardly out of the door: what stood there will have moved in an hour
                    been[f"{mx},{my}"] = now - 71
                self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        self.house.home()
        self.gear.stash()
        self.notes.note_items(self.game.do("look 4"))

    def loot(self, target):
        self.body.needs()
        self.body.rest(60, 4.5, False)
        s = self.game.state()
        if bad := self.body.unfit(s):
            raise Stop(f"not going out, {bad}: " + self.foes.describe(s, []))
        try:
            self.gear.wear_bag()
            self.gear.flashlight(False)
            self.gear.goggles(self.sky.dark(s, -0.5))
            if target:  # or here
                self.walking.go(target)
                self.snatch(30)  # the best first, while it is quiet
            self.search(24, haul=True)
            self.combat.pulp(12)
            self.food_beside()
        except Died:
            raise
        except Stop as why:
            self.game.say(f"cut short: {why}")
            self.left_behind("cut short")
            home, pos = self.notes.base_tile(), self.game.state()["pos"]
            if "too many" in str(why) and home and max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) <= 100:
                self.combat.doorway()
        self.inventory.unburden()
        self.gear.stash()
        self.house.to_den()

    @skill("loot [PLACE...]")
    def loot_skill(self, place=""):
        """Go to a place, by name or DX DY, search it, pulp, and bring everything home."""
        with self.errands.meant() if place else nullcontext():
            self.loot(place)

    @skill("search [TILES] [TEXT...]")
    def search_skill(self, tiles=None, text=""):
        """Open the doors around, look into rooms, take what is worth having, or only what has TEXT in its name."""
        self.search(tiles or 20, text)

    @skill("treasures")
    def treasures_skill(self):
        """What good things are known to lie where, and the way there."""
        for what, _go in self.treasure_trips():
            self.game.say(what)

    @skill("fetch [DX] [DY]")
    def fetch_skill(self, dx=None, dy=None):
        """Bring home food that was seen: the nearest, or what lies that many map tiles from home."""
        if dy is None:
            return self.fetch_food()
        x, y = (p // 24 + d for p, d in zip(self.notes.base_tile(), (dx, dy)))
        if not (lots := self.food_seen().get((x, y))):
            raise Stop("no food was seen there, or it was fetched lately")
        self.fetch_from(x, y, lots)

"""What grows outside."""
import json
import re

from .part import Died, Part, Stop
from .skills import skill
from .tables import PLACES, first_match


class Wilds(Part):
    """What grows outside."""

    PLANTS = r"cattail|lotus|underbrush$|blueberr|strawberr|blackberr|raspberr|huckleberr|cranberr|grape|apple tree|" \
             r"pear tree|cherry tree|peach tree|plum tree|apricot tree|mulberry|elderberr|hazelnut|walnut|chestnut|" \
             r"dandelion|burdock|chicory|sunflower|artichoke|wild|bird nest|squash|pumpkin|corn|potato|tomato|carrot|onion|garlic|" \
             r"asparagus|salsify"
    BARREN = r"harvested|dead|young|sapling|seedling|(?<!sun)flower|stump|wild ?life"
    LEASH = 4  # map tiles from where the picking began
    BERRY = r"(?:straw|black|rasp|huckle|blue|mul|elder|goose|cran)berr|mayapple"
    MOST_BERRIES = 100  # for each: they keep for two days and a half, and forty of them are a day's food
    REGROWS = 240  # hours

    def start(self):
        self.pick_orders = None

    def forage(self, where="", hours=3):
        """Pick what grows wild round here, or @p where in map tiles from here; cattails and lotus feed best."""
        self.pick_orders = None
        if where:
            dx, dy = (int(n) for n in where.split())
            self.walking.go(f"{dx} {dy}")
        t0, picked, tried, heed, fights, hunts = self.sky.hours(self.game.state()), 0, set(), 20, 0, 0
        known = len(self.sighted(t0))
        sated = False
        walked = [[p // 24 for p in self.game.state()["pos"][:2]]]
        self.gear.full_bags, ate = False, -1
        while self.sky.hours(self.game.state()) - t0 < float(hours):
            s = self.game.state()
            if self.foes.hostiles(s, heed):
                if self.combat.fight(heed) == "alone":  # behind a fence, or it has not seen us: pick on, and heed what comes nearer
                    heed = min((c["dist"] for c in self.foes.hostiles(self.game.state())), default=heed + 1) - 1
                    if heed < 4:
                        self.game.say("something is watching from close by: enough picked here")
                        break
                    continue
                fights += 1
                if where and self.combat.outdone(self.game.state()):
                    # twelve tiles back for a nut, and the wolf he had run from stood there
                    self.game.say("what he ran from is still about: home with what there is")
                    break
                here = [p // 24 for p in self.game.state()["pos"][:2]]
                known = len(self.sighted(t0))
                if where and (max(abs(a - b) for a, b in zip(here, walked[0])) > 2 or not self.picks_on(picked, fights, here)):
                    self.game.say("enough picked after that")
                    break
                continue
            if bad := self.body.unfit(s):
                self.game.say(f"enough picked, {bad}")
                break
            if where and len(afar := self.sighted(t0)) > known:  # seen from here, but not met yet: go on, or not
                known = len(afar)
                if not self.picks_on(picked, fights, [p // 24 for p in s["pos"][:2]], afar):
                    self.game.say("home before they come")
                    break
                continue
            if picked and re.search("hungry|famish|starv", s["hunger"], re.I) and self.sky.hours(s) - ate > .5:
                ate, had = self.sky.hours(s), []
                while len(had) < 12 and not re.search("satisf|full|engorged", self.game.state()["hunger"], re.I) and \
                        not self.foes.hostiles(self.game.state(), 30) and (got := self.kitchen.consume(False)):
                    had.append(got)
                self.game.say("ate on the way: " + (", ".join(had) or "nothing at hand"))
                self.gear.full_bags = self.gear.full_bags and not had
                continue
            load = int(re.sub(r"\D", "", str(s.get("carry", ""))) or 0)
            if where and (self.bags_full() or load >= 115):  # with more he is out of breath at every step, and nobody is outrun
                self.game.say("the bags are full: home with it" if self.gear.full_bags else f"a load of {load}% of what can be carried well: home with it")
                break
            if where and hunts < 2 and any(re.search(self.hunting.FOWL, c["name"]) and c["dist"] <= 25 and not c.get("dz") for c in s.get("creatures", [])):
                hunts += 1
                self.hunting.hunt_birds(20)
                continue
            look = self.game.do("look 45")
            cx, cy, _z = look["center"]
            if where and not sated and self.berries() >= self.MOST_BERRIES * self.people.mouths():
                sated = True
                self.game.say("berries enough for two days: only what keeps from here on")
            spoils = lambda name: sated and re.search(self.BERRY, name, re.I)
            near = sorted(((max(abs(f["dx"]), abs(f["dy"])) - self.plant_worth(f["name"]), f)
                           for f in look["features"] if re.search(self.PLANTS, f["name"], re.I) and
                           not re.search(self.BARREN, f["name"], re.I) and not spoils(f["name"]) and
                           (cx + f["dx"], cy + f["dy"]) not in tried),
                          key=lambda a: a[0])
            lying = [(x, y, good) for i in look["items"] if max(abs(i["dx"]), abs(i["dy"])) <= 24 and
                     (x := cx + i["dx"], y := cy + i["dy"]) not in tried and (good := self.worth_taking(self.looting.food_among(i["names"])))]
            for x, y, name in self.passed_by([cx, cy, _z], tried) if where else []:
                if re.search(self.PLANTS, name, re.I) and not re.search(self.BARREN, name, re.I) and not spoils(name):
                    near.append((max(abs(x - cx), abs(y - cy)) - self.plant_worth(name), {"dx": x - cx, "dy": y - cy, "name": name}))
                elif (x, y) not in [lot[:2] for lot in lying] and (good := self.worth_taking(self.looting.food_among([name]))):
                    lying.append((x, y, good))
            # one nut after another led ten map tiles off, into a pack from the shops
            strays = lambda x, y: bool(where) and max(abs(x // 24 - walked[0][0]), abs(y // 24 - walked[0][1])) > self.LEASH
            near = sorted((n for n in near if not strays(cx + n[1]["dx"], cy + n[1]["dy"])), key=lambda a: a[0])
            lying = [lot for lot in lying if not strays(*lot[:2])]
            if where and not lying and (rocks := [(x, y) for i in look["items"] if "large rock" in str(i["names"]) and
                                                  max(abs(i["dx"]), abs(i["dy"])) <= 24 and
                                                  (x := cx + i["dx"], y := cy + i["dy"]) not in tried]) and self.kitchen.rock_wanted():
                at = min(rocks, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                tried.add(at)
                self.game.say("a large rock to crack nuts on")
                full = self.gear.full_bags
                self.gather([(*at, ["large rock"])])
                if self.kitchen.rock_wanted():  # six litres fit in no small bag, which is not full for that
                    self.gear.full_bags = full
                    self.notes.trips["no_rock"] = self.sky.hours(s)
                continue
            if lying and where:  # dropped there before, or fallen from a tree
                tried.update(lot[:2] for lot in lying)
                self.game.say("food lies there: " + ", ".join(n for lot in lying for n in lot[2])[:200])
                self.gather(sorted(lying, key=lambda a: max(abs(a[0] - s["pos"][0]), abs(a[1] - s["pos"][1]))))
                continue
            if not near:
                if not where or self.sky.dark(s, -1) or not (on := self.fire.next_wood(walked)) or not self.picks_on(picked, fights, on):
                    break
                walked.append(on)
                self.notes.trips.setdefault("foraged", {})[f"{on[0]},{on[1]}"] = self.sky.hours(s)
                here = [p // 24 for p in s["pos"][:2]]
                self.walking.go(f"{on[0] - here[0]} {on[1] - here[1]}")
                continue
            plant = near[0][1]
            at = cx + plant["dx"], cy + plant["dy"]
            tried.add(at)
            if not self.game.do(f"goto @{at[0]},{at[1]} 1")["ok"]:
                continue
            if max(abs(a - b) for a, b in zip(self.game.state()["pos"], at)) > 1:
                continue
            picked += self.pick_plant(at)
        self.game.say(f"picked {picked} plants" if tried else "nothing to pick in sight")
        return picked

    def bags_full(self):
        """Whether the bags hold no more. One long thing that fitted in none does not say so."""
        if self.gear.full_bags and (free := self.inventory.things()[2]) >= 2:
            self.game.say(f"that was too long or too wide, there are {free:.0f} L free in the bags")
            self.gear.full_bags = False
        return self.gear.full_bags

    def sighted(self, since):
        """Enemies noted since then, as (name, map tile)."""
        return [(h[4], h[:2]) for h in self.notes.trips["hazards"] if h[3] >= since]

    def berries(self):
        """Handfuls of berries not yet rotten, those carried and those last seen at home."""
        base = self.notes.base_tile() or [-999, -999, 0]
        home = [n for at, names in self.notes.seen.items() for n in names
                if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 1]
        mine = [n for line in self.game.ask("inv").get("inventory", []) for n in re.split(r", |: ", line)]
        return sum(int(m[1] or 1) for n in home + mine if "rotten" not in n and " > " not in n
                   and (m := re.match(rf"(?:(\d+) x )?(?:cooked |handfuls? of )?{self.BERRY}", n.strip())))

    def throw_out(self):
        """What is rotten goes to the front door: beside good food the game cooks with it."""
        home = self.notes.base_tile()
        bad = [n for i in self.game.ask("look 1 (rotten)").get("items", []) for n in i["names"]]
        count = sum(int((re.match(r"(\d+) x ", n) or [0, 1])[1]) for n in bad)
        if count >= 10 and self.notes.post_file.exists() and not self.foes.hostiles(self.game.state(), 20):
            post = json.loads(self.notes.post_file.read_text())
            self.walking.haul(f"@{home[0]},{home[1]}", f"@{post[0]},{post[1]}", "(rotten)")
            self.notes.at_base()

    @staticmethod
    def plant_worth(name):
        """How many steps further a plant is worth walking: a berry bush always gives a meal, searched underbrush one time in ten."""
        return -2 if "underbrush" in name else 0 if re.search("dandelion|burdock|chicory", name) else 12

    def passed_by(self, here, tried, most=60):
        """What there was to eat along the way, seen in walking; what lies at home is no find."""
        base = self.notes.base_tile() or [-999, -999, 0]
        for at in [a for a in self.game.noticed if a[:2] in tried]:
            del self.game.noticed[at]
        return [(x, y, name) for (x, y, z), name in self.game.noticed.items()
                if z == here[2] and max(abs(x - here[0]), abs(y - here[1])) <= most and
                max(abs(x - base[0]), abs(y - base[1])) > 24 and not self.places.avoided(x // 24, y // 24)]

    def picks_on(self, picked, fights, on, afar=()):
        """Whether to go on looking for wild food at that map tile or to take home what he has: for the decider."""
        s = self.game.state()
        # the first light of the morning has the whole day after it
        dark, way = not self.sky.between(s, 4, 19.5), self.places.way_facts(*on)
        # "on x3" holds for three woods, as long as nothing but the wood is another one
        here = [p // 24 for p in s["pos"][:2]]
        seen = ", ".join(f"{name} {max(abs(a - b) for a, b in zip(at, here))} map tiles away" for name, at in afar)
        as_before = [fights, len(self.sighted(self.sky.hours(s) - 1)), self.body.worst_hp(s), bool(dark), bool(way) and "nothing dangerous is known" in way]
        if self.pick_orders and self.pick_orders[1] == as_before and self.pick_orders[0] > 0:
            self.pick_orders[0] -= 1
            return True
        self.mind.again = 1
        back = max(abs(p // 24 - b // 24) for p, b in zip(s["pos"][:2], self.notes.base_tile() or s["pos"]))
        go_on = self.mind.judge(
            "pick_on", f"Out for wild food, {picked} plants picked so far, {fights} fights on this trip. {s['time']}. "
            f"Head or torso at {self.body.worst_hp(s)} of 5, breath {self.body.bars(s['stamina'])} of 5, {s.get('pain') or 'no pain'}. " +
            (f"JUST SEEN from here, they have not come yet: {seen}. " if seen else "") +
            f"At home {self.notes.trips.get('portions', 0)} portions of food, {self.people.eaten()} are eaten a day; body weight: "
            f"{s.get('weight_feeling') or 'normal'}. {'It gets dark' if dark else 'Hours of daylight are left'}; crossing one more wood takes "
            f"a minute, picking a plant a few; home is {back} map tiles or some {back * .6 + 1:.0f} minutes away. "
            f"The next wood: {way or 'no way there is known'}.",
            "Go on looking for wild food in the next wood, or go home with what there is? One wood in two or three has something; "
            "every further wood is further from help.",
            {"on": "walk on to the next wood", "home": "go home now"}, "home" if fights or seen or not picked else "on") == "on"
        self.pick_orders = [self.mind.again - 1, as_before] if go_on else None
        return go_on

    def bare(self, x, y, now):
        """Was that map tile picked over not long ago?"""
        return now - self.notes.trips.setdefault("foraged", {}).get(f"{x},{y}", -999) < self.REGROWS

    def bare_beside(self, x, y, now):
        """How many of the eight map tiles round it were picked over: one sees some way into the next wood."""
        return sum(self.bare(x + dx, y + dy, now) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)

    def wild_places(self):
        """Where something to eat may grow, as (facts, what to call), the nearest and quietest first: by distance alone it was
        the gardens of the town again and again, where he died, and not the woods on the other side of the house."""
        self.notes.mark()
        here = [p // 24 for p in self.game.state()["pos"][:2]]
        now = self.sky.hours(self.game.state())
        r = self.game.do("overmap 20")
        self.places.built = self.places.built or [(here[0] + dx, here[1] + dy) for name, dx, dy in r["places"] if first_match(PLACES, name, 3)]
        found = [(name, dx, dy) for name, dx, dy in r["places"]
                 if re.search(r"\bpond|spring|swamp|lake shore|river bank|farm|garden", name)]
        rows = r["overmap"]
        mid = len(rows) // 2
        # on the map a swamp has the letter of a wood, but every second one holds giant insects: a dragonfly killed in half a minute
        swamps = {(dx, dy) for name, dx, dy in r["places"] if "swamp" in name}
        # what was picked bare is left out before the thinning, or the fresh wood next to it is never offered
        woods = [(x - mid, y - mid) for y, row in enumerate(rows) for x, c in enumerate(row) if c == "F" and
                 (x - mid, y - mid) not in swamps and not self.bare(here[0] + x - mid, here[1] + y - mid, now)]
        # the edge of the wood is enough, and one of every three tiles to choose from
        for dx, dy in sorted(woods, key=lambda a: max(map(abs, a))):
            if all(max(abs(dx - a), abs(dy - b)) >= 3 for n, a, b in found if n == "forest"):
                found.append(("forest", dx, dy))
        out = []
        open_to, wet = [], {}
        for name, dx, dy in found:
            x, y = here[0] + dx, here[1] + dy
            if self.bare(x, y, now) or self.places.avoided(x, y):
                continue
            if route := self.game.do(f"route {dx} {dy}").get("route", []):
                risk = self.foes.met(here, route, now) / 9 + self.notes.deaths(here, route) / 3 + self.notes.town(here, route) / 2
                way = {(dx, dy), *map(tuple, route)}  # what hunts there comes out of it too
                wet[x, y] = sum(any((a + i, b + j) in swamps for i in (-1, 0, 1) for j in (-1, 0, 1)) for a, b in way)
                risk += wet[x, y] / 3
                rich = .6 if re.search("river bank|lake shore", name) else 1  # cattails: seven of their roots feed for a day, and they grow by the dozen
                open_to.append((rich * (3 + len(route)) * (1 + risk) * (1 + self.bare_beside(x, y, now) / 4), name, x, y))
        for _, name, x, y in sorted(open_to):
            if len(out) >= 4:
                break
            if facts := self.places.way_facts(x, y, here):
                if beside := self.bare_beside(x, y, now):
                    facts += f"; {beside} of the 8 map tiles round it were picked over in the last ten days, so little may be left"
                if wet[x, y]:
                    facts += (f"; {wet[x, y]} map tiles of it are in or beside a swamp, where giant insects hunt: a giant dragonfly flies faster than "
                              "anyone runs and kills within half a minute")
                out.append((f"pick wild food at the {name}, {facts}", lambda x=x, y=y: self.forage_at(x, y)))
        return out

    def forage_at(self, x, y):
        here = [p // 24 for p in self.game.state()["pos"][:2]]
        self.notes.trips["foraged"][f"{x},{y}"] = self.sky.hours(self.game.state())
        self.hunting.bring_rocks(3)
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        self.notes.keep_save()
        try:
            self.gear.wear_bag()
            with self.errands.meant():
                self.forage(f"{x - here[0]} {y - here[1]}")
        except Died:
            raise
        except Stop as why:
            self.game.say(f"cut short: {why}")
        self.gear.stash()
        self.notes.note_items(self.game.do("look 4"))

    def gather(self, lots):
        """Take what was seen, as (x, y, names), on this map tile."""
        for x, y, good in lots:
            if not self.game.do(f"goto @{x},{y} 1")["ok"] and not self.walking.way_into(x, y):  # next to it: a rack is not stood on
                self.walking.go(f"@{x},{y}")
                self.game.do(f"goto @{x},{y} 1")
            names = [re.split(r" [(\[]", re.sub(r"^\d+ x |⁺", "", n.split(" > ")[0]))[0].strip() for n in good]
            r = self.game.do(f"take @{x},{y} " + ", ".join(names))
            self.gear.heed_room(r)
            self.game.say("; ".join(m for m in r.get("messages", []) if "pick up" in m)[:200] or
                     f"nothing taken at @{x},{y}: {r.get('error') or 'nothing said why'}"[:200])
            self.notes.seen.pop(f"{x},{y},{self.game.state()['pos'][2]}", None)

    def pick_plant(self, at):
        """Harvest the plant on that tile, next to us, and take what it gave."""
        x, y = self.game.state()["pos"][:2]
        first = len(self.game.messages)
        r = self.game.ask("act examine")
        if "Examine terrain" in str(r.get("windows")) or r.get("category") == "DEFAULTMODE" and not r.get("messages"):
            r = self.game.ask(f"act {self.combat.STEPS[at[0] - x, at[1] - y]}")
        for _ in range(4):
            if r.get("category") != "YESNO":
                break
            r = self.game.ask("act YES")
            self.game.messages += r.get("messages", [])
        self.game.close()
        got = [m for m in self.game.messages[first:] if re.search(r"You (found|harvest|forage|pick)|You didn", m)]
        look = self.game.do("look 1")
        food = [self.foes.short(n) for i in look["items"] for n in i["names"]
                if re.search(r"cattail|lotus|berr|egg|mushroom|dandelion|burdock|acorn|nut\b|nuts\b|apple|pear|cherr|"
                             r"peach|plum|apricot|grape|wild veg|wild root|garlic|onion|corn|potato|tomato|"
                             r"carrot|squash|pumpkin|chicory|sunflower|artichoke", n, re.I)]
        for name in dict.fromkeys(self.worth_taking(food)):
            self.gear.heed_room(self.game.do(f"take {name}"))
        if litter := {m[1] for g in got if (m := re.search(r"You harvest: (?:piece of )?(twig|birchbark|tanbark|withered plant|lotus flower)", g))}:
            self.game.ask("drop " + ", ".join(f"20 {n}" for n in litter))  # a few of them filled the bag and sent him home
        return bool(got or food)

    def worth_taking(self, names):
        """All of those but what he cannot make food of yet, what is poison raw without a pot, and ever more acorns, and but the
        stalks of cattails: too long for any bag, and a dozen of them feed no more than one of the roots."""
        names = [n for n in names if "cattail stalk" not in n]
        if not self.inventory.at_home(self.kitchen.COOKS):
            names = [n for n in names if not re.search(self.kitchen.TOXIC_RAW, n, re.I)]
        if any("acorn" in n for n in names) and self.game.state().get("skills", {}).get("food handling", 0) < 3 and \
                self.inventory.at_home("acorn") >= 30:
            return [n for n in names if "acorn" not in n]
        return names

    @skill("forage [DX] [DY] [HOURS]")
    def forage_skill(self, dx=None, dy=None, hours=None):
        """Pick cattails, lotus, berries and what the underbrush hides, here or that many map tiles off."""
        self.gear.wear_bag()
        self.forage("" if dy is None else f"{dx} {dy}", hours or 3)

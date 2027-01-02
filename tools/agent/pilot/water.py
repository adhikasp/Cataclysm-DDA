"""Finding, fetching, cleaning and keeping water."""
import json
import re
from contextlib import contextmanager

from .part import Died, Fenced, Part, Stop
from .skills import skill
from .tables import BAG


class Water(Part):
    """Finding, fetching, cleaning and keeping water."""

    RAW_WATER = r"(?<!clean )(?<!mineral )(?<!soapy )(?<!salt )water\b(?! purif| faucet| heater)"
    PURE = r"> (?:[\d.]+ ?m?L )?(?:clean|mineral) water\b"  # in a bottle or a can, as it is found
    EMPTIES = "2 empty jerrycan, empty gallon jug, 4 empty half gallon jug, 12 empty plastic bottle, 4 empty glass jar, 4 empty tupperware, 4 empty canteen, 4 empty waterskin, " \
        "4 empty glass bottle, 4 empty clay jug"
    HALF = "in progress clean water"
    TANK = r"water heater|standing tank|storage tank|wooden keg|collapsible drum"  # shut: what is in it shows only to who looks in
    HOLDS = {"half gallon": 1.89, "gallon": 3.75, "3 L": 3, "2.5 L": 2.5, "jerrycan": 10, "large plastic": 2, "medium plastic": 1, "small plastic": .35,
             "small glass": .33, "plastic bottle": .5, "glass jar": .5, "glass bottle": .75, "tupperware": .75, "canteen": 1.5,
             "small waterskin": 1.5, "waterskin": 3, "clay jug": 1}  # litres; the first that fits
    LADEN = 88  # percent: one more gallon is 9, and over 100 he crawls
    EMPTY = re.compile(r"^(?!.*very small)\W*(?:\d+ x )?(?:[\w. ]+ )?(?:gallon jug|plastic bottle|glass jar|canteen|tupperware|waterskin|glass bottle|jerrycan|clay jug)$")
    WATER_TRIP = "fetch water from where it was drawn before, and clean it"

    def start(self):
        self.boiling = False
        self.desperate = False  # out for water with none left: a dangerous way is better than none
        self.stock = None
        self.settled = False  # whether it was already decided that he goes for water now
        self.bagged = False
        self.tow = None  # the empty can that fits no bag, and follows him to the water along the floor

    def pour(self, lines):
        """What was made goes into the biggest thing in the menu that is neither pot nor bag to wear."""
        sizes = {}
        for line in lines:
            if m := re.match(r"\W*(?:\w )?\W*(?:\d+ )?([a-z].*?)\s{2,}([\d.]+) L", line):
                if not re.search(r"\bpan|\bpot\b|tin can|kit box|coffee|organi|duffel", m[1]):
                    sizes[m[1]] = float(m[2])
        if sizes and self.game.choose(re.escape(max(sizes, key=sizes.get).removesuffix("s")), self.game.ask("act DOWN")):
            return self.game.ask("state")
        r = self.game.ask("state")
        if r.get("category") == "UILIST":  # back in the menu whose first line is to drink it
            r = self.game.ask("pick Pour into a container")
        return self.game.ask("act CONFIRM") if r.get("category") == "INVENTORY" else r  # it lists only what can hold it

    def bring_water(self):
        """Water put down elsewhere in the house, as behind the door of the den, is carried to the hearth."""
        bx, by, bz = self.notes.base_tile()
        for at, names in list(self.notes.seen.items()):
            x, y, z = (int(n) for n in at.split(","))
            full = {m[1] for n in names if (m := re.match(r"(?:\d+ x )?([a-z][a-z \d.-]*?)\W* > (?:.* > )?(?:[\d.]+ ?m?L )?(?:clean |mineral )?water$", n))}
            if self.refuge.of_den(x, y, z) and self.notes.trips.get("stock", 0) >= .5:
                continue  # that is for the hours he cannot leave the den
            if z == bz and full and 1 < max(abs(x - bx), abs(y - by)) <= 14:
                self.work.undisturbed(f"goto @{x},{y} 1")
                self.work.undisturbed(f"take @{x},{y} " + ", ".join(sorted(full)))
                self.notes.note_items(self.game.do("look 2"))
                self.notes.at_base()
                self.game.ask("drop " + ", ".join(sorted(full)))
                self.work.activity("state")
                self.game.say("brought water to the hearth: " + ", ".join(sorted(full)))

    def sip(self, tile):
        """Thirst comes before the dough, which takes all the clean water there is."""
        for _ in range(4):
            if not re.search("thirst|dehydr|parched", self.game.state()["thirst"], re.I):
                return
            if not self.drinkable() and self.glasses(False):
                self.boil(tile, 16)
            if not self.game.ask("eat clean water" if self.glasses(True) else "eat mineral water").get("ok"):
                self.game.close()
                return

    def glasses(self, clean):
        """How many glasses of clean or else of raw water he can cook with: what stands in reach, and what he carries.
        No recipe takes the "mineral" kind."""
        kind = {True: "clean ", False: ""}.get(clean, f"{clean} ")
        mine = [n for line in self.game.ask("inv water").get("inventory", []) for n in re.split(r", |: ", line)]
        found = [re.search(r"^(?:(\d+) x )?[^>]*> (?:([\d.]+) ?(m?)L )?(clean |mineral )?water(?: \([a-z ]+\))*$", n) for n in mine]
        return self.kitchen.at_hand(f"{kind}water" if kind else self.RAW_WATER) + sum(
            int(m[1] or 1) * int(float(m[2] or .25) / (250 if m[3] else .25)) for m in found if m and (m[4] or "") == kind)

    def drinkable(self):
        """Glasses that need no fire first."""
        return self.glasses(True) or self.glasses("mineral")

    def worth_boiling(self):
        """Whether raw water waits for a fire: a litre of it, or any at all when next to nothing else is there to drink."""
        raw = self.glasses(False)
        return raw >= 4 or raw > 0 and self.glasses(True) < 2

    def half_boiled(self):
        """How many pots of water in reach were put on the fire and never finished."""
        return sum(int((re.match(r"(\d+) x ", n) or [0, 1])[1]) for i in self.game.ask(f"look 1 {self.HALF}").get("items", [])
                   for n in i["names"] if self.HALF in n)

    def pour_out(self):
        """What is boiled through but found no bottle at the time needs no fire any more, only the bottle."""
        for _ in range(6):
            before = self.half_boiled()
            if f"{self.HALF} (100%)" not in str(self.game.ask(f"look 1 {self.HALF}").get("items")) or not self.empties():
                return
            self.work.undisturbed(f"use {self.HALF} (100%)")
            if self.half_boiled() >= before:
                return
            self.game.say("poured out the water that was boiled already")

    def free_pot(self):
        """True if an empty pot is in reach. One that the last clean water went into for want of a bottle is emptied first."""
        names = [n for i in self.game.ask("look 1").get("items", []) for n in i["names"]]
        if any(re.match(self.kitchen.POTS, n) for n in names):
            return True
        full = next((m[1] for n in names if " > " in n and "clean water" in n and (m := re.match(self.kitchen.POTS, n.split(" > ")[0]))), None)
        if not full or not self.game.choose(rf"\b{re.escape(full)} > ", self.game.ask("act unload")):
            return False
        self.work.activity("state")  # into a bottle, or onto the ground when none has room
        self.game.say(f"emptied the {full}")
        return True

    def boil(self, tile, portions):
        if not self.glasses(False) and not self.half_boiled():
            raise Stop("no raw water to boil")  # before any wood is burned for it
        self.free_pot()
        for _ in range(8):  # four litres take an hour, and a few sticks burn for half of it
            if self.house.storm_at_work():
                return False
            self.fire.light(tile, 3)
            if self.boil_on(min(portions, max(2, int(self.room() * 4)))):
                return True
        return False

    def holding(self, names):
        """How many litres all of those bottles and jugs take."""
        return sum(int((re.match(r"(\d+) x ", n) or [0, 1])[1]) * next((much for kind, much in self.HOLDS.items() if kind in n), .25)
                   for n in names)

    def room(self):
        """How many litres the empty bottles in reach take: what is boiled beyond that ends on the ground."""
        return self.holding(self.empties())

    def vessel_trips(self):
        """[(what it is, how to do it)]: the empty bottles that were seen and left, while those at home hold less clean water than two
        people drink in a day. With a can of raw water and one jar to her name, half of every litre she boiled went onto the ground."""
        home = self.notes.base_tile()
        mine = [n for line in self.game.ask("inv").get("inventory", []) for n in re.split(r", |: ", line)]
        mine += [n for i in self.game.ask("look 1").get("items", []) for n in i["names"]]
        mine = [n for n in (n.split(" > ")[0].replace("⁺", "") for n in mine) if self.EMPTY.search(n.strip())]
        largest = max((self.holding([re.sub(r"^\d+ x ", "", n)]) for n in mine), default=0)  # that one is for the raw water
        if not home or self.holding(mine) - largest >= 4:
            return []
        now, spots, out = self.sky.hours(self.game.state()), {}, []
        been, owned = self.notes.trips.setdefault("fetched", {}), self.notes.trips.get("owned", {})
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            tile, far = f"{x // 24},{y // 24}", max(abs(x - home[0]), abs(y - home[1]))
            good = [n for n in names if self.EMPTY.search(n.strip())]
            if good and z == 0 and 2 < far < 340 and now - been.get(tile, -999) > 72 and tile not in owned:
                spots.setdefault((x // 24, y // 24), []).append((x, y, good))
        for (x, y), lots in sorted(spots.items(), key=lambda a: max(abs(a[0][0] - home[0] // 24), abs(a[0][1] - home[1] // 24))):
            if len(out) < 2 and not self.places.avoided(x, y) and (facts := self.places.way_facts(x, y)):
                what = ", ".join(n for _x, _y, names in lots for n in names)
                out.append((f"fetch the empty {what[:120]} seen there: too few bottles are at home to keep boiled water in; {facts}",
                            lambda x=x, y=y, lots=lots: self.looting.fetch_from(x, y, lots)))
        return out

    def boil_on(self, portions):
        """Go on with the pot that is half boiled, or put on that many glasses, or as much as there is."""
        for some in (*range(portions, 1, -2), 1):
            self.boiling = True  # nobody drinks out of a pond while the clean water is on the fire
            try:
                return self.crafts.make(f"{some} clean water")
            except Stop as e:
                if some <= 1 or "missing" not in str(e):
                    raise
            finally:
                self.boiling = False

    def purify(self):
        """Without a hearth: tablets or bleach make the raw water at the store clean, a litre at a time."""
        # with a hearth elsewhere at home this is only not the hour to cook: told as if there were no fire, it was looked for in vain
        no_fire = "the fire place at home is not wanted now" if self.notes.trips.get("hearth") else "nothing beside the store that holds a fire"
        if self.glasses(False) < 4:
            raise Stop(no_fire)
        before, first = self.glasses(True), self.glasses(False)
        while (raw := self.glasses(False)) >= 4:
            self.boiling = True
            try:
                self.crafts.make("1 clean water", fresh=True)
            except Stop as e:
                if "missing" in str(e) and self.glasses(True) == before:
                    raise Stop(f"{no_fire}, and nothing here purifies water") from e
                if "missing" not in str(e):
                    raise
                break
            finally:
                self.boiling = False
            if self.glasses(False) >= raw:
                break
        self.gear.arm()
        self.game.say(f"purified water: {first - self.glasses(False):g} glasses")  # counted raw: he drinks of the clean while he works

    @skill("fill [TILE]")
    def fill(self, tile=None):
        """Fill every empty container from the water he stands in or next to, or from the water heater or tank on @x,y.
        In the dark he would not find it."""
        tank = None
        if tile:
            tank = [*map(int, tile.lstrip("@").split(",")), self.game.state()["pos"][2]] if isinstance(tile, str) else tile
            self.walking.walk_to(tank, 1)
            self.notes.note_items(self.game.do("look 1"))  # by hand he may be sent to one that was never noted
        lit = not self.gear.torch and "dark" in str(self.game.ask("state").get("light")) and not self.gear.goggles(True)
        if lit:
            self.gear.flashlight(True)
        try:
            self.draw(tank)
        finally:
            self.notes.note_items(self.game.do("look 1"))  # an emptied toilet is not a known water any more
            if lit:
                self.gear.flashlight(False)

    def from_den(self, s):
        """Shut in and thirsty: what stands in the den itself, in a toilet or a tub, is drawn and made clean, without opening the
        door. He dried out to "dehydrated" two steps from six litres, with the tablets for them in his pack. @return whether he moved."""
        self.pour_out()
        if self.drinkable():
            return False
        (px, py, _z), door = s["pos"], self.house.den_door(s)
        room = self.house.spread(s, [(0, 0)], *([(door[0] - px, door[1] - py)] if door else []))
        full = [(i["dx"], i["dy"]) for i in self.game.ask("look 4 water").get("items", [])
                if (i["dx"], i["dy"]) in room and any(re.match(r"(?:\d+ x )?(?:clean )?water \[[\d.]+ L\]", n) for n in i["names"])]
        if self.glasses(False) < 4:
            if not full:
                return False
            x, y = min(full, key=room.get)
            self.game.say(f"draws the water that stands in the den itself @{px + x},{py + y}")
            if (x, y) != (0, 0):
                self.walking.steps_to(s, [px + x, py + y], 6)
            self.fill()
        try:
            self.purify()
        except Died:
            raise
        except Stop as e:
            self.game.say(f"not made clean: {e}")
        return True

    TABLET = "water purification tablet"

    def left_half_done(self):
        """What a fight broke off: water that is through needs only its bottle, and raw water beside him with a tablet for it
        needs nobody to go out. A litre of clean water stood on the counter for eleven hours while he counted his last glasses."""
        self.pour_out()
        if self.glasses(True) < 4 <= self.glasses(False) and \
                (self.kitchen.at_hand(self.TABLET) or self.TABLET in str(self.game.ask(f"inv {self.TABLET}").get("inventory"))):
            try:
                self.purify()
            except Died:
                raise
            except Stop as e:
                self.game.say(f"not made clean: {e}")

    def standing_by(self):
        """Where beside him water stands that somebody could count: a pond or a tap is told without litres."""
        return [(i["dx"], i["dy"]) for i in self.game.ask("look 1 water").get("items", [])
                if any(re.match(r"(?:\d+ x )?(?:clean )?water \[", n) for n in i["names"])]

    def draw(self, tank=None):
        done, odd, drained, beside = {}, False, False, None
        stands = bool(self.standing_by())
        for _ in range(60):
            s = self.game.state()  # so that what comes near is seen to between two bottles
            if done and self.gear.load(s) > self.LADEN and not (self.house.shut_in(s) and self.glasses(False) < 4):  # he drinks it here
                self.game.say(f"the rest stays empty, {s['carry']} of what can be carried is on him")
                break
            r = self.game.ask("act examine")
            if "Examine terrain" in str(r.get("windows")):  # which tile: his own, or that of the tank
                if beside is None:  # a toilet is drawn from as well from the next tile, and his own holds nothing then
                    beside = min(self.standing_by(), key=lambda d: max(map(abs, d)), default=(0, 0))
                r = self.game.ask("act " + self.combat.STEPS[(tank[0] - s["pos"][0], tank[1] - s["pos"][1]) if tank else beside])
            if "belongs to" in (r := self.notes.theirs(r)).get("stopped", ""):
                raise Stop("no water to draw here: " + r["stopped"])
            menu = r.get("menu", {})
            if tank and (menu or "It is empty" in " ".join(r.get("messages", []))):
                inside = re.search(r" with (?:clean )?water\b.*?([\d.]+) ?(m?)L */", menu.get("title", ""))
                much = float(inside[1]) / (1000 if inside[2] else 1) if inside else 0
                self.notes.tank(tank, much)
                if inside:
                    r = self.game.ask("pick Dispense")  # its own menu comes first, then the one of every water
                    menu = r.get("menu", {})
                elif not done:
                    self.game.close()
                    raise Stop(f"no water in the tank @{tank[0]},{tank[1]}: {menu.get('title') or 'it is empty'}")
            if not menu and not done and not odd:  # once more, and for the notes what it said
                odd = True
                self.game.say(f"examining the water gave: {json.dumps(r)[:600]}")
                self.game.close()
                continue
            if "water" not in menu.get("title", "") or not any("Pour into" in str(e) for e in menu.get("entries", [])):
                self.game.close()
                if done:  # drawn to the last drop, or so it seems
                    drained = True
                    self.game.say("no more to draw: " + (menu.get("title") or " ".join(r.get("messages", [])[-2:]) or str(r.get("windows"))[:150]))
                    break
                if tank:  # broken up or taken since
                    self.notes.tank(tank, 0)
                raise Stop("no water to draw here: " + (menu.get("title") or " ".join(r.get("messages", [])[-2:]) or
                                                        str(r.get("windows") or r.get("error") or "nothing to examine")[:200]))
            r = self.game.ask("pick Pour into")
            into = re.search(r"(?:\d+ )?(\S.*?)\s\s+[\d.]+ L", " ".join(r.get("highlighted", [])))
            if r.get("category") != "INVENTORY" or not into:
                self.game.say("nothing to pour into: " + str(r.get("highlighted") or r.get("messages") or r.get("windows"))[:150])
                self.game.close()
                break
            r = self.game.ask("act CONFIRM")
            if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
                self.game.say("the pouring asks: " + str(r.get("windows") or r.get("menu"))[:200])
                self.game.close()
                break
            name = re.sub(r"(?<=[a-z])s$", "", into[1])
            done[name] = done.get(name, 0) + 1
        if done:
            self.notes.trips.pop("dry_house", None)
            at = self.game.state()["pos"]
            spots = self.notes.trips.setdefault("water", [])
            if tank:  # the tank itself is noted, with what is left in it
                pass
            elif drained or stands:  # a toilet or a tub: nothing flows in again. Half a litre drawn from one was "10 L or more" the day after
                spots[:] = [s for s in spots if s != at]
                if (look := self.game.ask("look 1")).get("items") is not None:
                    self.notes.note_items(look)
            elif at not in spots:
                spots.append(at)
        self.game.say("filled: " + (", ".join(f"{n} {name}" for name, n in done.items()) or "nothing"))

    def litres(self, radius=0):
        """How much water stands at the store, or within @p radius of where he is. On the way: what stood there last."""
        if not radius:
            s = self.game.state()  # counting is no reason to walk home, five steps from a full tub, nor to leave a shut room
            if self.walking.away(s) or self.house.shut_in(s) or self.foes.at_large(s) or self.refuge.open_night(s):
                return self.stock if self.stock is not None else self.notes.trips.get("stock", 0)
            base = self.notes.base_tile()
            if base and self.machine.refused(f"goto @{base[0]},{base[1]}"):  # a report is told from where he stands
                if base[2] == s["pos"][2] and max(abs(base[i] - s["pos"][i]) for i in (0, 1)) <= 1:
                    self.drunk()
                return self.stock if self.stock is not None else self.notes.trips.get("stock", 0)
            self.house.home()
        much = self.counted(self.game.ask(f"look {radius or 1} water").get("items", []))
        if not radius:
            self.stock = self.notes.trips["stock"] = much
        return much

    def counted(self, items):
        found = [re.search(r"^(?:(\d+) x )?.*> (?:([\d.]+) ?(m?)L )?(?:clean |mineral )?water\b(?! purif| faucet| heater)", n)
                 for i in items for n in i["names"]]
        return sum(int(m[1] or 1) * float(m[2] or .25) / (1000 if m[3] else 1) for m in found if m)

    def drunk(self):
        """What he drank beside the store stands there no longer: he emptied the last two bags, was shut in the den,
        and "1.0 L of water" was counted on for hours. Nor what he drank in the den: three empty bottles were "1.5 L" for two days."""
        base, pos = self.notes.base_tile(), self.game.state()["pos"]
        store = base and pos[2] == base[2] and max(abs(pos[i] - base[i]) for i in (0, 1)) <= 1
        if not store and not self.house.in_den(self.game.state()):
            return
        if (look := self.game.ask("look 2")).get("items") is None:
            return
        self.notes.note_items(look)
        if store:
            self.stock = self.notes.trips["stock"] = self.counted(
                i for i in look["items"] if max(abs(pos[0] + i["dx"] - base[0]), abs(pos[1] + i["dy"] - base[1])) <= 1)

    def water_left(self):
        """What stands at the store and in the den, and what is in his own pockets, in litres."""
        mine = [n for line in self.game.ask("inv water").get("inventory", []) for n in re.split(r", |: ", line)]
        found = [re.search(r"^(?:(\d+) x )?[^>]*> (?:([\d.]+) ?(m?)L )?(?:clean |mineral )?water$", n) for n in mine]
        return self.litres() + self.refuge.laid_by()[1] + sum(
            int(m[1] or 1) * float(m[2] or .25) / (1000 if m[3] else 1) for m in found if m)

    def bottles_for(self, lying, lacks):
        """The smallest bottles that hold what is lacking, as [(how many, name)]."""
        full = sorted((self.counted([{"names": [re.sub(r"^\W*\d+ x ", "", n)]}]), n) for n in lying if re.search(self.PURE, n))
        picks = []
        for litres, n in full:
            if lacks > 0 and litres > 0:
                many = min(int((re.match(r"\W*(\d+) x ", n) or [0, 1])[1]), -int(-lacks // litres))
                picks.append((many, re.sub(r"^\W*(\d+ x )?\W*", "", n)))
                lacks -= many * litres
        return picks

    def vessel(self):
        """What is made to pour needs an empty bottle in hand's reach: he takes one along from the store."""
        home, pos = self.notes.base_tile(), self.game.state()["pos"]
        if home and home[2] == pos[2] and max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) <= 25 and \
                self.work.undisturbed(f"goto @{home[0]},{home[1]}"):
            self.work.undisturbed("take 1 empty jar, 1 empty bottle", 1)

    UNSEEN = 4  # litres, what a tank nobody has looked into counts for: most hold far more, many hold none

    def standing(self):
        """What he saw standing in toilets, tubs and tanks: [litres, x, y, z, what it is], and the tanks nobody has looked into."""
        out = []
        for at, names in self.notes.seen.items():
            litres = [re.match(r"(?:\d+ x )?water \[([\d.]+) L\]", n) for n in names]
            out += [(float(m[1]), *map(int, at.split(",")), "") for m in litres if m]
        for at, (name, much) in self.notes.trips.get("tanks", {}).items():
            if much is None or much > 0:
                out.append((self.UNSEEN if much is None else much, *map(int, at.split(",")),
                            f"a {name} nobody has looked into yet, they often hold clean water" if much is None else f"{much:g} L in a {name}"))
        return [one for one in out if not self.notes.owned(one[1], one[2])]

    def water_known(self):
        """A spring he drew from, a toilet or a tub that he saw holding some, or a tank that may."""
        return bool(self.notes.trips.get("water") or self.standing())

    def empties(self, store=True):
        """The bottles and jugs at the @p store and on him that hold nothing: the game names no content behind those."""
        names = [n for i in self.game.ask("look 1").get("items", []) for n in i["names"]] if store else []
        names += [n for line in self.game.ask("inv").get("inventory", []) for n in re.split(r", |: ", line)]
        return [n for n in names if self.EMPTY.search(n.strip())]

    def water_low(self, least=3):
        """Fetch water while there is still some left: healing takes days, and all of them drink."""
        s = self.game.state()
        if self.sky.hours(s) < self.notes.trips.get("water_light", -99) and not re.search("parched", s["thirst"], re.I):
            return  # settled for this night
        if self.sky.hours(s) - self.notes.trips.get("water_waits", -99) < (1 if s["thirst"] else 5) and not re.search("dehydr|parched", s["thirst"], re.I):
            return  # it was thought over not long ago
        if self.water_known() and (much := self.water_left()) < least:
            self.game.say(f"only {much:.1f} L of water left")
            if not self.walking.away(self.game.state()) and not self.empties():
                self.game.say("but there is no empty bottle at home: more of them are wanted")
                self.notes.trips["water_waits"] = self.sky.hours(s)
                return
            # A pond is found without a lamp, and most of them see three metres at night: with nothing left to drink he slept
            # ten hours, very thirsty, for the morning light in which the last one had been caught at his own door.
            dry_night = self.dry_night(s, much)
            if not (self.sky.out_hours(s) or self.walking.away(s) or self.water_indoors() or dry_night or
                    re.search("dehydr|parched", s["thirst"], re.I)):
                # merely thirsty at a quarter to six in August, he went out into six of them, four hours before dark
                self.game.say("the way to the water waits for the hours he goes out in")
                self.notes.trips["water_waits"] = self.sky.hours(s)
                return
            self.provide()

    def light_wait(self, s):
        """Hours until it gets light, when it is dark and that is more than an hour off, else None. "Wait" was said four times in
        one night to the same question, and for each of them he opened the den, with a horror about the house."""
        left = (self.sky.daylight(s)[0] - self.sky.clock(s)) % 24
        return left if self.sky.dark(s) and left > 1 else None

    def dry_night(self, s, much=None):
        """Thirsty, with next to nothing left, and the dark is here or near: the hours in which a pond is reached unseen."""
        return bool(s["thirst"]) and self.sky.dark(s, 1.5) and (self.water_left() if much is None else much) < .5

    def before_bed(self, s):
        """Very thirsty in a siege he waited for the dark, and then slept through four hours of it, until he was dehydrated."""
        now = self.sky.hours(s)
        if re.search("very|dehydr|parched", s["thirst"], re.I) and now - self.notes.trips.get("dry_bed", -99) > 2 and \
                not self.walking.away(s) and self.dry_night(s) and self.water_known():
            self.notes.trips["dry_bed"] = now
            self.notes.trips.pop("water_waits", None)
            self.game.say("nothing to drink, and it is dark: water before sleep")
            self.water_low()

    def water_indoors(self):
        """What stands in this very house, in a toilet, a tub or a tank: in words, or "" when there is none that is known."""
        home = self.notes.base_tile()
        s, failed = self.game.ask("state"), self.notes.trips.get("no_water", {})
        again = 2 if re.search("dehydr|parched", s["thirst"], re.I) else 24  # hours, as in `fetch_water`
        here = [(much, words or f"{much:g} L") for much, x, y, _z, words in self.standing()
                if home and (x // 24, y // 24) == (home[0] // 24, home[1] // 24)
                and not 0 <= self.sky.hours(s) - failed.get(f"{x},{y}", -99) <= again]
        return max(here)[1] if here else ""

    def trip_words(self, out):
        """How a question offers the water: @p out, or that it stands in this very house."""
        inside = self.water_indoors()
        return f"fetch water in this very house, without going outside: {inside}" if inside else out

    @skill("water")
    def provide(self, settled=False):
        """With all empty jugs and bottles to one of the known waters, and home again."""
        self.machine.hand_over("fetch water", lambda: self.fetch(settled))

    def fetch(self, settled):
        self.not_among_them(self.game.state())
        self.settled = settled
        self.desperate = bool(re.search("dehydr|parched", self.game.state()["thirst"], re.I)) and self.water_left() < .25
        with self.errands.meant():
            try:
                self.fetch_water()
            finally:
                self.desperate = self.settled = False

    def not_among_them(self, s, coming=""):
        """Thirst that does no harm yet waits while something is at the house. A trip counts as thought over, which opens the
        fences of den and house: very thirsty he went out by day, met four of them at the door, and was besieged for hours."""
        if why := self.kept_from(s, coming):
            self.notes.trips["water_waits"] = self.sky.hours(s)
            raise Fenced(f"no trip for water yet, {s['thirst'].lower() or 'not thirsty'}: {why}")

    def kept_from(self, s, coming=""):
        """What at the house speaks against a trip for water now, or None. The day asks as well: what is refused is not offered."""
        now = self.sky.hours(s)
        if re.search("dehydr|parched", s["thirst"], re.I) or self.walking.away(s) or \
                0 <= now - self.notes.trips.get("let_out", -99) < self.refuge.LET_OUT:  # `Recovering` asked, and was told of it
            return None
        stock = self.notes.trips.get("stock", 9) if self.stock is None else self.stock
        dry = re.search("very", s["thirst"], re.I) and stock < .25  # waiting for silence, he dries out
        noise = self.foes.at_the_house(s) if dry else self.foes.heard(s)
        return coming or ("groans or blows were heard at the house in the last ten minutes" if noise else
                "about the house: " + ", ".join(sorted({c["name"] for c in near})) if (near := self.foes.hostiles(s, 20)) else
                f"{self.foes.who_is_about()} was near it in the last two hours"
                if 0 <= now - self.notes.trips.get("stalked", -99) < 2 else None)

    def bottles_seen(self):
        """[(what it is, how to fetch it)]: full bottles of clean water seen and left somewhere. They need neither empties nor a
        fire, and yet the question where to get water never named the three that stood next door. Half a day's way for one glass is none."""
        out, home = [], [p // 24 for p in self.notes.base_tile()[:2]]
        spots = self.looting.food_seen().items()
        for (x, y), lots in sorted(spots, key=lambda a: max(abs(a[0][0] - home[0]), abs(a[0][1] - home[1]))):
            full = [n for _x, _y, names in lots for n in names if re.search(self.PURE, n)]
            litres, far = self.counted([{"names": full}]), max(abs(x - home[0]), abs(y - home[1]))
            if full and litres * 4 >= far and len(out) < 2 and not self.places.avoided(x, y) and (facts := self.places.way_facts(x, y)):
                out.append((f"fetch the full bottles seen there, clean already and {litres:.1f} L in all: "
                            f"{', '.join(full)[:120]}; {facts}", lambda x=x, y=y, lots=lots: self.looting.fetch_from(x, y, lots)))
        return out

    def fetch_water(self):
        if not self.walking.away(self.game.state()):  # else he is on the way already, with the jugs
            if self.notes.trips.get("at_fire"):
                self.kitchen.from_fire()  # the bottles may stand there, and some of them full
                self.house.home()
                if (much := self.water_left()) >= 2:
                    return self.game.say(f"no trip for water: {much:.1f} L stood at the fire place")
            self.house.home()
            with self.gear.lamp_at_home():
                self.big_bag()
                self.large_first()
                for size in re.split(r", (?=\d)", self.EMPTIES, maxsplit=3):  # one list is taken in the order things lie in: the small ones filled the bag
                    self.work.undisturbed("take " + size)
                self.tow = self.too_big()
            if not self.empties(False) and not self.tow and not self.desperate:  # three walks to the pond brought nothing home
                self.notes.trips["water_waits"] = self.sky.hours(self.game.state())
                raise Stop("no room on him for even one empty bottle: a bag is wanted before water")
        hx, hy, hz = self.notes.base_tile()
        spots = [(10, *at) for at in self.notes.trips.get("water", [])]  # a spring, for all that is known
        words = {one[1:3]: one[4] for one in self.standing() if one[4]}  # the tanks
        spots += [one[:4] for one in self.standing()]
        now, failed = self.sky.hours(self.game.state()), self.notes.trips.setdefault("no_water", {})
        home = (hx // 24, hy // 24)
        risk = {(x, y): self.foes.met(home, [(x // 24 - home[0], y // 24 - home[1])], now) for _much, x, y, _z in spots}
        stock = self.water_left()  # counted here: counting means walking to the store
        bottles = {} if self.walking.away(self.game.state()) else {f"bottles_{i + 1}": a for i, a in enumerate(self.bottles_seen())}
        for tried in range(4):
            px, py, _pz = self.game.state()["pos"]  # out there already, what lies near him counts, not what lies near home
            left = sorted((-min(10, much) / (3 + max(abs(x - px), abs(y - py)) / 24) / (1 + risk[x, y] / 5), x, y)
                          for much, x, y, z in {s[1:]: s for s in spots}.values()  # the amount seen there, if one was
                          if z in (0, hz) and not self.places.avoided(x // 24, y // 24) and not self.notes.owned(x, y)
                          and not 0 <= now - failed.get(f"{x},{y}", -99) <= (2 if self.desperate else 24))
            bottles = {} if tried else bottles
            if not left and not bottles:
                if tried:
                    break
                raise Stop("no water known, look at toilets, tubs and streams with `search`")
            ponds = {}  # two tiles of one pond are one choice
            for one in left:
                ponds.setdefault((one[1] // 24, one[2] // 24), one)
            left = list(ponds.values())
            facts = {(x, y): (f"{words.get((x, y)) or f'{min(10, much):.0f} L or more'} in this very house, a minute's work without going outside"
                              if (x // 24, y // 24) == home else
                              f"{words.get((x, y)) or f'{min(10, much):.0f} L or more'} at map tile {x // 24 - home[0]:+d},{y // 24 - home[1]:+d}, {way}") for (_s, x, y) in left[:6]
                     for much, a, b, _z in spots if (a, b) == (x, y) and (way := self.places.way_facts(x // 24, y // 24))}
            names = {f"water_{i + 1}": at for i, at in enumerate(facts)}
            state = self.game.state()
            wait = (f"go home, and wait with it: {stock:.1f} L are left there and about 2 L are drunk a day" if tried else
                    f"wait with it, {stock:.1f} L of clean water are left, {self.glasses(False) / 4:.1f} L of raw water "
                    "wait to be boiled, and about 2 L are drunk a day")
            waits, dark = {"wait": wait}, None if tried or self.walking.away(state) else self.light_wait(state)
            if dark:
                waits["light"] = f"stay in until it gets light, in {dark:.0f} hours, and decide then: nothing is asked about water before"
            near = next((k for k, (x, y) in names.items() if (x // 24, y // 24) == home), None)  # no trip, nothing to weigh up
            told = "" if near or not (names or bottles) else self.house.about(state)
            if told and self.house.put_off and not self.walking.away(state):  # seen only now, while he shut the doors
                self.not_among_them(state, self.house.put_off)
            first = near or self.mind.judge("water", told, "Where should the survivor fetch water now?" +
                               (" The last place gave none, and the survivor is still out there." if tried else ""),
                               {k: what for k, (what, _do) in bottles.items()} |
                               {k: "fetch water there: " + facts[at] for k, at in names.items()} | ({} if self.settled and not tried else waits),
                               next(iter([*bottles, *names])) if self.desperate or stock < 1 and not tried else "wait",
                               up=True) if names or bottles else "wait"
            if first in bottles:
                self.game.say("to the full bottles that were seen")
                bottles[first][1]()
                break
            if first not in names:
                self.game.say("the water waits")
                self.notes.trips["water_waits"] = now
                if first == "light":
                    self.notes.trips["water_light"] = now + dark
                break
            x, y = names[first]
            why = self.body.unfit(state)
            if why and (max(abs(x - hx), abs(y - hy)) > 100 or "storm" in why) and not re.search("parched|dehydr", state["thirst"], re.I):
                if tried:
                    break
                raise Stop(f"{why}: the water must wait")
            self.game.say(f"to the water @{x},{y}")
            self.errands.chosen = True  # also the next one, after a trip that was broken off
            try:
                if not tried:
                    self.notes.keep_save()
                    if self.tow and self.walking.grab(self.tow, "{},{}".format(*self.notes.store_tile())).get("ok"):
                        self.game.say(f"drags the {self.tow} along")
                here = state["pos"]
                self.gear.goggles(self.sky.dark(state, -0.5))
                far = (x // 24 - here[0] // 24, y // 24 - here[1] // 24)
                if far != (0, 0):
                    self.walking.go(f"{far[0]} {far[1]}")
                there = [x, y, next(z for _much, a, b, z in spots if (a, b) == (x, y))]
                if (x, y) in words:
                    self.walking.walk_to(there, 1)
                    with self.tow_down():
                        self.fill(there)
                else:
                    self.walking.walk_to(there)
                    with self.tow_down():
                        self.fill()
                if lots := self.looting.food_seen().get((x // 24, y // 24)):  # the food seen there comes along
                    self.wilds.gather(lots)
                break
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
                chased = self.foes.hostiles(self.game.state(), 20)
                failed[f"{x},{y}"] = now  # the next best place, unless something is after him
                self.notes.trips_file.write_text(json.dumps(self.notes.trips))
                if chased or not self.errands.chosen and not self.desperate:
                    break
        self.errands.over()
        if self.walking.dragged:  # to the store itself, before anything else is done at home
            self.house.home()
            self.walking.let_go(self.game.state()["pos"] == self.notes.store_tile())
        self.gear.stash()
        if self.bagged:  # it hinders in a fight, and is worn for the water alone
            self.work.undisturbed("takeoff duffel bag")
            self.bagged = False
        self.house.to_den()
        self.body.needs()

    def too_big(self):
        """The largest empty can or jug that stayed on the floor because no bag takes it, unless one as large came along. Aug 29: a can
        of ten litres did not go into a sling of ten, and the walk of two hours brought home one and a quarter."""
        size = lambda n: next((much for kind, much in self.HOLDS.items() if kind in n), 0)
        here = [n for i in self.game.ask("look 1").get("items", []) if (i.get("dx"), i.get("dy")) == (0, 0) for n in i["names"]]
        left = re.sub(r"^\d+ x ", "", max((n for n in here if self.EMPTY.search(n)), key=size, default=""))
        return left if size(left) > max(3, *map(size, self.empties(False)), 0) else None

    @contextmanager
    def tow_down(self):
        """What was dragged to the water lies beside him while he fills it, and comes along again."""
        load = self.walking.dragged
        self.walking.let_go()
        try:
            yield
        finally:
            if load:
                self.walking.grab(*load)

    def big_bag(self):
        """Put on a duffel bag from the store for the empty jugs: no pocket holds more than one of them."""
        names = [n for i in self.game.ask("look 1").get("items", []) for n in i["names"]]
        jugs = sum(int(m[1] or 1) for n in names if (m := re.match(r"(?:(\d+) x )?gallon jug$", n)))
        jugs += 2 * any(re.search(r"jerrycan$", n) for n in names)
        if jugs > 1 and any(re.search(r"duffel bag$", n) for n in names):
            self.bagged = bool(self.work.undisturbed("wear duffel bag"))
        if not self.bagged:  # bottles do not fit into a jumpsuit either
            self.gear.wear_bag()

    def large_first(self):
        """The small bottles on him make room for the jugs that lie here. Aug 22: 7.5 L of jugs stayed at home, for the only bag was
        full of bottles, and a walk of two hours brought 2.7 L."""
        lying = [n for i in self.game.ask("look 1").get("items", []) for n in i["names"]]
        if not any(re.match(r"(?:\d+ x )?(?:(?:half )?gallon jug|(?:\w+ )?jerrycan)$", n) for n in lying):
            return
        names = [n.strip() for line in self.game.ask("inv").get("inventory", []) for n in re.split(r", |: ", line)]
        if spare := self.packed_bags():
            self.work.undisturbed("drop " + ", ".join(spare))
            self.game.say("what is packed in the bag makes room for the jugs: " + ", ".join(spare))
        drinks = {self.foes.short(n.split(" > ")[0]) for n in names if re.search(r" > .*clean water", n)}  # what he drinks on the way
        small = {}
        for n in names:
            if m := re.match(r"(?:(\d+) x )?([^>]*?)[⁺ ]*(?:> (?:[\d.]+ ?m?L )?water)?$", n):
                if self.EMPTY.search(m[2]) and not re.search("gallon|jerrycan", m[2]) and m[2] not in drinks:
                    small[m[2]] = small.get(m[2], 0) + int(m[1] or 1)
        if small:
            self.work.undisturbed("drop " + ", ".join(f"{n} {name}" for name, n in small.items()))
            self.game.say("the small bottles make room for the jugs: " + ", ".join(small))

    def packed_bags(self):
        """Bags carried inside the worn one, by what lies in them, for their own name is that of the worn one too. Aug 23: a second
        sling with one lantern in it filled half of the first, and the jugs stayed at home."""
        spare = []
        for line in self.game.ask("inv").get("inventory", []):
            worn, _, packed = line.partition("]: ")
            for name in packed.split(", "):
                if BAG.search(name.split(" > ")[0]):
                    name = self.foes.short(name.split(" > ")[-1])
                    if not (BAG.search(name) and name in worn):  # an empty one of the same name cannot be told from it
                        spare.append(name)
        return spare

    def water_trip(self):
        self.provide(True)
        self.kitchen.serve()

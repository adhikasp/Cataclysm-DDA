"""Fire: wood, lighting, feeding, and keeping it from the house."""
import re

from .part import Died, Part, Stop


class Fire(Part):
    """Fire: wood, lighting, feeding, and keeping it from the house."""

    HEARTH = "oven", "fireplace", "wood stove", "brazier", "fire ring"
    BILLETS = ("splintered wood", "small wood block", "straight stick", "stick")  # a fire burns all that lies in it, so these are counted out
    FUEL = re.compile(r"(?:\|. |\\. |\|\\ )?(?:(\d+) x )?(splintered wood|small wood block|straight stick|stick|long stick|plank)\b")
    WOOD = BILLETS + ("long stick", "plank", "wooden panel")
    DRILL = "bow fire drill"  # a stick and a splinter; five minutes of rubbing
    STARTERS = "lighter", "matchbook", "matchbox", "survival match", "flint and steel", "fire piston", "pump fire drill", DRILL
    DRY = DRILL, "pump fire drill", "flint and steel", "fire piston"  # a spark or a glow, which catches only in tinder
    TINDER = "handful of leaves", "twig", "withered plant", "pile of straw", "napkin"
    PLANKS = 12  # as many are dragged at once
    seen_from = 0, 0  # from which side of the fire place the last young tree was seen
    TREES = 45  # steps from the fire place to a young tree by day, when wood is stocked: the near ones are soon used up

    def start(self):
        self.fire_side = None  # while he cooks at a fire away from the store, that tile stands for it
        self.dousing = False
        self.fire_asked = -99

    def wood_on(self, tile):
        look = self.game.ask("look 1")
        at = [int(n) - c for n, c in zip(tile[1:].split(","), look["center"])]
        names = [n for i in look["items"] if [i["dx"], i["dy"]] == at for n in i["names"]]
        return sum(int(m[1] or 1) * {"plank": 3, "long stick": 3, "wooden panel": 9}.get(m[2], 1)
                   for m in (re.match(rf"(?:\W*\s)?(?:(\d+) x )?({'|'.join(self.WOOD)})", n) for n in names) if m)

    def feed(self, tile, wood):
        """Carry wood to the hearth until that much lies there, a plank counts for three."""
        weapon = self.game.state()["wielding"]
        try:
            return self.feed_on(tile, wood)
        finally:
            if weapon != "nothing" and self.guns.plain(self.game.state()["wielding"]) != self.guns.plain(weapon):
                self.gear.recover(self.guns.plain(weapon))  # a plank takes both hands
                self.notes.at_base()

    def lay(self, tile, wood, kind):
        """Put that kind of wood on the hearth up to the amount, and the rest at his feet for the next fire."""
        if kind not in self.BILLETS:
            self.game.ask(f"drop {tile} {kind}")
            self.work.activity("state")
            return
        self.game.ask(f"drop {tile} {max(1, wood - self.wood_on(tile))} {kind}")
        self.work.activity("state")
        if self.game.ask(f"inv {kind}").get("inventory"):
            self.game.ask(f"drop {kind}")
            self.work.activity("state")
        self.notes.note_items(self.game.do("look 2"))

    def feed_on(self, tile, wood):
        failed = set()
        self.gear.lamp_check()
        for kind in self.BILLETS:  # what he carries comes first
            if self.wood_on(tile) < wood and self.game.ask(f"inv {kind}").get("inventory"):
                self.lay(tile, wood, kind)
        feet = "@{},{}".format(*(self.notes.base_tile() or self.game.state()["pos"]))
        while (have := self.wood_on(feet)) + self.wood_on(tile) < wood:  # first a heap: one by one they burn up before the next is there
            if not (todo := self.nearest_wood(tile, feet, failed)):
                break
            _d, x, y, kind = todo
            self.work.undisturbed(f"goto @{x},{y} 1")
            cz = self.game.state()["pos"][2]
            self.notes.seen.pop(f"{x},{y},{cz}", None)
            self.notes.note_items(self.game.do("look 2"))
            if kind not in str(self.notes.seen.get(f"{x},{y},{cz}")):  # the note was old; what lies in reach may be the burnt rest
                continue
            self.lift(x, y, kind)
            self.notes.seen.pop(f"{x},{y},{cz}", None)
            back = self.work.undisturbed(f"goto {feet}")
            self.game.ask(f"drop {kind}")
            self.work.activity("state")
            if self.wood_on(feet) <= have:
                failed.add((x, y))
                self.game.close()
                if not back or len(failed) >= 4:  # each time it fell where it was found, and he went 330 steps from wood to wood
                    break
        laid = self.wood_on(tile)
        for kind in self.WOOD:
            while laid < wood and self.at(feet, kind):
                heap = self.wood_on(feet)
                self.lift(*map(int, feet[1:].split(",")), kind)
                self.lay(tile, wood, kind)
                if self.wood_on(feet) >= heap:
                    self.game.close()
                    break
                laid += heap - self.wood_on(feet)  # not what lies on the hearth: in flames it is burnt wood at once
        return laid >= wood

    def at(self, tile, kind):
        look = self.game.ask("look 1")
        return any([look["center"][0] + i["dx"], look["center"][1] + i["dy"]] == [*map(int, tile[1:].split(","))] and
                   any(re.match(rf"(?:\W*\s)?(?:\d+ x )?{kind}", n) for n in i["names"]) for i in look["items"])

    def nearest_wood(self, tile, feet, failed):
        """(steps, x, y, kind) of the next wood on this floor, None if there is none worth going for."""
        self.notes.note_items(self.game.do("look 25"))
        cz = self.game.state()["pos"][2]
        cx, cy = (int(n) for n in feet[1:].split(","))  # from the fire, where it has to be carried
        todo = []
        for at, names in self.notes.seen.items():  # in the other rooms too
            x, y, z = (int(n) for n in at.split(","))
            away = max(abs(x - cx), abs(y - cy))
            if z == cz and away <= 25 and f"@{x},{y}" not in (tile, feet) and (x, y) not in failed:
                todo += [(away, x, y, kind) for kind in self.WOOD if any(re.match(rf"(\W*\s)?(\d+ x )?{kind}", n) for n in names)]
        if todo and (min(todo)[0] <= 6 or self.far_wood(min(todo))):
            return min(todo)
        return None

    def lift(self, x, y, kind):
        """Into a bag, or in hand what is too long for any."""
        r = {"ok": False}
        if kind in self.BILLETS:
            r = self.game.ask(f"take @{x},{y} {kind}")
            self.work.activity("state")
        if not r["ok"] or "not picked up" in str(r.get("messages")):  # with empty hands the game calls that a success
            held = self.game.state()
            if held["wielding"] != "nothing":
                self.gear.dropped[self.guns.plain(held["wielding"])] = held["pos"]
            r = self.game.ask(f"wield @{x},{y} {kind}")
            if not r["ok"]:
                r = self.game.ask(f"wield {kind}")
            if "Stop wielding" in str(r.get("menu")):
                self.game.ask("pick Drop item")

    def far_wood(self, nearest):
        """Whether to walk out in the dark for wood: the lamp shows him from far, and ten amalgamations came for it once."""
        s = self.game.state()
        if not s.get("outside") or not self.sky.dark(s):
            return True
        away, _x, _y, kind = nearest
        return self.mind.judge(
            "wood_in_the_dark", f"{s['time']}, dark, {s.get('weather')}. {self.foes.describe(s, [])} The next {kind} for the fire lies {away} steps away "
            "in the open. A lamp is needed to find it, and everything around sees the lamp from far.",
            "Go out there for it?",
            {"go": "fetch it with the lamp on", "stay": "leave it: break up something at home, or cook by daylight"}, "stay") == "go"

    def burning(self):
        """Whether the game counts a fire near enough to cook on."""
        r = self.game.ask("recipes cooked meat")
        return "nearby fire" not in str(r.get("cannot_make", {}).get("cooked meat", ""))

    def firewood(self):
        """Cut a young tree beside an outdoor fire, or break up the nearest wooden furniture known in the house;
        false if there is none or it holds."""
        s = self.game.state()
        if self.refuge.kept_in(s) or self.foes.stalked(s):  # he died of this walk, hurt and in the dark
            return False
        if self.cut_tree():
            return True
        self.gear.lamp_check()
        for _ in range(9):
            look = self.game.do("look 15")
            self.notes.note_items(look)
            x, y, z = look["center"]
            near = sorted((max(abs(a - x), abs(b - y)), a - x, b - y)
                          for a, b in self.notes.wooden(z) if (a, b) not in self.combat.holds)
            if not near:
                if self.walking.walk_rooms():
                    continue
                return False
            _d, dx, dy = near[0]
            if any((f["dx"], f["dy"]) == (dx, dy) for f in look["features"]):
                break
            self.work.undisturbed(f"goto @{x + dx},{y + dy} 1")  # in another room
            if self.game.state()["pos"][:2] == [x, y]:
                self.notes.trips["wooden"].pop(f"{x + dx},{y + dy},{z}", None)
        else:
            return False
        self.crafts.smash(f"@{x + dx},{y + dy}")
        self.notes.note_items(self.game.do("look 8"))
        look = self.game.do("look 15")
        gone = not any((look["center"][0] + f["dx"], look["center"][1] + f["dy"]) == (x + dx, y + dy) for f in look["features"])
        if not gone:
            self.combat.holds.add((x + dx, y + dy))
        self.notes.at_base()
        return gone or any(at not in self.combat.holds for at in self.notes.wooden(z))

    def loose_wood(self):
        """Known heaps of wood lying around the fire place but not yet near it, as {(x, y): {kind: how many}}."""
        at, stuck = self.notes.trips["hearth"], self.notes.trips.get("no_haul", [])
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        return {a: lot for a, lot in self.fuel(self.TREES + 20, 15, floor=at[2]).items() if far(a, at) <= self.TREES and
                self.fuel_count({a: lot}) >= 3 and not any(far(a, b) <= 2 for b in stuck) and not self.places.avoided(a[0] // 24, a[1] // 24)}

    def collect(self, side, enough=20):
        """Drag the loose heaps beside the fire place, the nearest first. The twenty that lay around trees broken earlier were never fetched, as
        the store is a floor below, and nothing was boiled for want of wood."""
        brought, left = 0, self.loose_wood()
        while left and self.at_home() < enough and not self.foes.hostiles(self.game.state(), 20):
            a = min(left, key=lambda b: max(abs(b[0] - side[0]), abs(b[1] - side[1])))
            lot = left.pop(a)
            self.work.undisturbed(f"goto @{a[0]},{a[1]}")
            if self.game.state()["pos"][:2] != list(a):
                continue
            self.notes.seen.pop(f"{a[0]},{a[1]},{side[2]}", None)
            if self.walking.grab(", ".join(lot), f"@{side[0]},{side[1]}").get("ok"):
                if self.drag_to(side):
                    brought += self.fuel_count({a: lot})
                self.walking.let_go()
                self.notes.note_items(self.game.do("look 3"))
        return brought

    def at_home(self):
        """How much there is to burn in and around the house."""
        return self.fuel_count(self.fuel(14, floors=True))

    def stock_wood(self, most=4):
        """By day, before it is needed: drag loose wood beside the fire place, then break young trees around it for more."""
        at, cut, brought, held = self.notes.trips["hearth"], 0, 0, set(self.combat.holds)
        with self.errands.meant(), self.crafts.heavy_in_hand(at):
            try:
                self.work.undisturbed(f"goto @{at[0]},{at[1]} 1")
                self.notes.note_items(self.game.do("look 3"))
                side = self.game.state()["pos"]
                if side[2] == at[2]:
                    brought = self.collect(side)
                while cut < most and not (brought and self.at_home() >= 20) and self.game.state()["pos"][2] == at[2] and self.cut_around(side):
                    cut += 1
                    x, y, z = self.game.state()["pos"]
                    for (a, b), lot in self.fuel_here(z, x, y).items():
                        self.work.undisturbed(f"goto @{a},{b}")
                        if self.game.state()["pos"][:2] == [a, b] and self.walking.grab(", ".join(lot), f"@{side[0]},{side[1]}").get("ok"):
                            self.drag_to(side)
                            self.walking.let_go()
                            self.notes.note_items(self.game.do("look 3"))
                    self.work.undisturbed(f"goto @{side[0]},{side[1]}")
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
        if brought:
            self.notes.trips.pop("cook_later", None)
            self.game.say(f"brought {brought} pieces of loose wood to the fire place")
        if not cut and brought and self.at_home() >= 20:
            pass  # enough without
        elif not cut and (why := self.no_cutting(self.game.state())):  # the trees are still there: in an hour again
            self.notes.trips["treeless"] = self.sky.hours(self.game.state()) - 47
            self.game.say(f"no young tree broken: {why}")
        elif not cut:
            stood = self.combat.holds - held  # too strong for him as he is now, hurt or tired: in half a day again
            self.combat.holds -= stood
            self.notes.trips["treeless"] = self.sky.hours(self.game.state()) - (36 if stood else 0)
        else:
            self.notes.trips.pop("cook_later", None)  # put off for want of wood
        self.house.home()
        self.game.say(f"broke {cut} young trees; firewood at home now: {self.at_home()}")

    def cut_around(self, side):
        """Break a young tree seen from beside the hearth, or else from one of the four sides around it: the house and the big trees hide many."""
        x, y = side[:2]
        for spot in sorted([(0, 0), (0, -30), (30, 0), (0, 30), (-30, 0)], key=lambda d: d != self.seen_from):
            if spot != (0, 0):
                self.work.undisturbed(f"goto @{x + spot[0]},{y + spot[1]} 4")
            if self.cut_tree(self.TREES, back=False):
                self.seen_from = spot  # there first for the next one
                return True
        return False

    def fuel_here(self, z, x, y):
        """Known wood within two steps of x,y."""
        out = {}
        for at, names in self.notes.seen.items():
            a, b, c = map(int, at.split(","))
            kinds = [m[2] for n in names if (m := self.FUEL.match(n)) and "burnt" not in n]
            if c == z and max(abs(a - x), abs(b - y)) <= 2 and kinds:
                out[a, b] = list(dict.fromkeys(kinds))
        return out

    def no_cutting(self, s):
        """Why no tree is broken here and now, whether there are any or not; "" if nothing is in the way."""
        near = self.foes.hostiles(s, 20)
        return f"a {near[0]['name']} is {near[0]['dist']} m away" if near else "it is too dark" if s.get("light") != "bright" else \
            "" if s.get("outside") else "not under the open sky"

    def cut_tree(self, far=25, back=True):
        """Break the nearest young tree around the hearth under the open sky: sticks and splinters for the fire."""
        s = self.game.state()
        if self.no_cutting(s):
            return False
        look = self.game.do(f"look {far} young tree")
        x, y, _z = look["center"]
        for f in sorted(look["features"], key=lambda f: max(abs(f["dx"]), abs(f["dy"]))):
            at = x + f["dx"], y + f["dy"]
            if at in self.combat.holds or f["name"] != "young tree":
                continue
            with self.crafts.heavy_in_hand([*at, s["pos"][2]]):  # a spear only breaks its own point on it
                self.walking.walk_to([*at, s["pos"][2]], beside=1)
                self.crafts.smash_on(f"@{at[0]},{at[1]}", "young tree")
            self.notes.note_items(self.game.do("look 8"))
            look = self.game.do("look 12 young tree")
            if any((look["center"][0] + g["dx"], look["center"][1] + g["dy"]) == at for g in look["features"]):
                self.combat.holds.add(at)
                continue
            if back:
                self.notes.at_base()
            return True
        return False

    def starter(self, dx=None, dy=None):
        """What lights a fire, out of his pockets; @p dx, dy: it is lit there. In August the lighter ran dry, and for two days no water
        was boiled, with a matchbox and a flint and steel in the store."""
        for name in self.STARTERS:
            if not self.gear.carried(name):
                continue
            if "Light where" in self.game.question(self.game.ask(f"use {name}")):  # one that is empty does not ask
                self.game.ask("act QUIT" if dx is None else "act " + self.combat.STEPS[dx, dy])
                return name
        return None

    def take_starter(self):
        """Before he goes to the fire: whatever lights one, from the store, or else a fire drill is carved; and tinder with it."""
        name = self.starter() or self.stored_starter()
        if not name:
            try:
                self.crafts.make(self.DRILL)
            except Died:
                raise
            except Stop as why:
                self.game.say(f"no {self.DRILL}: {why}")
            name = self.starter()
        if name in self.DRY:
            self.take_tinder()
        return bool(name)

    def stored_starter(self):
        for name in self.STARTERS:
            if name in str(self.game.ask(f"look 1 {name}").get("items")):
                self.game.ask(f"take {name}")
                if able := self.starter():
                    self.game.say(f"a fire is lit with the {able} from now on")
                    return able
        return None

    def take_tinder(self, count=4):
        """Every try burns one. With 52 handfuls of leaves in the store she struck the flint four times over bare wood, and went home
        with the raw water."""
        if any(self.gear.carried(dry) for dry in self.TINDER):
            return True
        for dry in self.TINDER:
            if dry in str(self.game.ask(f"look 1 {dry}").get("items")) and (
                    self.game.ask(f"take {count} {dry}").get("ok") or self.game.ask(f"take {dry}").get("ok")):
                return True
        self.game.say("no tinder in the store for a spark to catch in")
        return False

    def light(self, tile, wood=4):
        """A fire on the hearth with that much wood."""
        while not self.feed(tile, wood) and not self.wood_on(tile):
            if not self.firewood():
                self.notes.trips["woodless"] = [self.sky.hours(self.game.state()), self.fuel_count(self.fuel(14, floors=True))]
                raise Stop("no wood in the house")
        for _ in range(4):
            hx, hy = (int(n) for n in tile[1:].split(","))
            x, y, _z = self.game.state()["pos"]
            if (hx - x, hy - y) not in self.combat.STEPS:  # called away meanwhile; never strike a light anywhere else
                self.notes.at_base()
                x, y, _z = self.game.state()["pos"]
                if (hx - x, hy - y) not in self.combat.STEPS:
                    raise Stop("not beside the hearth, so no fire is lit")
            if self.burning():
                return
            if not self.starter(hx - x, hy - y):
                raise Stop("nothing to light a fire with")
            self.work.activity("state")
        raise Stop("the fire does not catch")

    def cool_off(self):
        """Heat takes a third of the speed: away from the hearth, and out of the thick clothes, until it is over."""
        s = self.game.state()
        hot = lambda s: re.search("hot|scorch|blaz", s.get("warmth") or "", re.I)
        if not hot(s) or self.walking.away(s) or self.foes.hostiles(s, 20) or self.sky.hours(s) - self.notes.trips.get("cooled", -99) < 1:
            return
        self.notes.trips["cooled"] = self.sky.hours(s)
        self.house.to_den()
        before, here = s["speed"], self.game.state()["pos"]
        with self.gear.coat_off(self.gear.THICK, f"@{here[0]},{here[1]}"):
            for _ in range(12):
                self.game.do("act pause 300")
                s = self.game.state()
                if not hot(s) or self.foes.hostiles(s, 15):
                    break
        self.game.say(f"cooled off: speed {before} -> {self.game.state()['speed']}, {s.get('warmth') or 'comfortable'}")

    def fire_watch(self, look):
        """Flames in the house outside the hearth: what to do about them is for whoever watches to say."""
        home = self.notes.base_tile()
        if not home or "center" not in look or look["center"][2] != home[2]:
            return
        cx, cy, _z = look["center"]
        at = lambda f: (cx + f["dx"], cy + f["dy"])
        hearths = {at(f) for f in look.get("features", []) if any(w in f["name"] for w in self.HEARTH)}
        fires = sorted({at(f) for f in look.get("features", []) if re.search(r"DANGER: (small |raging )?fire$", f["name"])
                        and max(abs(at(f)[0] - home[0]), abs(at(f)[1] - home[1])) <= 14} - hearths)
        now = self.sky.hours(self.game.state())
        if not fires or 0 <= now - self.fire_asked < .05:
            return
        self.fire_asked = now
        if self.mind.handback("fire at home", f"{len(fires)} tiles burn in or beside the house, outside the hearth: {fires[:8]}",
                         {"put_out": "fetch the extinguisher and spray, the nearest flame first",
                          "leave": "carry on, it is no danger"}, self.foes.describe(self.game.state(), []), "put_out")[0] == "put_out":
            with self.machine.danger():
                self.douse(hearths)

    def douse(self, hearths):
        """Spray what burns near by, from the next tile; stops when hurt, when it is out, or when the spray is."""
        weight = {"DANGER: small fire": 1, "DANGER: fire": 2, "DANGER: raging fire": 3}
        self.dousing = True
        try:
            x, y, _z = self.game.state()["pos"]
            if "small fire extinguisher" not in str(self.game.ask("inv extinguisher").get("inventory")):
                self.notes.at_base()
                self.game.ask("take small fire extinguisher")
                self.work.activity("state")
                self.game.ask(f"goto @{x},{y}")
            for _ in range(20):
                look = self.game.ask("look 9")
                cx, cy, _z = look["center"]
                fires = {(f["dx"], f["dy"]): weight[f["name"]] for f in look["features"] if f["name"] in weight
                         and (cx + f["dx"], cy + f["dy"]) not in hearths}
                if not fires:
                    self.game.say("the fire is out")
                    return True
                if self.body.worst_hp(self.game.state()) < 3:
                    break
                if near := [k for k in fires if k in self.combat.STEPS]:
                    r = self.game.ask("use small fire extinguisher")
                    if r.get("category") != "DIRECTION":
                        break
                    self.game.ask("act " + self.combat.STEPS[max(near, key=fires.get)])
                    continue
                for dx, dy in sorted(fires, key=lambda k: max(map(abs, k))):
                    self.game.ask(f"goto {dx} {dy} 1")
                    if self.game.state()["pos"][:2] != [cx, cy]:
                        break
                else:
                    break
            self.game.say("the fire still burns")
            return False
        finally:
            self.dousing = False

    def next_wood(self, walked, most=12):
        """The forest tile next to here that he has not been on, for walking on through a wood; None at its end."""
        x, y = (p // 24 for p in self.game.state()["pos"][:2])
        seen = self.game.do("overmap 2")
        rows, swamps = seen["overmap"], [[x + dx, y + dy] for name, dx, dy in seen.get("places", []) if "swamp" in name]  # the same letter
        mid = len(rows) // 2
        woods = [[x + cx - mid, y + cy - mid] for cy, row in enumerate(rows) for cx, c in enumerate(row) if c == "F"]
        woods = [w for w in woods if w not in swamps]
        now = self.sky.hours(self.game.state())
        woods = [w for w in woods if w not in walked and not self.places.avoided(*w) and not self.wilds.bare(*w, now) and
                 max(abs(w[0] - walked[0][0]), abs(w[1] - walked[0][1])) <= self.wilds.LEASH]  # not ever further into the wild
        return min(woods, key=lambda w: abs(w[0] - x) + abs(w[1] - y), default=None) if len(walked) < most else None

    def woodless(self):
        """Nothing to burn was found within the last half day, and none has come into the house since."""
        at, had = self.notes.trips.get("woodless") or (-99, 0)
        return 0 <= self.sky.hours(self.game.state()) - at < 12 and self.fuel_count(self.fuel(14, floors=True)) <= had

    def fuel(self, near, far=0, floors=False, floor=None):
        """Known wood on the floor of the store, or on that @p floor, or on all, between so many tiles from it, as {(x, y): {kind: how many}}."""
        hx, hy, hz = self.notes.base_tile()
        out = {}
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            if (floors or z == (hz if floor is None else floor)) and far <= max(abs(x - hx), abs(y - hy)) <= near:
                for n in names:
                    if (m := self.FUEL.match(n)) and "burnt" not in n:
                        lot = out.setdefault((x, y), {})
                        lot[m[2]] = lot.get(m[2], 0) + int(m[1] or 1)
        return out

    def fuel_count(self, lots):
        """How much that is to burn, a plank counts for three; a meal takes about five, an evening of cooking ten to twenty."""
        return sum(n * (3 if kind in ("plank", "long stick") else 1) for lot in lots.values() for kind, n in lot.items())

    def wood_need(self, here):
        """Why wood is wanted, with what waits for a fire."""
        if here >= 5:
            return f"only {here} pieces are left (without a fire no cooking and no boiled water)"
        raw, clean = self.water.glasses(False), self.water.glasses(True)
        return ((f"almost nothing is left to burn ({here} pieces)" if here else "nothing is left to burn, so nothing can be cooked") +
                (f", and {raw} glasses of raw water stand at home that make ill unless they are boiled, with only {clean} clean ones to drink: "
                 "this comes before more food" if raw and clean < 4 else ""))

    def wood_rounds(self):
        """Where wood was seen lying, when little is left at home, as (facts, what to call)."""
        here, out = self.at_home(), []
        loose = self.fuel_count(self.loose_wood()) if self.notes.trips.get("hearth") and here < 20 else 0
        if loose >= 6:
            out.append((f"bring firewood to the fire place at home: about {loose} pieces lie loose within {self.TREES} steps of it, and if that is not "
                        f"enough young trees are broken: {self.wood_need(here)}; an hour or so", self.stock_wood))
        elif self.notes.trips.get("hearth") and here < 20 and not 0 <= self.sky.hours(self.game.state()) - self.notes.trips.get("treeless", -99) < 48:
            out.append((f"break young trees around the fire place at home, for firewood: {self.wood_need(here)}; "
                        f"an hour or so, never more than {self.TREES + 30} steps from the house", self.stock_wood))
        lots = {at: {kind: n for kind, n in lot.items() if kind != "long stick"} for at, lot in self.fuel(110, 15).items() if not self.places.avoided(at[0] // 24, at[1] // 24)}
        for x, y in self.notes.trips.get("no_haul", []):  # planks that stuck there once, behind a window
            for at in [a for a in lots if max(abs(a[0] - x), abs(a[1] - y)) <= 2]:
                lots[at].pop("plank", None)
        lots = {at: lot for at, lot in lots.items() if lot}
        if here >= 20 or not lots:
            return out
        hx, hy = self.notes.base_tile()[:2]
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        def brings(group):
            """One walk brings what fits the bags and a dozen planks, dragged."""
            return min(40, sum(n for lot in group.values() for kind, n in lot.items() if kind != "plank")) + \
                3 * min(self.PLANKS, sum(lot.get("plank", 0) for lot in group.values()))

        best = lambda at: brings({a: lot for a, lot in lots.items() if far(a, at) <= 12}) / (40 + far(at, (hx, hy)))
        while lots and len(out) < 2:
            mid = max(lots, key=best)
            group = {a: lot for a, lot in lots.items() if far(a, mid) <= 12}
            lots = {a: lot for a, lot in lots.items() if a not in group}
            if brings(group) >= 6 and (facts := self.places.way_facts(mid[0] // 24, mid[1] // 24)):
                out.append((f"fetch firewood: about {brings(group)} pieces can be brought from {far(mid, (hx, hy))} m away and only {here} are left in the "
                            f"house (without a fire no cooking and no boiled water), {facts}", lambda group=group: self.gather_wood(group)))
        return out

    def drag_to(self, goal):
        """Walk there with what follows him. One walk ends where sight ends, so it is taken up again while it gets on."""
        for _ in range(12):
            before = self.game.state()["pos"]
            self.work.undisturbed(f"goto @{goal[0]},{goal[1]}")
            if (now := self.game.state()["pos"])[:2] == list(goal[:2]):
                return True
            if now == before:
                return False
        return False

    def drag_planks(self, piles, home):
        """From the farthest pile to the nearest, each added to what already follows, then home; says how many came along."""
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        z, got, at, stuck = self.game.state()["pos"][2], 0, None, []
        while piles and got < self.PLANKS:
            nearer = [p for p in piles if at is None or far(p, home) <= far(at, home) + 2]
            if not nearer:
                break
            goal = max(nearer, key=lambda p: far(p, home)) if at is None else min(nearer, key=lambda p: far(p, at))
            n = piles.pop(goal)
            if at is None:
                self.walking.go(f"@{goal[0]},{goal[1]}")
            elif not self.drag_to(goal):
                continue
            if self.walking.grab("plank", f"@{home[0]},{home[1]}")["ok"]:
                got, at = got + n, goal
                stuck.append(list(goal))
            self.notes.seen.pop(f"{goal[0]},{goal[1]},{z}", None)
        if not got:
            return 0
        self.drag_to(home)
        x, y = self.game.state()["pos"][:2]
        self.walking.let_go()
        self.notes.note_items(self.game.do("look 12"))
        # they stop at a window or a fence without a word: only what lies round him now has come along
        came = far((x, y), home) <= 14 and any("plank" in lot and far(p, (x, y)) <= 1 for p, lot in self.fuel(16).items())
        if not came:
            self.notes.trips.setdefault("no_haul", []).extend(stuck)
        self.game.say(f"dragged {got} planks, " + ("they are home" if came else "they got stuck on the way"))
        return got

    def gather_wood(self, group):
        """What fits the bags goes in; planks, which fit in none, are dragged home behind him."""
        self.notes.keep_save()
        self.gear.wear_bag()
        self.gear.full_bags = False
        home = self.notes.base_tile()
        with self.errands.meant():
            try:
                left = {at: lot for at, lot in group.items() if set(lot) - {"plank"}}
                while left and not self.gear.full_bags and self.gear.load() < 115:
                    x, y = self.game.state()["pos"][:2]
                    at = min(left, key=lambda a: max(abs(a[0] - x), abs(a[1] - y)))
                    self.walking.go(f"@{at[0]},{at[1]}")
                    self.wilds.gather([(*at, [k for k in left.pop(at) if k != "plank"])])
                    self.notes.note_items(self.game.do("look 12"))
                stuck = self.notes.trips.get("no_haul", [])
                planks = {at: n for at, lot in self.fuel(110, 15).items() if at in group and (n := lot.get("plank", 0))
                          and not any(max(abs(at[0] - x), abs(at[1] - y)) <= 2 for x, y in stuck)}
                if planks:
                    self.drag_planks(planks, home)
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
            finally:
                self.gear.full_bags = False
        self.house.home()
        self.gear.stash()
        self.notes.note_items(self.game.do("look 12"))
        self.game.say(f"firewood in the house now: {self.fuel_count(self.fuel(14))}")

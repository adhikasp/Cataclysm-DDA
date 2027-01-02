"""Making, building and taking apart."""
import re
from contextlib import contextmanager

from .part import Died, Part, Stop
from .skills import skill
from .tables import BAG


class Crafts(Part):
    """Making, building and taking apart."""

    HEAVY = r"sledge ?hammer|Halligan bar|fire axe|wood axe|crowbar|baseball bat|sturdy stick|(?<!in progress )(?:large )?wooden club|cudgel"
    WOODEN = r"wooden chair|^(coffee |pool )?table|desk|dresser|bookcase|wardrobe|stool|^bed( frame)?$|sofa|entertainment|" \
             r"^bench|crate|cupboard|^counter|glass front cabinet|speaker cabinet"  # what they hold stays on the floor

    @skill("build TILE NAME...")
    def build(self, tile, name):
        """Walk up to the tile @x,y and build there until it is done."""
        for _ in range(20):  # a cough is enough to interrupt it
            first, at = len(self.game.messages), self.game.do(f"goto {tile} 1").get("pos")
            if not self.work.undisturbed(f"build {tile} {name}", 1):
                # no meal and no fight led away from it; after a fight he may stand here again, and a desk was left half apart
                if self.game.state()["pos"] == at and (not self.work.disturbed or self.house.later()):
                    break
                continue
            if any("finished construction" in m for m in self.game.messages[first:]):
                self.game.say(f"built {name} at {tile}")
                return
            if self.work.missing and not self.fetch_parts(tile):
                break
        self.game.say(f"not built: {self.work.missing or 'interrupted, see `state`'}")

    def fetch_parts(self, tile):
        """Drag one missing part of a construction next to it, from the nearest place where it was seen."""
        short = re.search(r"components are missing: (.*)", self.work.missing)
        if not short:
            return False
        self.notes.note_items(self.game.do("look 20"))
        x, y = (int(n) for n in tile.lstrip("@").split(","))
        z = self.game.state()["pos"][2]
        for part in short[1].split(" and "):
            for one in part.split(" or "):  # "4 planks" is listed as "4 x plank"
                want = re.sub(r"^\d+ ", "", one.strip())
                want = want[:-1] if want.endswith("s") else want
                heaps = []
                for key, names in self.notes.seen.items():
                    ix, iy, iz = (int(n) for n in key.split(","))
                    away = max(abs(ix - x), abs(iy - y))
                    if iz == z and 5 < away < 40 and any(re.fullmatch(rf"(\d+ x )?{re.escape(want)}s?", n)
                                                         for n in names):
                        heaps.append((away, ix, iy))
                for away, ix, iy in sorted(heaps):
                    if away > 12 and self.house.later():  # for three planks he went out to the next house, past a boomer
                        return False
                    lay, self.notes.seen[f"{ix},{iy},{z}"] = self.notes.seen[f"{ix},{iy},{z}"], []  # what is left shows in the next look
                    beside = self.game.do(f"goto {tile} 1")["pos"]
                    try:
                        self.walking.haul(f"@{ix},{iy}", f"@{beside[0]},{beside[1]}", want)
                        return True
                    except Died:
                        raise
                    except Stop as e:  # used up since it was seen there, or never reached
                        if self.game.state()["pos"][:2] == [ix, iy]:
                            self.game.say(f"no {want} at @{ix},{iy} any more: {e}")
                        else:
                            self.notes.seen[f"{ix},{iy},{z}"] = lay
                            self.game.say(f"no {want} from @{ix},{iy}: {e}")
        return False

    @skill("smash TILE")
    def smash(self, tile):
        """Break what stands on @x,y to pieces with the heaviest thing he carries: planks, nails and firewood."""
        with self.heavy_in_hand([*map(int, tile.lstrip("@").split(",")), self.game.state()["pos"][2]]):
            return self.smash_on(tile)

    @contextmanager
    def heavy_in_hand(self, there):
        """Inside, something heavy to smash with is in his hand if there is one, and he is on the floor of there; his weapon after that again."""
        s = self.game.state()
        before = self.guns.plain(s["wielding"])
        mine = "; ".join(w for w in self.game.ask("gear").get("weapons", []) if "(carried)" in w or "(wielded)" in w)
        heavy = re.search(self.HEAVY, before) or re.search(self.HEAVY, mine) or self.fetch_heavy()
        swapped = heavy and not re.search(self.HEAVY, before)
        if swapped:
            self.gear.dropped[before] = self.game.state()["pos"]
            self.gear.wield(heavy[0])
        try:
            self.walking.to_floor(s["pos"])  # the search for something heavy may have led downstairs, and a tree is too far from there
            self.walking.to_floor(there)
            yield
        finally:
            if swapped and before != "nothing":
                self.gear.recover(before)

    def fetch_heavy(self):
        """Go to where something heavy lies in the house: it is too long for a bag, so it is taken in hand there."""
        px, py, pz = self.game.state()["pos"]
        near = []
        for at, names in self.notes.seen.items():
            x, y, z = (int(n) for n in at.split(","))
            found = re.search(self.HEAVY, "; ".join(names))
            if found and abs(z - pz) <= 1 and max(abs(x - px), abs(y - py)) <= 15:  # the store may be a cellar
                near.append((abs(z - pz), max(abs(x - px), abs(y - py)), f"@{x},{y}", z, found))
        if not near and (store := self.notes.store_tile()) and abs(store[2] - pz) <= 1 and max(abs(store[0] - px), abs(store[1] - py)) <= 15:
            near = [(0, 0, f"@{store[0]},{store[1]}", store[2], None)]  # nothing is known of, and home is where such things are kept
        for _floor, _far, at, z, found in sorted(near, key=lambda n: n[:3]):
            if not self.walking.to_floor([*map(int, at[1:].split(",")), z]):
                continue
            self.work.undisturbed(f"goto {at} 1")
            lies = self.game.do(f"look 1 {found[0]}" if found else "look 1")
            found = re.search(self.HEAVY, "; ".join(n for i in lies["items"] for n in i["names"]))
            self.game.say(f"something heavy at {at}: {found[0] if found else 'nothing'}")
            if found:
                return found
            self.notes.note_items(self.game.do("look 2"))  # somebody took it
        return None

    def smash_on(self, tile, name=""):
        """What is no furniture, as a young tree, is only listed when it is asked for by name."""
        x, y = (int(n) for n in tile.lstrip("@").split(","))

        def standing():
            look = self.game.do(f"look 15 {name}".strip())  # as far as whoever sends him here has looked
            here = {(look["center"][0] + f["dx"], look["center"][1] + f["dy"]): f["name"] for f in look["features"]}
            return look["center"], here.get((x, y))

        what = standing()[1]
        self.game.do(f"goto {tile} 1")
        if not (what := what or standing()[1]):  # from the stairs, with the heavy thing in hand, no wall is seen through
            raise Stop(f"no furniture in sight at {tile}")
        for _ in range(4):
            (px, py, _z), now = standing()
            if now != what:
                break
            if self.body.bars(self.game.state()["stamina"]) < 2:  # without breath nothing breaks, and the heat only grows
                self.body.rest(30, 4)
            if (x - px, y - py) not in self.combat.STEPS:
                raise Stop(f"cannot get next to {tile}")
            self.game.ask("act smash")
            r = self.game.ask(f"act {self.combat.STEPS[x - px, y - py]}")
            if r.get("category") == "YESNO":  # "Keep smashing until destroyed?"
                self.work.activity("act YES")
        left = [n for i in self.game.do("look 2")["items"] if (px + i["dx"], py + i["dy"]) == (x, y) for n in i["names"]
                if re.search("plank|nail|wood|metal|wire|pipe|glass|sheet", n)]  # what it broke into
        self.game.say(f"{'still standing:' if standing()[1] == what else 'smashed'} {what}, there: {', '.join(left)}")

    @skill("make WHAT...")
    def make(self, what, fresh=False):
        """Craft "[N] NAME" where you stand, or go on with one lying half done: with fresh those are left alone,
        as water half boiled, which only a fire finishes."""
        half = f"in progress {re.sub(r'^[0-9]+ +', '', what)}"
        x, y, z = self.game.state()["pos"]

        def halves():
            return str(self.game.ask(f"look 20 {half}")["items"]).count(half) + str(self.game.ask("inv")).count(half)

        old = halves() if fresh else 0

        def begun():
            return halves() > old

        def back():
            """A drink in between was down in the store: a spear half hardened in the fire, out of sight from there, passed for made."""
            if self.house.sheltering:
                return False
            if self.game.state()["pos"] != [x, y, z]:
                self.walking.to_floor([x, y, z])
                self.game.do(f"goto @{x},{y}")
            self.house.own_door()  # a fight, or the body pulped in the doorway, left it open
            px, py, pz = self.game.state()["pos"]
            return pz == z and max(abs(px - x), abs(py - y)) <= 1

        def go_on():
            back()
            lies = self.game.ask(f"look 20 {half}")
            at = [(px + i["dx"], py + i["dy"]) for px, py, *_ in [lies.get("center") or (x, y)] for i in lies["items"] if half in str(i["names"])]
            if at and all(max(abs(a - x), abs(b - y)) > 1 for a, b in at):  # begun in another room, out of reach from here
                a, b = min(at, key=lambda t: max(abs(t[0] - x), abs(t[1] - y)))
                self.game.do(f"goto @{a},{b} 1")
                self.game.ask(f"take @{a},{b} {half}")
            self.game.do(f"goto @{x},{y}")  # a fight may have led away from it, and from the fire
            self.work.undisturbed(f"use {half}", back=back)

        with self.gear.lamp_at_home():  # nobody sews in the dark
            self.house.own_door()  # forty minutes over the water with the den open behind him: a zombie had his arm, and then a boomer
            if begun():
                go_on()
            else:
                r = self.game.ask(f"make {what}")
                if "rotten components" in str(r):
                    self.game.ask("act NO")
                    self.game.close()
                    raise Stop(f"only rotten things left for {what}")
                if not r["ok"]:
                    raise Stop(f"cannot make {what}: {r.get('error', '')}")
                self.work.undisturbed("state", again=f"use {half}", back=back)
            for _ in range(4):  # an interruption looks like the end of it
                if not back() or not begun() or "continue crafting" in self.work.missing:
                    break
                go_on()
        done = back() and not begun()
        self.game.say(f"{'made' if done else 'not finished:'} {what}")
        return done

    @skill("outfit")
    def outfit(self):
        """What a bare house and the grass around it still give, once a day: an edge from a flaking rock, with it
        bandages and a bag from a flag, and a stake from a plank. Two weeks were played with a bent pipe over all that."""
        s = self.game.state()
        if self.notes.trips.get("outfit") == s["date"] or self.sky.dark(s) or self.body.unfit(s) or self.body.worst_hp(s) < 3 or not self.notes.base_tile():
            return
        self.notes.trips["outfit"] = s["date"]
        x, y, _z = self.notes.base_tile()
        self.walking.to_floor([x, y, 0])
        look = self.game.do("look 30")
        if self.foes.hostiles(self.game.state(), 30):
            return self.house.to_den()
        cx, cy, _z = look["center"]

        def near(kind, pattern):
            tiles = []
            for i in look[kind]:
                names = i.get("names") or [i.get("name", "")]
                if any(re.search(pattern, n.split(" > ")[0]) for n in names):
                    tiles.append((max(abs(i["dx"]), abs(i["dy"])), f"@{cx + i['dx']},{cy + i['dy']}"))
            return [at for _far, at in sorted(tiles)]

        def get(what):
            for at in near("items", what):
                if self.game.do(f"goto {at} 1").get("ok") and self.game.ask(f"take {at} {what}").get("ok"):
                    return True
            return False
        try:
            if self.body.carried_bandages() < 4 and (cloth := near("items", r"\bflag$")):
                if not re.search(r"knife|scissors|sharp rock|shears|scalpel|cleaver|machete|razor", str(self.game.ask("inv"))) and \
                        not get("sharp rock") and get("flaking rock"):
                    self.make("sharp rock")
                    self.game.ask("take sharp rock")  # with something in hand it lies on the ground
                if self.work.undisturbed(f"goto {cloth[0]}"):
                    self.apart("flag")
                    self.body.bandages(12)
                    if not any(BAG.search(t.split(" > ")[0]) for t in self.game.ask("gear").get("worn", [])):
                        self.make("makeshift sling")
                        self.gear.wear_bag()
            blows = [float(m[1]) for t in self.game.ask("gear").get("weapons", []) if (m := re.search(r"Vs. Agile ([\d.]+)", t))]
            if max(blows, default=0) < 2.2:
                planks = near("items", r"(^|\d x )plank$")
                if not planks and (bench := near("features", "^(bench|wooden crate|pallet)$")):
                    self.smash(bench[0])
                    planks = bench
                if planks and self.work.undisturbed(f"goto {planks[0]} 1"):
                    self.make("pointy stick")
                    self.gear.arm()
        except Died:
            raise
        except Stop as why:
            self.game.say(f"outfit: {why}")
        self.house.to_den()

    @skill("cut NAME...")
    def cut(self, name):
        """Cut one up with scissors or a knife at hand."""
        for tool in ("office scissors", "scissors", "X-Acto knife", "steak knife"):
            r = self.game.ask(f"use {tool}")
            if r["ok"]:
                break
        if "Cut up" in str(r.get("menu")):
            r = self.game.ask("pick Cut up")
        if r.get("category") != "INVENTORY" or not self.game.choose(rf"\b{name}\b", r):
            self.game.close()
            raise Stop(f"cannot cut up {name}")
        self.work.activity("state")

    @skill("apart NAME...")
    def apart(self, name):
        """Take one apart that lies at hand: a bedsheet gives eleven cotton sheets, each of them a bandage."""
        with self.gear.lamp_at_home():
            self.work.activity(f"apart {name}")

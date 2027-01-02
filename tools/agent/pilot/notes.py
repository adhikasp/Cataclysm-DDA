"""What is remembered between skills: places, dangers, people, and where home is."""
import json
import re
import shutil

from kept import keep
from .part import Part, Stop
from .skills import skill
from .tables import danger_of


def lying(seen, look):
    """Put into `seen` what a look shows, for the autopilot as well as for what is done by hand."""
    cx, cy, cz = look["center"]
    for dx in (-1, 0, 1):  # what lay within reach and is not listed any more has been taken or burned
        for dy in (-1, 0, 1):
            seen.pop(f"{cx + dx},{cy + dy},{cz}", None)
    for i in look["items"]:
        seen[f"{cx + i['dx']},{cy + i['dy']},{cz}"] = i["names"] + i.get("inside", [])


class Notes(Part):
    """What is remembered between skills: places, dangers, people, and where home is."""

    def start(self):
        at = self.state_dir
        self.seen_file, self.trips_file = at / "seen.json", at / "trips.json"
        self.base_file, self.den_file, self.post_file = at / "base.json", at / "den.json", at / "post.json"
        self.seen, self.trips = {}, {"visited": {}, "hazards": []}
        for name in ("seen", "trips"):
            try:
                setattr(self, name, json.loads((at / f"{name}.json").read_text()))
            except (OSError, ValueError):
                pass
        self.hours_to_settings()

    def hours_to_settings(self):
        """When to go out once stood among the notes; it is a setting of the character now."""
        if (when := self.trips.pop("hours", None)) and "hours" not in self.character.settings:
            self.character.set("hours", when)

    def theirs(self, r):
        """Others live here and mind: leave what is theirs alone, now and later."""
        asked = " ".join(re.findall(r"\w+", self.game.question(r)))  # the lines are broken anywhere
        taken = re.search("considered stealing from (.+?) continue", asked)
        owner = taken or re.search("in the territory of (.+?) they probably won t appreciate", asked)
        if r.get("category") != "YESNO" and not taken or not owner:
            return r
        pos = self.game.ask("state")["pos"]
        self.belongs_to(owner[1], *pos[:2])
        return {**self.game.ask("act NEVER" if taken else "act NO"), "stopped": f"it belongs to {owner[1]}"}

    def belongs_to(self, owner, x, y):
        if not self.owned(x, y):
            self.trips.setdefault("owned", {})[f"{x // 24},{y // 24}"] = owner
            self.game.say(f"what is here belongs to {owner}: leaving it alone")

    def owned(self, x, y):
        return f"{x // 24},{y // 24}" in self.trips.get("owned", {})

    def keep_notes(self):
        self.seen_file.write_text(json.dumps(self.seen, ensure_ascii=False))
        self.trips_file.write_text(json.dumps(self.trips))
        self.game.tally_file.write_text(json.dumps(self.game.tally))

    def load_notes(self):
        self.seen = json.loads(self.seen_file.read_text().replace("\xa0", " "))  # written before the game sent plain spaces
        self.trips = json.loads(self.trips_file.read_text())
        self.character.reread()
        self.hours_to_settings()
        self.foes.shrugged = self.trips.setdefault("shrugged", {})
        self.gear.torch = None

    def far_off(self, s):
        """What was only seen from afar is no encounter, but the next trip should know of it."""
        home, now = self.base_tile() or s["pos"], round(self.sky.hours(s), 2)
        for c in self.foes.hostiles(s):
            at = [(s["pos"][0] + c["dx"]) // 24, (s["pos"][1] + c["dy"]) // 24]
            if c["dist"] <= 30 or danger_of(c["name"]) < 1.5 or max(abs(at[i] - home[i] // 24) for i in (0, 1)) < 2 or \
                    any(h[4] == c["name"] and abs(now - h[3]) < 24 and max(abs(h[0] - at[0]), abs(h[1] - at[1])) < 2 for h in self.trips["hazards"]):
                continue
            self.trips["hazards"].append([*at, round(danger_of(c["name"]) * self.body.bars(c["health"]) / 5, 1), now, c["name"]])
            self.game.say(f"seen from afar, kept in mind: {c['name']} at map tile {at[0] - home[0] // 24:+d},{at[1] - home[1] // 24:+d}")

    def base_tile(self):
        return self.fire.fire_side or self.store_tile()

    def store_tile(self):
        return json.loads(self.base_file.read_text()) if self.base_file.exists() else None

    def den_tile(self):
        return json.loads(self.den_file.read_text()) if self.den_file.exists() else None

    def one_horde(self):
        """Restored saves repeat a death: what killed at about the same time and place is one crowd, not three."""
        kept = []
        for h in sorted(self.trips["hazards"], key=lambda h: -h[2]):
            if h[4] != "died here" or not any(k[4] == h[4] and abs(k[3] - h[3]) <= 24 and
                                              max(abs(k[0] - h[0]), abs(k[1] - h[1])) <= 2 for k in kept):
                kept.append(h)
        self.trips["hazards"] = kept

    def tame(self, x, y, power):
        """Fewer of them roam around that map tile now."""
        for h in sorted(self.trips["hazards"], key=lambda h: max(abs(h[0] - x), abs(h[1] - y))):
            if max(abs(h[0] - x), abs(h[1] - y)) <= 2 and power > 0:
                h[2], power = round(max(0, h[2] - power), 1), power - h[2]
        self.trips["hazards"] = [h for h in self.trips["hazards"] if h[2] > 0]

    @skill("post")
    def post(self):
        """Fight from this tile when hunting: just inside a door is best."""
        self.post_file.write_text(json.dumps(self.game.do("state")["pos"]))

    def note_items(self, look):
        lying(self.seen, look)
        cx, cy, cz = look["center"]
        for f in look.get("features", []):  # a water heater stood two rooms from the den of a man who dried out
            if re.search(self.water.TANK, f["name"]):
                self.trips.setdefault("tanks", {}).setdefault(f"{cx + f['dx']},{cy + f['dy']},{cz}", [f["name"], None])
        home, wooden = self.base_tile(), self.trips.setdefault("wooden", {})
        if (store := self.store_tile()) and abs(store[2] - cz) <= 1:
            for f in look.get("features", []):
                x, y = cx + f["dx"], cy + f["dy"]
                if any(w in f["name"] for w in self.fire.HEARTH) and 1 < max(abs(store[0] - x), abs(store[1] - y)) + abs(store[2] - cz) and \
                        max(abs(store[0] - x), abs(store[1] - y)) <= 20:
                    self.trips["hearth"] = [x, y, cz]
        if home and home[2] == cz and max(abs(home[0] - cx), abs(home[1] - cy)) <= 25:
            for x, y in self.wooden(cz):
                if max(abs(x - cx), abs(y - cy)) <= 1:
                    del wooden[f"{x},{y},{cz}"]
            for f in look.get("features", []):
                x, y = cx + f["dx"], cy + f["dy"]
                if re.search(self.crafts.WOODEN, f["name"]) and max(abs(home[0] - x), abs(home[1] - y)) <= 14:
                    wooden[f"{x},{y},{cz}"] = f["name"]

    def tank(self, at, litres):
        """Somebody looked into the tank there: so much water is in it."""
        known = self.trips.setdefault("tanks", {}).setdefault(",".join(map(str, at)), ["tank", None])
        if known[1] is None:
            self.game.say(f"the {known[0]} @{at[0]},{at[1]} holds " + (f"{litres:g} L of water" if litres else "no water"))
        known[1] = litres

    def wooden(self, floor):
        """Where wooden furniture is known to stand on that floor of the house."""
        return [(x, y) for x, y, *z in (map(int, k.split(",")) for k in self.trips.get("wooden", {})) if z == [floor]]

    @skill("base")
    def base(self):
        """Make this tile the home base, where `stash` puts things."""
        x, y, z = self.game.do("state")["pos"]
        self.base_file.write_text(json.dumps([x, y, z]))
        self.game.say(f"the base is @{x},{y}")

    def settle_at(self, store, den, doors):
        """All that makes a home, at once: half of it would send him to bed in a house that stands open."""
        self.trips["doors"] = [list(d) for d in doors]
        self.den_file.write_text(json.dumps(den))
        self.base_file.write_text(json.dumps(store))
        self.keep_notes()

    def at_base(self):
        """Walk to the very tile of the store at home, the hearth is next to it; False if already there or too far."""
        home = self.base_tile()
        self.walking.to_floor(home)
        pos = self.game.state()["pos"]
        if not home or home[2] != pos[2] or max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) > 25 or \
                home[:2] == pos[:2]:
            return False
        return self.work.undisturbed(f"goto @{home[0]},{home[1]}")

    def at_store(self, wanted):
        """At home: walk to where such food or drink stands in the house, each place once a call."""
        home = self.base_tile()
        self.walking.to_floor(home)
        pos = self.game.state()["pos"]
        if not home or home[2] != pos[2] or max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) > 25:
            return False
        for spot in ("", f"@{home[0]},{home[1]}"):
            if spot and not self.work.undisturbed(f"goto {spot}"):
                return False
            look = self.game.do("look 12")
            cx, cy, _z = look["center"]
            for i in look["items"]:
                tile = f"@{cx + i['dx']},{cy + i['dy']}"
                if tile not in self.body.visited and any(
                        w in n and "rotten" not in n for w in wanted for n in i["names"]):
                    self.body.visited.add(tile)
                    if self.work.undisturbed(f"goto {tile} 1"):
                        return True
        # the den's door hides what is laid by in there: in pain he found nothing at hand, five steps from fifteen aspirins
        den = self.den_tile() if wanted is self.body.PILLS else None
        for at, names in self.seen.items() if den else ():
            x, y, z = map(int, at.split(","))
            if z == den[2] == pos[2] and max(abs(x - den[0]), abs(y - den[1])) <= 2 and f"@{x},{y}" not in self.body.visited and \
                    any(w in n for w in wanted for n in names):
                self.body.visited.add(f"@{x},{y}")
                if self.work.undisturbed(f"goto @{x},{y} 1"):
                    return True
        return False

    def deaths(self, here, route):
        """How often he died near that way, however long ago: that kind of place stays what it is."""
        home = [p // 24 for p in (self.base_tile() or [0, 0])[:2]]  # that lies on every way
        return sum(h[4] == "died here" and h[:2] != home and min(max(abs(h[0] - here[0] - wx), abs(h[1] - here[1] - wy)) for wx, wy in route) <= 2
                   for h in self.trips["hazards"])

    def town(self, here, route):
        """The part of that way that lies in streets, where the dead stand in crowds."""
        return sum(sum(max(abs(here[0] + wx - bx), abs(here[1] + wy - by)) <= 2 for bx, by in self.places.built) >= 6
                   for wx, wy in route) / max(1, len(route))

    def power(self, now):
        """@return how dangerous each bad map tile still is. What was met fades with the days; a place the agent said to avoid does not."""
        power = {}
        for h in self.trips["hazards"]:
            power[h[0], h[1]] = power.get((h[0], h[1]), 0) + self.kitchen.left(h, now)
        for at, (word, _why) in self.trips.get("said", {}).items():
            if word == "avoid":
                at = tuple(map(int, at.split(",")))
                power[at] = max(power.get(at, 0), 5)  # enough for every way to go around it
        return power

    def mark(self):
        """Note the bad places on the game's own map, so that every walk goes around them."""
        s = self.game.state()
        here = [p // 24 for p in s["pos"][:2]]
        home = [p // 24 for p in self.base_tile()[:2]] if self.base_tile() else None
        bad = self.power(self.sky.hours(s))
        for x, y in [m for m in self.trips.get("marks", []) if bad.get(tuple(m), 0) < 5]:
            self.game.do(f"unmark {x - here[0]} {y - here[1]}")
        marks = {at: power for at, power in bad.items() if power >= 5}
        for (x, y), power in marks.items():
            radius = min(2 if power >= 12 else 1, max(abs(x - home[0]), abs(y - home[1])) - 2 if home else 2,
                         max(abs(x - here[0]), abs(y - here[1])) - 1)  # else no way leads out of it
            if radius >= 0:
                self.game.do(f"mark {x - here[0]} {y - here[1]} {radius} enemies, strength {power:.0f}")
        self.trips["marks"] = [list(at) for at in marks]

    def keep_save(self):
        """The way back if a trip ends badly: before-trip-1 is the newest of three."""
        s = self.game.state()
        self.body.sore = s["pain"]
        if self.base_tile() == list(s["pos"]):
            self.gear.spare()
        r = self.game.ask("save")
        if not r["ok"]:  # a menu left open by hand
            self.game.close()
            r = self.game.ask("save")
        if not r["ok"]:
            raise Stop(f"not saved: {r.get('error', '')}")
        old = [self.state_dir / f"before-trip-{i}" for i in (1, 2, 3)]
        shutil.rmtree(old[2], ignore_errors=True)
        for a, b in ((old[1], old[2]), (old[0], old[1])):
            if a.exists():
                a.rename(b)
        self.keep_notes()
        keep(self.state_dir, old[0])

    @skill("seen TEXT...")
    def find_seen(self, text):
        """Where things with that in their name were noticed earlier."""
        for at, names in self.seen.items():
            hits = [n for n in names if text.lower() in n.lower()]
            if hits:
                self.game.say(f"@{at}: " + ", ".join(hits))

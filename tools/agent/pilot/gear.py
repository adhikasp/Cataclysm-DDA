"""What is worn, wielded and carried."""
import itertools
import json
import re
from contextlib import contextmanager

from .loose import ARMS, BAGS, TAKEN_OFF, UNPACK
from .part import Died, Interrupted, Part, Stop
from .skills import skill
from .tables import among, BAG, CLOTHES, GUN


class Gear(Part):
    """What is worn, wielded and carried."""

    BLADES = r"knife|cleaver|machete|sword|dagger|hatchet"  # as good as nothing against armour
    TOOLS = "binocular|goggles|flashlight|lantern|lamp|radio|camera|phone|laptop|tablet|mp3|battery"  # the game gives blows for them too
    NEVER = ""  # weapons this character does not fight with
    TRIED = 12  # weapons, one after the other: with one good arm the game refuses the heavy ones, which takes no time
    SHAFT = "long pointy stick|long stick"
    BROKEN = r"no handle|broken"
    LAST_LIGHT = 21  # hour by which work in the open is to be done, late in July
    BREAKING = r"\|\.|\\\.|\."  # how the bars before the name begin when little is left of it
    BULKY = r"bag|pack|purse|makeshift sling|respirator|gauntlet|\bheels\b"
    ARMOUR = {"head": (r"helmet", r"helmet|hard hat"), "chest": (r"ballistic vest|plate carrier", r"ballistic vest|plate carrier")}
    GOGGLES = "night vision goggles"
    SHEET = re.compile(r"^\W*(?:\d+ x )?\W*(?:sheet|blanket|quilt)$")
    THICK = ("turnout coat", "turnout trousers", "flame-resistant hood", "flame-resistant gloves", "turnout boots",
             "full-face motorcycle helmet", "ballistic vest")

    ENOUGH = 4  # rounds in a gun that make it worth more than any club
    DOORWAY = 10  # damage a second that holds a doorway without a shot, one at a time

    def start(self):
        self.full_bags = False  # something did not fit any more
        self.against = None  # whether the weapon in hand was chosen for armour
        self.changed = -99  # when it was last changed for another
        self.dropped = {}  # weapon: where it was let go for a better one
        self.frisked = set()  # where the dead were searched
        self.eyes = None  # by night or not, and in which hour the goggles were last seen to
        self.heavy = False  # whether a blow with the weapon in hand costs much breath
        self.torch = None  # not known yet: it may have been left on
        self.held = 0  # how many tasks at home work by it right now
        self.no_lamp = self.notes.trips.get("no_lamp", False)

    def suit(self, foes):
        """The right weapon in hand for what comes: a blade does nothing to armour, a bar costs breath."""
        first = min(foes, key=lambda c: c["dist"])
        hard = first.get("harm", 9) < 1 if "harm" in first else bool(re.search(self.foes.ARMOURED, first["name"], re.I))
        hard = hard or \
            self.foes.shrugged.get(first["name"], 0) >= (3 if self.foes.pace(first) < 1.15 else 6)  # slow blows miss the quick ones
        s = self.game.do("state")
        before = s["wielding"]
        # a knife without its handle, or blow after blow without harm: any change is better, also among many
        broken = bool(re.search(self.BROKEN, before))
        tired = self.heavy and self.body.bars(s["stamina"]) < 2
        if broken or self.combat.useless >= 3:
            hard, self.combat.useless = hard or not broken, 0
        elif tired:
            pass  # blows without breath are slow and weak
        elif first["dist"] <= 2 and self.outclassed(first):
            hard = True
        elif first["dist"] <= 1 or hard == self.against or sum(c["dist"] <= 4 for c in foes) > 1 or \
                0 <= self.sky.hours(s) - self.changed < .1:  # else it costs more than it gives; not to and fro in one fight
            return
        if hard and not broken and any(n >= self.ENOUGH for n, _gun in self.guns.at_hand()):
            return  # the seconds for another club are those for taking up the loaded rifle, see draw_gun()
        self.against = hard
        self.arm(hard, tired, fight=True)
        after = self.game.do("state")["wielding"]
        if after != before:
            self.dropped[self.guns.plain(before)] = s["pos"]
            if before != "nothing" and not broken and not self.carried(self.guns.plain(before)) and \
                    not any(e["kind"] == ARMS and self.guns.plain(before) in e["what"] for e in self.loose.open):
                self.loose.note(ARMS, [self.guns.plain(before)], at=s["pos"])  # too long for the bags: he walked on without it
            self.changed = self.sky.hours(s)
            self.game.say(f"{before} -> {after} for the {first['name']}")

    def outclassed(self, foe):
        """Whether something else in reach hurts that one far more than what is in his hand, so much that the turn it takes is well
        spent with the enemy beside him: the hatchet did 1 a second to a vest, and the bayonet that killed it lay two steps off."""
        return foe.get("harm", 9) < 3 and any(
            m[1] != "wielded" and float(m[2]) >= max(3, 3 * foe["harm"]) and not re.search(f"stun gun|{self.TOOLS}|{self.BROKEN}", text, re.I) and not among(self.NEVER, text)
            for text in self.game.ask("gear").get("weapons", []) if (m := re.search(r"\((wielded|carried|nearby)\): .*against the .*? here ([\d.]+)", text)))

    def arm(self, hard=False, tired=False, fight=False):
        """Take up the best weapon in reach. @p hard is for armour, @p tired wants the light weapon. Outside of a @p fight a
        loaded rifle stays in his hands: no bag holds it, so for a hatchet it was left on the floor and he went out without it."""
        if not fight and self.rifle_in_hand():
            return True
        best = self.weapons(hard, tired)
        # a change costs time and leaves the old one lying about: only for something clearly better
        mine = max((b[0] for b in best if b[2] == "wielded"), default=0)
        house = self.notes.base_tile() and not self.walking.away(self.game.ask("state"))  # there the better one may lie beside the stove
        best = [b for b in best if b[2] == "wielded" or b[0] > (1.1 if house else 1.3) * mine and
                (hard or not mine or house or b[2] == "carried")]
        for _score, weapon, where, cost in best[:self.TRIED]:
            if where == "wielded" or self.wield(weapon):
                self.heavy = cost > 3
                return True
        return False

    def rifle_in_hand(self):
        """Whether he holds a long gun with enough rounds in it."""
        held = self.guns.plain(self.game.ask("state").get("wielding", ""))
        return bool(self.guns.LONG.search(held)) and any(n >= self.ENOUGH and self.guns.plain(name) == held for n, name in self.guns.at_hand())

    def for_blows(self, near=False):
        """His own weapon while a gun is in hand: the best one that he carries, or with @p near that lies in reach, or None."""
        return next((name for _score, name, where, _cost in self.weapons()
                     if (where == "carried" or near and where == "nearby") and not re.search(GUN, name, re.I)), None)

    def steel(self):
        """The weapon for blows that he has on him and that holds a doorway without a shot, or None. The door stayed shut for
        "the last rounds are in the gun", two days long, with a bayonet on his belt that had beaten a SWAT zombie there."""
        for text in self.game.ask("gear").get("weapons", []):
            m = re.match(r"(.*) \((wielded|carried)\): .*Vs. Agile ([\d.]+)", text)
            if m and float(m[3]) >= self.DOORWAY and not re.search(f"{GUN}|stun gun|{self.BROKEN}", m[1], re.I):
                return m[1]
        return None

    def weapons(self, hard=False, tired=False):
        """Those in reach, the best first: [(worth, name, where, breath)], by the figures that the game shows for them. The
        strongest blows win while there is breath: a full one is enough for two or three of them with a heavy bar."""
        best = []
        for text in self.game.ask("gear").get("weapons", []):
            m = re.match(r"(.*) \((wielded|carried|nearby)\): .*Vs. Agile ([\d.]+), Vs. Armored ([\d.]+), .*?([\d.]+)% of stamina", text)
            if m and not re.search(f"stun gun|{self.TOOLS}|{self.BROKEN}", m[1], re.I) and not among(self.NEVER, m[1]):  # breath runs out long before the enemies do
                agile, armoured, cost = (float(n) for n in m.groups()[2:])
                # a kitchen blade cuts bare skin well and does nothing at all to a shell or a uniform
                good = armoured if hard else .8 * agile + .4 * armoured
                if hard and (real := re.search(r"against the .*? here ([\d.]+)", text)):  # its own armour: bones turn a spear, not a club
                    good = float(real[1])
                best.append((good / ((2 if tired else 30) + cost), m[1], m[2], cost))
        return sorted(best, reverse=True)

    def spare(self):
        """Before a trip: a second weapon that fits a pocket. A spear that snaps in a fight leaves bare hands."""
        found = []
        for text in self.game.ask("gear").get("weapons", []):
            m = re.match(r"(.*) \((wielded|carried|nearby)\): .*Vs. Agile ([\d.]+), .*?(\d+) moves", text)
            if m and m[2] != "wielded" and float(m[3]) >= 1.5 and int(m[4]) <= 90 and not re.search(self.BROKEN, m[1]) and not among(self.NEVER, m[1]):
                if m[2] == "carried":
                    self.notes.trips["spare"] = m[1]
                    return
                found.append((float(m[3]), m[1]))
        for _score, weapon in sorted(found, reverse=True)[:4]:
            if self.game.ask(f"take {weapon}").get("ok"):
                self.notes.trips["spare"] = weapon
                self.game.say("a spare weapon in the pocket: " + weapon)
                return

    def lighten(self, but=None):
        """Put down what is in the way in a fight or for a wound, but never the bag with a loaded gun in it: he was driven off
        before he had it on again, and the rifle lay at home. @return the names of it."""
        names = []
        for text in self.game.ask("gear").get("worn", []):
            m = re.match(r"\W*(.*?)(?: \(pair\))?(?: > .*)?: encumbrance (\d+),", text)
            name = re.sub(r" \(.*", "", m[1]) if m else ""  # "backpack (filthy)": any other filthy bag would answer to that
            if m and re.search(self.BULKY, name) and int(m[2]) >= 3 and but not in (name, m[1]) and name not in names:
                names.append(name)
        if names and (guns := [name for _n, name in self.guns.at_hand()]):
            lines = self.game.ask("inv rounds").get("inventory", [])
            names = [bag for bag in names if not any(f"{bag} > " in line and gun in line.split("]: ", 1)[-1] for line in lines for gun in guns)]
        if names:
            packed = [line.split("]: ", 1)[-1] for line in self.game.ask("inv").get("inventory", []) if any(f"{bag} > " in line for bag in names)]
            if self.notes.base_tile() == list(self.game.state()["pos"]):  # inside a bag nobody counts it, or finds it when thirsty
                inside = [n for line in self.game.ask("inv").get("inventory", []) for bag in names if f"{bag} > " in line
                          for n in line.split("]: ", 1)[-1].split(", ")]
                wet = [re.sub(r"^\d+ x |⁺", "", n) for n in inside if re.search(r"> .*(water|juice|milk|cola|soda)", n)]
                if stock := wet + self.looting.food_among([n for n in inside if re.sub(r"^\d+ x |⁺", "", n) not in wet]):
                    self.game.do("drop " + ", ".join("20 " + re.sub(r"^\d+ x |⁺", "", n) for n in stock))
            self.game.do("drop " + ", ".join(names))
            self.game.say("put down: " + ", ".join(names))
            if self.walking.away(self.game.state()):  # at home they lie where they belong
                self.loose.note(BAGS, names, holds=[n for line in packed for n in line.split(", ")])
        return names

    def has_on(self, name):
        """Whether that is worn: the game refuses what counts as somebody else's without a word."""
        return any(name in text.split(" > ")[0].split(": enc")[0] for text in self.game.ask("gear").get("worn", []))

    def put_on(self, name):
        """Wear it. @return whether it is really on."""
        if not self.work.activity(f"wear {name}"):
            return False
        if not self.has_on(name):
            self.game.say(f"the {name} did not go on: it counts as somebody else's, or there is no room for it")
            return False
        return True

    def bag_on(self):
        """The place of the worn bag in the order of what is best, or None when none is worn."""
        return min((BAG.pattern.split("|").index(m[0].lower()) for text in self.game.ask("gear").get("worn", [])
                    if (m := BAG.search(text.split(" > ")[0]))), default=None)

    def wear_bag(self):
        """Before a trip: the best bag that lies here, or one tied from a sheet, unless one is worn already, and the armour."""
        self.armour()
        order = BAG.pattern.split("|")  # the home-made one last; but the bag that holds the rifle before all
        worn = self.bag_on()
        if worn is not None and worn < len(order) - 1:
            return
        lying = {name for item in self.game.do("look 2")["items"] for name in item["names"]
                 if (m := BAG.search(head := name.split(" > ")[0])) and "filthy" not in head and "in progress" not in head
                 and order.index(m[0].lower()) < (len(order) if worn is None else worn)}  # a sling does not keep a backpack off the back
        for name in sorted(lying, key=lambda n: (not self.guns.LONG.search(n), order.index(BAG.search(n)[0].lower()), n)):
            if self.put_on(self.foes.short(name)):
                return
        if worn is not None:
            return
        here = self.game.state()["pos"]
        if any(self.SHEET.search(name) for item in self.game.do("look 1")["items"] for name in item["names"]) or self.to_sheet(here):
            try:
                self.crafts.make("makeshift sling")
                self.put_on("makeshift sling")
            except Stop as why:
                self.game.say(f"no bag from a sheet: {why}")
            if self.walking.to_floor(here) and self.game.state()["pos"] != here:
                self.game.do(f"goto @{here[0]},{here[1]}")

    def to_sheet(self, here):
        """To a sheet that lies in another room at home. For a week a survivor went for berries with two pockets, home again after
        three plants, and a sheet lay four tiles from the stairs."""
        base = self.notes.store_tile()
        if not base or max(abs(here[0] - base[0]), abs(here[1] - base[1])) > 14:
            return False
        for at, names in self.notes.seen.items():
            x, y, z = map(int, at.split(","))
            if max(abs(x - base[0]), abs(y - base[1])) <= 14 and any(map(self.SHEET.search, names)):
                self.game.say("a sheet lies at home: a bag is tied from it")
                return self.walking.to_floor([x, y, z]) and self.game.do(f"goto @{x},{y} 1")["ok"]
        return False

    def protection(self, name):
        """What the game's own description of a piece of clothing says about it, in a line."""
        info = self.game.do("info " + name).get("info", "")
        keep = re.findall(r"^ *((?:Covers|Total Coverage|Encumbrance|Warmth|Weight|Protection for|Bash|Cut|\d+%?: The).*)$",
                          info, re.M)
        return "; ".join(dict.fromkeys(keep))[:700]

    def armour(self):
        """Before a trip: helmet and vest from the store, each weighed once by the model with the game's figures."""
        worn = " ".join(t.split(" > ")[0].split(": enc")[0] for t in self.game.ask("gear").get("worn", [])).lower()
        fitted = self.notes.trips.setdefault("fitted", {})
        for part, (good, cover) in self.ARMOUR.items():
            if re.search(cover, worn):
                continue
            lying = {self.foes.short(name.split(" > ")[0]) for item in self.game.do("look 1")["items"] for name in item["names"]
                     if re.search(good, name.split(" > ")[0], re.I)}
            sheets = {name: self.protection(name) for name in sorted(lying)}
            if not sheets:
                continue
            known = fitted.get(part)
            if known not in sheets and known != "none":
                options = {f"wear_{i}": f"{name}: {sheet}" for i, (name, sheet) in enumerate(sheets.items(), 1)}
                picked = self.mind.judge(
                    "gear", f"{self.foes.describe(self.game.do('state'), [])} Nothing hard protects the {part} on trips. The figures are the "
                    "game's: Bash and Cut are taken off every blow that lands on a covered spot; the dead hit for about "
                    "5 to 20. Encumbrance of the chest over 20 slows blows, that of the head alone does no harm, that of "
                    "the mouth over 20 costs breath; warmth makes the summer heat worse.",
                    f"What should the survivor wear on the {part}?", options | {"none": "nothing there"}, next(iter(options)))
                fitted = self.notes.trips.setdefault("fitted", {})  # asking reads the file anew
                known = fitted[part] = options.get(picked, "none").split(": ")[0]
                self.notes.trips_file.write_text(json.dumps(self.notes.trips))
            if known != "none" and self.work.activity("wear " + known):
                self.game.say(f"wearing the {known}")

    def uncovered(self):
        """The parts of the body that nothing protects yet."""
        worn = " ".join(text.split(" > ")[0].split(": enc")[0] for text in self.game.ask("gear").get("worn", [])).lower()
        return {part for part, (_good, cover) in CLOTHES.items() if not re.search(cover, worn)}

    @staticmethod
    def dresses(name, bare):
        """The bare part that this thing would cover; what the dead wore is filthy and makes wounds fester."""
        if "filthy" in name or "corpse" in name or " > " in name:
            return None
        return next((part for part in bare if re.search(CLOTHES[part][0], name, re.I)), None)

    def dead_weight(self, s):
        """Whoever is hurt cannot walk off under much steel: each
        heavy thing worn is thought over once, by the model."""
        weighed = self.notes.trips.setdefault("weighed", {})
        home, pos = self.notes.base_tile(), s["pos"]
        if not home or home[2] != pos[2] or max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) > 15 or self.foes.hostiles(s, 15):
            return
        for text in self.game.ask("gear").get("worn", []):
            m = re.match(r"\W*(.*?)(?: \(pair\))?(?: \([^)]*\))*(?: > .*)?: encumbrance (\d+), ([\d.]+) kg", text)
            if not m or float(m[3]) < 3.5 or m[1] in weighed or re.search(self.BULKY + "|belt|holster|coat|jacket", m[1]):
                continue
            verdict = self.mind.judge(
                "gear", f"{self.foes.describe(s, [])} Speed {s.get('speed')} (100 is healthy). Worn: {text}. The game says of it: "
                f"{self.protection(m[1])}. Bash and Cut are taken off every blow that lands on a covered spot; the dead hit "
                "for about 5 to 20. When the survivor is hurt, strength falls and every kilogram costs breath.",
                f"Should the survivor go on wearing the {m[1]}, or leave it at home?",
                {"wear": "go on wearing it, it protects against what is met here", "leave": "leave it in the house"}, "wear")
            weighed = self.notes.trips.setdefault("weighed", {})  # asking reads the file anew
            weighed[m[1]] = verdict
            if verdict == "leave":
                self.notes.at_base()
                self.game.do(f"drop {m[1]}")
                self.game.say(f"left at home as dead weight: {m[1]}, {m[3]} kg")
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))

    def wield(self, weapon):
        """Take the weapon in hand; the one held before goes to its holster or bag, else to the ground. To the ground at once
        with an enemy beside him: the empty rifle went into the bag for 17 seconds while three of them struck."""
        s = self.game.do("state")
        before = self.guns.plain(s["wielding"])
        if before.lower() == self.guns.plain(weapon).lower():
            return True  # asked again the game would put it away
        r = self.game.ask("wield " + weapon)
        if "within reach" in r.get("error", "") and not self.foes.hostiles(self.game.do("state"), 30):  # a few steps away in the same house
            look, name = self.game.do("look 12"), self.guns.plain(weapon)
            spots = [(max(abs(i["dx"]), abs(i["dy"])), look["center"][0] + i["dx"], look["center"][1] + i["dy"])
                     for i in look["items"] if any(self.guns.plain(n) == name for n in i["names"])]
            if spots and self.game.do("goto @{},{} 1".format(*min(spots)[1:])).get("ok"):
                r = self.game.ask("wield " + weapon)
        entries = [re.sub(r"^>? *\d+: ", "", e) for e in r.get("menu", {}).get("entries", []) if "(disabled)" not in e]
        ways = ("Store in ++", "Wear", "Store", "Drop")  # a gun on a sling goes back over the shoulder
        put = next((e for start in (ways[::-1] if self.foes.hostiles(s, 2) else ways) for e in entries if e.startswith(start)), None)
        if put:
            self.game.do("pick " + put.split("|")[0].strip())
            if put.startswith("Drop") and before != "nothing" and not any(e["kind"] == ARMS and before in e["what"] for e in self.loose.open):
                self.dropped[before] = s["pos"]
                self.loose.note(ARMS, [before], at=s["pos"])
        elif entries:
            self.game.ask("act QUIT")
        return weapon.lower() in self.game.do("state")["wielding"].lower()

    def carried(self, name):
        """Whether it is on him, in hand or in a bag."""
        return name in str(self.game.ask(f"inv {name}").get("inventory", []))

    @skill("recover NAME...")
    def recover(self, weapon):
        """Fetch the weapon that a fight took out of the hands; no weapon is worth going back hurt for."""
        s = self.game.do("state")
        if s["wielding"] != "nothing" and (self.body.unfit(s) or self.body.worst_hp(s) < 3.5 or self.foes.hostiles(s, 15)):
            self.game.say(f"left behind for now: {weapon}")
            return False
        if self.combat.outdone(s) and not self.carried(weapon):
            at = self.dropped.get(weapon) or s["pos"]
            if self.combat.lurks_at(s, *at[:2]):  # he walked back to the spear, straight into the bear he had just outrun
                if not any(e["kind"] == ARMS and weapon in e["what"] for e in self.loose.open):
                    self.loose.note(ARMS, [weapon], at=at)
                self.game.say(f"left behind, {self.combat.fled['who']} is about there: {weapon}")
                return False
        if weapon in self.dropped:
            self.walking.to_floor(self.dropped[weapon])
        look = self.game.ask(f"look 25 {weapon}")
        places = [(look["center"][0] + i["dx"], look["center"][1] + i["dy"]) for i in look.get("items", [])]
        if weapon in self.dropped:  # in the dark it is out of sight
            places.insert(0, tuple(self.dropped.pop(weapon)[:2]))
        for x, y in places:
            try:
                self.game.do(f"goto @{x},{y}")
            except Died:
                raise
            except Stop:
                continue
            if self.wield(weapon):
                self.game.say(f"got the {weapon} back")
                return True
        if self.carried(weapon):
            return True
        self.game.say(f"LOST: {weapon}")
        return False

    def in_hand_instead(self, name):
        """Carry home in hand what is too long for the bags, if the weapon held now fits into one."""
        before = self.guns.plain(self.game.state()["wielding"])
        r = self.game.ask("wield " + name)
        entries = [re.sub(r"^>? *\d+: ", "", e) for e in r.get("menu", {}).get("entries", []) if "(disabled)" not in e]
        put = next((e for e in entries if e.startswith("Store")), None)
        if put:
            self.game.do("pick " + put.split("|")[0].strip())
        elif entries:
            self.game.ask("act QUIT")
        if name.lower() in self.game.state()["wielding"].lower():
            self.game.say(f"carrying the {name} in hand, it fits in no bag" + (f"; the {before} is in the bag" if put else ""))
        else:
            self.game.say(f"LEFT BEHIND: the {name} fits in no bag, and the {before} in hand fits in none either")

    def load(self, s=None):
        """How much he carries, in percent of what he can."""
        return int(re.sub(r"\D", "", str((s or self.game.state()).get("carry", ""))) or 0)

    def sees_by_night(self, s):
        """Whether the goggles are as the hour asks for; asked once an hour, or when day turns to night."""
        return self.eyes == (self.sky.dark(s, -0.5), int(self.sky.hours(s)))

    def eyes_right(self, s):
        """Out there the goggles are on by night and off by day."""
        on = self.goggles(self.sky.dark(s, -0.5))
        self.eyes = (self.sky.dark(s, -0.5), int(self.sky.hours(s)))
        return on

    def mounted(self):
        """Whether the goggles sit where they can be looked through: on a helmet, they are not worn by themselves."""
        return any(self.GOGGLES in text.split(" > ", 1)[-1] and " > " in text and "helmet" in text.split(" > ")[0]
                   for text in self.game.ask("gear").get("worn", []))

    def mount(self):
        """Fit the goggles that he carries to the helmet on his head. Not every helmet takes them."""
        helmet = next((self.foes.short(text.split(" > ")[0].split(": enc")[0]) for text in self.game.ask("gear").get("worn", [])
                       if "helmet" in text.split(" > ")[0]), None)
        refused = self.notes.trips.get("no_goggles_on", [])
        if not helmet or helmet in refused or not self.carried(self.GOGGLES):
            return False
        if self.put_into(self.GOGGLES, helmet) and self.mounted():
            self.game.say(f"the goggles are on the {helmet} now")
            return True
        self.notes.trips["no_goggles_on"] = [*refused, helmet]
        self.game.say(f"the {helmet} does not take the goggles")
        return False

    def put_into(self, thing, holder):
        """Put a thing into or onto another. @return whether the game let him mark it there."""
        if self.game.ask("act insert").get("category") != "INVENTORY":
            return False
        marked = False
        for name, last in (holder, False), (thing, True):
            r = self.game.filtered(name)
            if name not in str(r.get("highlighted")):
                break
            if last:
                r = self.game.ask("act TOGGLE_ENTRY")
                marked = not re.search(r"Selected\s+0\.00\s", " ".join(r.get("text") or []))
            if last and not marked:
                break
            self.game.ask("act CONFIRM")
        for _ in range(3):  # whatever list or notice is still open
            if self.game.ask("state").get("category") not in ("INVENTORY", "POPUP_WAIT", "STRING_INPUT"):
                break
            self.game.ask("key ESC")
        return marked

    HOLDERS = {"holster": "gun", "sheath": "blade", "scabbard": "blade"}

    @skill("quick_draw")
    def quick_draw(self):
        """The pocket gun in a holster and the blade in a sheath, whatever of these he owns: from there they are out in half a
        second, from the bottom of a pack not before the first bites."""
        refused = self.notes.trips.setdefault("not_in_holder", [])

        def worn(holder):
            """Those on the body, and the text of all the bags."""
            kit = [str(line) for line in self.game.ask("inv").get("inventory", [])]
            return [m for line in kit if (m := re.match(rf"(?!wielding)(?:[^\w\s]\S )?([^>\[]*\b{holder}\b[^>\[]*?)(?: >| \[)(0\.0 of )?", line))], "\n".join(kit)
        for holder, kind in self.HOLDERS.items():
            on, kit = worn(holder)
            own = not on and re.search(rf"[>,:] (?:[^\w\s]\S )?([a-z ]*\b{holder})\b(?! \()", kit)
            if own and self.game.ask(f"wear {own[1]}").get("ok"):
                on, kit = worn(holder)
            free = next((m[1] for m in on if m[2]), None)
            if not free:
                continue
            things = [name for _n, name in self.guns.at_hand() if self.guns.SHORT.search(name)] if kind == "gun" else \
                [self.guns.plain(name) for _worth, name, where, _cost in self.weapons() if where == "carried" and not re.search(GUN, name, re.I)]
            held = self.guns.plain(self.game.state()["wielding"])
            for thing in things[:3]:
                if thing == held or [thing, free] in refused:
                    continue
                if self.put_into(thing, free) and f"{free} [0.0 of" not in str(self.game.ask("inv").get("inventory")):
                    self.game.say(f"the {thing} is in the {free} now, quick to draw")
                    break
                refused.append([thing, free])  # too long, or not made for it: not asked before every trip

    def goggles(self, on):
        """Night vision shows a dark house and nobody sees it, unlike a lamp. Answers whether they are on."""
        def lit():
            return f"{self.GOGGLES} (on" in str(self.game.ask("gear"))
        self.eyes = None  # somebody else's choice, such as off at home
        now = lit()
        if now == on:
            return now
        if on and not self.mounted() and not self.mount():
            return False
        r = self.game.ask(f"use {self.GOGGLES}" + ("" if on else " (on"))
        if on and re.search("dead|0 charges|batter", str(r.get("messages"))) and not lit():
            if not self.guns.reload(self.GOGGLES):
                self.game.say("the goggles have no battery left")
                return False
            self.game.ask(f"use {self.GOGGLES}")
        return lit()

    def lamp_on(self):
        """Whether a light of his own is on. After a question to the agent the pilot no longer knows, and a second lamp would be lit."""
        if self.torch is None:
            kit = str(self.game.ask("inv").get("inventory"))
            self.torch = "flashlight (on)" in kit or "smartphone - Flashlight" in kit and "phone" or self.other_lamp(kit, "on")
        return self.torch

    def flashlight(self, on):
        """Only for indoors at night: outside it shows the bearer to all who look that way."""
        if on == bool(self.lamp_on()):
            return
        if not on and self.torch not in (True, "phone"):
            self.torch = self.light_other(False)
            return
        r = self.game.ask("use flashlight (" + ("off" if on else "on"))
        if on and "0 charges" in str(r.get("messages")) and self.guns.reload("flashlight (off"):
            r = self.game.ask("use flashlight (off")
        if r.get("category") == "UILIST":  # some lamps have a menu
            r = self.game.ask("pick Turn o" + ("n" if on else "ff"))
        lit = " on" in str(r.get("messages")).lower() and "0 charges" not in str(r.get("messages"))
        if on and lit and self.game.ask("state").get("light") == "very dark":  # it fades with the last fifth of its battery
            self.game.ask("use flashlight (on")
            self.guns.reload("flashlight (off", least=15)
            r = self.game.ask("use flashlight (off")
            lit = self.game.ask("state").get("light") != "very dark"
            if not lit:
                self.game.ask("use flashlight (on")
        if not lit if on else self.torch == "phone":
            lit = self.phone_light(on) and "phone" or on and self.light_other(True)
        if on:
            if not lit and not self.no_lamp:
                self.game.say("no working lamp")
            self.no_lamp = self.notes.trips["no_lamp"] = not lit
        self.torch = on and lit

    @staticmethod
    def other_lamp(kit, how):
        """The name of a lamp that burns gas or oil, or of a lantern, which is on or off; or False."""
        m = re.search(rf"([a-z][\w' -]*?(?:lamp|lantern)) \({how}\)", kit)
        return m[1] if m and "smart lamp" not in m[1] else False

    def light_other(self, on):
        """A full acetylene lamp stood in the bag, and he searched a shop in the dark. @return the name of the lamp that burns now, or False."""
        name = self.other_lamp(str(self.game.ask("inv").get("inventory")), "off" if on else "on")
        if not name:
            return False
        r = self.game.ask(f"use {name} (" + ("off" if on else "on"))
        entry = next((e for e in r.get("menu", {}).get("entries", []) if re.search("turn " + ("on" if on else "off"), e, re.I)), None)
        if entry:
            r = self.game.ask("pick Turn o" + ("n" if on else "ff"))
        if r.get("category") != "DEFAULTMODE":  # an empty one has the entry, greyed out: the open menu kept him from his bandages
            self.game.close()
        return self.other_lamp(str(self.game.ask("inv").get("inventory")), "on")

    def ready_lamp(self):
        """Before a trip: the fullest battery at home goes into the flashlight, and it is tried; it was empty in a dark shop a mile away."""
        if "flashlight (off)" in str(self.game.ask("inv flashlight").get("inventory", [])):
            self.guns.reload("flashlight (off", better=True)
        self.flashlight(True)
        self.flashlight(False)

    def try_lamp(self):
        """A lamp that was brought home since the last one failed may shine."""
        if self.no_lamp and re.search(r"(flashlight|lamp|lantern) \(off\)", str(self.game.ask("inv").get("inventory", []))):
            self.flashlight(True)
            self.flashlight(False)
            if not self.no_lamp:
                self.game.say("there is a working lamp again")

    def phone_light(self, on):
        """A phone shines too, when the flashlight is empty."""
        r = self.game.ask("use smartphone" + ("" if on else " - Flashlight"))  # so it is called while it shines
        entry = next((e for e in r.get("menu", {}).get("entries", []) if f"Turn {'on' if on else 'off'} flashlight" in e
                      and "(disabled)" not in e), None)
        if not entry:
            self.game.close()
            return False
        r = self.game.ask("pick " + re.search(r"\d+", entry)[0])
        return "flashlight app" in str(r.get("messages"))

    @contextmanager
    def lamp_at_home(self):
        """Behind the boarded windows the light may stay on while he looks for his things; in a cellar it is dark by day too."""
        s, home = self.game.state(), self.notes.base_tile()
        left = self.torch is None and not self.held and self.lamp_on()  # left burning by whoever played before: it goes out after this
        on = not self.lamp_on() and not s["outside"] and home and \
            (self.sky.dark(s, -0.5) or s["pos"][2] < 0 and s.get("light") not in ("bright", "lit")) and \
            max(abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) <= 25 and not self.foes.hostiles(s, 15)
        if on:
            self.flashlight(True)
        self.held += 1
        try:
            yield
        finally:
            self.held -= 1
            if on or left:
                self.flashlight(False)

    def lamp_check(self):
        """At home in the dark: the batteries last a few hours, and in the dark he finds nothing."""
        if self.torch and self.game.ask("state").get("light") not in ("bright", "lit"):
            self.torch = False
            self.flashlight(True)

    @contextmanager
    def coat_off(self, names=("turnout coat", "flame-resistant hood", "flame-resistant gloves"), at=None):
        """Firefighter's clothes beside a fire halve the speed from heat; they come back on even if the cooking fails."""
        off, s = [], self.game.state()
        if self.foes.hostiles(s, 20) or self.body.bars(s["stamina"]) < 2.5:  # no time to stand there half dressed
            names = ()
        try:
            for name in names:
                if self.game.ask(f"takeoff {name}").get("ok"):
                    off.append(name)
                    self.loose.note(TAKEN_OFF, [name])
                self.game.close()
            yield
        except Interrupted:  # no time for that now, and the day begins with it
            off = []
            raise
        finally:
            for name in off:
                self.game.do(f"goto {at}") if at else self.notes.at_base()
                if not self.work.activity(f"wear {name}"):
                    self.game.close()
                    self.game.do(f"goto {at}") if at else self.notes.at_base()
                    if not (r := self.game.ask(f"wear {name}"))["ok"]:
                        self.game.say(f"NOT PUT BACK ON: {name}: {r.get('error') or r.get('menu')}"[:200])
                        continue
                self.loose.done(TAKEN_OFF, name)

    @skill("stash")
    def stash(self):
        """Carry the loot home and drop all but the everyday kit. With something after him he keeps it all on him and goes
        straight behind the den's door: for 41 seconds he sorted his bags, and they stood in the yard by then."""
        if self.notes.den_tile() and self.foes.stalked(self.game.ask("state")):
            self.torch = None
            self.flashlight(False)
            self.goggles(False)
            if self.loose.unpacked:
                self.loose.note(UNPACK, ["his load"], at=self.notes.store_tile() or self.notes.base_tile())
            self.game.say("the bags wait: " + self.foes.who_is_about())
            return self.house.to_den()
        self.house.home()
        self.torch = None
        self.flashlight(False)
        self.goggles(False)
        self.guns.reload("flashlight (off")
        r = self.game.do("drop all but " + ", ".join(self.inventory.keeps()))
        self.game.say(r.get("note", r.get("error", "")))
        self.loose.done(UNPACK, "his load")
        self.notes.trips.pop("counted", None)  # what he brought is food too: "only 0 portions left", with 51 just laid down
        self.inventory.fresh()
        self.lighten()
        self.arm()

    def heed_room(self, r):
        if "fits in no bag" in r.get("error", "") or any("not picked up" in m for m in r.get("messages", [])):
            self.full_bags = True

    @skill("equip")
    def equip_skill(self):
        """Make a better weapon or clothes now, whenever it was last thought of."""
        self.notes.trips.pop("equipped", None)
        if not self.equip(self.game.state()):
            raise Stop("nothing was made")

    def equip(self, s):
        """Once a day by daylight: make a clearly better weapon than all at hand, or clothes for what is bare. What is
        missing for it is remembered for the next trip."""
        now = self.sky.hours(s)
        if self.walking.away(s) or self.sky.dark(s) or self.foes.hostiles(s, 20) or self.body.bars(s["stamina"]) < 3 or now - self.notes.trips.get("equipped", -99) < 20:
            return False
        self.notes.trips["equipped"] = now
        self.notes.at_base()
        known = self.game.ask("recipes gear").get("gear", {})
        fired = self.by_fire(s, known)

        def worth(e):
            m = re.search(r"per second ([\d.]+)", e["what"])
            return float(m[1]) if m else 99 if "shoes" in e["what"] else 0

        def hours(e):
            m = re.search(r"(\d+) (hour|day)", e["time"])
            return int(m[1]) * (24 if m[2] == "day" else 1) if m else 0

        known.update(fired)
        ranked = sorted(known, key=lambda n: -worth(known[n]))
        near = sorted((n for n in ranked if "missing" in known[n]), key=lambda n: len(known[n]["missing"]))  # the least is missing
        kinds = [[n for n in near if kind in known[n]["what"]][:2] for kind in ("weapon", "shoes", "bare skin")]
        self.notes.trips["wanted"] = [f"{n} ({known[n]['what']}): {known[n]['missing'][:160]}" for two in itertools.zip_longest(*kinds) for n in two if n][:5]
        left = self.sky.at(s, self.LAST_LIGHT) - self.sky.clock(s)
        can = [n for n in ranked if "time" in known[n] and hours(known[n]) < left][:6]
        if not can:
            return False
        options = {f"make_{i + 1}": f"make {n}: {known[n]['what']}; takes {known[n]['time']}, uses up {known[n]['uses'] or 'nothing'}"
                   for i, n in enumerate(can)}
        options["nothing"] = "make none of it today; think of it again tomorrow"
        choice = self.mind.judge("equip", f"{self.foes.describe(s, [])} The survivor is {s['hunger'] or 'fed'}, {s['thirst'] or 'not thirsty'}, "
                            f"{s['tiredness'] or 'awake'}. At home behind locked doors, {left:.0f} hours of daylight left.",
                            "Should the survivor make something better to fight with or to wear now? It serves for weeks; "
                            "what is used up should not be needed for something better.", options, next(iter(options)))
        if choice == "nothing":
            return False
        name = can[int(choice.split("_")[1]) - 1]
        if name in fired:
            return self.make_by_fire(name, known[name]["what"])
        pieces = known[name]["pieces"]
        if not self.learning.carry_up(pieces):
            self.game.say(f"no place with light to make {name}")
            self.learning.carry_down(pieces)
            return False
        try:
            made = self.crafts.make(name)
        except Stop as why:
            self.game.say(str(why))
            made = False
        if made:
            if "weapon" in known[name]["what"]:
                self.arm()
            else:
                self.game.ask(f"wear {name}")
                self.game.close()
            self.game.say(f"made for the survivor: {name}, {known[name]['what']}")
        self.learning.carry_down(pieces)
        return True

    def by_fire(self, s, known):
        """What could be made at the fire place outside, where its wood lies and the store is out of reach, if only the fire burned."""
        at = self.notes.trips.get("hearth")
        if not at or re.search("rain|drizzle|storm|snow", s.get("weather") or "", re.I) or self.fire.fuel_count(self.fire.fuel(25, floors=True)) < 8 or \
                not any("nearby fire" in e.get("missing", "") for e in known.values()):
            return {}
        self.shaft(at)
        if not self.to_fire(at):
            return {}
        there = self.game.ask("recipes gear").get("gear", {})
        self.notes.at_base()
        lacks = {n: e.get("missing", "") for n, e in there.items()}
        return {n: {"what": there[n]["what"], "time": "about 2 hours beside the fire place, which is seen from far", "uses": "wood that lies there", "pieces": []}
                for n, lack in lacks.items() if ("nearby fire" in lack and lack.count("missing") == 1 and " and " not in lack) or
                (not lack and "nearby fire" in there[n].get("pieces", []))}  # the fire may burn already

    def shaft(self, at):
        """Without a spear: a long stick to the fire place, where the point of a new one is hardened. One lay in the next room,
        others thirty tiles off, and a rock stayed his weapon as none was within reach of the fire."""
        if any("spear" in w and not re.search(self.BROKEN, w) for w in self.game.ask("gear").get("weapons", [])):
            return
        found = []
        for tile, names in self.notes.seen.items():
            x, y, z = map(int, tile.split(","))
            far = max(abs(x - at[0]), abs(y - at[1]))
            if z == at[2] and far <= 50:
                # a pointed one is no firewood and is still there when the fire burns
                found += [(far > 4, "pointy" not in m[0], far, m[0], x, y) for n in names if (m := re.search(self.SHAFT, n)) and "burnt" not in n]
        for elsewhere, _plain, _far, name, x, y in sorted(found)[:3]:
            if not elsewhere:
                return
            self.walking.to_floor(at)
            if self.work.undisturbed(f"goto @{x},{y} 1") and self.game.do(f"goto @{x},{y}")["ok"] and self.walking.grab(name).get("ok"):
                self.game.say(f"a {name} for a new spear goes to the fire place")
                try:
                    self.to_fire(at)
                finally:
                    self.walking.let_go()
                return
            self.notes.note_items(self.game.do("look 1"))  # it lies there no more

    def to_fire(self, at):
        """Walk beside the fire place on that tile. @return whether he stands there."""
        self.walking.to_floor(at)
        self.work.undisturbed(f"goto @{at[0]},{at[1]} 1")
        self.notes.note_items(self.game.do("look 3"))  # what was dropped on the way home from it
        x, y, z = self.game.state()["pos"]
        return z == at[2] and max(abs(at[0] - x), abs(at[1] - y)) == 1

    def make_by_fire(self, name, what):
        """Light the fire outside and make that beside it, as a wooden spear with a hardened point."""
        at, made = self.notes.trips["hearth"], False
        self.body.needs()  # the water is down in the store, and the fire burns on while somebody drinks there
        try:
            if self.fire.fuel_count(self.fire.fuel(14, floors=True)) < 8:  # a tree takes minutes now, and no walk for sticks while the fire goes out
                self.fire.stock_wood(2)
            if self.to_fire(at):
                self.fire.fire_side = self.game.state()["pos"]
                made = self.kitchen.roast(f"@{at[0]},{at[1]}", name)
        except Died:
            raise
        except Stop as why:
            self.game.say(str(why))
        finally:
            self.fire.fire_side = None
        if made:  # it fits in no bag: into the hand here, where it lies, or it stays outside
            self.arm()
            mine = any(name in w and "(wielded)" in w and not re.search(self.BROKEN, w) for w in self.game.ask("gear").get("weapons", []))
            self.game.say(f"made for the survivor: {name}, {what}" if mine or "weapon" not in what else f"{name} is made, but not in hand")
        self.notes.at_base()
        return True

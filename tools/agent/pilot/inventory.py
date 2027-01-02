"""What he carries: what belongs on him, what is looted first, and what is put down when it gets too much."""
import json
import re
from dataclasses import dataclass, replace

from .part import Part, Stop
from .skills import skill
from .tables import among, ENOUGH, GUN, INSETS, KIT


@dataclass(frozen=True)
class Thing:
    """One kind of thing, on him or within reach."""
    where: str  # wielded, carried or near
    name: str  # with what is in it: "plastic bottle > 500mL water"
    count: int
    kg: float  # all of them together
    litres: float
    fits: bool = True


class Inventory(Part):
    """What he carries: what belongs on him, what is looted first, and what is put down when it gets too much.

    Every thing has a worth (`worth`, from the tables and from what is short or plentiful at home), and a burden: the
    share of what he can carry, or of the room in his bags, that it takes. What is clearly better by these two is done
    at once; where it is close the model is asked, and whoever watches when the model is unsure."""

    CLEAR = 1.5  # this many times better needs no asking
    HEAVY = 1.  # kg, one piece: a thing of the kit that is thought over once in a while
    FINE = 40  # worth that much or more: one of the things no survivor leaves behind
    LADEN, SPARE_KG, SPARE_L = 90, 3., 3.  # % of what he can carry, or this little left of it: the load goes home
    LITTLE = 2.5  # worth less than this it stays where it lies

    ALSO: list = []  # what this character packs beside the usual kit: [what for, [names], how many]
    NOT_PACKED = ""  # and what of the kit stays at home

    def start(self):
        self.fresh()

    def kit(self):
        """What is packed for every trip: [(what for, names, how many)]."""
        usual = [(why, [name for name in names if not among(self.NOT_PACKED, name)], n) for why, names, n in KIT]
        return [row for row in usual if row[1]] + [tuple(row) for row in self.ALSO]

    def fresh(self):
        """At the start of a search and after the loot is put away: count again what lies at home, and nothing is out of favour."""
        self.put_down = set()  # (tile, name): let go for something better, not to be picked up again at once
        self.counted = {}

    # what there is

    def things(self):
        """@return the things on him and within reach, kg he can still carry, litres still free."""
        r = self.game.ask("weigh")
        return ([Thing(t["where"], self.full(t["name"]), t["count"], t["kg"], t["l"], t.get("fits", True)) for t in r.get("things", [])],
                r.get("capacity_kg", 50) - r.get("carried_kg", 0), r.get("room_l", 0))

    @staticmethod
    def full(name):
        """The name as the commands take it: without the marks in front, and a comma would end it."""
        return re.sub(r"^[|\\/.+]{1,3}\s", "", name).split(",")[0]

    def at_home(self, pattern):
        """How many of it were last seen lying at home."""
        if pattern in self.counted:
            return self.counted[pattern]
        store, n = self.notes.store_tile(), 0
        for at, names in self.notes.seen.items():
            x, y, _z = map(int, at.split(","))
            if store and max(abs(store[0] - x), abs(store[1] - y)) <= 14:
                n += sum(int((re.match(r"\d+(?= x )", name) or [1])[0]) for name in names if re.search(pattern, name, re.I))
        self.counted[pattern] = n
        return n

    # what it is worth

    def worth(self, name):
        """What it is worth now: of what lies at home in heaps one more is worth little, of what is missing there much."""
        value = self.looting.worth(name) or 7 * self.looting.precious(name)
        if self.looting.precious(name):
            return value + self.FINE
        if re.search(self.kitchen.COOKS, name, re.I) and not self.at_home(self.kitchen.COOKS):
            return self.FINE  # weeks of elderberries and roots are poison or nothing without one
        for pattern, enough in ENOUGH:
            if re.search(pattern, name, re.I):
                have = self.at_home(pattern)
                return value * (.3 if have >= enough else 1.5 if have < enough / 4 else 1)
        if value and re.search(self.water.PURE, name):  # with 13 empty bottles at home he left three full ones, and had not a drop there
            have = self.water.stock if self.water.stock is not None else self.notes.trips.get("stock", 0)
            return value * (2 if have < 3 else .5 if have > 20 else 1)
        if value and self.looting.food_among([name]):
            have = self.counted["food"] = self.counted["food"] if "food" in self.counted else self.kitchen.food_left()
            return value * (1.5 if have < 12 else .5 if have > 60 else 1)
        return value

    @staticmethod
    def burden(thing, kilos, litres):
        """The share of what he can still take that it uses up, by weight or by room, whichever is scarcer."""
        return max(thing.kg / max(kilos, .1), thing.litres / max(litres, .1), .01)

    # what belongs on him

    @staticmethod
    def pieces(thing, name):
        """How many of @p name one of these is: a box of 66 wipes is 66."""
        m = re.search(rf"> (\d+) (?=[^>]*{re.escape(name)})", thing.name, re.I)
        return int(m[1]) if m else 1

    def sort_out(self, things):
        """Tells the kit from the loot. What stays on him is the kit, no more of each than serves it, what belongs to the guns that can
        shoot, and the spare weapon. @return ([what stays, as `drop all but` wants it], [Thing: what he carries beyond that])."""
        left_at_home, spare = self.notes.trips.get("kit_left", {}), self.notes.trips.get("spare")
        rows = [(names, n) for _why, names, n in self.kit() + INSETS] + [([name], 0) for name in self.guns.armoury()] + ([([spare], 1)] if spare else [])
        if blade := re.search(GUN, self.game.ask("state").get("wielding", ""), re.I) and self.gear.for_blows():
            rows.append(([self.full(blade)], 1))  # with the rifle in hand his hatchet counted as loot, and was put away with it
        over, stays = {i: t.count for i, t in enumerate(things) if t.where != "near"}, {}
        for names, n in rows:
            for name in names:
                for i in over:
                    each = self.pieces(things[i], name)
                    if name in left_at_home or not over[i] or name.lower() not in things[i].name.lower() or n < 0:
                        continue
                    some = min(over[i], -(-n // each)) if n else over[i]
                    over[i] -= some
                    stays[name] = stays.get(name, 0) + some
                    n = n - some * each or -1 if n else 0
        share = {i: n / things[i].count for i, n in over.items() if n and things[i].where == "carried"}
        return [f"{n} {name}" for name, n in stays.items()], [
            replace(things[i], count=over[i], kg=things[i].kg * part, litres=things[i].litres * part) for i, part in share.items()]

    def keeps(self):
        """What stays on him when the loot is put away."""
        return self.sort_out(self.things()[0])[0]

    def loose_things(self, things):
        """What he carries beyond that: loot, and more of a thing than the kit asks for."""
        return self.sort_out(things)[1]

    def pack(self):
        """Before a trip: what the kit asks for and lies at home goes into the pockets."""
        self.fresh()
        mine = [t for t in self.things()[0] if t.where != "near"]
        left, got, missing = self.notes.trips.get("kit_left", {}), [], []
        for why, names, n in self.kit():
            have = sum(t.count * self.pieces(t, name) for t in mine for name in names if name.lower() in t.name.lower())
            for name in names:
                if have >= n or name in left or not self.at_home(re.escape(name.split(" > ")[0])):
                    continue
                if self.game.ask(f"take {n - have} {name}").get("ok"):
                    got.append(f"{n - have} {name}")
                    have = n
            if not have and not any(name in left for name in names):
                missing.append(f"{names[0]} ({why})")
        if got:
            self.game.say("packed: " + ", ".join(got))
        if missing != self.notes.trips.get("kit_missing", []):
            self.notes.trips["kit_missing"] = missing
            if missing:
                self.game.say("the kit lacks: " + ", ".join(missing))

    def review(self, s):
        """Once a week each heavy thing of the kit has to earn its place: what was of no use is left at home."""
        now = self.sky.hours(s)
        seen = self.notes.trips.setdefault("kit_weighed", {})
        for t in self.things()[0]:
            role = next(((why, name) for why, names, _n in self.kit() for name in names if name.lower() in t.name.lower()), None)
            if t.where != "carried" or not role or t.kg / t.count < self.HEAVY or now - seen.get(role[1], -999) < 7 * 24:
                continue
            verdict = self.mind.judge(
                "kit", f"{self.foes.describe(s, [])} In the pockets on every trip: {t.count} {t.name}, {t.kg:.1f} kg, {role[0]}. "
                f"He carries {self.gear.load(s)}% of what he can with nothing looted yet; what stays at home leaves room for more loot.",
                f"Should the {t.name} go along on every trip, or stay at home?",
                {"carry": f"take it along, {role[0]}", "leave": "leave it at home, it can be fetched when it is needed"}, "carry")
            self.notes.trips.setdefault("kit_weighed", {})[role[1]] = now  # asking reads the file anew
            if verdict == "leave":
                self.notes.trips.setdefault("kit_left", {})[role[1]] = now
                self.notes.at_base()
                self.game.do(f"drop {t.name}")
                self.game.say(f"left at home from now on: {t.name}, {t.kg:.1f} kg")
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))

    # what is looted

    def wants(self, at, name):
        """Whether it is worth picking up there at all."""
        return not self.was_put_down(at, name) and self.worth(name) >= self.LITTLE

    def was_put_down(self, at, name):
        return (tuple(at), self.foes.short(name)) in self.put_down

    def leave(self, at, names):
        """It stays there, and is not gone for again on the same round."""
        self.put_down |= {(tuple(at), self.foes.short(n)) for n in names}

    def worth_going_home(self, left):
        """Whether the load is brought home before the search goes on: the bags are full, or something fine had to stay. One plank
        that is too long for any bag is no reason."""
        _things, kilos, litres = self.things()
        return self.gear.load() >= self.LADEN or kilos < self.SPARE_KG or litres < self.SPARE_L or any(map(self.looting.precious, left))

    def take(self, x, y, names):
        """The finds of one tile, the best for its burden first. What does not fit is weighed against what he carries already."""
        things, kilos, litres = self.things()
        near = {}
        for t in things:
            if t.where == "near":
                name = self.foes.short(t.name)
                was = near.get(name, replace(t, name=name, count=0, kg=0, litres=0))
                near[name] = replace(was, count=was.count + t.count, kg=was.kg + t.kg, litres=was.litres + t.litres, fits=was.fits and t.fits)
        short = {self.foes.short(n): n for n in names}
        finds = [(self.worth(full), near.get(n) or Thing("near", n, 1, .5, .5)) for n, full in short.items()]
        if all(t.fits for _w, t in finds) and sum(t.kg for _w, t in finds) <= kilos and sum(t.litres for _w, t in finds) <= litres * .8:
            return self.looting.pick_up(x, y, list(short))
        said, last = [], {}
        for worth, t in sorted(finds, key=lambda f: (f[0] >= self.FINE, f[0] / self.burden(f[1], kilos, litres)), reverse=True):
            things, kilos, litres = self.things()
            if t.kg > kilos or t.litres > litres or not t.fits:
                if not self.make_room(t, worth, things, kilos, litres):
                    said.append(f"{t.name} is not picked up: " + ("too heavy" if t.kg > kilos else "no room"))
                    continue
            last = self.looting.pick_up(x, y, [t.name])
            said += last.get("messages", []) or ([f"{t.name} is not picked up"] if not last.get("ok") else [])
        return {**last, "ok": True, "messages": said}

    def make_room(self, find, worth, things, kilos, litres):
        """Put down what is worth least for its burden until the find fits, if that is a good trade. @return whether it was done."""
        need_kg, need_l, goes, lost = find.kg - kilos, find.litres - litres, [], 0
        pile = [(self.worth(t.name), t) for t in self.loose_things(things)]
        for value, t in sorted(pile, key=lambda p: p[0] / max(p[1].kg, p[1].litres, .05)):
            if need_kg <= 0 and need_l <= 0:
                break
            if t.kg <= 0 and need_l <= 0 or value >= self.FINE > worth:
                continue
            goes.append(t)
            lost += value
            need_kg, need_l = need_kg - t.kg, need_l - t.litres
        if need_kg > 0 or need_l > 0 or not goes:
            return False
        told = ", ".join(f"{t.count} {t.name} ({t.kg:.1f} kg, {t.litres:.1f} L)" for t in goes)
        if lost * self.CLEAR > worth:  # not clearly better
            if lost >= worth * self.CLEAR or max(lost, worth) < self.FINE:  # clearly worse, or not worth a question
                return False
            s = self.game.state()
            choice = self.mind.judge(
                "swap", f"{self.foes.describe(s, [])} His bags are full. Found: {find.count} {find.name} ({find.kg:.1f} kg, {find.litres:.1f} L). "
                f"To take it he has to put down: {told}. {self.home_told()}",
                f"Should he take the {find.name} and leave the other things here?",
                {"swap": f"take the {find.name}, put down {', '.join(t.name for t in goes)}", "leave": f"leave the {find.name}"}, "leave")
            if choice != "swap":
                return False
        self.let_go(goes, f"for the {find.name}")
        return True

    def let_go(self, goes, why):
        """Put things down here, and remember not to pick them up again on the same round."""
        pos = self.game.state()["pos"]
        self.game.do("drop " + ", ".join(f"{t.count} {t.name}" for t in goes))
        self.put_down |= {(tuple(pos[:2]), self.foes.short(t.name)) for t in goes}
        self.notes.note_items(self.game.do("look 1"))
        self.game.say(f"put down {why}: " + ", ".join(f"{t.count} {t.name}" for t in goes))

    def home_told(self):
        return f"At home are {self.kitchen.larder_told('of food')}."

    # what is too much

    def relief(self, things, over):
        """Ways to get rid of @p over kg: [(what goes, what it is worth)], the one that costs least first."""
        pile = [(self.worth(t.name), t) for t in self.loose_things(things) if t.kg >= .05]
        ways = []
        for order in (lambda p: p[0] / p[1].kg, lambda p: -p[1].kg):
            goes, kg = [], 0
            for value, t in sorted(pile, key=order):
                if kg < over:
                    goes.append((value, t))
                    kg += t.kg
            if kg >= over and {t.name for _v, t in goes} not in [{t.name for t in w[0]} for w in ways]:
                ways.append(([t for _v, t in goes], sum(v for v, _t in goes)))
        return sorted(ways, key=lambda w: w[1])

    def unburden(self):
        """Over his limit every step costs breath, and a fight met without breath is lost: something has to go."""
        s = self.game.state()
        load = self.gear.load(s)
        if load <= 100:
            return True
        things, kilos, _litres = self.things()
        ways = self.relief(things, -kilos)
        if not ways:  # the kit itself is too much for him: what of it stays is not for a rule to say
            self.mind.handback("load", f"he carries {load}% of what he can, and nothing of it is loot: every step costs breath, and a fight "
                               "on the way finds him without any", {"go": "on with it as it is, or after dropping something by hand"}, "", "go")
            return False
        goes, lost = ways[0]
        if max(self.worth(t.name) for t in goes) >= self.FINE or len(ways) > 1 and lost * self.CLEAR > ways[1][1]:
            options = {f"drop_{i + 1}": "put down " + ", ".join(f"{t.count} {t.name} ({t.kg:.1f} kg)" for t in way) for i, (way, _lost) in enumerate(ways)}
            options["carry"] = "carry it all home, slowly and short of breath"
            choice = self.mind.judge(
                "load", f"{self.foes.describe(s, [])} He carries {load}% of what he can: over 100% every step costs breath, and a fight on the "
                f"way finds him without any. {self.home_told()} What is put down here can be fetched later.",
                "What should he put down?", options, "drop_1")
            if choice == "carry":
                return False
            goes = ways[int(choice.split("_")[1]) - 1][0]
        self.let_go(goes, "as too heavy")
        return True

    @skill("pack")
    def pack_skill(self):
        """Put the kit for a trip into the pockets, and say what is missing."""
        if self.walking.away(self.game.state()):
            raise Stop("only at home")
        self.pack()

    @skill("unburden")
    def unburden_skill(self):
        """Put down what is worth least when he carries more than he can."""
        self.put_down.clear()
        self.unburden()

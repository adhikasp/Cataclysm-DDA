"""Unfinished business: what was put down, taken off or left behind, and has to be fetched, put on or brought home yet.

It is written down the moment it happens and struck off when it is settled, so nothing is forgotten however the work
ended. What lies near is settled by the day's loop, what lies far is a trip to choose like any other.
"""
import json
import re
from collections import Counter

from .part import Part, Stop

BAGS, TAKEN_OFF, LOAD, TORN, ARMS, UNPACK = "bags", "clothes", "load", "torn", "arms", "unpack"


class Loose(Part):
    """Unfinished business."""

    NEAR = 15  # tiles: picked up at once when all is quiet
    TRIES = 3

    @property
    def open(self):
        return self.notes.trips.setdefault("loose", [])

    def note(self, kind, what, at=None, to=None, holds=()):
        """These things are at @p at now, and @p to is where a load was to go."""
        s = self.game.state()
        self.open.append({"kind": kind, "what": list(what), "at": list(at or s["pos"]), "to": to, "holds": list(holds),
                          "since": self.sky.hours(s), "tries": 0})
        self.keep()

    def keep(self):
        """Written down at once: a skill that is cut short forgot the pack with the rifle it had just put down."""
        new = self.notes.trips_file.with_suffix(".new")
        new.write_text(json.dumps(self.notes.trips))
        new.replace(self.notes.trips_file)  # whole or not at all: this may be cut short as well

    def carried(self):
        """How many he has of each thing, by name without its marks for wear and contents."""
        mine = Counter()
        for line in self.game.ask("inv").get("inventory", []):
            for one in re.split(r", |: | > |^wielding ", line):
                many, name = re.match(r"(?:(\d+) x )?(?:[^\w(]+ )?(.*)", re.sub(r" ?\[[^\]]*\]|⁺", "", one)).groups()
                if name and not re.match(r"\d+ (?:\w+ / \d+ )?\w+$", name):  # "9 items" is no thing
                    mine[name.strip()] += int(many or 1)
        return mine

    def fell(self, before, now, at):
        """A grab or a fall tore a pocket open here: what is missing since lies on a tile beside. It was the rifle, twice."""
        lost = [name for name, n in before.items() if now.get(name, 0) < n]
        self.game.say(f"TORN OFF at @{at[0]},{at[1]}: " + (", ".join(lost) or "something"))
        self.note(TORN, lost or ["something"], at=at)

    def pick_up(self, e):
        """What was torn off around there. @return whether that is over."""
        look, names = self.game.do("look 3"), e["what"]
        self.notes.note_items(look)
        for lot in sorted(look["items"], key=lambda i: max(abs(i["dx"]), abs(i["dy"]))):
            his = [n for n in names if any(n in lying for lying in lot["names"])] if names != ["something"] else \
                [self.foes.short(n) for n in lot["names"] if self.looting.precious(n)]
            if his and self.game.do(f"take @{look['center'][0] + lot['dx']},{look['center'][1] + lot['dy']} " + ", ".join(his)).get("ok"):
                names = e["what"] = [n for n in names if n not in his]
        if names and names != ["something"] and e["tries"] < self.TRIES:
            return False
        self.open.remove(e)
        self.keep()
        return True

    def done(self, kind, name, at=None):
        """That is on his back again, or where it belongs."""
        for e in reversed(self.open):
            if e["kind"] == kind and name in e["what"] and at in (None, e["at"]):
                e["what"].remove(name)
                if not e["what"]:
                    self.open.remove(e)
                self.keep()
                return

    def worn_again(self):
        """Strikes off what he wears, whoever put it on him: it sent him out at night for the bag on his own back."""
        worn = " | ".join(text.split(" > ")[0].split(": enc")[0] for text in self.game.ask("gear").get("worn", []))
        for e in [e for e in self.open if e["kind"] in (BAGS, TAKEN_OFF)]:
            for name in [n for n in e["what"] if n in worn]:
                self.done(e["kind"], name, e["at"])
        for e in [e for e in self.open if e["kind"] == ARMS]:
            for name in [n for n in e["what"] if self.gear.carried(n) or n in self.game.state()["wielding"]]:
                self.done(ARMS, name, e["at"])

    @property
    def unpacked(self):
        """Whether the last load is where it belongs. If not, the state `Laden` sees to it once nobody is after him any more."""
        return not any(e["kind"] == UNPACK for e in self.open)

    def away_from(self, e, s):
        return max(abs(e["at"][i] - s["pos"][i]) for i in (0, 1)) + 50 * abs(e["at"][2] - s["pos"][2])

    def near(self, s, kinds=(BAGS, TAKEN_OFF, LOAD, TORN, ARMS)):
        """The nearest that can be settled right here, or None."""
        lot = [e for e in self.open if e["kind"] in kinds and e["tries"] < self.TRIES and self.away_from(e, s) <= self.NEAR]
        return min(lot, key=lambda e: self.away_from(e, s), default=None)

    @staticmethod
    def told(e):
        return {BAGS: "put down", TAKEN_OFF: "taken off", LOAD: "left on the way", TORN: "torn off in a fight",
                ARMS: "laid down for another weapon", UNPACK: "brought home and not yet put away"}[e["kind"]] + ": " + ", ".join(e["what"])

    def settle(self, e):
        """Go there and see to it. @return whether that is over."""
        self.worn_again()
        if e not in self.open:
            return True
        e["tries"] += 1
        self.keep()
        x, y, z = e["at"]
        if self.game.state()["pos"] != e["at"]:
            self.work.undisturbed(f"goto @{x},{y}")
        s = self.game.state()
        if s["pos"] != e["at"] or self.foes.hostiles(s, 4):
            return False
        if e["kind"] == TORN:
            return self.pick_up(e)
        if e["kind"] == LOAD:
            self.open.remove(e)  # noted anew if it does not get there this time either
            try:
                self.walking.haul(f"@{x},{y}", e["to"], ", ".join(e["what"]))
            except Stop as why:
                self.game.say(f"{', '.join(e['what'])}: {why}")
            return True
        self.notes.note_items(self.game.do("look 1"))
        lying = " | ".join(self.notes.seen.get(f"{x},{y},{z}", []))
        for name in list(e["what"]):
            if e["kind"] == ARMS and name in lying and self.as_good(name):
                self.game.say(f"the {name} may lie here: what is in his hands is as good")
                self.done(ARMS, name, e["at"])
                continue
            if (self.gear.wield if e["kind"] == ARMS else self.gear.put_on)(name):
                self.done(e["kind"], name, e["at"])
                continue
            self.game.close()
            if name not in lying:
                self.game.say(f"{name} is not there any more")
                self.done(e["kind"], name, e["at"])
        return e not in self.open

    def as_good(self, name):
        """Whether the weapon in hand does as well as that one beside him. Taken up in any case, each was laid down for the other:
        club and spear changed places for a whole day."""
        plain, worth = self.guns.plain, {}
        for score, weapon, where, _cost in self.gear.weapons():
            worth[where == "wielded", plain(weapon)] = score
        mine = max((score for (held, _), score in worth.items() if held), default=0)
        return 0 < worth.get((False, plain(name)), 0) <= 1.1 * mine

    def fetch(self, bags, at, clear=12):
        """Take up the bags again that were put down for a fight; at home they may lie, before a trip one is put on."""
        s = self.game.state()
        if self.notes.base_tile() and not self.walking.away(s):
            return
        there = [c for c in self.foes.hostiles(s, 20) if self.foes.pace(c) >= .3 and  # by the time we are there, so is it
                 max(abs(at[i] - s["pos"][i] - c[d]) for i, d in ((0, "dx"), (1, "dy"))) <= clear]
        if there or self.combat.lurks_at(s, *at[:2]) or self.foes.hostiles(s, clear) or not self.game.do(f"goto @{at[0]},{at[1]}")["ok"] or \
                self.foes.hostiles(self.game.state(), 4):
            self.game.say(f"LEFT BEHIND at @{at[0]},{at[1]}: " + ", ".join(bags))
            return
        for bag in bags:
            if self.gear.put_on(bag):
                self.done(BAGS, bag, list(at))

    def trips(self):
        """What lies too far off to be settled in passing: [(what it is, how to do it)]."""
        s, out = self.game.state(), []
        if self.open:
            self.worn_again()
        for e in self.open:
            far = self.away_from(e, s)
            if e["kind"] in (TAKEN_OFF, UNPACK) or far <= self.NEAR or e["tries"] >= 2 * self.TRIES or not (facts := self.places.way_facts(*(p // 24 for p in e["at"][:2]))):
                continue
            holds = f", with {', '.join(e['holds'][:6])} in it" if e["holds"] else ""
            hours = self.sky.hours(s) - e["since"]
            out.append((f"fetch what is his own and was {self.told(e)}{holds}, {hours:.0f} hours ago; {facts}", lambda e=e: self.bring(e)))
        return out

    def bring(self, e):
        """All the way there and home again."""
        x, y, _z = e["at"]
        self.walking.to_floor(e["at"])  # right above the cellar he sat in lay the spear, and the walk knew no way there
        self.walking.go(f"@{x},{y}")
        self.settle(e)
        self.house.home()
        if e["kind"] == BAGS:
            self.gear.stash()

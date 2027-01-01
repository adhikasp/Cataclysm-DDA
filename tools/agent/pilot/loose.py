"""Unfinished business: what was put down, taken off or left behind, and has to be fetched, put on or brought home yet.

It is written down the moment it happens and struck off when it is settled, so nothing is forgotten however the work
ended. What lies near is settled by the day's loop, what lies far is a trip to choose like any other.
"""
from .part import Part, Stop

BAGS, TAKEN_OFF, LOAD = "bags", "clothes", "load"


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

    def done(self, kind, name, at=None):
        """That is on his back again, or where it belongs."""
        for e in reversed(self.open):
            if e["kind"] == kind and name in e["what"] and at in (None, e["at"]):
                e["what"].remove(name)
                if not e["what"]:
                    self.open.remove(e)
                return

    def away_from(self, e, s):
        return max(abs(e["at"][i] - s["pos"][i]) for i in (0, 1)) + 50 * abs(e["at"][2] - s["pos"][2])

    def near(self, s, kinds=(BAGS, TAKEN_OFF, LOAD)):
        """The nearest that can be settled right here, or None."""
        lot = [e for e in self.open if e["kind"] in kinds and e["tries"] < self.TRIES and self.away_from(e, s) <= self.NEAR]
        return min(lot, key=lambda e: self.away_from(e, s), default=None)

    @staticmethod
    def told(e):
        return {BAGS: "put down", TAKEN_OFF: "taken off", LOAD: "left on the way"}[e["kind"]] + ": " + ", ".join(e["what"])

    def settle(self, e):
        """Go there and see to it. @return whether that is over."""
        e["tries"] += 1
        x, y, z = e["at"]
        if self.game.state()["pos"] != e["at"]:
            self.work.undisturbed(f"goto @{x},{y}")
        s = self.game.state()
        if s["pos"] != e["at"] or self.foes.hostiles(s, 4):
            return False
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
            if self.work.activity(f"wear {name}"):
                self.done(e["kind"], name, e["at"])
                continue
            self.game.close()
            if name not in lying:
                self.game.say(f"{name} is not there any more")
                self.done(e["kind"], name, e["at"])
        return e not in self.open

    def fetch(self, bags, at, clear=12):
        """Take up the bags again that were put down for a fight; at home they may lie, before a trip one is put on."""
        s = self.game.state()
        if self.notes.base_tile() and not self.walking.away(s):
            return
        there = [c for c in self.foes.hostiles(s, 20) if self.foes.pace(c) >= .3 and  # by the time we are there, so is it
                 max(abs(at[i] - s["pos"][i] - c[d]) for i, d in ((0, "dx"), (1, "dy"))) <= clear]
        if there or self.foes.hostiles(s, clear) or not self.game.do(f"goto @{at[0]},{at[1]}")["ok"] or \
                self.foes.hostiles(self.game.state(), 4):
            self.game.say(f"LEFT BEHIND at @{at[0]},{at[1]}: " + ", ".join(bags))
            return
        for bag in bags:
            if self.work.activity(f"wear {bag}"):
                self.done(BAGS, bag, list(at))

    def trips(self):
        """What lies too far off to be settled in passing: [(what it is, how to do it)]."""
        s, out = self.game.state(), []
        for e in self.open:
            far = self.away_from(e, s)
            if e["kind"] == TAKEN_OFF or far <= self.NEAR or e["tries"] >= 2 * self.TRIES or not (facts := self.places.way_facts(*(p // 24 for p in e["at"][:2]))):
                continue
            holds = f", with {', '.join(e['holds'][:6])} in it" if e["holds"] else ""
            hours = self.sky.hours(s) - e["since"]
            out.append((f"fetch what is his own and was {self.told(e)}{holds}, {hours:.0f} hours ago; {facts}", lambda e=e: self.bring(e)))
        return out

    def bring(self, e):
        """All the way there and home again."""
        x, y, _z = e["at"]
        self.walking.go(f"@{x},{y}")
        self.settle(e)
        self.house.home()
        if e["kind"] == BAGS:
            self.gear.stash()

"""The car: up to it, in, along the road to a map tile, and parked there.

`travel` drives only for whoever is at the wheel with the engine on; else it walks, out of the car and all the way.
"""
import json
import re

from .guard import unguarded
from .part import Part, Stop
from .skills import skill


class Driving(Part):
    """The car: up to it, in, along the road to a map tile, and parked there."""

    NO_WAY = "Can't see a path|about to crash|lose control|can't see anything"

    def remember(self, tile):
        """Where its controls are: it stays there until he drives it."""
        self.notes.trips["car"] = list(tile[:2])
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))

    def seat(self):
        """The vehicle he sits in, as the game tells it, or {}."""
        return self.game.ask("state").get("vehicle") or {}

    def quietly(self, line):
        """A command at the wheel: whoever comes into view stops it, and is left behind."""
        r = self.game.ask(line)
        for _ in range(8):
            if r.get("category") != "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                break
            r = self.game.ask("act IGNORE")
        self.game.messages += [m for m in r.get("messages", []) if "safe mode" not in m]
        return r

    @skill("drive DX DY")
    def drive(self, dx, dy):
        """Drive the car to the road nearest to that map tile, counted from here, and park it there."""
        s = self.game.state()
        goal = [p // 24 + int(d) for p, d in zip(s["pos"], (dx, dy))]
        if not (at := self.notes.trips.get("car")):
            raise Stop("no car known, look at one with `auto car @X,Y` first")
        self.walking.go("@{},{}".format(*at))
        try:
            self.take_the_wheel()
            self.roll(goal)
        finally:
            self.park()
        x, y = (p // 24 for p in self.game.state()["pos"][:2])
        off = max(abs(goal[0] - x), abs(goal[1] - y))
        if off > 3:
            raise Stop(f"the car stands {off} map tiles from where it should go")
        self.game.say("drove there" + (f", {off} map tiles short of it" if off else ""))

    @unguarded
    def take_the_wheel(self):
        for _ in range(8):
            car = self.seat()
            if not car:
                raise Stop("not in the car: its controls are not where they were")
            if car["at_wheel"] and car["engine_on"]:
                return
            r = self.game.ask("act control_vehicle")
            if r.get("category") == "YESNO":  # a two-handed weapon is put away first
                r = self.game.ask("key Y")
                if lost := [m for m in r.get("messages", []) if "falls to" in m]:  # no room for it in the car
                    raise Stop("not driven off: " + " ".join(lost)[-200:] + " Make room on a seat for it first.")
            entries = " ".join(r.get("menu", {}).get("entries", []))
            for what in ("Turn on the engine", "Drop item", "Control vehicle"):
                if what in entries:
                    self.quietly(f"pick {what}")
                    break
            else:
                if entries:
                    self.game.ask("act QUIT")
            self.quietly("key .")
        raise Stop("the car does not start: " + " ".join(self.game.messages[-4:])[:300])

    @unguarded
    def roll(self, goal):
        """A car needs a road: the map tile itself, or the nearest one around it that there is a way to."""
        near = sorted(((x, y) for x in range(-3, 4) for y in range(-3, 4)), key=lambda d: (max(map(abs, d)), sum(map(abs, d))))
        troubles = 0
        while troubles <= 4:
            x, y = (p // 24 for p in self.game.ask("state")["pos"][:2])
            left = max(abs(goal[0] - x), abs(goal[1] - y))
            for dx, dy in near:
                if max(abs(dx), abs(dy)) >= max(left, 1):  # no nearer than he is
                    return
                r = self.quietly(f"travel {goal[0] + dx - x} {goal[1] + dy - y}")
                if r.get("ok"):
                    break
            else:
                return
            said = " ".join(r.get("messages", []))
            if "reached your destination" in said:
                return
            if not self.seat().get("at_wheel"):
                raise Stop("no longer at the wheel: " + said[-200:])
            now = tuple(p // 24 for p in self.game.ask("state")["pos"][:2])
            troubles += 1 if now == (x, y) else 0
            if re.search(self.NO_WAY, said) and now == (x, y):
                self.back_up(3 + 3 * troubles)

    def back_up(self, steps):
        """Something stands right before the car: some way backward, and then another look."""
        self.brake()
        start = self.game.ask("state")["pos"]
        self.quietly("act DOWN")
        for _ in range(4 * steps):
            self.quietly("key .")
            pos = self.game.ask("state")["pos"]
            if max(abs(pos[i] - start[i]) for i in (0, 1)) >= steps:
                break
        self.brake()

    def brake(self):
        for _ in range(12):
            if not self.seat().get("speed"):
                return
            self.quietly("act smash")  # at the wheel that is the handbrake

    @unguarded
    def park(self):
        """Stand still, engine off, and everything as before the ride."""
        if self.seat().get("at_wheel"):
            self.brake()
            r = self.game.ask("act control_vehicle")
            if "Stop driving" in " ".join(r.get("menu", {}).get("entries", [])):
                self.quietly("pick Stop driving")
        if self.seat():
            self.remember(self.game.ask("state")["pos"])
        self.gear.arm()

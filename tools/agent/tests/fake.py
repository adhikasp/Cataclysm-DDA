"""A pretend game: just enough of one to see what the pilot does, and in what order, without the real thing."""
import re
import tempfile
from pathlib import Path

from pilot import Pilot

ZOMBIE = {"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 2, "dx": 2, "dy": 0}


class Game:
    """Answers one line like the game does. Time passes with every walk and every wait; what a test wants to happen
    on the way stands in @p events: [(pattern of a line, what to do with this game)], each of them once."""

    def __init__(self, **state):
        self.s = {
            "ok": True, "category": "DEFAULTMODE", "windows": [], "date": "Sunday, Jul 27", "weather": "Clear", "light": "bright", "place": "house",
            "outside": False, "pos": [100, 100, 0], "standing_on": "the floor", "stamina": "|||||", "pain": "", "speed": 100, "focus": 100,
            "hp": {k: "|||||" for k in ("head", "torso", "left arm", "right arm", "left leg", "right leg")}, "skills": {}, "morale": 0,
            "hunger": "", "thirst": "", "tiredness": "", "warmth": "Comfortable", "weight_feeling": "Normal", "carry": "20%", "move_mode": "walk",
            "wielding": "crowbar", "effects": [], "wounds": [], "creatures": [], "messages": [],
            "map_radius": [20, 20], "map": ["." * 41] * 41, **state}
        self.minutes, self.asked, self.events = 10 * 60., [], []
        self.prepared = None  # run or walk from the next step on; until then the state names the old mode, like the game
        self.who = None  # {name, world, ...}; an older game does not say
        self.watch, self.frozen = True, False  # frozen: no wait passes any time
        self.worn, self.not_his = [], ()  # what belongs to somebody else does not go on, and the game does not say so
        self.things, self.capacity, self.room = [], 50., 60.  # [where, name, count, kg of one, litres of one]

    def reply(self, **more):
        h, m = divmod(self.minutes, 60)
        return {**self.s, "pos": list(self.s["pos"]), "since_start": self.minutes * 60,
                "time": f"{(int(h) - 1) % 12 + 1}:{int(m):02}:{int(m * 60 % 60):02} {'AM' if h % 24 < 12 else 'PM'}", **more}

    def __call__(self, line):
        self.asked.append(line)
        for event in self.events:
            if re.search(event[0], line):
                self.events.remove(event)
                event[1](self)
                break
        if walk := re.match(r"goto @(-?\d+),(-?\d+)", line):
            self.s["pos"][:2] = int(walk[1]), int(walk[2])
            self.minutes += 1
            self.s["move_mode"], self.prepared = self.gait(), None
            if self.s["move_mode"] == "run":
                self.ran = getattr(self, "ran", 0) + 1
        elif line == "who" and self.who:
            return {"ok": True, **self.who}
        elif line == "act toggle_run":
            self.prepared = "walk" if self.gait() == "run" else "run"
        elif line.startswith("wear "):
            self.worn += [line[5:]] if line[5:] not in self.not_his else []
        elif line == "gear":
            return self.reply(worn=[f"{name}: encumbrance 2, 0.5 kg" for name in self.worn])
        elif line.startswith("look"):
            return {"ok": True, "category": "DEFAULTMODE", "center": self.s["pos"], "items": [], "features": []}
        elif line == "act wait":
            return self.reply(menu={"entries": ["Wait a while", "Wait till dawn"]} if self.watch else {"entries": ["Wait 300 heartbeats", "Wait 1800 heartbeats"]})
        elif line == "pick Wait a while" and self.watch:
            return self.reply(menu={"entries": ["5 minutes", "30 minutes", "1 hour"]})
        elif (span := re.match("pick (1 hour|30 min)" if self.watch else "pick Wait (1800) heart", line)) and not self.frozen:
            self.minutes += 60 if "hour" in span[1] else 30
        elif line.startswith("act pause") and not self.frozen:
            self.minutes += .5
        elif line == "weigh":
            return self.weigh()
        elif line.startswith(("take ", "drop ")) and self.things:
            return self.move(line)
        return self.reply()

    def gait(self):
        return self.prepared or self.s["move_mode"]

    def carried(self):
        return sum(n * kg for where, _name, n, kg, _l in self.things if where != "near")

    def weigh(self):
        return {"ok": True, "carried_kg": self.carried(), "capacity_kg": self.capacity,
                "room_l": self.room - sum(n * litres for where, _name, n, _kg, litres in self.things if where == "carried"),
                "things": [{"where": where, "name": name, "count": n, "kg": n * kg, "l": n * litres} for where, name, n, kg, litres in self.things]}

    def move(self, line):
        """`take @X,Y [N] NAME, ...` and `drop [N] NAME, ...`."""
        here, there = ("near", "carried") if line.startswith("take") else ("carried", "near")
        said = []
        for part in re.sub(r"^\w+ (@\S+ )?", "", line).split(", "):
            n, name = re.match(r"(?:(\d+) )?(.*)", part).groups()
            for thing in [t for t in self.things if t[0] == here and name in t[1]]:
                some = min(int(n or thing[2]), thing[2])
                thing[2] -= some
                self.things.append([there, thing[1], some, *thing[3:]])
                said.append(f"You {'pick up' if there == 'carried' else 'drop'}: {some} {thing[1]}")
        self.things = [t for t in self.things if t[2]]
        self.s["carry"] = f"{100 * self.carried() / self.capacity:.0f}%"
        return self.reply(ok=bool(said), messages=said)

    def enemy(self, **more):
        self.s["creatures"] = [{**ZOMBIE, **more}]

    def quiet(self):
        self.s["creatures"] = []


def pilot(game):
    """A whole pilot, with a folder of its own for what it notes."""
    p = Pilot(game, None, Path(tempfile.mkdtemp(prefix="pilot-test-")))
    p.notes.base_file.write_text("[100, 100, 0]") if not p.notes.base_file.exists() else None
    p.mind.started = True  # as if a skill ran
    return p

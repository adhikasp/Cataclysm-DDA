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
            if self.s["move_mode"] == "run":
                self.ran = getattr(self, "ran", 0) + 1
        elif line == "act toggle_run":
            self.s["move_mode"] = "walk" if self.s["move_mode"] == "run" else "run"
        elif line.startswith("look"):
            return {"ok": True, "category": "DEFAULTMODE", "center": self.s["pos"], "items": [], "furniture": []}
        elif re.match("pick 1 hour|pick 30 min", line):
            self.minutes += 60 if "hour" in line else 30
        elif line.startswith("act pause"):
            self.minutes += .5
        return self.reply()

    def enemy(self, **more):
        self.s["creatures"] = [{**ZOMBIE, **more}]

    def quiet(self):
        self.s["creatures"] = []


def pilot(game):
    """A whole pilot, with a folder of its own for what it notes."""
    p = Pilot(game, None, Path(tempfile.mkdtemp(prefix="pilot-test-")))
    p.notes.base_file.write_text("[100, 100, 0]") if not p.notes.base_file.exists() else None
    return p

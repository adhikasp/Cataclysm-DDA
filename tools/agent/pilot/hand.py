"""The rules of the den for commands given by hand. The states of the machine bind only what the autopilot does: by hand the
survivor was led out by day past those at his house, rested behind an open door, and opened it with his last rounds. What is taken by
hand is struck from the notes as well: dried out, he was sent next door for three bottles that had been drunk two days before."""
import json
import re

from .combat import Combat
from .notes import lying

STEPS = Combat.STEPS
MEANT = " anyway"  # at the end of a command: it is known, and meant
ASKS = r"goto|travel|act (?:%s|wait|sleep)\b" % "|".join(sorted(STEPS.values(), key=len, reverse=True))
TOUCHES = r"(?:take|haul|drop|eat|drink|wear|wield|look)\b"  # after these it may lie otherwise than it is noted


def why_not(p, line):
    """What speaks against this command, or None. @p p is an autopilot that runs nothing, it only looks."""
    if line.startswith(("goto", "travel")):
        return p.refuge.fenced(line)[1]
    s = p.game.ask("state")
    if not p.house.in_den(s) or not (door := p.house.den_door(s)):
        return None
    open_ = p.house.ajar(s, door)
    if re.match(r"act (wait|sleep)\b", line):
        return "the door of the den stands open" if open_ else None
    step = next(at for at, name in STEPS.items() if line.split()[1] == name)
    if open_ or [s["pos"][0] + step[0], s["pos"][1] + step[1]] != list(door[:2]):
        return None
    if (sum(p.foes.hammered(s)) or p.foes.heard(s)) and not p.gear.steel() and (p.guns.spent() or not any(n > p.guns.LAST for n, _name in p.guns.at_hand())):
        return "this opens the door of the den to what beats at it, and the last rounds are in the gun"
    return None


def with_looks(lines):
    """[(command, whether it is only asked for the notes)]: after each that moves things, a look at what lies within reach."""
    return [pair for line in lines for pair in [(line, False)] + [("look 1", True)] * bool(re.match(TOUCHES, line))]


def noted(at, look):
    """What lies within reach goes into the notes in the folder @p at, as the autopilot does it by itself."""
    notes = at / "seen.json"
    if look.get("ok") and "center" in look and notes.exists():
        seen = json.loads(notes.read_text())
        lying(seen, look)
        notes.write_text(json.dumps(seen, ensure_ascii=False))

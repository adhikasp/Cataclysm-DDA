"""The rules of the den for commands given by hand. The states of the machine bind only what the autopilot does: by hand the
survivor was led out by day past those at his house, rested behind an open door, and opened it with his last rounds."""
import re

from .combat import Combat

STEPS = Combat.STEPS
MEANT = " anyway"  # at the end of a command: it is known, and meant
ASKS = r"goto|travel|act (?:%s|wait|sleep)\b" % "|".join(sorted(STEPS.values(), key=len, reverse=True))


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
    if (sum(p.foes.hammered(s)) or p.foes.heard(s)) and (p.guns.spent() or not any(n > p.guns.LAST for n, _name in p.guns.at_hand())):
        return "this opens the door of the den to what beats at it, and the last rounds are in the gun"
    return None

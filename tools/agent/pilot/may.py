"""What may be done from a state: every state names it, and the one channel to the game (`Game.ask`) refuses the rest.

To look, to answer a menu, to open a door, to eat, to see to a wound and to strike at what stands beside him is always free.
What is asked for by name here is what takes him somewhere or takes hours. A state inside another (the meal inside an
evening at home) is held to both lists, so nothing can be done in a roundabout way that the outer state may not do.
"""
import re
from enum import Flag, auto
from typing import NamedTuple


class May(Flag):
    HANDS = auto()  # take, drop, wear, wield, load
    CRAFT = auto()  # make, read, butcher, build
    SLEEP = auto()
    FIGHT = auto()  # shoot and throw: what goes looking for a fight, or is heard far off
    HOUSE = auto()  # walk about the house
    YARD = auto()  # and around it: the fire place, the wood
    NEAR = auto()  # a few steps from where it began, wherever that is
    BACK = auto()  # toward home, never away from it
    OUT = auto()  # anywhere, and at the wheel


NOTHING = May(0)
INSIDE = May.HOUSE | May.HANDS
STEPS = INSIDE | May.NEAR  # what lies about him is picked up, or put on, wherever that is
WORK = May.YARD | May.HANDS | May.CRAFT  # what is done at home
HOME = WORK | May.SLEEP
ALL = HOME | May.FIGHT | May.OUT
DANGER = ALL & ~May.SLEEP  # no state but what cuts into any of them: to get away or to win, whatever that takes
WALKS = May.HOUSE | May.YARD | May.NEAR | May.BACK | May.OUT

WORDS = {May.HANDS: "handle things", May.CRAFT: "make or read", May.SLEEP: "sleep", May.FIGHT: "shoot", May.HOUSE: "the house",
         May.YARD: "the house and yard", May.NEAR: "a few steps", May.BACK: "toward home", May.OUT: "anywhere"}
KINDS = {May.HANDS: r"(take|drop|wear|takeoff|wield|haul|reload) |act (grab|insert|unload|butcher)\b",
         May.CRAFT: r"(make|read|build|apart) |act read\b|pick (Quick|Full) butchery",
         May.SLEEP: r"act sleep\b",
         May.FIGHT: r"act (fire|FIRE|throw_wielded|autoattack)\b",
         May.OUT: r"act control_vehicle\b"}
REACH = {May.HOUSE: 25, May.YARD: 60}  # tiles from the store
FEW, ROUND = 35, 48  # from where he was; how much farther from home a way round a fence may lead


class Level(NamedTuple):
    """One state being acted on, within the others."""
    name: str
    may: May
    then: tuple  # the states it may hand over to
    at: list  # where it began


def told(may):
    return "anything" if may == ALL else ", ".join(word for kind, word in WORDS.items() if kind in may) or "only look"


def far(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def goal(line, pos):
    """Where a walk leads, or None where only the game knows. @p pos is asked for when the line counts from there."""
    if m := re.match(r"goto @(-?\d+),(-?\d+)", line):
        return int(m[1]), int(m[2])
    if m := re.match(r"(goto|travel) (-?\d+)[ ,](-?\d+)", line):
        x, y, _z = pos()
        each = 24 if m[1] == "travel" else 1
        return x + each * int(m[2]), y + each * int(m[3])
    return None


def refused(line, levels, home, pos):
    """Why this command may not be given now, or None. Given by hand, with no state at work, it always may."""
    if line.startswith(("goto", "travel")):
        if not (bound := [level for level in levels if May.OUT not in level.may]) or not home:
            return None
        to, began = goal(line, pos), levels[-1].at
        for level in bound:
            if not (level.may & WALKS and (to is None or any(kind in level.may and far(to, home) <= reach for kind, reach in REACH.items()) or
                                           May.NEAR in level.may and far(to, began) <= FEW or
                                           May.BACK in level.may and far(to, home) <= far(level.at, home) + ROUND)):
                return f"{level.name} may not go there: {told(level.may & WALKS) if level.may & WALKS else 'no walks'}"
        return None
    kind = next((kind for kind, lines in KINDS.items() if re.match(lines, line + " ")), None)
    held = kind and next((level for level in levels if kind not in level.may), None)
    return f"{held.name} may not {'drive' if kind is May.OUT else WORDS[kind]}" if held else None

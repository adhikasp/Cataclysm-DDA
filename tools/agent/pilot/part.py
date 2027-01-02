"""What every part of the pilot has in common: it knows the others by name, and can stop the work at hand."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .air import Air
    from .body import Body
    from .care import Care
    from .character import Character
    from .combat import Combat
    from .crafts import Crafts
    from .days import Days
    from .driving import Driving
    from .errands import Errands
    from .fire import Fire
    from .foes import Foes
    from .game import Game
    from .gear import Gear
    from .guard import Guard
    from .guns import Guns
    from .house import House
    from .hunting import Hunting
    from .inventory import Inventory
    from .kitchen import Kitchen
    from .learning import Learning
    from .loose import Loose
    from .looting import Looting
    from .machine import Machine
    from .mind import Mind
    from .notes import Notes
    from .people import People
    from .lodging import Lodging
    from .places import Places
    from .noise import Noise
    from .refuge import Refuge
    from .sky import Sky
    from .walking import Walking
    from .water import Water
    from .wilds import Wilds
    from .work import Work


class Stop(Exception):
    """A skill cannot go on."""


class Fenced(Stop):
    """The way is free, but the house rules keep him in for now: a matter of minutes, not of finding another way."""


class Died(Stop):
    """The survivor is dead: nothing left to play."""


class Halt(BaseException):
    """Whoever was asked wants it all to end here: no skill may take it for one of its own troubles and go on."""


class Interrupted(BaseException):
    """What he was at cannot go on after a danger on the way. No skill catches it: it goes up to the machine, which then
    decides from the top, or ends a skill that was started by hand."""


class Alarm(Interrupted):
    """What goes on about him cannot wait until this is done: it goes up to the loop that has a state for it."""


class HandOver(Interrupted):
    """What is wanted now is for another state to do: this one may not. The loop that has such a state takes it up."""

    def __init__(self, why, call):
        super().__init__(why)
        self.call = call


class Part:
    """One subject of the survivor's life. Its own state is set in `start`, and all other parts are attributes of it."""

    body: Body
    care: Care
    character: Character
    combat: Combat
    crafts: Crafts
    days: Days
    driving: Driving
    errands: Errands
    fire: Fire
    foes: Foes
    game: Game
    gear: Gear
    guns: Guns
    house: House
    guard: Guard
    hunting: Hunting
    inventory: Inventory
    kitchen: Kitchen
    learning: Learning
    loose: Loose
    looting: Looting
    machine: Machine
    mind: Mind
    notes: Notes
    people: People
    lodging: Lodging
    noise: Noise
    places: Places
    sky: Sky
    walking: Walking
    water: Water
    wilds: Wilds
    work: Work

    def start(self):
        """The state this part begins with, once all the others are there."""

    def unwound(self):
        """The work was cut short from outside: forget what was half done."""

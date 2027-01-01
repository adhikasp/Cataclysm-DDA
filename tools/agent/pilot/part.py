"""What every part of the pilot has in common: it knows the others by name, and can stop the work at hand."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .body import Body
    from .care import Care
    from .combat import Combat
    from .crafts import Crafts
    from .days import Days
    from .errands import Errands
    from .fire import Fire
    from .foes import Foes
    from .game import Game
    from .gear import Gear
    from .guns import Guns
    from .house import House
    from .hunting import Hunting
    from .kitchen import Kitchen
    from .learning import Learning
    from .looting import Looting
    from .mind import Mind
    from .notes import Notes
    from .people import People
    from .places import Places
    from .sky import Sky
    from .walking import Walking
    from .water import Water
    from .wilds import Wilds


class Stop(Exception):
    """A skill cannot go on."""


class Died(Stop):
    """The survivor is dead: nothing left to play."""


class Halt(BaseException):
    """Whoever was asked wants it all to end here: no skill may take it for one of its own troubles and go on."""


class Part:
    """One subject of the survivor's life. Its own state is set in `start`, and all other parts are attributes of it."""

    body: Body
    care: Care
    combat: Combat
    crafts: Crafts
    days: Days
    errands: Errands
    fire: Fire
    foes: Foes
    game: Game
    gear: Gear
    guns: Guns
    house: House
    hunting: Hunting
    kitchen: Kitchen
    learning: Learning
    looting: Looting
    mind: Mind
    notes: Notes
    people: People
    places: Places
    sky: Sky
    walking: Walking
    water: Water
    wilds: Wilds

    def start(self):
        """The state this part begins with, once all the others are there."""

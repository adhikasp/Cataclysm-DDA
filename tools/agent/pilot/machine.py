"""What to do next: a list of states, the most urgent first, and the loop that looks at it again after every act.

A state says why it is wanted now, or nothing, and does one piece of work. The loop takes the first that is wanted, and when
something came of it starts from the top: so whatever grows urgent meanwhile comes first by itself, and no state has to
think of the others. A new thing to do in a day is one more state in the list (`days.py`), or one more `Chore`.

Danger is no state: it does not wait for the work to end. The guard (`guard.py`) sees to it around every single action, and
only when the work cannot go on after that does `Interrupted` bring the loop back to the top.
"""
from typing import NamedTuple

from .part import Interrupted, Part, Stop


class Now(NamedTuple):
    """What every state looks at to know whether it is wanted."""
    s: dict  # the game's `state`
    hours: float
    clock: str
    away: bool  # from home
    dark: bool


class State(Part):
    """Something to be in the middle of."""

    lasting = False  # wanted for hours on end, such as rest: only when no time passes does it get nowhere
    vital = False  # nothing below it may go on while it is wanted, even if it gets nowhere

    @property
    def name(self):
        return type(self).__name__

    def wanted(self, now):
        """Why this has to be done now, in a few words, or None."""
        raise NotImplementedError

    def act(self, now):
        """One piece of it: the loop looks again after that whether more is wanted. @return True when another state
        is wanted now, even if no time has passed"""
        raise NotImplementedError


class Chore(State):
    """A small thing seen to every so often."""

    def __init__(self, name, call, every=.25):
        self.label, self.call, self.every, self.due = name, call, every, -1e9

    @property
    def name(self):
        return self.label

    def wanted(self, now):
        return "due" if now.hours >= self.due else None

    def act(self, now):
        self.due = now.hours + self.every
        self.call(self, now)


class Machine(Part):
    """Runs a list of states."""

    TRIES, WITHIN, REST = 3, 1., .5  # as often within so many hours to no avail, and it is left alone for so long
    IDLE = 20  # rounds without time passing

    def start(self):
        self.depth = 0  # how many of these loops run inside each other: the work of a state may have to wait an hour
        self.parts = {k: v for k, v in vars(self).items() if isinstance(v, Part)}

    def made(self, states):
        for state in states:
            vars(state).update(self.parts)
            state.start()
        return states

    def now(self):
        s = self.game.state()
        return Now(s, self.sky.hours(s), self.sky.clock_text(s), self.walking.away(s), self.sky.dark(s))

    def run(self, states, until):
        """Until that hour. @return False when there was nothing left to do before."""
        tried, rest, idle, last = {}, {}, 0, None
        self.depth += 1
        try:
            while True:
                try:
                    now = self.now()
                    if now.hours >= until:
                        return True
                    idle = idle + 1 if last is not None and now.hours - last < 1 / 60 else 0
                    last = now.hours
                    if idle > self.IDLE:
                        raise Stop("going in circles: " + ", ".join(sorted({name for name, _why in tried})))
                    if not self.step(states, now, tried, rest):
                        return False
                except Interrupted as why:
                    self.unwind()
                    if self.depth > 1 and self.walking.away(self.game.ask("state")):
                        raise  # waiting was part of something bigger out there, which is off now
                    self.game.say(f"cut short, {why}: what comes first now?")
        finally:
            self.depth -= 1

    def step(self, states, now, tried, rest):
        """The first state that gets something done. @return whether any did."""
        stuck = []
        for state in states:
            if rest.get(state.name, -1e9) > now.hours:
                stuck.append(state.name)
                continue
            if not (why := state.wanted(now)):
                continue
            self.game.caption(state=state.name, why=why)
            again = state.act(now)
            then = self.now()
            moved = then.hours - now.hours >= 1 / 60
            if not isinstance(state, Chore) and not (moved and state.lasting):
                times = [h for h in tried.get((state.name, why), []) if then.hours - h < self.WITHIN] + [then.hours]
                tried[state.name, why] = times
                if len(times) >= self.TRIES:
                    if state.vital:
                        raise Stop(f"{state.name.lower()} gets nowhere: {why}")
                    self.game.say(f"{state.name.lower()} gets nowhere ({why}): left alone for a while")
                    tried[state.name, why] = []
                    rest[state.name] = then.hours + self.REST
            if again is True or moved or then.s["pos"] != now.s["pos"]:
                return True
            now = then
        if stuck:
            raise Stop("nothing more to be done while these get nowhere: " + ", ".join(stuck))
        return False

    def unwind(self):
        """What was going on is off: every part forgets what it was in the middle of."""
        for part in self.parts.values():
            part.unwound()

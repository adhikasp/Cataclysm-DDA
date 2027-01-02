"""What to do next: a list of states, the most urgent first, and the loop that looks at it again after every act.

A state says why it is wanted now, or nothing, and does one piece of work. The loop takes the first that is wanted, and when
something came of it starts from the top: so whatever grows urgent meanwhile comes first by itself, and no state has to
think of the others. What may be done from a state is a list of its own, `may`, and the game hears nothing else from it
(`may.py`). Where more is wanted, to fetch water while he rests, the state does not go: it hands over to one that may. A new thing to do in a day is one more state in the list (`days.py`), or one more `Chore`.

Danger is no state: it does not wait for the work to end. The guard (`guard.py`) sees to it around every single action, and
only when the work cannot go on after that does `Interrupted` bring the loop back to the top.
"""
from contextlib import contextmanager
from typing import NamedTuple

from .may import ALL, DANGER, NOTHING, Level, May, refused
from .part import Alarm, Fenced, HandOver, Interrupted, Part, Stop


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
    may = NOTHING  # what can be done from it, beside looking
    then = ()  # the states it may hand over to
    alarmed = False  # an alarm calls it out of whatever goes on below it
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

    def __init__(self, name, may, call, every=.25, then=()):
        self.label, self.may, self.call, self.every, self.then, self.due = name, may, call, every, then, -1e9

    @property
    def name(self):
        return self.label

    def wanted(self, now):
        return "due" if now.hours >= self.due else None

    def act(self, now):
        self.due = now.hours + self.every
        self.call(self, now)


class Outing(State):
    """Out for the one thing that another state wanted and may not do itself, such as water for who lies hurt."""
    lasting = True
    may = ALL

    def start(self):
        self.wish = None

    def wanted(self, now):
        return str(self.wish) if self.wish else None

    def act(self, now):
        wish, self.wish = self.wish, None
        wish.call()


class Machine(Part):
    """Runs a list of states."""

    TRIES, WITHIN, REST = 3, 1., .5  # as often within so many hours to no avail, and it is left alone for so long
    FENCED = 1 / 6  # hours until that is tried again which the rules of the house did not let him walk to
    IDLE = 20  # rounds without time passing

    def start(self):
        self.peril = 0  # how many fights and fires he is in the middle of
        self.depth = 0  # how many of these loops run inside each other: the work of a state may have to wait an hour
        self.loops = []  # the states of each of them
        self.levels = []  # the states being acted on, the outermost first
        self.held = {}  # states that wait for the house rules to let him out of the room, and until when
        self.handed = {}  # what was handed over, and when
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
        if not self.depth and not any(isinstance(state, Outing) for state in states):
            states = self.made([Outing()]) + states  # started by hand, nobody else is there to hand over to
        self.depth += 1
        self.loops.append(states)
        try:
            while True:
                try:
                    now = self.now()
                    if now.hours >= until:
                        return True
                    if last is None or not 0 <= now.hours - last < 1 / 60:  # short pieces add up; without a watch the clock is put back at times
                        idle, last = 0, now.hours
                    else:
                        idle += 1
                    if idle > self.IDLE:
                        raise Stop("going in circles: " + ", ".join(sorted({name for name, _why in tried})))
                    if not self.step(states, now, tried, rest):
                        return False
                except HandOver as wish:
                    self.unwind()
                    if not (out := next((state for state in states if isinstance(state, Outing)), None)):
                        raise
                    out.wish = wish
                except Alarm as why:
                    self.unwind()
                    if not any(state.alarmed for state in states):
                        raise
                    self.game.say(f"drops what he was at: {why}")
                except Interrupted as why:
                    self.unwind()
                    if self.depth > 1 and self.walking.away(self.game.ask("state")):
                        raise  # waiting was part of something bigger out there, which is off now
                    self.game.say(f"cut short, {why}: what comes first now?")
        finally:
            self.loops.pop()
            self.depth -= 1

    def heeds_alarms(self):
        """Whether one of the loops at work has a state for an alarm: without one it would only end them all."""
        return any(state.alarmed for states in self.loops for state in states)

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
            try:
                with self.within([*self.levels, Level(state.name, state.may, state.then, now.s["pos"])]):
                    again = state.act(now)
            except Fenced as why_not:
                if state.vital:
                    raise
                self.game.say(f"{state.name.lower()} has to wait ({why}): {why_not}")
                now = self.now()
                if not isinstance(state, Outing):  # that one only did what another wanted, and the next wish may be another
                    rest[state.name] = self.held[state.name] = now.hours + self.FENCED
                    stuck.append(state.name)
                continue
            then = self.now()
            moved = then.hours - now.hours >= 1 / 60
            if not isinstance(state, Chore) and not (state.lasting and (moved or again is True and then.hours > now.hours)):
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
        if stuck and all(self.held.get(name, -1e9) > now.hours for name in stuck):  # only the house rules are in the way
            self.work.wait(10)
            return True
        if stuck:
            raise Stop("nothing more to be done while these get nowhere: " + ", ".join(stuck))
        return False

    @contextmanager
    def within(self, levels):
        before, self.levels = self.levels, levels
        try:
            yield
        finally:
            self.levels = before

    @contextmanager
    def danger(self):
        """While it lasts no state's list counts: whatever he was at, he may run and fight. After it they count again."""
        self.peril += 1
        try:
            with self.within([Level("danger", DANGER, (), self.levels[-1].at)] if self.levels else []):
                yield
        finally:
            self.peril -= 1

    def refused(self, line):
        """Why the states at work do not let this command through, or None."""
        return refused(line, self.levels, self.notes.base_tile(), lambda: self.game.ask("state")["pos"]) if self.levels else None

    def hand_over(self, why, call):
        """To go out for something: at once where that may be done, else by the state that may. @return False when it
        was handed over within the hour and is wanted again: then it did not help, and the state goes on with its own."""
        if all(May.OUT in level.may for level in self.levels):
            call()
            return True
        if Outing.__name__ not in self.levels[-1].then:
            raise Stop(f"{self.levels[-1].name} may not send him out: {why}")
        now = self.sky.hours(self.game.state())
        if 0 <= now - self.handed.get(why, -99) < self.WITHIN:
            self.game.say(f"{why}: that was tried within the hour")
            return False
        self.handed[why] = now
        raise HandOver(why, call)

    def unwind(self):
        """What was going on is off: every part forgets what it was in the middle of."""
        for part in self.parts.values():
            part.unwound()

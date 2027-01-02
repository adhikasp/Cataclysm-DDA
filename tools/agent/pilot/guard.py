"""Watches over everything the survivor does: whatever he is at, an enemy that comes near is dealt with first.

`Game.do` shows every look around to `settle` before the caller gets to see it, so no other part has to think of being
attacked: it gets its answer when the danger is over and he stands where he stood before. Is he not fit to go on by then,
or too far from there, `Interrupted` ends the work, and the machine decides from the top what comes first now.
"""
import re
from contextlib import contextmanager
from functools import wraps

from .part import Interrupted, Part, Stop


def unguarded(method):
    """For work that looks after the enemies itself, such as a fight or an ambush in a doorway."""
    @wraps(method)
    def call(self, *args, **more):
        with self.guard.off_duty():
            return method(self, *args, **more)
    return call


class Guard(Part):
    """Watches over everything the survivor does, and deals with what comes near."""

    NEAR = 8  # tiles: nearer than this, whatever he does has to wait
    ROUNDS = 5  # fights in a row, before the work is given up
    AGAIN = .25  # hours: what beats on the house is let be no longer than this at a time
    BACK = 12  # tiles: driven off farther than this, the work is not taken up again by itself

    def start(self):
        self.off = 0  # how many of those at work look after the enemies themselves
        self.passing = False  # whether he is on a walk, see on_the_way()
        self.passed = ()  # (name, metres) of those it was decided to take no notice of
        self.passed_at = 0  # the hour of that
        self.hits = 0  # blows in a row out of nowhere

    @contextmanager
    def off_duty(self):
        self.off += 1
        try:
            yield
        finally:
            self.off -= 1

    @contextmanager
    def on_the_way(self):
        """On a walk in here: it goes on from wherever a fight leaves him, never back to where he met them."""
        before, self.passing = self.passing, True
        try:
            yield
        finally:
            self.passing = before

    def leave_alone(self, foes):
        """Take no notice of these until they come much nearer."""
        self.passed = tuple((c["name"], c["dist"]) for c in foes)
        self.passed_at = self.sky.hours(self.game.ask("state")) if foes else 0

    def known(self, foes):
        """Are these only the ones it was just decided to take no notice of, none of them much nearer since?"""
        left = list(self.passed)
        for c in foes:
            same = [k for k in left if k[0] == c["name"] and c["dist"] > min(k[1] - 1, max(6, k[1] * 2 / 3))]
            if not same:
                return False
            left.remove(min(same, key=lambda k: abs(k[1] - c["dist"])))
        return True

    def threats(self, s):
        """Those near enough to drop everything for."""
        near = self.foes.hostiles(s, self.NEAR)
        if near and self.known(near) and not (self.house.battered(s, near) and self.sky.hours(s) - self.passed_at >= self.AGAIN):
            return []
        return near

    def settle(self, line, r):
        """Deal with the enemies in this reply to @p line, if any. @return the reply as it is after that."""
        if self.off or self.game.talking or "creatures" not in r or r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
            return r
        self.foes.sighted(r)
        hurt = "you were hurt" in str(r.get("stopped"))
        if not self.threats(r):
            self.hits = self.hits + 1 if hurt else 0
            if self.hits == 2 and not self.gear.torch and self.sky.dark(r):  # something bites that he cannot see
                self.game.say("hit by something out of the dark: light on")
                self.gear.flashlight(True)
                return self.settle(line, self.game.do("state"))
            return r
        if not self.mind.started:
            # a helper that only wanted the rifle in hand fought five of them for twenty minutes, with nobody asked, and he died
            if re.match(r"(state|look|inv|gear|weigh|screen)\b", line):
                return r
            raise Stop(f"enemies near: {self.foes.describe(r, self.threats(r))} No skill was started, so no fight begins by itself: `fight` does")
        self.hits, stood = 0, r["pos"]
        walk = re.match(r"goto @(-?\d+),(-?\d+)", line)
        self.house.closed = None
        with self.off_duty(), self.machine.danger(), self.walking.hands_free():
            before = self.body.unfit(r)
            for _ in range(self.ROUNDS):  # one that flies or runs is back before the wounds are seen to
                self.drive_off()
                s = self.game.state()
                if self.threats(s) or self.combat.chased(s):
                    continue
                worse = self.body.unfit(s)
                if worse and not before:
                    raise Interrupted(f"{worse} after a fight")
                if self.house.sheltering:
                    raise Interrupted("sheltering")
                if line.startswith("travel"):  # the walk itself goes on from wherever he is
                    return {**s, "stopped": "a fight"}
                if self.house.shut_off(s, *(map(int, walk.groups()) if walk else stood[:2])):
                    raise Interrupted("got away behind a door, and what he was at lies on its other side")
                if self.go_on(s, stood) if walk else self.step_back(stood):
                    far = max(abs(a - b) for a, b in zip(self.game.state()["pos"], stood))
                    if self.passing and far and (far > 3 or self.combat.lurks_at(s, *stood[:2])):
                        return {**self.game.do("state"), "stopped": "a fight"}
                    break
            else:
                raise Interrupted("they keep coming")
        return self.game.do(line) if line.startswith("goto") else {**self.game.do("state"), "stopped": "a fight"}

    def drive_off(self):
        """Fight them, or whatever else is decided; at home the dead are seen to as well, or they get up again in the house."""
        how = self.combat.fight(20 if self.combat.chased(self.game.state()) else self.NEAR)
        s = self.game.state()
        near = self.foes.hostiles(s, self.NEAR)
        self.leave_alone(self.foes.hostiles(s) if how == "alone" else ())
        if how == "alone" or near:
            return
        if self.walking.away(s):
            self.body.rest(20, 4, False)  # the noise brings the next one, and a winded man is held and bitten
        elif self.body.bars(s["stamina"]) >= 2.5 and not self.foes.at_large(s):  # with the others on their way the dead can wait
            self.combat.pulp(self.NEAR)

    def go_on(self, s, stood):
        """An interrupted walk names its own goal: it goes on from here. Led back to where he had met them first, he opened the
        door of the den that he had just shut behind him, and they stood before it."""
        far = max(abs(a - b) for a, b in zip(s["pos"][:2], stood[:2]))
        if s["pos"][2] != stood[2]:
            raise Interrupted("driven off to another floor")
        if not self.passing and (far > self.BACK or far and self.combat.lurks_at(s, *stood[:2])):
            raise Interrupted(f"driven off, {far} tiles away")
        return True

    def step_back(self, stood):
        """To where the work was: every part counts on standing where it left off. @return False if what he got away
        from waits on the way: then it is met again, by now with a weapon in hand."""
        here = self.game.state()["pos"]
        if here == stood:
            return True
        far = max(abs(a - b) for a, b in zip(here[:2], stood[:2]))
        if here[2] == stood[2] and (self.combat.lurks_at(self.game.state(), *stood[:2]) or self.passing and far > 3):
            if self.passing:
                return True
        elif here[2] == stood[2] and far <= self.BACK:
            self.game.do(f"goto @{stood[0]},{stood[1]}")
            s = self.game.state()
            if s["pos"] == stood:
                return True
            if self.threats(s):
                return False
        raise Interrupted(f"driven off, {far} tiles away" if here[2] == stood[2] else "driven off to another floor")

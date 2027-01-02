"""A noise that goes on for hours: who makes it, and whether it is any of his business.

Something beat at a thing behind the next house from noon to five. "Blows were heard near the house in the last ten minutes", said
every rule that minds blows, all that time: so he neither cooked nor fetched water nor closed his windows, for a noise that was
never at his walls. Nobody knew that it was always the same one, for the game remembers ninety lines, which was two minutes.
So it is kept here how long a noise lasts, he goes and looks once from his own windows and doors, and what is not at the house is
no longer counted as blows at the house.
"""
import json
import re

from .machine import State
from .may import INSIDE
from .part import Interrupted, Part
from .skills import skill

WAYS = {"north": (0, -1), "northeast": (1, -1), "east": (1, 0), "southeast": (1, 1),
        "south": (0, 1), "southwest": (-1, 1), "west": (-1, 0), "northwest": (-1, -1)}


def same_side(a, b):
    """Less than a quarter turn apart: what is southeast of the one room is east of the other."""
    return a[0] * b[0] + a[1] * b[1] > 0


class Noise(Part):
    """What goes on pounding out of his sight."""
    AFAR = re.compile(r"^From the (\w+) you hear ([\w ]+?)[!.]*(?: x \d+)?$", re.I)
    PAUSE = .5  # hours of silence after which it is another one
    LONG = .5  # hours until it is worth a look
    HOLDS = 6  # hours that the look is good for
    CLOSE = 15  # metres: who stands so near is at the house
    LOOKS = 4  # windows and doors on that side

    def steady(self):
        """The noises kept, as {what, way, first, last, looked}; the hours are those of the game."""
        return self.notes.trips.setdefault("noises", [])

    def source(self, text):
        """(what it sounds like, which way), or None for what has no direction or is no blow."""
        m = self.AFAR.match(text)
        way = m and WAYS.get(m[1].lower())
        return (m[2].lower(), way) if way and self.house.BLOWS.search(text) else None

    def find(self, text):
        what = self.source(text)
        return what and next((n for n in self.steady() if n["what"] == what[0] and same_side(n["way"], what[1])), None)

    def note(self, s, lines):
        """Keep count of what was heard at home: @p lines as [(seconds ago, text)], the oldest first."""
        if self.walking.away(s):
            return
        now = self.sky.hours(s)
        for ago, text in lines:
            if not (what := self.source(text)):
                continue
            at, noise = now - ago / 3600, self.find(text)
            if noise and at - noise["last"] > self.PAUSE or noise and noise["last"] > now + .1:  # the second: play was undone
                self.steady().remove(noise)
                noise = None
            if not noise:
                self.steady().append({"what": what[0], "way": list(what[1]), "first": at, "last": at})
            elif at > noise["last"]:
                noise["last"] = at

    def elsewhere(self, s, text):
        """Whether he has looked for the source of this one and it is not at his house."""
        noise = self.find(text)
        return bool(noise) and 0 <= self.sky.hours(s) - noise.get("looked", -99) < self.HOLDS

    def unexplained(self, s):
        """The noise that has lasted longest, still goes on, and was not looked for; or None."""
        now = self.sky.hours(s)
        return max((n for n in self.steady() if now - n["last"] < 1 / 6 and n["last"] - n["first"] >= self.LONG and
                    not 0 <= now - n.get("looked", -99) < self.HOLDS), key=lambda n: n["last"] - n["first"], default=None)

    @staticmethod
    def side(noise):
        return next(name for name, way in WAYS.items() if list(way) == list(noise["way"]))

    def outlooks(self, s, way):
        """From where one sees out to that side: [(where to stand, the door to open or None)], the windows first, for a door has to
        be opened. From one of two neighbours only."""
        (px, py, _z), home = s["pos"], self.notes.base_tile()
        rooms = self.house.spread(s, [(0, 0)], *((x - px, y - py) for x, y in self.house.breaches()))
        doors = {(x, y): (x + a, y + b) for x, y in self.notes.trips.get("doors", []) for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1))
                 if (x + a - px, y + b - py) in rooms}
        some = [(at, stand, None) for at, (_n, *stand) in self.house.panes(s).items()] + [(at, stand, at) for at, stand in doors.items()]
        chosen = []
        for at, stand, door in some:
            if same_side((at[0] - home[0], at[1] - home[1]), way) and all(
                    door or other or max(abs(at[i] - there[i]) for i in (0, 1)) > 2 for there, _stand, other in chosen):
                chosen.append((at, stand, door))
        return [(tuple(stand), door) for _at, stand, door in chosen[:self.LOOKS] + [c for c in chosen[self.LOOKS:] if c[2]]]

    def in_view(self):
        """Who of them is at the house, or hunts him from farther off."""
        s = self.game.state()
        near = self.foes.hostiles(s, self.CLOSE)
        return near + [c for c in self.foes.hunters(s) if c not in near]

    @skill("look_out")
    def look_out(self, noise):
        """Blade in hand to the windows and doors on the side a noise comes from, and behind the shut door again. @return who was seen
        there, an empty list for nobody, or None if he did not get to see."""
        if (steel := self.gear.steel()) and steel not in self.game.state()["wielding"]:
            self.gear.wield(steel)
        looked, seen, why = 0, [], ""
        with self.refuge.leave():
            try:
                s, home = self.game.state(), self.notes.base_tile()
                if s["pos"] != home:
                    self.walking.steps_to(s, home, 60)
                for stand, door in self.outlooks(self.game.state(), noise["way"]):
                    if not self.walking.steps_to(self.game.state(), stand, 40):
                        continue
                    seen = self.through(stand, door) if door else self.in_view()
                    looked += seen is not None
                    if seen:
                        break
            except Interrupted as broken:
                looked, why = 0, str(broken)
            self.house.to_den()
        if not looked:
            self.game.say(f"did not get to see who pounds in the {self.side(noise)}{': ' + why if why else ''}")
            return None
        self.game.say(f"looked out to the {self.side(noise)} from {looked} windows or doors: " + (
            ", ".join(f"{c['name']} {c['dist']} m off" for c in seen[:5]) if seen else f"nobody within {self.CLOSE} m, so what pounds there is not at this house"))
        return seen or []

    def through(self, stand, door):
        """Who is seen from the open doorway, where the wall on both sides is in sight; it is shut again whatever comes. None if it does not open."""
        step = self.combat.STEPS[door[0] - stand[0], door[1] - stand[1]]
        try:
            if not self.house.ajar(self.game.state(), door):
                self.game.ask("act " + step)
            if not self.house.ajar(self.game.state(), door):
                return None
            if seen := self.in_view():
                return seen
            return self.in_view() if self.walking.steps_to(self.game.state(), door, 2) else None
        finally:
            self.combat.shut_behind(stand, door)


class Pounding(State):
    """Something pounds out of sight for a long while. As long as nobody knows what, all that waits for a quiet house waits."""
    may = INSIDE
    FROM, TO = 7, 18.5
    AGAIN = 2  # hours until it is asked, or tried, again

    def start(self):
        self.tried, self.heard = -99, None

    def wanted(self, now):
        s = now.s
        if now.away or now.dark or 0 <= now.hours - self.tried < self.AGAIN or not self.sky.between(s, self.FROM, self.TO) or \
                not self.notes.den_tile() or self.foes.hostiles(s, self.noise.CLOSE):
            return None
        here, _there = self.foes.hammered(s)  # reads what was heard, too
        self.heard = self.noise.unexplained(s)
        if here or not self.heard or self.refuge.plight(s) or self.body.worst_hp(s) < 3 or self.guns.spent() and not self.gear.steel():
            return None
        return f"a {self.heard['what']} in the {self.noise.side(self.heard)} goes on for {self.lasts():.1f} hours, and nobody knows who makes it"

    def lasts(self):
        return self.heard["last"] - self.heard["first"]

    def act(self, now):
        self.tried = now.hours
        s, steel = now.s, self.gear.steel()
        answer = self.mind.judge(
            "pounding", f"He is in his locked house by day. In the {self.noise.side(self.heard)}, out of his sight, something has gone '{self.heard['what']}' for "
            f"{self.lasts():.1f} hours; no blow fell on the room he sits in. It may be at the walls of this house, or at something else altogether. As long as that "
            f"is not known he keeps behind the door of his den: no cooking, no water fetched, no window mended. Head and torso {self.body.worst_hp(s)} of 5 bars, "
            f"{s['pain'] or 'no pain'}, stamina {s['stamina']}. Weapon: {steel or s['wielding']}. Dark in {self.sky.daylight(s)[1] - self.sky.clock(s):.0f} hours"
            f"{self.foes.seen_last(s)}.", "Does he find out who makes that noise?",
            {"look": "weapon in hand to his own windows and outer doors on that side, look out, and straight back behind the shut door; he does not go outside",
             "stay": "keep behind the door for two more hours, without knowing"},
            "stay" if self.foes.at_large(s, 2) else "look", grave=True)
        if answer == "look" and self.noise.look_out(self.heard) == []:
            self.heard["looked"] = self.sky.hours(self.game.state())
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))

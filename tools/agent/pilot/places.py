"""The map: what is out there, how dangerous it is, and where to go next."""
import re

from .part import Part, Stop
from .skills import skill
from .tables import PLACES, first_match


class Places(Part):
    """The map: what is out there, how dangerous it is, and where to go next."""

    ROAMER = r"amalgamation|wasp|dog|wolf|runner|hunter"  # fast: met two map tiles further on the next day

    def start(self):
        self.built = []  # map tiles with a building on them, from the last look at the overmap

    @staticmethod
    def ago(hours):
        hours = max(0, hours)
        return f"{hours / 24:.0f} days ago" if hours >= 36 else f"{hours:.0f} hours ago" if hours >= 2 else f"{hours * 60:.0f} minutes ago"

    def hazard_text(self, h, now):
        return (f"{'the survivor died there' if h[4] == 'died here' else h[4]} {self.ago(now - h[3])} ({h[2] / 4.5:.1f} times our strength "
                f"then, {'it roams far and outruns everyone' if re.search(self.ROAMER, h[4]) else 'perhaps gone since'})")

    def way_facts(self, x, y, here=None):
        """What is known about that map tile and the way there, in words; None when no way is known."""
        now, home = self.sky.hours(self.game.state()), [p // 24 for p in (self.notes.base_tile() or self.game.state()["pos"])[:2]]
        here = here or [p // 24 for p in self.game.state()["pos"][:2]]
        target = f"route {x - here[0]} {y - here[1]}"
        route, around = self.game.do(target).get("route", []), True
        if not route and [x, y] != here:
            route, around = self.game.do(target + " anyway").get("route", []), False
            if not route:
                return None
        bad = sorted(((self.kitchen.left(h, now), h) for h in self.notes.trips["hazards"]
                      if min([max(abs(h[0] - here[0] - wx), abs(h[1] - here[1] - wy)) for wx, wy in route] or [9]) <=
                      (2 if re.search(self.ROAMER, h[4]) else 1)),
                     key=lambda a: -a[0])
        bad = [(n, h) for n, h in bad if n >= .5 and h[:2] != home]  # what was at home is the same for every way
        bad = list({h[4]: (n, h) for n, h in reversed(bad)}.values())[::-1]  # one that walked along is told of once
        text = f"{max(abs(x - home[0]), abs(y - home[1]))} map tiles from home, {len(route)} to walk; "
        text += ("beside the way were met: " + ", ".join(self.hazard_text(h, now) for n, h in bad[:3]) +
            (f" and {len(bad) - 3} more" if len(bad) > 3 else "")) if bad else "nothing dangerous is known on the way"
        if route:
            died, town = self.notes.deaths(here, route), self.notes.town(here, route)
            text += (f"; died {died} times near this way before" if died else "") + \
                (f"; {town:.0%} of the way leads through streets, where crowds of the dead stand" if town >= .2 else "")
        said = self.notes.trips.setdefault("said", {}).get(f"{x},{y}")
        tries = self.notes.trips.get("tries", {}).get(f"{x},{y}", 0)
        text += "" if around else "; no way around the places marked as dangerous is known"
        return text + (f"; turned back before it {tries} times" if tries else "") + \
            (f"; the watcher calls it {said[0]}{': ' + said[1] if said[1] else ''}" if said else self.near_avoided(x, y, here, route))

    def near_avoided(self, x, y, here, route):
        """A crowd at the next door is as near as one at the target itself."""
        for at, (word, why) in self.notes.trips.get("said", {}).items():
            a = tuple(map(int, at.split(",")))
            if word == "avoid" and min(max(abs(a[0] - wx), abs(a[1] - wy)) for wx, wy in
                                       [(x, y), *((here[0] + dx, here[1] + dy) for dx, dy in route)]) <= 1:
                return f"; a place next to {'it' if max(abs(a[0] - x), abs(a[1] - y)) <= 1 else 'the way'} is to be avoided: {why}"
        return ""

    def avoided(self, x, y):
        return self.notes.trips.setdefault("said", {}).get(f"{x},{y}", [""])[0] == "avoid"

    def options(self):
        """Places worth looting as (score, name, x, y, distance, risk), best first, x and y in map tiles."""
        self.notes.mark()
        s = self.game.state()
        here = [p // 24 for p in s["pos"][:2]]
        home = [p // 24 for p in (self.notes.base_tile() or s["pos"])[:2]]
        now = self.sky.hours(s)
        found = [(name, here[0] + dx, here[1] + dy) for name, dx, dy in self.game.do("overmap 15")["places"]]
        built = self.built = [(x, y) for name, x, y in found if first_match(PLACES, name, 3)]
        out = []
        hungry = self.kitchen.food_left() < 20 * self.people.mouths()
        base = self.notes.base_tile() or s["pos"]
        lying = [n for at, names in self.notes.seen.items() for n in names
                 if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 3]
        # an uncleaned bite festers within half a day, and that kills five times in six
        bare = not any(re.search("antiseptic|disinfect", n) for n in [str(self.game.ask("inv")), *lying])
        # a big building covers several map tiles: given up at one, it is given up at those beside it
        for at, n in [(a, n) for a, n in self.notes.trips["visited"].items() if n.endswith(" (given up)")]:
            self.notes.trips.setdefault("later", {})[at] = [n[:-len(" (given up)")], 0]  # noted before they came back
            del self.notes.trips["visited"][at]
        later = {at: n for at, (n, until) in self.notes.trips.get("later", {}).items() if until > self.sky.hours(self.game.state())}
        given_up = [(*map(int, at.split(",")), n) for at, n in later.items() if not re.search("house|home", n)]
        for gx, gy, n in given_up:  # grows while it is read: from tile to tile through the same building
            given_up += [(x, y, n) for name, x, y in found if name == n and max(abs(x - gx), abs(y - gy)) == 1
                         and (x, y, n) not in given_up]
        for name, x, y in found:
            if (x, y, name) in given_up:
                continue
            worth = first_match(PLACES, name, 3)
            if hungry and re.search(r"grocer|supermarket|butcher|food|megastore|restaurant|diner|bakery|cafe|"
                                    r"house|home|apartment|gas station", name):
                worth *= 1.6
            if bare and re.search("pharmac|doctor|clinic|hospital|veterinar|medical", name):
                worth *= 3
            if not worth or f"{x},{y}" in self.notes.trips["visited"] or f"{x},{y}" in later or [x, y] == home \
                    or any(f"{x + i},{y + j}" in self.notes.trips.get("owned", {}) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                continue
            dist = max(abs(x - home[0]), abs(y - home[1]))
            # the way there passes by what was met before
            route = self.game.do(f"route {x - here[0]} {y - here[1]}").get("route", [])
            met = self.foes.met(here, route, now)
            town = sum(max(abs(x - bx), abs(y - by)) <= 3 for bx, by in built) - 1
            if any(max(abs(x - cx), abs(y - cy)) <= 1 and now - when < 72
                   for cx, cy, when in self.notes.trips.get("cleared", [])):
                town /= 3
            risk = met / 9 + town / 14 + (0 if route else 9)  # in the dark: by day three times that
            out.append((worth / (3 + dist) / (1 + risk) ** 3, name, x, y, dist, risk))
        return sorted(out, reverse=True)

    @skill("places")
    def report(self):
        """How it ranks what is on the map."""
        home = [p // 24 for p in (self.notes.base_tile() or self.game.state()["pos"])[:2]]
        self.game.say("score, place, map tiles from home, risk: " + "; ".join(
            f"{score:.2f} {name} ({x - home[0]:+d},{y - home[1]:+d}) {risk:.1f}"
            for score, name, x, y, _d, risk in self.options()[:15]))

    def fit_for_trip(self, hp=4, pain=True):
        """Sleep and heal at home until it is the time for trips."""
        dry = -99
        self.kitchen.serve()
        for _ in range(48):
            self.body.needs()
            s = self.game.state()
            parched = re.search("dehydr|parched", s["thirst"], re.I)
            fit = not self.body.unfit(s) and self.body.worst_hp(s) >= 3 and re.search("thirst", s["thirst"], re.I)
            now = self.sky.hours(s)  # with few jugs it stays low, so once; but with nothing left again and again, also by day
            if dry < 0 and self.sky.out_hours(s) or now - dry > 2 and (parched or fit and self.water.water_left() < 0.5):
                dry = now
                self.water.water_low()
                continue
            if not self.sky.dark(s) and self.body.worst_hp(s) >= 2:  # what lies about the house gets up again
                self.combat.pulp(15)
            again = self.sky.hours(s) - self.notes.trips.get("back", -99) < 6  # the second trip of a night starts whole
            night = self.sky.out_hours(s, 1) or self.notes.trips.get("hours") != "day" and self.sky.clock(s) >= 17 and not (self.sky.dusk() and self.sky.clock(s) > 20)  # or soon: whoever goes to bed now misses it
            if re.search("dead|exhaust|sleep" if night else "tired|exhaust|sleep", s["tiredness"], re.I):
                self.body.sleep()  # by day if it can wait that long, or the days turn round
            elif "portal storm" in str(s.get("weather")).lower() or not (self.sky.out_hours(s) and self.sky.out_hours(s, 1)) or self.body.worst_hp(s) < (4.2 if again else hp) or \
                    min(map(self.body.bars, s["hp"].values())) < 3 or \
                    pain and re.search("moderate|distract|" + self.body.TOO_SORE, s["pain"], re.I):
                day = s["date"]
                if 7 <= self.sky.clock(s) <= 18.5 and self.body.worst_hp(s) >= 4 and self.body.bars(s["stamina"]) >= 4 and \
                        not self.body.unfit(s) and not re.search("moderate|distract|" + self.body.TOO_SORE, s["pain"], re.I) and self.notes.trips.get("siege", [""])[0] != day + str(int(self.sky.clock(s)) // 2) and \
                        "storm" not in str(s.get("weather")).lower() and self.body.carried_bandages():
                    self.notes.trips["siege"] = [day + str(int(self.sky.clock(s)) // 2)]
                    if not self.combat.thin_out():
                        self.combat.siege()
                    continue
                self.house.to_den()
                self.days.pass_time(60)
            else:
                self.body.rest(60, 4.5, False)
                self.body.bandages()
                if self.sky.out_hours(self.game.state(), 1):  # else too late for tonight: on to the next one
                    break
        self.gear.arm()
        self.body.festers = False
        if "antiseptic" not in str(self.game.ask("inv")):  # a bite on the way festers before he is back
            self.game.ask("take antiseptic")
            self.game.ask("take 20 alcohol wipe")
        s = self.game.state()
        if "soap bar" not in str(self.game.ask("inv")) and self.game.ask("take soap bar").get("ok"):  # for wounds on the way
            n = sum(map(int, re.findall(r"(\d+) x soap bar", str(self.game.ask("inv")))))
            if n > 4:
                self.game.ask(f"drop {n - 4} soap bar")
        if self.body.worst_hp(s) < 3 or not self.sky.out_hours(s, 1):
            raise Stop("still not fit to go out: " + self.foes.describe(s, []))

    @skill("judge DX DY VERDICT [WHY...]")
    def judge(self, dx, dy, verdict, why=""):
        """What the watcher thinks of the map tile that far from home: `avoid` is never offered again, `risky` and `fine`
        are told to the model with the facts."""
        if verdict not in ("avoid", "risky", "fine"):
            raise Stop("the verdict is one of avoid, risky, fine")
        x, y = (p // 24 for p in self.notes.base_tile()[:2])
        self.notes.trips.setdefault("said", {})[f"{x + dx},{y + dy}"] = [verdict, why]

    @skill("hours WHEN")
    def hours(self, when):
        """When to go out: day, night or dusk."""
        if when not in ("day", "night", "dusk"):
            raise Stop("it is one of day, night, dusk")
        self.notes.trips["hours"] = when

"""Who is around, what they can do, and how a fight against them would go."""
import json
import re

from .part import Part
from .tables import DANGER, GUN, HABITS, danger_of, first_match


class Foes(Part):
    """Who is around, what they can do, and how a fight against them would go."""

    HEARD = re.compile(r"You hear .*(moan|groan|grunt|wheez|gasp|shuffl|growl|shriek)", re.I)
    FOLLOW = 60  # tiles from home: nearer than that, even the slow come after him to the door
    GUNMEN = r"feral (soldier|militia|guard|cop|police|sniper|sapper)"
    ARMOURED = r"\bcop\b|hazmat|fireman|firefighter|soldier|swat|guard|skelet|armou?red|hulk|brute|riot|armor|bio-op|pupating"
    SHOOTS = "thorny|spitter|shocker|feral|turret|soldier"
    BREATHES = r"^(?!.*(?:zombi|skelet)).*(?:feral|maniac|murderer|scientist|survivalist|militia|bandit|raptor|wolf|coyote|cougar|bear|moose)"  # the dead do not mind the gas
    ARMORED = r"amalgamation|soldier|armou?red|kevlar|skeletal juggernaut|riot|swat"
    SWIMMERS = r"jawed terror|abyssal terror|seweranha|naiad|nether fish|waterbed skulker|giant (?:carp|salmon|water )|(?:huge|leaper) salmon"  # never leave the water
    PREY = r"^(\w+ chick\b|chick\b|chicken|rooster|duck|goose|turkey|pheasant|grouse|quail|pigeon|rabbit|hare|cottontail|squirrel|groundhog|woodchuck)"

    def start(self):
        self.enemies = set()  # kinds that were hostile; one that bites and backs off is "neutral" meanwhile
        self.stood = {}  # (name, tile): since which hour it is seen there
        self.shrugged = self.notes.trips.setdefault("shrugged", {})  # name: how often the usual weapon did it no harm

    def bound(self, s, c):
        """Whether it swims over there and cannot come after him: an undead shark at 70 times his strength is nothing to whoever
        stands two steps from the bank."""
        return c["dist"] > 2 and "water" not in s.get("standing_on", "") and bool(re.search(self.SWIMMERS, c["name"]))

    def hostiles(self, s, within=60):
        return [c for c in s.get("creatures", []) if c["dist"] <= within and not c.get("dz") and not self.bound(s, c) and
                (c["attitude"] == "hostile" or c["attitude"] == "neutral" and not c.get("person") and
                 # one that stands right here in between bites blocks the way just the same
                 (c["name"] in self.enemies or c["dist"] <= 25 and "raptor" in c["name"] or c["dist"] <= 2 and first_match(DANGER, c["name"], None) is not None))]

    def danger(self, creatures):
        """Those near count fully, those far hardly."""
        return sum(danger_of(c["name"]) * self.body.bars(c["health"]) / 5 *
                   min(1, 12 / max(c["dist"], 1)) for c in creatures)

    def describe(self, s, foes):
        return (f"Health (5 bars is full): head {self.body.bars(s['hp'].get('head', ''))}, torso "
                f"{self.body.bars(s['hp']['torso'])}. Stamina {self.body.bars(s['stamina'])} of 5. "
                f"{s['pain'] or 'No pain'}. Weapon: {s['wielding']}.{self.weakness(s)}\nEnemies: " +
                ("; ".join(f"{c['name']}{' (a human with ' + (c['wields'] or 'empty hands') + ')' if c.get('person') else ''} "
                           f"{c['dist']} m away, health {self.body.bars(c['health'])} of 5"
                           for c in sorted(foes, key=lambda c: c["dist"])[:8]) or "none") +
                (f"; and {len(foes) - 8} more behind them" if len(foes) > 8 else "") + "." +
                "".join(f" A {c['name']}: {habit}." for name, c in {c["name"]: c for c in foes}.items()
                        if (habit := first_match(HABITS, name, ""))))

    def odds(self, s, foes, narrow=False, loaded=None):
        """The enemies' strength over ours; 1 is an even fight. In the open several at once hold, crush and
        surround, so a group is worth much more than its members; in a @p narrow place they come one by one.
        A @p loaded gun in hand is no club: what it would do as one says nothing."""
        loaded = bool(re.search(GUN, s["wielding"], re.I)) if loaded is None else loaded
        group = sum(min(1, 15 / max(c["dist"], 1)) for c in foes)
        crowd = .7 if narrow else 1 + .25 * max(0, group - 1)
        pain = first_match([("mild", .95), ("moderate", .85), ("distract", .7), (".", .5)], s["pain"], 1)
        ours = 4.5 * self.body.worst_hp(s) / 5 * (.35 + .65 * self.body.bars(s["stamina"]) / 5) * pain * self.grip(s)
        first = min(foes, key=lambda c: c["dist"], default=None)
        blunt = bool(first and re.search(self.ARMOURED, first["name"], re.I) and re.search(self.gear.BLADES, s["wielding"], re.I))
        harm = first.get("harm") if first else None  # the game's figure for this weapon on this enemy, armour taken off
        club = re.search(self.guns.LONG, s["wielding"]) or re.search(self.guns.SHORT, s["wielding"])
        vain = 1 if loaded else 2 if blunt or club and harm is None else 1 if harm is None else min(4, max(1, 1.5 / max(harm, .1)))
        if first and first["dist"] <= 12 and not loaded:
            # both arms hurt, each blow took five to ten seconds, and they bit all the while: by health alone it was an even fight
            vain = max(vain, min(4, self.blow_seconds(s) / self.BRISK))
        return self.danger(foes) * crowd * vain / max(ours, .1)

    BRISK = 2  # seconds for a blow: up to that, he strikes as often as they do

    def blow_seconds(self, s):
        """How long one blow takes with what is in hand: with hurt arms and in pain four times as long as in health.
        Asked of the game once a look, for each weapon."""
        held, known = self.guns.plain(s["wielding"]), s.setdefault("blow_seconds", {})
        if held == "nothing":
            return 0
        if held not in known:
            m = re.search(r"Adjusted moves per attack: (\d+)", str(self.game.ask(f"info {held}")))
            known[held] = int(m[1]) / max(30, s.get("speed", 100)) if m else 0
        return known[held]

    @staticmethod
    def grip(s):
        """What our blows are worth, 1 for a sound arm with a weapon. Pain takes the strength: a fist at strength 2
        does no harm at all, and 24 such blows at a zombie child were the end of him."""
        strength = min(1, s.get("lowered_stats", {}).get("str", 8) / 8)
        return max(.08, .5 * strength ** 1.5) if s["wielding"] == "nothing" else .4 + .6 * strength

    def glances(self, c):
        """Whether blows with what is in his hand do next to nothing to this one: the game's own figure, else what was seen."""
        return c["harm"] < 3 if "harm" in c else self.shrugged.get(c["name"], 0) >= 2 or bool(re.search(self.ARMORED, c["name"], re.I))

    def weakness(self, s):
        """What the bars do not show: strength, pace and a weapon about to break."""
        low, text = s.get("lowered_stats", {}), ""
        if low.get("str", 8) <= 5:
            text += f" Pain or illness has the strength down to {low['str']} (8 is average)" + \
                (": bare-handed blows do no damage at all." if s["wielding"] == "nothing" and low["str"] <= 3 else ", blows are weak.")
        if s.get("speed", 100) < 75:
            text += f" The survivor moves and strikes at {s['speed']}% of the normal speed."
        if (blow := s.get("blow_seconds", {}).get(self.guns.plain(s["wielding"]), 0)) >= 2 * self.BRISK:
            text += f" One blow takes {blow:.0f} seconds: they strike several times in between."
        if s.get("can_run") is False:
            text += " Running is not possible."
        for name, harm in {c["name"]: c["harm"] for c in s.get("creatures", []) if c["attitude"] == "hostile" and
                           c["dist"] <= 30 and c.get("harm", 9) < 1 and not re.search(GUN, s["wielding"], re.I)}.items():
            text += f" Blows with what is in hand do next to nothing to the {name} ({harm} damage per second)" + \
                (": points and edges slide off bones, a heavy blunt thing breaks them." if "skelet" in name else ".")
        if re.match(self.gear.BREAKING, s["wielding"]):
            text += " The weapon is close to breaking."
        elif s["wielding"].startswith("|\\"):
            text += " The weapon is worn and may snap in a long fight."
        return text

    def quick(self, s, within=30):
        """Those in sight that are upon him before he has finished anything."""
        return [c for c in self.hostiles(s, within) if self.pace(c) >= 1.25]

    def idle(self, s, foes, seconds=20):
        """Those of them that stand where they stood that long ago, and not near: they have not noticed him, or cannot get out.
        One behind a fence 22 m off put off the boards for as long as it stood there."""
        now, (x, y, z) = self.sky.hours(s), s["pos"]
        tile = {id(c): (c["name"], x + c["dx"], y + c["dy"], z) for c in foes}
        self.stood = {t: min(self.stood.get(t, now), now) for t in tile.values()}
        return [c for c in foes if c["dist"] > 8 and now - self.stood[tile[id(c)]] >= seconds / 3600 - 1e-6]

    @staticmethod
    def pace(foe):
        """How fast it is next to us at a walk: the game's own figure, or what it says about it in words."""
        if "pace" in foe:
            return foe["pace"]
        return first_match([("immobile", 0), ("much faster", 1.5), ("bit faster", 1.1), ("faster", 1.25),
                            ("as fast", 1), ("bit slower", .85), ("much slower", .45), ("slower", .7)],
                           foe.get("speed", ""), 1)

    def unseen(self, s, foes):
        """How much stronger they are by those the dark still hides: heard just now, or likely in a built-up
        street. Where two are close at night, more are coming."""
        if not self.sky.dark(s) or sum(c["dist"] <= 5 for c in foes) < 2:
            return 0
        x, y = (p // 24 for p in s["pos"][:2])
        town = sum(max(abs(x - bx), abs(y - by)) <= 2 for bx, by in self.places.built)
        return .2 * sum(bool(self.HEARD.search(m)) for m in self.game.messages[-8:]) + .05 * town

    def ahead_of(self, foes, x, y, speed=1):
        """How far the nearest of them still is once we have walked to that offset."""
        return min(max(abs(x - c["dx"]), abs(y - c["dy"])) - max(abs(x), abs(y)) * self.pace(c) / speed for c in foes)

    def shied_from(self, foes):
        """What the decider cannot know from one look: that this one was there before, and let him go."""
        times = [d for name, d in self.combat.shied if name == foes[0]["name"]]
        return (f"\nEarlier on this same way the survivor already turned back {len(times)} times from a {foes[0]['name']} "
                f"(at {', '.join(map(str, times[-5:]))} m), and it did not come after them; each time the way began anew."
                if len(times) > 1 else "")

    def beware(self, s, foes):
        """Where a gang stood that is too strong: the ways after this one lead around it. Also after a save is put back,
        for the gang stands there again."""
        foes = [c for c in foes if c["dist"] <= 30 and danger_of(c["name"]) >= .3]
        home = self.notes.base_tile()
        if not foes:
            return
        first = max(foes, key=lambda c: danger_of(c["name"]))
        at = [(p + first[d]) // 24 for p, d in zip(s["pos"], ("dx", "dy"))]
        if home and max(abs(at[i] - home[i] // 24) for i in (0, 1)) < 2:  # no way leads around the own door
            return
        power, now = round(sum(danger_of(c["name"]) * self.body.bars(c["health"]) / 5 for c in foes), 1), round(self.sky.hours(s), 2)
        same = [h for h in self.notes.trips["hazards"] if h[:2] == at and h[4] == first["name"] and abs(now - h[3]) < 24]
        if same and same[0][2] >= power:
            return
        self.notes.trips["hazards"] = [h for h in self.notes.trips["hazards"] if h not in same] + [[*at, power, now, first["name"]]]
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        self.notes.mark()

    @staticmethod
    def short(name):
        """The bare name. The count goes too: "take 3 x sparrow egg" was "not there" to the game five hundred times over."""
        return re.split(r" [>(\[]", re.sub(r"^[^\w]*(?:\d+ x )?[^\w]*", "", name))[0].replace(",", " ")

    def write_down(self, s, foes):
        """Each of them where it stands, by map tiles. All under the tile of the nearest one put a crowd of 22 at his own feet,
        for one straggler there, and the next house he chose lay straight behind the crowd."""
        now, there = round(self.sky.hours(s), 2), {}
        for c in foes:
            there.setdefault(tuple((p + c[d]) // 24 for p, d in zip(s["pos"], ("dx", "dy"))), []).append(c)
        for at, them in there.items():
            first = max(them, key=lambda c: danger_of(c["name"]))["name"]
            power = round(sum(danger_of(c["name"]) * self.body.bars(c["health"]) / 5 for c in them), 1)
            same = [h for h in self.notes.trips["hazards"] if h[:2] == [*at] and h[4] == first and abs(now - h[3]) < 24]
            self.notes.trips["hazards"] = [h for h in self.notes.trips["hazards"] if h not in same] + \
                [[*at, max([power, *(h[2] for h in same)]), now, first]]

    def guarded(self, s, foe):
        """Where a turret or its searchlight stands, others do: no way leads past there again."""
        at = [(p + foe[d]) // 24 for p, d in zip(s["pos"], ("dx", "dy"))]
        if re.search("turret|searchlight", foe["name"]) and \
                not any(h[:2] == at and h[4] == foe["name"] for h in self.notes.trips["hazards"]):
            self.notes.trips["hazards"].append([*at, 40, round(self.sky.hours(s), 2), foe["name"]])
            self.notes.mark()

    def quiet(self, x, y):
        """Seen with own eyes: nobody is left around that map tile."""
        for h in self.notes.trips["hazards"]:
            if max(abs(h[0] - x), abs(h[1] - y)) <= 1 and not re.search("turret|searchlight", h[4]):
                h[2] = round(h[2] / 4, 1)
        self.notes.trips.setdefault("cleared", []).append([x, y, round(self.sky.hours(self.game.state()))])
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))

    def hunters(self, s):
        """Those in sight that nobody outruns and he cannot beat, or that shoot."""
        return [c for c in self.hostiles(s, 40) if c["dist"] <= 30 and re.search(self.GUNMEN, c["name"], re.I) or
                c["dist"] <= 20 and re.search(self.house.SHUT_OUT, c["name"], re.I) or
                self.pace(c) >= 1.25 and self.odds(s, [{**c, "dist": 13}]) > self.BEATEN]

    BEATEN = 1.4  # times his strength: with one that much stronger there is no fight

    def company(self, s, hours=1.5):
        """Whether anybody hostile that moves about was in sight of the house lately. From the den nothing of them is seen: that
        nobody is in view there says nothing."""
        return 0 <= self.sky.hours(s) - self.notes.trips.get("company", -99) < hours

    def sighted(self, s):
        """Such a one seen from home is remembered, whatever he is at: a headless horror stood 34 m from the window, and two
        minutes later he left the den for a snack."""
        if not s.get("creatures") or self.walking.away(s):
            return
        about = self.hostiles(s, 50)
        idle = self.idle(s, about)
        if any(c not in idle for c in about) and not self.company(s, .05):
            self.notes.trips["company"] = self.sky.hours(s)
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        if (near := self.hunters(s)) and not self.at_large(s, .02):
            self.about(self.sky.hours(s), [c["name"] for c in near])
            self.game.say(f"seen from the house: {self.who_is_about()}")

    def stalked(self, s):
        """Whether one of those that nobody outruns, or that shoot, was about in the last two hours."""
        now = self.sky.hours(s)
        if near := [c["name"] for c in self.hunters(s)]:
            self.about(now, near)
        if "portal storm" in s.get("weather", "").lower() or self.heard(s):
            return True
        return abs(now - self.notes.trips.get("stalked", -99)) < (8 if self.sky.dark(s) else 2)

    def at_large(self, s, hours=.25):
        """Whether such a one was seen minutes ago and not killed since: it looks for him now."""
        return 0 <= self.sky.hours(s) - self.notes.trips.get("stalked", -99) < hours

    def about(self, now, names):
        """These are near the house, or will be soon."""
        self.notes.trips.update(stalked=now, stalkers=sorted(set(names)))
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))

    def after_him(self, s, foes):
        """A trip was broken off because of those. What is quick, or not far from home, comes there behind him: so the trip is
        over, with all that it allowed him, and the house is a place to hide in. He ran home from seven, shut two doors,
        and opened the den again at once to count the water."""
        home = self.notes.base_tile()
        if home and foes and (max(abs(home[i] - s["pos"][i]) for i in (0, 1)) <= self.FOLLOW or any(self.pace(c) >= 1.25 for c in foes)):
            self.errands.over()
            self.about(self.sky.hours(s), [c["name"] for c in foes])

    def seen_last(self, s):
        """Who of them was near the house in the last day, as the end of a sentence."""
        ago = self.sky.hours(s) - self.notes.trips.get("stalked", -99)
        return f"; near the house was last seen, {ago:.1f} hours ago: {', '.join(self.notes.trips.get('stalkers', [])[:5])}" if 0 <= ago < 24 else ""

    def who_is_about(self):
        """Who was seen there last, in words."""
        names = self.notes.trips.get("stalkers")
        return f"Danger ({', '.join(names[:5])})" if names else "Something quick, or armed,"

    def heard(self, s, minutes=10):
        """Whether something groaned or struck at the house just now, by the game's own list of messages: a pilot that was
        only just started has read none. He left a shut room for his supper right after "you hear groaning", and four
        of them stood at the door when he came back."""
        return not self.walking.away(s) and any(
            self.HEARD.search(text) or self.house.BLOWS.search(text) for text in self.told(s, minutes))

    def told(self, s, minutes):
        """What was heard from others in that time, without the blows from before he opened the door to them or one of them died."""
        texts = [text for text in self.recent(s, minutes) if "rom your position" not in text]
        over = max((n for n, text in enumerate(texts) if self.OVER.search(text)), default=-1)
        return [text for n, text in enumerate(texts) if n > over or not self.house.BLOWS.search(text)]

    def at_the_house(self, s, minutes=10):
        """Blows, or groan upon groan: in a town one groan every ten minutes comes from somewhere all day long."""
        told = [] if self.walking.away(s) else self.told(s, minutes)
        return any(self.house.BLOWS.search(text) for text in told) or sum(bool(self.HEARD.search(text)) for text in told) > 2

    OVER = re.compile("^You open the .*door|^The .* (dies|is destroyed)!")

    def hammered(self, s, minutes=30):
        """Blows heard in that time: (at a place in his sight, such as the door of the room he sits in, and elsewhere). The game
        names the direction only of what he does not see."""
        here = there = 0
        for text in self.recent(s, minutes):
            if self.OVER.search(text):  # the dog that had beaten there all night lay dead, and he stayed in because of its blows
                here = 0
            elif m := self.house.BLOWS.search(text):
                n = int(m[1] or 1)
                here, there = (here + n, there) if re.match("you hear", text, re.I) else (here, there + n)
        return here, there

    def recent(self, s, minutes):
        """What the game told in the last minutes, without the time. Thirty lines are not enough: loading a magazine and a
        walk over his own stores filled them, and the groans at the door had gone by unread."""
        if not (clock := self.seconds(s.get("time", ""))):
            return
        told = [(line.partition("M ")[0] + "M", line.partition("M ")[2]) for line in self.game.ask("messages 90").get("messages", [])]
        told = [((clock - when) % 86400, text) for at, text in told if (when := self.seconds(at)) is not None]
        self.noise.note(s, [(ago, text) for ago, text in told if ago <= 3600])
        for ago, text in told:
            if ago <= 60 * minutes and not self.noise.elsewhere(s, text):
                yield text

    @staticmethod
    def seconds(clock):
        """Of the day, for "6:57:44 PM"; None without a watch."""
        m = re.match(r"(\d+):(\d+):(\d+) ?([AP])M", clock)
        return m and (int(m[1]) % 12 + 12 * (m[4] == "P")) * 3600 + int(m[2]) * 60 + int(m[3])

    def met(self, here, route, now):
        """How much of what was met before stands along that way, from map tile @p here."""
        return sum(self.kitchen.left(h, now) for h in self.notes.trips["hazards"]
                   if min([max(abs(h[0] - here[0] - wx), abs(h[1] - here[1] - wy)) for wx, wy in route] or [9]) <= 1)

"""Fights, from the first sight of an enemy to the last blow."""
import json
import re
from contextlib import nullcontext

from .fight import Fight
from .guard import unguarded
from .part import Died, Interrupted, Part, Stop
from .skills import skill
from .tables import danger_of


class Combat(Part):
    """Fights, from the first sight of an enemy to the last blow."""

    STANCES = {"fight": "stand and fight them here, until they are dead or it turns bad",
               "leave": "no fight: get away from them, or put a door or distance between",
               "pass_by": "take no notice of them and go on with the errand, keeping an eye on them"}
    LEAVING = {"hide", "over_fence", "walk_away", "run_away", "go_home", "to_den", "indoors", "shut_door"}
    BESIDE = 4  # tiles: a body no farther than this is smashed before he lies down
    STEPS = {(0, -1): "UP", (1, -1): "RIGHTUP", (1, 0): "RIGHT", (1, 1): "RIGHTDOWN", (0, 1): "DOWN",
             (-1, 1): "LEFTDOWN", (-1, 0): "LEFT", (-1, -1): "LEFTUP", (0, 0): "pause"}

    def start(self):
        self.cornered = False
        self.burying = False
        self.facing = None  # the encounter that was last decided: who, how strong, and what to do about it
        self.holds = set()  # furniture that did not break
        self.aim = ""  # where the survivor is going, for whoever decides what to do about the enemies on the way
        self.held_up = 0
        self.bound = None  # the place he is on the way to
        self.held_at = (0, 0, 0)  # where the count of being held up began
        self.shied = []  # (name, metres) of those he turned back from on this way, and that did not come after him
        self.fled = None  # from whom he got away in the last fight, and where they were: {who, at, hour}
        self.outmatched = -99  # the hour when he last had to leave before somebody stronger
        self.weighed = 0  # the odds at which it was last decided to go on
        self.weighed_at = 0  # and how far off the nearest was
        self.killed = 0
        self.felled = []  # (hour, position) of each fight that somebody died in: one after another at his own door is a stream of them
        self.swarmed = -99  # the hour when he last had enough of that
        self.lost = None  # the weapon last reported as knocked away
        self.sheltered = -99  # the hour when he last went indoors from a fight
        self.useless = 0  # blows in a row that did no harm
        self.turns_fought = 0

    @skill("fight [TILES]")
    @unguarded
    def fight(self, within=20):
        """Whoever fights indoors in the dark hits little: there the light is on for as long as it lasts."""
        dark = not self.gear.torch
        s = self.game.ask("state")
        if not s["outside"] and not self.walking.away(s) and self.foes.hostiles(s, 6):
            self.lodging.storm(s)
        try:
            with self.machine.danger():
                how = Fight(self, within).run()
        finally:
            if dark and self.gear.torch:
                self.gear.flashlight(False)
        self.enough(self.game.ask("state"))
        return how

    STREAM, STREAM_HOURS, STREAM_TILES = 2, .25, 30  # so many fights with dead in so short a time and so near

    def arrivals(self, s):
        """How many fights somebody died in just now, out there before his own house. 0 away from it, and behind its walls."""
        now, here = self.sky.hours(s), s["pos"]
        if not s["outside"] or not self.notes.base_tile() or self.walking.away(s):
            return 0
        self.felled = [(hour, at) for hour, at in self.felled if 0 <= now - hour < self.STREAM_HOURS]
        return sum(at[2] == here[2] and max(abs(at[i] - here[i]) for i in (0, 1)) <= self.STREAM_TILES for _hour, at in self.felled)

    def enough(self, s):
        """After a fight: each of them is beaten, and the noise of it has called the next one. He stood two steps from his own door for a
        quarter of an hour, smashed the dead in between, and was worn down by the seventh. So the work out there is over and the
        trip too; `Hiding` takes him in and shuts the door."""
        if not self.machine.depth or not self.notes.den_tile() or (n := self.arrivals(s)) < self.STREAM:
            return
        self.swarmed = self.sky.hours(s)
        self.errands.over()
        self.refuge.errand = -99
        self.foes.about(self.swarmed, self.notes.trips.get("stalkers", []) if self.foes.at_large(s) else ["whatever the noise of the last fights called"])
        raise Interrupted(f"they keep coming, {n} fights in a quarter of an hour at his own door")

    def encounter(self, s, foes, options, odds, rifle=None, hidden=()):
        """What to do about those that came into view is for the decider, and when it is unsure for whoever watches, never for
        a rule; the moves after that only carry it out. Asked again when others turn up, or when it gets worse.
        As one question of three, for among six moves its voice for leaving was split over three of them.
        With a loaded @p rifle, as (rounds, name, odds with it), he is another man than with a cleaver.
        The @p hidden ones are out of sight, but near and too strong for him; the @p odds count them.
        Gives back (the stance, whether it was decided just now)."""
        ways = [w for w, yes in (
            ("fight", any(re.match("hit|stab|zap|shoot|hold|draw|wait|approach|narrow", k) for k in options)),
            ("leave", self.LEAVING & set(options)), ("pass_by", "carry_on" in options)) if yes]
        # what whoever watches chose a moment ago is not turned around without them
        names, hp, now, m = {c["name"] for c in foes[:8]}, self.body.worst_hp(s), self.sky.hours(s), self.facing
        stream = n if (n := self.arrivals(s)) >= self.STREAM else 0
        if m and stream > m.get("stream", 0):
            m = None  # "fight" was said of the first one, not of every one that the noise brings
        beset = self.people.beset(s, foes)
        if m and not set(beset) <= set(m.get("beset", ())):
            m = None  # to get away was decided while they came for the survivor
        if m and 0 <= now - m["at"] < .25 and names <= m["names"] and m["stance"] in ways and \
                odds <= max(.5, 1.3 * m["odds"]) and hp > m["hp"] - 1:
            m["at"] = now
            return m["stance"], False
        if len(ways) < 2:
            if m and m["stance"] == "leave" and ways == ["fight"] and 0 <= now - m["at"] < .25:
                self.cornered = True  # to leave was decided, and no way is left to do it
            return (ways or [None])[0], False
        rule = "leave" if odds > 1 and "leave" in ways else "pass_by" if "pass_by" in ways and foes[0]["dist"] > 8 else \
            "fight" if "fight" in ways else ways[0]
        # Sep 6: 1.2 times as strong, "leave": he ran twenty metres and stood there, while the tough zombie held Francisco and killed them
        shared = odds / (1 + .5 * len(beset))
        if beset and "fight" in ways and shared <= 1.3 and self.body.worst_hp(s) >= 2:
            rule = "fight"
        ordered = m["stance"] if m and m.get("ordered") and 0 <= now - m["at"] < .25 and m["stance"] in ways else None
        told = {}
        at_home = self.notes.base_tile() and not self.walking.away(s)
        if stream and "leave" in ways:
            door = self.house.haven(s, foes)
            rule, told["leave"] = "leave", "; " + (f"his own door is {door[0]} steps away, and it shuts behind him" if door else "his own house is near")
            told["fight"] = "; the noise of it calls the next one, as it did before"
        elif at_home and odds <= .5 and "fight" in ways and len(foes) <= 2:
            # he ran for days from a crawler in its cocoon in his own corridor, a tenth of his strength
            rule, told["fight"] = "fight", "; it is at his own house, much weaker than he is, and it will still be there tomorrow, " \
                "stronger if it is changing or pupating"
            told["leave"] = "; there is nowhere better to go than this house"
        if "pass_by" in ways:  # what each of them means for the way he is on
            told.setdefault("leave", "; the errand waits or is given up")
            if all(self.foes.pace(c) <= .8 for c in foes):
                told["pass_by"] = "; all of them are slower than the survivor and fall behind"
            if any(re.search(self.foes.SHOOTS, c["name"], re.I) for c in foes):
                told["pass_by"] = "; no way to be left alone: one of them hits from afar whoever it sees"
        quick = [c for c in foes if self.foes.pace(c) > 1.05 and c["dist"] <= 25 and danger_of(c["name"]) >= .3]
        if quick and "leave" in ways:  # two raptors bit him in the back all the way home, while the crowd had long fallen behind
            who = " and ".join(sorted({c["name"] for c in quick}))
            slow = min((c["dist"] for c in foes if c not in quick), default=99)
            told["leave"] = told.get("leave", "") + f"; the {who} is faster than the survivor and bites from behind all the way"
            if "pass_by" in ways:
                told["pass_by"] = f"; the {who} is faster than the survivor and will not be left behind: it comes while his back is turned"
            told["fight"] = f"; the {who} alone would be {self.foes.odds(s, quick):.1f} times as strong as the survivor" + \
                (f", the others are {slow} m off" if slow < 99 else "")
        if rifle and "fight" in ways and any(re.match("shoot|hold|draw", k) for k in options):
            told["fight"] = told.get("fight", "") + f"; with the {rifle[1]}, {rifle[0]} rounds loaded, they are {rifle[2]:.1f} times as strong as the survivor"
            if rule == "leave" and quick and rifle[2] <= 1:
                rule = "fight"  # nobody outruns them, and this is what the rounds are kept for
        if beset:
            who = " and ".join(beset)
            told["fight"] = told.get("fight", "") + f"; {who}, who came along, has them upon them already: side by side it is more like {shared:.1f} times as strong"
            for w in {"leave", "pass_by"} & set(ways):
                told[w] = told.get(w, "") + f"; {who} stays behind alone with them, and one companion was killed that way"
        stance = self.mind.judge(
            "encounter", self.foes.describe(s, foes) + ("\nJust out of sight, and no less dangerous for it: " + ", ".join(
                f"{c['name']}, some {c['dist']} m away" for c in hidden) + "." if hidden else "") + f"\nBy strength, health and breath together the enemies are {odds:.1f} times "
            "as strong as the survivor." + self.foes.shied_from(foes) + (f" The errand: {self.aim}." if "pass_by" in ways else "") +
            (f" They come one after another: {stream} fights were won here in the last quarter of an hour." if stream else "") +
            (f" An arm or leg is down to {self.body.worst_limb(s)} of 5; broken, it cannot hold or stand." if self.body.worst_limb(s) <= 2 else "") +
            "\nJust happened: " + (" ".join(self.game.messages[-3:]) or "nothing"),
            "An encounter: what should the survivor do about these enemies? Fight what can be beaten without much harm, leave "
            "before what is too strong, and do not spend breath on what is no threat to the errand.",
            {w: self.STANCES[w] + told.get(w, "") for w in ways}, rule, grave=odds > 1.4 and rule == "leave", keep=ordered)
        s, self.cornered = self.game.state(), False  # decided anew: what was decided before no longer counts
        self.facing = {"names": names | {c["name"] for c in self.foes.hostiles(s)}, "odds": odds, "hp": self.body.worst_hp(s), "at": self.sky.hours(s), "stance": stance, "stream": stream, "beset": beset,
                       "ordered": self.mind.asked or bool(ordered) and stance == ordered}
        self.game.say(f"encounter: {', '.join(sorted(names))}, {foes[0]['dist']} m, {odds:.1f} times as strong as us: {stance} "
                 f"(model {self.mind.decider.said} {self.mind.decider.sure:.0%})")
        if odds > 1:
            self.foes.beware(s, foes)
            if stance == "leave":
                self.outmatched = self.sky.hours(s)
        return stance, True

    def leaving(self, s):
        """Whether to leave is what was decided about those around a moment ago."""
        m = self.facing
        return bool(m) and m["stance"] == "leave" and 0 <= self.sky.hours(s) - m["at"] < .25

    def got_away(self, fight):
        """Out of sight is not gone: they stand where they were last seen, and whoever goes back there meets them again."""
        s = self.game.state()
        if self.leaving(s) and set(fight.moves) & self.LEAVING and self.walking.away(s):
            dead = " ".join(m for m in fight.news() if fight.DEAD.search(m))
            if left := [c for c in fight.seen_at if c[0] not in dead]:
                self.fled = {"who": ", ".join(sorted({c[0] for c in left})), "at": [c[1:] for c in left], "hour": self.sky.hours(s)}

    CLEAR = 25  # tiles from where a stronger one was last seen: nearer, it comes into sight again at the first walk

    def get_clear(self, fight):
        """On and away from a stronger one that is out of sight but on his track: six steps, a walk again, and the bear had
        him. @return whether one came into sight again, so that the fight goes on."""
        for _ in range(8):
            s = self.game.state()
            if not self.outdone(s) or not self.fled or not s["outside"] or not self.walking.away(s):
                return False
            if any(c["dist"] <= fight.within for c in self.foes.hostiles(s)):
                return True
            px, py = s["pos"][:2]
            paces = {name: pace for name, (_move, _x, _y, pace) in fight.met.items()}
            left = [{"name": name, "dx": x - px, "dy": y - py, "dist": max(abs(x - px), abs(y - py)), "pace": paces.get(name, 1)}
                    for name, x, y in fight.seen_at]
            if not left or min(c["dist"] for c in left) >= self.CLEAR:
                return False
            run = self.body.bars(s["stamina"]) >= 2 and s.get("can_run", True)
            places = self.house.way_out(s, left, run, left)
            if not places or not self.house.leave(s, places, run):
                return False
        return False

    def chased(self, s, within=20):
        """Those he just got away from, when they come into sight again: they are on his track, and the head start is what he has."""
        if not self.fled or not 0 <= self.sky.hours(s) - self.fled["hour"] < .5:
            return []
        return [c for c in self.foes.hostiles(s, within) if c["name"] in self.fled["who"].split(", ")]

    def outdone(self, s):
        """Whether he had to leave before somebody stronger in the last half hour: out of sight, they are still about."""
        return 0 <= self.sky.hours(s) - self.outmatched < .5

    def lurks_at(self, s, x, y, clear=8):
        """Whether those he just got away from were last seen near that tile; a stronger one comes after him, so it may be further on."""
        clear = max(clear, 20) if self.outdone(s) else clear
        return bool(self.fled) and 0 <= self.sky.hours(s) - self.fled["hour"] < .5 and \
            any(max(abs(x - a), abs(y - b)) <= clear for a, b in self.fled["at"])

    def search_the_dead(self):
        """What the fallen carried: a weapon or armour among their clothes is worth the look."""
        if quick := self.foes.quick(self.game.state()):  # bent over the first hunter's clothes, he had the second one on his back
            self.game.say(f"the dead can wait: {quick[0]['name']} {quick[0]['dist']} m away")
            return
        if self.air.blind(s := self.game.state()) or self.air.foul(s):
            self.game.say("the dead can wait: gas in the air")
            return
        gas = self.air.clouds(6)
        look = self.game.do("look 5 corpse")
        cx, cy, _z = look["center"]
        fresh = {(cx + i["dx"], cy + i["dy"]) for i in look["items"]
                 if not any(max(abs(i["dx"] - x), abs(i["dy"] - y)) <= 1 for x, y in gas)} - self.gear.frisked
        for x, y in sorted(fresh, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))[:6]:
            if not self.game.do(f"goto @{x},{y} 1")["ok"] or self.foes.hostiles(self.game.state(), 10):
                continue
            self.gear.frisked.add((x, y))
            look = self.game.do("look 1 corpse")
            cx, cy, _z = look["center"]
            names = [n for i in look["items"] if (cx + i["dx"], cy + i["dy"]) == (x, y) for n in i.get("inside", [])]
            names = [self.foes.short(n) for n in names if self.looting.worth(n) >= 8]
            if names:
                r = self.game.do(f"take @{x},{y} " + ", ".join(names))
                self.game.say("on the dead: " + ", ".join(m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m))

    def stab(self, foe):
        """With a long weapon, from more than a step away. @return False when nothing could be reached."""
        return self.strike(foe, "act autoattack")

    def strike(self, foe, how=None):
        before = len(self.game.messages)
        if self.blow(foe, how) is False:
            return False
        for m in self.game.messages[before:]:  # what this weapon does to them is learnt by using it
            if m.startswith("You ") and foe["name"] in m and \
                    not re.match(r"You (punch|kick|elbow|knee|headbutt|bite|slap|jab|claw)", m):  # fists prove nothing
                glanced = bool(re.search(r"no damage|for [12] damage", m))  # one point through a vest counts as little as none
                self.useless = self.useless + 1 if glanced else 0
                if self.gear.against is True or re.search(self.gear.BROKEN, self.game.last["wielding"] if self.game.last else ""):
                    continue
                self.foes.shrugged[foe["name"]] = max(0, self.foes.shrugged.get(foe["name"], 0) + (1 if glanced else -1))
        return not any("No hostile creature in reach" in m for m in self.game.messages[before:])

    def just_sheltered(self, s, badly=False):
        """Whether he came in from a fight a while ago: in and out again is no plan. Hurt or out of rounds (@p badly) it is the
        best one there is, and only a door that he shut in these minutes is no way out."""
        return 0 <= self.sky.hours(s) - self.sheltered < (.05 if badly else .5)

    def blow(self, foe, how=None):
        """@return False when it was not struck, because a friend stands in the way of the spear."""
        r = self.game.ask(how or "act " + self.STEPS[foe["dx"], foe["dy"]])
        if r.get("category") == "YESNO" and "accidental injury" in str(r.get("menu", "")) + self.game.question(r):
            self.game.ask("act NO")
            return False
        if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
            self.game.do("act YES")  # "will take a long time": out of breath, but it is next to us
        else:
            self.game.messages += [m for m in r.get("messages", []) if "safe mode" not in m]

    def clear_way(self, s):
        """An animal that means no harm stops every walk as long as it stands there. Small ones are food, and a companion changes places."""
        beside = [c for c in s.get("creatures", []) if c["dist"] <= 1 and not c.get("dz") and c["attitude"] != "hostile"
                  and (c["dx"], c["dy"]) in self.STEPS]
        for c in beside:
            if not re.search(self.foes.PREY, c["name"], re.I):
                continue
            for _ in range(12):
                now = [d for d in self.game.state()["creatures"] if d["name"] == c["name"] and d["dist"] <= 1 and (d["dx"], d["dy"]) in self.STEPS]
                if not now:
                    break
                self.strike(now[0])
            r = self.game.ask(f"take corpse of a {c['name']}")
            self.game.say(f"killed a {c['name']}" + (", taken along" if r["ok"] else ""))
            return True
        if any(c.get("person") and c.get("follows") for c in beside) and self.people.swap_places():
            return True
        if beside:
            self.game.do("act pause")  # it walks on by itself
        return bool(beside)

    DOORSTEP = 30  # tiles from home: nearer than that, going back in is no loss

    def turn_back_from(self, s, foes, nearing=False):
        """Not on against such odds, and remember where that was. @p nearing: the way just led much nearer to one of them,
        or it came: then the dark hides him from it no more than from those close by."""
        if self.sky.dark(s) and not s.get("lit_at_night"):  # those in far lamplight cannot see into the dark
            foes = [c for c in foes if c["dist"] <= (24 if nearing else 12)]
        odds, hurt = self.foes.odds(s, foes), self.refuge.plight(s)
        if odds <= (.2 if hurt else .6):  # weak and slow he gets away from nobody: back at the first one, while the door is near
            self.weighed = 0
            return
        near = min(foes, key=lambda c: c["dist"])
        # What is at home will keep: in this state nobody is asked, and a "walk on" from before does not count any more.
        # Only whoever dies of thirst or hunger there has something to gain by going on.
        # Without a home there is nothing to turn back to: three slow ones far off kept a hurt newcomer from every house.
        home = self.notes.base_tile()
        back = bool(hurt and home) and not re.search("parched|starving", s["thirst"] + s["hunger"], re.I)
        # thought over already, and not worse: of a far crowd one more comes into view at every step
        if not back and odds <= (1.25 if near["dist"] < .75 * self.weighed_at else 1.6) * self.weighed:
            return
        x, y, _z = s["pos"]
        at = [(x + near["dx"]) // 24, (y + near["dy"]) // 24]
        far = max(abs(home[i] - s["pos"][i]) for i in (0, 1)) if home else 0
        fast = [c["name"] for c in foes if self.foes.pace(c) >= 1.25]
        # by day a circle around quick ones is a longer walk in their sight: three steps from his own window he went around a
        # hunter 50 m off, and a second one had him in the open half a minute later
        doorstep = bool(home and fast) and odds > 1 and far <= self.DOORSTEP and not self.sky.dark(s)
        options = {"turn_back": f"give up this errand and go back in, his own walls are only {far} tiles behind him; there they come one at a time"
                   if doorstep else
                   f"give up this errand and walk the {far} tiles home; what is faster than us follows" if home else
                   "give up this place and look for another one, away from them; what is faster than us follows",
                   "walk_on": "keep to the way, and fight what comes close"}
        if at != [x // 24, y // 24] and not doorstep:
            options["go_around"] = "walk on, but in a wide circle around them"
        choice = "turn_back" if back else self.mind.judge("way", f"{self.foes.describe(s, foes)} Together they are {odds:.1f} times as strong as the survivor "
                            f"in the open (1 is an even fight). Faster than the survivor: {', '.join(fast) or 'none of them'}. "
                            f"{f'In what state he is: {hurt}; slow and weak, one fight may be the last. ' if hurt else ''}"
                            f"{'It is dark, few see farther than 3 tiles.' if self.sky.dark(s) else 'It is light, they see far.'} "
                            f"{'The quick ones cannot be left behind once they have seen him, and shots at them call every one of the dead around. ' if fast else ''}"
                            + (f"Food at home: {self.kitchen.food_left()} portions." if home else "The survivor has no home yet to go back to."),
                            "Enemies near the way. What should the survivor do to come home alive and not with empty hands?" if home else
                            "Enemies near the way to what may become a first home. What should the survivor do to stay alive and find one?",
                            options, "turn_back" if hurt or odds > self.body.TOO_MANY or fast and odds > 1 and "go_around" not in options else
                            "go_around" if fast and odds > 1 else "walk_on", grave=odds > 2 * self.body.TOO_MANY)
        self.weighed, self.weighed_at = odds, near["dist"]
        self.walking.wide = choice == "go_around"
        if choice in ("walk_on", "go_around"):  # decided: not asked again as an encounter at the next step
            self.facing = {"names": {c["name"] for c in foes}, "odds": odds, "hp": self.body.worst_hp(s), "at": self.sky.hours(s), "stance": "pass_by"}
        if choice == "walk_on":
            return
        self.foes.write_down(s, foes)
        if choice == "go_around":
            self.walking.detour = []  # chosen before these were known
            self.notes.mark()
            return
        self.weighed = 0
        self.foes.after_him(s, foes)
        raise Stop(f"too many on the way: {self.foes.describe(s, foes)}")

    def delayed(self, s, target, place=None):
        """The same way, and again something kept him from it: whether that is still worth it is not for the code to say."""
        if (place or target) != self.bound:  # the place itself: "from here" reads differently at every step
            self.bound, self.held_up, self.shied, self.held_at = place or target, 0, [], s["pos"]
        self.aim = target
        if len(self.shied) >= 3 and "(home)" not in target:  # not home, where each such step is on the way; the decider has said it three times: setting out once more only overrules it
            names = ", ".join(dict.fromkeys(name for name, _d in self.shied))
            foes = self.foes.hostiles(s, 20)
            if self.errands.chosen and self.mind.handback(
                    "trip", f"turned back {len(self.shied)} times from {names} on the way {target}, a trip that was chosen",
                    {"go": "go on and pass them by at a distance", "home": "give it up, home"}, self.foes.describe(s, foes), "home")[0] == "go":
                self.facing = {"names": {c["name"] for c in foes} | {name for name, _d in self.shied}, "odds": self.foes.odds(s, foes) if foes else .5,
                               "hp": self.body.worst_hp(s), "at": self.sky.hours(s), "stance": "pass_by"}
                self.shied = []
                return
            self.bound = None
            self.foes.after_him(s, foes)
            raise Stop(f"gave up the way {target}: turned back {len(self.shied)} times from {names}")
        if max(abs(a - b) for a, b in zip(s["pos"], self.held_at)) >= 12:  # he does get on, if in short stretches
            self.held_up, self.held_at = 0, s["pos"]
        self.held_up += 1
        if self.held_up % 8 == 0:
            picked, _times = self.mind.handback("trip", f"held up for the {self.held_up}th time on the way {target}",
                                           {"go": "go on trying", "home": "give it up, home"}, self.foes.describe(s, self.foes.hostiles(s, 20)), "go")
            if picked == "home":
                raise Stop("given up, too much in the way")

    @unguarded
    def hunt(self, target, times=3):
        """Thin out what roams near the house: go and be seen, then meet them one by one in the doorway.
        @p target counts in steps from the store. True if nobody is left there."""
        for _ in range(times):
            self.body.needs()
            self.gear.stash()
            self.body.rest(60, 4.5, False)
            if bad := self.body.unfit(self.game.state()):
                raise Stop(f"no hunting, {bad}")
            x, y, _z = self.notes.base_tile() or self.game.state()["pos"]
            dx, dy = (int(n) for n in target.split())
            foes, stuck = [], 0
            for i in range(1, 9):
                s = self.game.state()
                if foes := self.foes.hostiles(s, 32):
                    break
                self.game.do(f"goto @{x + dx * i // 8},{y + dy * i // 8} 1 40")
                stuck = stuck + 1 if self.game.state()["pos"] == s["pos"] else 0
                if stuck == 3:
                    break
            foes = foes or self.foes.hostiles(self.game.state(), 32)
            if not foes:
                x, y, _z = self.game.state()["pos"]
                self.foes.quiet(x // 24, y // 24)
                self.game.say(f"nobody there, map tile {x // 24},{y // 24}")
                return True
            self.game.say(f"seen: {self.foes.describe(self.game.state(), foes)}")
            self.doorway()
        return False

    @unguarded
    def doorway(self):
        """Call them, go back to the doorway and fight what follows there."""
        x, y, _z = self.game.state()["pos"]
        before = self.killed
        post = self.notes.base_tile() if not self.notes.post_file.exists() else json.loads(self.notes.post_file.read_text())

        def too_quick():
            return any(re.search(self.house.SHUT_OUT, c["name"]) for c in self.foes.hostiles(self.game.state(), 45))
        if too_quick():
            return self.house.shut_out(post)
        self.yell()
        for _step in range(20):
            s = self.game.state()
            if s["pos"] == post:
                break
            if self.foes.hostiles(s, 1) or self.house.pressed(self.foes.hostiles(s)):
                self.fight(8)
            elif not self.walking.steps_to(s, post, 15):
                break
        for waited in range(24):
            if too_quick() and not self.foes.hostiles(self.game.state(), 3):
                self.house.shut_out(post)
                break
            if self.foes.hostiles(self.game.state(), 12):
                self.fight(12)
                continue
            if waited in (0, 8):
                self.yell()
            elif waited > 12 and not self.foes.hostiles(self.game.state(), 45):
                break
            self.game.do("act pause 5")
        self.notes.tame(x // 24, y // 24, 1.5 * (self.killed - before))
        s = self.game.state()
        self.game.say(f"killed {self.killed - before}; after it: {self.foes.describe(s, self.foes.hostiles(s))}")

    @skill("siege")
    @unguarded
    def siege(self):
        """By day: call them to the open door of the house, and fight them one at a time from inside it."""
        if not self.notes.post_file.exists():
            return False
        x, y, _z = json.loads(self.notes.post_file.read_text())
        self.game.say("calling them to the door")
        before = self.killed
        self.game.do(f"goto @{x},{y}")
        for door in self.notes.trips.get("doors", []):
            if abs(door[0] - x) + abs(door[1] - y) == 1:
                self.game.do(f"goto @{door[0]},{door[1]}")  # walking into it opens it
        self.doorway()
        self.body.treat()
        self.pulp(12)
        self.house.to_den()
        return self.killed > before

    def thin_out(self):
        """By day: lure the nearest of what is known to roam within four map tiles to the door of the house.
        What blocks every way out is beaten there one by one, never where it was met."""
        home = [p // 24 for p in self.notes.base_tile()[:2]]
        now, bad = self.sky.hours(self.game.state()), {}
        for h in self.notes.trips["hazards"]:
            bad[h[0], h[1]] = bad.get((h[0], h[1]), 0) + self.kitchen.left(h, now)
        near = sorted((max(abs(x - home[0]), abs(y - home[1])), -n, x, y) for (x, y), n in bad.items() if n >= 2)
        for dist, n, x, y in near:
            if not 1 <= dist <= 4 or any(max(abs(x - cx), abs(y - cy)) < 1 and now - when < 48
                                         for cx, cy, when in self.notes.trips.get("lured", [])):
                continue
            said = "; ".join(self.places.hazard_text(h, now) for h in self.notes.trips["hazards"] if (h[0], h[1]) == (x, y) and self.kitchen.left(h, now) > 0)
            if self.mind.judge("lure", self.house.about(self.game.state()) + f" {dist} map tiles from home were met: {said}.",
                          "Should the survivor walk there now, be seen on purpose and lead them to the door to fight there one by one?",
                          {"lure": "go and lure them: what is killed makes the next trips safer, but it costs breath, food and wounds, "
                                   "and what runs faster catches the survivor on the way",
                           "rest": "stay in the house and heal"}, "rest", grave=True) != "lure":
                return True  # thought over for these two hours
            self.game.say(f"--- {self.game.state()['time']}: luring what roams at ({x - home[0]:+d},{y - home[1]:+d}), danger {-n:.0f}")
            self.notes.trips.setdefault("lured", []).append([x, y, round(now)])
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))
            self.notes.keep_save()
            try:
                before = self.killed
                if not self.hunt(f"{(x - home[0]) * 24} {(y - home[1]) * 24}", 1):
                    self.notes.tame(x, y, 6 * (self.killed - before))
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
            self.house.home()
            self.body.treat()
            self.pulp(12)
            return True
        return False

    def next_hunt(self, clock):
        """Hunt toward the best place that is not quiet yet."""
        home = [p // 24 for p in self.notes.base_tile()[:2]]
        now = self.sky.hours(self.game.state())
        for _v, name, x, y, dist, risk in self.places.options():
            dx, dy = x - home[0], y - home[1]
            for far in range(2, 1 + min(dist, 4)):  # nearest first
                at = [home[0] + round(dx * far / dist), home[1] + round(dy * far / dist)]
                if any(max(abs(at[0] - cx), abs(at[1] - cy)) < 1 and now - when < 36
                       for cx, cy, when in self.notes.trips.get("cleared", [])):
                    continue
                self.game.say(f"--- {clock}: hunting toward the {name} ({dx:+d},{dy:+d}), risk {risk:.1f}")
                if self.hunt(f"{(at[0] - home[0]) * 24} {(at[1] - home[1]) * 24}", 1):
                    self.notes.trips["cleared"].append([*at, round(now)])
                return True
        self.game.say("nothing left to hunt or to visit")
        return False

    @unguarded
    def yell(self):
        self.game.ask("act chat")
        self.game.messages += self.game.ask("pick 0").get("messages", [])

    @skill("pulp [TILES]")
    @unguarded
    def pulp(self, radius=12, how=""):
        """Smash the corpses around, or they get up again. @p how is added to each walk, as "indoors"."""
        failed = {}
        while True:
            todo = [t for t in self.whole(radius) if failed.get(t[1], 0) < 3]
            if todo and (gas := self.air.clouds(radius)):  # they lie there until it is gone
                x, y = self.game.ask("state")["pos"][:2]
                todo = [t for t in todo if not any(max(abs(t[1][0] - x - a), abs(t[1][1] - y - b)) <= 1 for a, b in gas)]
            if not todo:
                break
            at = min(todo)[1]
            if self.beset():
                break
            self.body.rest(20, 3, False)
            # hurt he stays in, and lay beside a hunter that was about to get up again: what is at arm's length is dealt with
            with self.refuge.leave() if self.at_hand(at) else nullcontext():
                r = self.game.do(f"goto @{at[0]},{at[1]} {how}".strip())
            if r["ok"] and "stopped" not in r and not self.beset():
                first = len(self.game.messages)
                self.game.messages += self.game.ask("act smash").get("messages", [])
                self.work.activity("act pause")
                if any(re.search("acid-filled|no tool heavy enough", m) for m in self.game.messages[first:]):
                    self.dismember()
            failed[at] = failed.get(at, 0) + (1 if r["ok"] or not self.refuge.refused else 3)  # asked again it is refused again
        if failed:  # by another look: eight tiles were once told of as done, and seven of those bodies could still rise
            x, y = self.game.ask("state")["pos"][:2]
            left = {at for _n, at in self.whole(max(max(abs(a - x), abs(b - y)) for a, b in failed))} & set(failed)
            self.game.say(f"pulped the corpses on {len(failed) - len(left)} tiles" + f", on {len(left)} they are still whole" * bool(left))

    def dismember(self):
        """Take apart the bodies underfoot that cannot be smashed, as those full of acid, or as big as a cow: that needs no light either.
        An acidic dog left "still whole" in the den's door got up in the night and stood there in the morning."""
        look = self.game.ask("look 0 corpse of")
        for name in [m[1] for i in look["items"] for n in i["names"]
                     for m in re.finditer(r"(?<!pulped )corpse of an? ([^,(>]+?) *(?=[,(>]|$)", n)]:
            r = self.game.ask("act butcher")
            if "Dismember" not in str(r.get("menu", "")):  # more than one body lies here
                r = self.game.ask(f"pick {name}")
            if "Dismember" not in str(r.get("menu", "")) or not self.work.activity("pick Dismember corpse"):
                self.game.close()
                return

    def at_hand(self, at, steps=2):
        """Whether @p at is no more than so many steps off, and not merely behind the wall."""
        s = self.game.state()
        return self.house.spread(self.house.with_openings(s), [(0, 0)]).get((at[0] - s["pos"][0], at[1] - s["pos"][1]), 99) <= steps

    def whole(self, radius):
        """The tiles around with corpses that can get up again: [(distance, (x, y))]."""
        look = self.game.do(f"look {radius} corpse of")
        cx, cy, _z = look["center"]
        return [(max(abs(i["dx"]), abs(i["dy"])), (cx + i["dx"], cy + i["dy"])) for i in look["items"]
                if any(re.search("zombie|skelet|zombear|amalgam", n) and "pulped" not in n for n in i["names"])]

    QUIET, SALLY = 6, 40  # looks with nobody there before the door is shut again, and looks at most
    SHUTS = 5  # tries to shut it

    @skill("await_door")
    def await_door(self):
        """Weapon in hand and eyes on the door of the den while something beats at it, until that ends or it comes through."""
        s = self.game.state()
        if not self.guns.at_hand():
            self.guns.arm()
        if (guns := self.guns.at_hand()) and self.guns.plain(guns[0][1]) not in self.guns.plain(s["wielding"]):
            self.gear.wield(guns[0][1])
        den, quiet = self.notes.den_tile(), 0
        with self.refuge.leave(), self.guard.off_duty():
            if door := self.house.den_door(s):  # a shot from two steps off hits more than one at arm's length
                back = tuple(den[i] + (den[i] > door[i]) - (den[i] < door[i]) for i in (0, 1))
                if max(abs(door[i] - s["pos"][i]) for i in (0, 1)) < 2:
                    self.walking.steps_to(s, back, 2)
            for _ in range(self.SALLY):
                s = self.game.state()
                if self.foes.hostiles(s, 12):
                    self.fight(12)
                    quiet = 0
                elif quiet >= self.QUIET:
                    self.game.say("stood ready behind the door: the blows have ended")
                    return
                else:
                    quiet = 0 if self.foes.hammered(s, .25)[0] else quiet + 1
                    self.game.ask("act pause 5")

    @skill("answer_door")
    def answer_door(self):
        """Open the door of the den to whoever hammers at it, from the tile behind it, where one at a time can come: and shut it
        again when nobody more comes, when he is hurt, or when the last magazine is in the gun."""
        s = self.game.state()
        if not (door := self.house.den_door(s)):
            self.game.say("there is no single door to the den to answer")
            return
        den = self.notes.den_tile()
        inside = min(((door[0] + x, door[1] + y) for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1))), key=lambda t: abs(t[0] - den[0]) + abs(t[1] - den[1]))
        self.guns.arm()
        self.guns.fill()
        if (guns := self.guns.at_hand()) and self.guns.plain(guns[0][1]) not in self.guns.plain(self.game.state()["wielding"]):
            self.gear.wield(guns[0][1])
        if self.guns.spent() and not ((steel := self.gear.steel()) and self.gear.wield(steel)):
            self.game.say("does not open the door: the last rounds are in the gun")
            return
        before, over = self.killed, "nobody more came"
        with self.refuge.leave(), self.guard.off_duty():  # he looks after them himself here, and the door is shut whatever comes
            try:
                if tuple(s["pos"][:2]) != inside and not self.walking.steps_to(s, inside, 5):
                    return
                if not self.house.ajar(self.game.state(), door):
                    self.game.ask("act " + self.STEPS[door[0] - inside[0], door[1] - inside[1]])
                quiet = 0
                for _ in range(self.SALLY):
                    s = self.game.state()
                    if why := self.refuge.plight(s) or "hurt" * (self.body.worst_hp(s) < 3) or "the last rounds are in the gun" * self.guns.spent():
                        over = why
                        break
                    if self.foes.hostiles(s, 12):
                        self.fight(12)
                        quiet = 0
                    elif quiet >= self.QUIET:
                        self.pulp(6, "indoors")
                        break
                    else:
                        self.game.ask("act pause 5")
                        quiet += 1
            except Interrupted as why:
                over = str(why)
            self.game.say(f"answered the door, {self.killed - before} of them fell; shuts it again: {over}")
            self.shut_behind(inside, door)
        self.house.to_den()

    def shut_behind(self, inside, door):
        """Back to that tile and the door shut, from the inside only: who stands in the doorway is fought out of it first."""
        why = "did not get back inside"
        for _ in range(self.SHUTS):
            s = self.game.state()
            if s["pos"][:2] != list(inside):
                self.walking.steps_to(s, inside, 15)
                s = self.game.state()
            if s["pos"][:2] == list(inside) and not (why := self.house.shut(door[0], door[1], "open")):
                return
            if self.foes.hostiles(s, 2):
                try:
                    self.fight(2)
                except Interrupted:
                    pass  # the door comes first
        self.game.say(f"the door of the den is not shut: {why}")

    def beset(self):
        """Whether the corpses have to wait. He smashed on at one of them while a soldier walked up to him."""
        s = self.game.state()
        near = self.foes.hostiles(s, self.guard.NEAR) or self.foes.quick(s)
        if near:
            self.game.say(f"leaves the corpses: {near[0]['name']} {near[0]['dist']} tiles away")
        return bool(near)

    def lay_to_rest(self, pos):
        """Before he lies down there: no body stays whole in the room or behind the next door. One got up beside him
        while he rested, badly hurt, behind a door that he had shut on the two of them."""
        if self.burying or self.foes.hostiles(self.game.state(), 8):
            return
        self.burying = True  # pulping takes breath, and a rest leads to the den
        try:
            self.pulp(self.BESIDE, "indoors")
            s = self.game.state()
            if s["pos"] != pos and s["pos"][2] == pos[2] and not self.foes.hostiles(s, 8):
                self.walking.steps_to(s, pos, 20)
        finally:
            self.burying = False

    def obituary(self):
        """Mark where he died as a place to keep away from, with what stood there."""
        s = self.game.last
        if not s:
            return
        x, y = (p // 24 for p in s["pos"][:2])
        foes = self.foes.hostiles(s, 12)
        # by night only the nearest of them were in sight
        self.notes.trips["hazards"].append([x, y, max(25, round(2 * self.foes.danger(foes), 1)), round(self.sky.hours(s), 2), "died here"])
        self.game.say(f"at map tile {x},{y}: {self.foes.describe(s, foes)}")

    @skill("hunt DX DY")
    def hunt_skill(self, dx, dy):
        """Draw what roams there, in steps from the store, to the doorway and fight it there."""
        self.hunt(f"{dx} {dy}")

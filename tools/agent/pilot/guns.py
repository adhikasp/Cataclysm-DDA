"""Firearms, sprays and stun guns."""
import json
import re

from .part import Part, Stop
from .tables import among


class Guns(Part):
    """Firearms, sprays and stun guns."""

    AFAR = re.compile("boomer|bloated|gas|acid|spitter|corrosive|shocker|necro|hulk|brute|grabber|grappler|smoker|feral|soldier|turret", re.I)
    QUIET = re.compile(r"bow\b", re.I)
    LONG = re.compile(r"\b(carbine|rifle|shotgun|submachine gun|SMG)\b(?! (magazine|scope|bipod|stock))", re.I)
    SHORT = re.compile(r"\b(pistol|handgun|revolver|glock|desert eagle)\b", re.I)
    LAST = 10  # rounds: about what one more of them at the door costs
    TOY = re.compile("toy|airsoft|BB gun|nail gun|paint|broken|holster$", re.I)
    JAM = re.compile(r"Your .*?(?:malfunctions|misfires)", re.I)
    SLING = "two point sling"
    AIMED = {"Current": "FIRE", "Regular": "AIMED_SHOT", "Careful": "CAREFUL_SHOT", "Precise": "PRECISE_SHOT"}

    def start(self):
        self.shots = 0
        self.drained = False  # the stun gun, found out in a fight
        self.fires = {}  # name: whether the game describes it as a gun

    def charged(self, tool):
        """Whether a battery with something in it is in the tool: without one the game names no charges at all."""
        told = str(self.game.ask(f"info {tool}").get("info", ""))
        return not told or bool(re.search(r"Charges: ([2-9]|\d\d)", told))

    def shoots(self, name):
        """Whether that is a gun: a lighter and a can of tear gas have "rounds" as well, and the lighter's 64 once were the
        fullest gun he had, the one to take in hand at the door."""
        name = self.plain(name)
        if name not in self.fires:
            told = str(self.game.ask(f"info {name}").get("info", ""))
            if not told:
                return True  # the game tells nothing: what it listed with rounds is believed
            self.fires[name] = "Skill used: " in told
        return self.fires[name]

    def at_hand(self):
        """The guns at hand with rounds in them: [(rounds, name)], the one in hand first, then the fullest."""
        text = "\n".join(self.game.ask("inv rounds").get("inventory", []))
        found = [(text[max(0, m.start() - 1):m.start(1)].strip().endswith("wielding"), int(m[2]), self.plain(m[1].strip()))
                 for m in re.finditer(r"(?:^ *wielding|^|[>,:]) *([^>,:\[\]\n]+?) \[(\d+)/\d+ rounds\](?!: \d+ x (?:\w+ )?batter)", text, re.M)]  # a watch has "rounds" too
        for m in re.finditer(r"^ *(wielding)? *([^>,:\[\]\n]*\b(cross)?bow)\b[^\[\n]*\[\d+ rounds\]", text, re.M):  # strung for each shot, from the quiver
            arrows = re.findall(rf"(\d+) x [^,>\n]*{'bolt' if m[3] else 'arrow'}", text)
            found.append((bool(m[1]), sum(int(n) for n in arrows), self.plain(m[2].strip())))
        return [(n, name) for _, n, name in sorted(found, reverse=True) if n and not re.search("magazine|speedloader|belt|clip", name) and not among(self.gear.NEVER, name) and self.shoots(name)]

    def arm(self):
        """Before a trip: the best gun from the store that has rounds, one for the shoulder and one for the pocket, loaded,
        with every magazine and all the rounds that fit."""
        for kind in (self.LONG, self.SHORT):
            things = {name for item in self.game.ask("look 1").get("items", []) for name in item["names"]}
            ready = {name for _n, name in self.at_hand() if kind.search(name)}
            stored = {self.foes.short(part) for name in things for part in name.split(" > ") if kind.search(part) and not self.TOY.search(name) and not among(self.gear.NEVER, part)}
            for gun in sorted(ready) or sorted(stored):
                fits = sorted((n for n in self.feeds(gun) if any(n.lower() in name.lower() for name in things)), key=lambda n: "magazine" not in n)
                if gun not in ready and not (fits and self.game.ask(f"take {gun}").get("ok")) and \
                        not (kind is self.LONG and self.gear.wield(gun)):  # without a sling it fits no bag: then into his hands
                    continue
                for n in fits:
                    self.game.ask(f"take {n}")
                self.fill()
                # With no fuller magazine at hand it keeps its own: the game took seven rounds out for the empty one (Aug 7)
                has = next((n for n, name in self.at_hand() if name == gun), 0)
                loaded = has and "magazine" in str(self.feeds(gun)) and self.fuller(gun) <= has or self.reload(gun) or any(self.plain(name) == gun for _n, name in self.at_hand())
                if fits or not loaded:
                    self.game.say(f"{'armed with' if loaded else 'could not load'} the {gun}: {', '.join(fits)}")
                if loaded:
                    if kind is self.LONG and self.sling(gun):
                        self.gear.arm()
                    break
                self.gear.arm()  # an empty one is no weapon to hold

    def sling(self, gun):
        """The long gun in his hands goes over the shoulder: no bag holds it, and with it in hand the spear stayed at home. One
        without a strap gets a sling, tied from three patches of cloth. @return whether it hangs there and his hands are free."""
        name = re.sub(r"\+\d+$", "", self.plain(gun))  # the strap itself makes it one better: a +1 is a +2 then

        def held():
            return self.plain(self.game.ask("state").get("wielding", "")).startswith(name)

        def hung():
            return not held() and self.gear.has_on(name)
        if not held() or not self.gear.for_blows(near=True):  # with nothing else to fight with it stays where it is
            return False
        self.game.ask(f"wear {name}")
        self.game.close()
        if hung():
            return True
        refused = self.notes.trips.setdefault("takes_no_sling", [])
        if name in refused:
            return False
        if not self.gear.carried(self.SLING):
            try:
                self.crafts.make(self.SLING)
            except Stop as e:  # no cloth or no light today: another time
                self.game.say(f"no sling for the {gun}: {e}")
                return False
            if not held() and not self.gear.wield(gun):
                return False
            self.game.ask(f"take {self.SLING}")
        r = self.game.ask(f"use {self.SLING}")
        # By its name: the list opens on the pistol, that takes none, and the rifle counted as one without a place for it. It was
        # dropped for the hatchet in the next fight and stayed behind (Aug 7).
        asked = r.get("category") == "INVENTORY"
        found = asked and name in str(r.get("highlighted")) or asked and name in str(self.game.filtered(name).get("highlighted"))
        if found:
            self.game.ask("act CONFIRM")
            self.game.ask("act CONFIRM")  # the figures with and without it
        self.game.close()
        self.game.ask(f"wear {name}")
        self.game.close()
        if not hung():
            if found:  # only what was really tried
                refused.append(name)
            return False
        self.game.say(f"the {gun} hangs on a sling now, and his hands are free")
        return True

    def fill(self):
        """Every magazine at hand full: changing one is quick in a fight, pressing rounds into one is not. Not only before a
        trip: with 45 loose rounds in the pack he stood in the next fight with two in the spare one."""
        for name in dict.fromkeys(n for _rounds, gun in self.at_hand() if self.loose_rounds(gun) for n in self.feeds(gun) if "magazine" in n):  # by its name: "magazine" alone finds one without rounds first
            for _ in range(6):
                held = self.game.state()["wielding"]
                more = self.reload(name)
                now = self.game.state()["wielding"]
                if now != held and name in now:  # one in a bag on the floor: the game takes the whole bag in hand for it
                    bag = self.plain(now.split(" > ")[0])
                    self.game.say(f"the {bag} came into the hands with the magazine, in place of: {held}")
                    if " > " in now:
                        self.gear.put_on(bag)
                    if held != "nothing":
                        self.gear.wield(self.plain(held.split(" > ")[0]))
                if not more:
                    break

    def loose_rounds(self, gun):
        """Whether rounds for that gun lie at hand outside of any magazine. Without them the game only took the magazine in hand
        and laid the spear down for it, six times over and every hour of the night."""
        text = "\n".join([*self.game.ask("inv").get("inventory", []),
                          *(name for item in self.game.ask("look 1").get("items", []) for name in item["names"])])
        text = re.sub(r"\([^()]*\)", "", text)  # what is in a magazine
        return any(re.search(rf"(?:^|[>,:]) *(?:\d+ x )?{re.escape(n)}(?! *\w)", text, re.M) for n in self.feeds(gun) if "magazine" not in n)

    def armoury(self):
        """What belongs to the guns that can shoot: an empty one is dead weight until rounds for it are found."""
        text = "\n".join(self.game.ask("inv").get("inventory", []))
        mine = [name for _n, name in self.at_hand()]
        return sorted(set(mine) | {n for gun in mine for n in self.feeds(gun) if n in text} |
                      (set(re.findall(r"\d+ x ([^,>:\[\]\n]*\b(?:arrow|bolt))\b", text)) if self.QUIET.search(text) else set()))  # they stay in the quiver

    def feeds(self, gun):
        """The rounds and magazines that go into that gun, as its description lists them."""
        known = self.notes.trips.setdefault("feeds", {})
        if gun not in known:
            told = str(self.game.ask(f"info {gun}").get("info", ""))
            lists = re.findall(r"^\W*(?:Variants|Types): (.*)", told, re.M)
            if not lists:
                return []
            known[gun] = sorted({re.sub(r"^and |\(\d+\)$", "", n) for names in lists for n in names.split(", ")} - {"reloaded", "black powder"})
        return known[gun]

    def worth_a_bullet(self, s, foes, odds, guns, keeps=""):
        """What speaks for and against a shot: rounds are few and a bang is heard by the whole street; some must never come close."""
        rounds, hp = sum(n for n, _ in guns), self.body.worst_hp(s)
        quiet = bool(guns and self.QUIET.search(guns[0][1]))
        said = [f"Shoot or strike? {rounds} arrows are in the quiver, for {len(foes)} of them; a shot is quiet, most arrows can be picked up again, "
                "and every shot teaches; weak bows take many hits." if quiet else
                f"Shoot or strike? {rounds} rounds are loaded, for {len(foes)} of them; one of the dead takes two to five hits, and rounds are hard to find."]
        never = sorted({c["name"] for c in foes if self.AFAR.search(c["name"])})
        if never:
            said.append(f"The {' and '.join(never)} does its worst up close or from afar: a good one to shoot before it gets there.")
        elif keeps:
            said.append(f"The gun stays in his hands: {keeps}. As a club it does little, so a near one is shot.")
        elif not quiet and odds <= .5 and hp >= 3 and self.body.bars(s["stamina"]) >= 2.5:
            said.append("They are weak against him: blows are enough, and the rounds are saved for what is strong.")
        elif odds > 1:
            said.append("They are stronger than he is with blows: this is what the rounds are kept for, unless he can simply get away.")
        if quiet:
            return " " + " ".join(said)
        at, now = [p // 24 for p in s["pos"][:2]], self.sky.hours(s)
        near = [h for h in self.notes.trips["hazards"] if max(abs(h[0] - at[0]), abs(h[1] - at[1])) <= 3 and now - h[3] < 24 * 10 and h[4] != "died here"]
        if near:
            said.append("Within earshot of a shot were seen lately: " + ", ".join(
                f"{h[4]} {24 * max(abs(h[0] - at[0]), abs(h[1] - at[1]))} m off" for h in sorted(near, key=lambda h: -h[2])[:4]) + "; the bang may bring them.")
        else:
            said.append("Nothing else dangerous was seen lately within earshot.")
        if not self.walking.away(s):
            said.append("This is his own house: a shot calls the neighbourhood to his door.")
        return " " + " ".join(said)

    def aims(self):
        """What the aiming window says: {mode: (moves it takes, per cent to hit, its own words)}. Looking costs no time.
        Empty when nothing can be shot at from here."""
        r = self.game.ask("act fire")
        if r.get("category") != "TARGET":
            if r.get("category") not in ("DEFAULTMODE", None):
                self.game.ask("act QUIT")
            return {}, ""
        text = self.at_nearest()[0]
        self.game.ask("act QUIT")
        aimed = re.search(r"Target: *([^\n|]+)|-CREATURE-+\n\W*([^\n|]+)", text)
        aimed = (aimed[1] or aimed[2]).strip() if aimed else ""  # the name, and after it what ails it
        aimed = max((c["name"] for c in self.foes.hostiles(self.game.ask("state")) if aimed.startswith(c["name"])), key=len, default=aimed)
        found = {}
        for m in re.finditer(r"\] *(\w+) Aim *\| *Moves to fire: *(\d+)[^\n]*\n((?:(?!\[)[^\n]*\n)+)", text):
            miss = re.search(r"Miss: *(\d+)%", m[3])
            if miss and m[1] in self.AIMED:
                found[m[1]] = (int(m[2]), 100 - int(miss[1]), " ".join(re.findall(r"\w+: *\d+%", m[3])))
        if not found:  # seen, but behind something that stops a bullet: the log has to say so
            self.game.say(f"no line of fire: the aiming window names {(re.search(r'Targets: *([0-9]+)', text) or [0, 'no'])[1]} targets")
        return found, aimed

    SHOT = re.compile(r"^You (shoot|fire|loose)\b|Blam!")

    def shoot(self, mode):
        """One shot, aimed as long as the mode asks. Blows of one in reach spoil the aim again and again: he aimed for
        seventeen seconds at a biter that had hold of him, and the gun fell from his hands with every round still in it.
        So at the first of them he fires with what aim he has."""
        fired = False

        def ask(what):
            nonlocal fired
            r = self.game.ask(what)
            fired = fired or any(self.SHOT.search(m) or self.JAM.search(m) for m in r.get("messages") or [])
            return r

        if ask("act fire").get("category") != "TARGET":
            self.game.ask("act QUIT")
            return False
        self.at_nearest()
        r = ask("act " + self.AIMED[mode])
        for _ in range(8):
            where = r.get("category")
            if where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                r = ask("act YES" if not fired and self.in_reach() else "act IGNORE")
            elif where in ("TARGET", "DEFAULTMODE"):
                break
            else:
                r = ask("act QUIT")
        if not fired and mode != "Current" and self.in_reach() and (r.get("category") == "TARGET" or ask("act fire").get("category") == "TARGET"):
            miss = re.search(r"Miss: *(\d+)%", self.at_nearest()[0])
            if miss and 100 - int(miss[1]) >= self.HELD:
                self.game.say(f"the aim is spoiled by blows: fires at once, {100 - int(miss[1])}% to hit")
                r = ask("act FIRE")
        for _ in range(4):
            if self.game.ask("state").get("category") == "DEFAULTMODE":
                break
            self.game.ask("act QUIT")
        self.shots += fired
        return fired

    def in_reach(self):
        return any(c["dist"] <= 1 for c in self.foes.hostiles(self.game.ask("state")))

    # Per cent to hit that is worth a shot; the later rounds of a burst stray, and a last chance is taken with less.
    SURE, BURST, NO_BETTER, HELD = 60, 75, 40, 25

    def window(self):
        """The aiming window in words, and how far off the one aimed at is."""
        r = self.game.ask("screen")
        lines = [line for w in r.get("windows", []) for line in w["lines"]]
        drawn = [line.rstrip() for line in r.get("text", [])]  # since the merge the window is drawn into the whole screen, frame and all
        top = next((i for i, line in enumerate(drawn) if "-< Firing " in line), None)
        if top is not None:
            left = drawn[top].rindex("+", 0, drawn[top].index("-< Firing ")) + 1
            lines += [line[left:].strip("| ") for line in drawn[top + 1:]]
        text = "\n".join(lines) + "\n"
        at = re.search(r"Range: *(\d+)", text)
        return text, int(at[1]) if at else None

    def at_nearest(self):
        """Aims at the nearest of them: the window opens on whomever it likes."""
        nearest = min((c["dist"] for c in self.foes.hostiles(self.game.ask("state"))), default=None)
        text, far = self.window()
        several = re.search(r"Targets: *(\d+)", text)
        for _ in range(int(several[1]) - 1 if several else 0):
            if nearest is None or far is None or far <= nearest:
                break
            self.game.ask("act NEXT_TARGET")
            text, far = self.window()
        return text, far

    def firing_mode(self, burst, text):
        """A burst for what is strong, single shots else; one that the gun does not have changes nothing."""
        now = re.search(r"Firing mode: *(\S+)", text)
        if not now or (now[1] != "semi-auto") == burst:
            return
        r = self.game.ask("act SWITCH_MODE")
        rows = [str(row) for row in r.get("text") or []]
        want = r"(?<!-)\b(?:auto|burst|\d+ rd)" if burst else r"semi-auto"
        row = next((m[1] for line in rows for m in [re.search(rf"(\d+)\W+{want}", line)] if m), None)
        if r.get("category") == "UILIST":
            self.game.ask(f"pick {row}" if row else "act QUIT")

    def hold(self, burst, pace=1):
        """Keeps the sights on the nearest while it comes, and fires once as soon as the chance to hit is good: that chance
        knows the hand's skill, the weapon, its sights and the distance, so a practised one fires from far off and a beginner
        when it is almost beside him. Wasted rounds only call more of them. Answers whether a shot was fired."""
        last = max(2, round(2 * pace))  # metres: a quick one is there before the next look down the sights
        if self.game.ask("act fire").get("category") != "TARGET":
            self.game.ask("act QUIT")
            return False
        text, _far = self.at_nearest()
        self.firing_mode(burst, text)
        fired = False
        for _ in range(30):
            text, far = self.window()
            miss = re.search(r"Miss: *(\d+)%", text)
            if "gnore this" in text:
                self.game.ask("act IGNORE")
                continue
            if far is None or not miss:  # it went out of sight, or something else came up
                break
            if 100 - int(miss[1]) >= (self.NO_BETTER if far <= last else self.BURST if burst else self.SURE):
                self.game.ask("act FIRE")
                self.shots += 1
                fired = True
                break
            self.game.ask("act AIM")
        for _ in range(3):
            if self.game.ask("state").get("category") == "DEFAULTMODE":
                break
            self.game.ask("act QUIT")
        return fired

    def unjam(self, name):
        """With nobody near: pull the trigger until the round that is stuck comes out. Answers whether it did."""
        for _ in range(30):
            r = self.game.ask("act fire")
            if r.get("category") == "TARGET":
                self.game.ask("act QUIT")
                self.game.say(f"the {name} shoots again")
                return True
            if r.get("category") != "DEFAULTMODE" or not r.get("messages") or self.foes.hostiles(self.game.state(), 25):
                break
        self.game.close()
        return False

    @staticmethod
    def plain(name):
        """The name without the marks for wear, which a fight changes."""
        return re.sub(r"^(?:[|\\/.+]+\s)+", "", name)  # the game puts a hard space there

    def best_shot(self, aims, foes, options):
        """The surest aim there is time for before the first of them arrives. With time for none that is likely to hit it is the
        quickest that is: six rounds went at a dog three metres off at one chance in ten each, and it bit all the same."""
        time = 100 * (foes[0]["dist"] - 1) / max(.1, self.foes.pace(foes[0]))
        offered = [m for m in aims if f"shoot_{m.lower()}" in options]
        ready = [m for m in offered if aims[m][0] <= time or len(aims) == 1]
        if max((aims[m][1] for m in ready), default=0) < self.NO_BETTER:
            likely = [m for m in offered if aims[m][1] >= self.NO_BETTER]
            ready = [min(likely, key=lambda m: aims[m][0])] if likely else ready or [min(offered, key=lambda m: aims[m][0])]
        return "shoot_" + max(ready, key=lambda m: (aims[m][1], -aims[m][0])).lower()

    def spray(self, foe):
        r = self.game.ask("use tear gas sprayer")
        if not r["ok"] or not any("Spray where" in line for w in r.get("windows", []) for line in w["lines"]):
            return False
        return self.game.do("act " + self.combat.STEPS[foe["dx"], foe["dy"]])["ok"]

    def zap(self, foe):
        r = self.game.ask("use stun gun")
        if r.get("category") == "UILIST":  # which one of them
            r = self.game.ask("pick 1")
        if r.get("ok") and "irection" in json.dumps(r):
            r = self.game.do("act " + self.combat.STEPS[foe["dx"], foe["dy"]])
            if "nothing happens" not in str(r.get("messages")):
                return r["ok"]
        elif r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
            self.game.ask("act QUIT")
        # The empty one costs no time, so it was tried twenty times over while two of them held him
        self.drained = self.drained or bool(re.search(r"\b0 charges|nothing happens", str(r.get("messages"))))
        return False

    def reload(self, name, least=0, better=False):
        """Load it, with the fullest magazine or battery at hand, else with the first that fits; answers whether that worked.
        With nothing that holds at least that much, or with @p better more than what is in it, it stays as it is."""
        r = self.game.ask("reload " + name)
        if not r.get("ok"):
            return False
        if r.get("category") == "UILIST" or "Choose ammo" in str(r.get("text", r)):
            if better and (inside := re.search(r"Reload .*?\((\d+)/\d+", str(r.get("text")))):
                least = max(least, int(inside[1]) + 1)
            if self.fullest(r) < least:
                self.game.close()
                return False
            return self.work.activity("act CONFIRM")
        if r.get("category") == "POPUP_WAIT":  # "You have nothing to reload"
            self.game.dismiss()
            return False
        return r.get("category") == "DEFAULTMODE"

    def fuller(self, gun):
        """The rounds in the fullest magazine for that gun at hand, its own too."""
        text = "\n".join(self.game.ask("inv").get("inventory", []))
        return max((int(n) for fit in self.feeds(gun) if "magazine" in fit for n in re.findall(re.escape(fit) + r" \[(\d+)/", text)), default=0)

    def spare(self, wielding):
        """The long or short gun in hand and a fuller magazine for it: (its name, rounds in it, rounds in that magazine), or None."""
        held = next((m for line in self.game.ask("inv").get("inventory", []) if (m := re.match(r"\W*wielding (.+?) \[(\d+)/\d+ rounds\]", line))), None)
        if not held or not (self.LONG.search(wielding) or self.SHORT.search(wielding)):
            return None
        name = self.plain(held[1].strip())
        most = self.fuller(name)
        return (name, int(held[2]), most) if most > int(held[2]) else None

    def spent(self):
        """Whether the last rounds are in the gun in hand, with no fuller magazine for it. Five more came while he smashed
        bodies outside with four rounds left, and every gun he had was empty before the third of them fell."""
        held = next((m for line in self.game.ask("inv").get("inventory", []) if (m := re.match(r"\W*wielding (.+?) \[(\d+)/\d+ rounds\]", line))), None)
        return bool(held) and bool(self.LONG.search(held[1]) or self.SHORT.search(held[1])) and int(held[2]) <= self.LAST and not self.spare(held[1])

    def change(self, name):
        """The fullest magazine into the gun while they are there. Blows interrupt it, and half a change is time lost for nothing:
        it is carried through. @return whether there is more in it than before."""
        before = self.spare(name)
        r = self.game.ask("reload " + name)
        if r.get("category") == "UILIST" or "Choose ammo" in str(r.get("text", r)):
            self.fullest(r)
            r = self.game.ask("act CONFIRM")
        for _ in range(12):
            self.game.messages += r.get("messages", [])
            if r.get("category", "DEFAULTMODE") == "DEFAULTMODE":
                break
            r = self.game.ask("act NO") if r["category"] == "CANCEL_ACTIVITY_OR_IGNORE_QUERY" else self.game.close() or self.game.ask("state")
        after = next((n for n, gun in self.at_hand() if gun == self.plain(name)), 0)
        return after > (before[1] if before else 0)

    def fullest(self, r):
        """Moves the mark to the fullest magazine or battery on the list, or to the biggest pile of loose rounds if there is none.
        @return how much that holds."""
        rows = [str(row) for row in r.get("text") or [] if "Reload " not in str(row)]
        for mark in (r"\((\d+)/\d+", r"\((\d+)\)"):
            most = max((int(n) for row in rows for n in re.findall(mark, row)), default=0)
            if most:
                break
        for _ in range(len(rows) if most else 0):
            if str(most) in re.findall(mark, str(r.get("highlighted"))):
                break
            r = self.game.ask("act UP")
        return most

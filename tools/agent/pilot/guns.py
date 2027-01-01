"""Firearms, sprays and stun guns."""
import json
import re

from .part import Part


class Guns(Part):
    """Firearms, sprays and stun guns."""

    AFAR = re.compile("boomer|bloated|gas|acid|spitter|corrosive|shocker|necro|hulk|brute|grabber|grappler|smoker|feral|soldier|turret", re.I)
    QUIET = re.compile(r"bow\b", re.I)
    AIMED = {"Current": "FIRE", "Regular": "AIMED_SHOT", "Careful": "CAREFUL_SHOT", "Precise": "PRECISE_SHOT"}

    def start(self):
        self.shots = 0

    def at_hand(self):
        """The guns at hand with rounds in them: [(rounds, name)], the one in hand first, then the fullest."""
        text = "\n".join(self.game.ask("inv rounds").get("inventory", []))
        found = [(text[max(0, m.start() - 1):m.start(1)].strip().endswith("wielding"), int(m[2]), self.plain(m[1].strip()))
                 for m in re.finditer(r"(?:^ *wielding|^|[>,:]) *([^>,:\[\]\n]+?) \[(\d+)/\d+ rounds\](?!: \d+ x (?:\w+ )?batter)", text, re.M)]  # a watch has "rounds" too
        for m in re.finditer(r"^ *(wielding)? *([^>,:\[\]\n]*\b(cross)?bow)\b[^\[\n]*\[\d+ rounds\]", text, re.M):  # strung for each shot, from the quiver
            arrows = re.findall(rf"(\d+) x [^,>\n]*{'bolt' if m[3] else 'arrow'}", text)
            found.append((bool(m[1]), sum(int(n) for n in arrows), self.plain(m[2].strip())))
        return [(n, name) for _, n, name in sorted(found, reverse=True) if n and not re.search("magazine|speedloader|belt", name)]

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

    def worth_a_bullet(self, s, foes, odds, guns):
        """What speaks for and against a shot: rounds are few and a bang is heard by the whole street; some must never come close."""
        rounds, hp = sum(n for n, _ in guns), self.body.worst_hp(s)
        quiet = bool(guns and self.QUIET.search(guns[0][1]))
        said = [f"Shoot or strike? {rounds} arrows are in the quiver, for {len(foes)} of them; a shot is quiet, most arrows can be picked up again, "
                "and every shot teaches; weak bows take many hits." if quiet else
                f"Shoot or strike? {rounds} rounds are loaded, for {len(foes)} of them; one of the dead takes two to five hits, and rounds are hard to find."]
        never = sorted({c["name"] for c in foes if self.AFAR.search(c["name"])})
        if never:
            said.append(f"The {' and '.join(never)} does its worst up close or from afar: a good one to shoot before it gets there.")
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
        text = "\n".join(line for w in self.game.ask("screen").get("windows", []) for line in w["lines"])
        self.game.ask("act QUIT")
        target = re.search(r"Target: *([^\n|]+)", text)
        found = {}
        for m in re.finditer(r"\] *(\w+) Aim *\| *Moves to fire: *(\d+)[^\n]*\n((?:(?!\[)[^\n]*\n)+)", text):
            miss = re.search(r"Miss: *(\d+)%", m[3])
            if miss and m[1] in self.AIMED:
                found[m[1]] = (int(m[2]), 100 - int(miss[1]), " ".join(re.findall(r"\w+: *\d+%", m[3])))
        return found, target[1].strip() if target else ""

    def shoot(self, mode):
        """One shot, aimed as long as the mode asks; broken off when something comes close."""
        r = self.game.ask("act fire")
        if r.get("category") != "TARGET":
            self.game.ask("act QUIT")
            return False
        r = self.game.ask("act " + self.AIMED[mode])
        for _ in range(8):
            where = r.get("category")
            if where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                r = self.game.ask("act IGNORE")
            elif where == "TARGET":  # shot, and the window is back for the next one
                self.game.ask("act QUIT")
                break
            elif where == "DEFAULTMODE":
                break
            else:
                r = self.game.ask("act QUIT")
        self.shots += 1
        return True

    @staticmethod
    def plain(name):
        """The name without the marks for wear, which a fight changes."""
        return re.sub(r"^(?:[|\\/.+]+\s)+", "", name)  # the game puts a hard space there

    def best_shot(self, aims, foes, options):
        """The surest aim there is time for before the first of them arrives."""
        time = 100 * (foes[0]["dist"] - 1) / max(.1, self.foes.pace(foes[0]))
        ready = [m for m in aims if f"shoot_{m.lower()}" in options and (aims[m][0] <= time or len(aims) == 1)]
        ready = ready or [min((m for m in aims if f"shoot_{m.lower()}" in options), key=lambda m: aims[m][0])]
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
        if not r.get("ok") or "irection" not in json.dumps(r):
            self.game.ask("act QUIT")
            return False
        return self.game.do("act " + self.combat.STEPS[foe["dx"], foe["dy"]])["ok"]

    def reload(self, name):
        """Load it with the first that fits; answers whether that worked."""
        r = self.game.ask("reload " + name)
        if not r.get("ok"):
            return False
        if r.get("category") == "UILIST" or "Choose ammo" in str(r.get("text", r)):
            return self.work.activity("act CONFIRM")
        if r.get("category") == "POPUP_WAIT":  # "You have nothing to reload"
            self.game.dismiss()
            return False
        return r.get("category") == "DEFAULTMODE"

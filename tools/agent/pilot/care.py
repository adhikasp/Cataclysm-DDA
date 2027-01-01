"""Clean, fed, rested and in good spirits."""
import re

from .part import Part


class Care(Part):
    """Clean, fed, rested and in good spirits."""

    WASHER = "washing kit"

    def wash(self):
        """What is worn and filthy spoils the mood all day, and with it the focus: washed with soap and water, 2 L for each litre."""
        def filthy():
            return [n for n in self.game.ask("gear").get("worn", []) if "(filthy)" in n]

        if not (before := filthy()):
            return
        found = self.game.ask(f"look 20 {self.WASHER}").get("items", [])
        held = self.WASHER in str(self.game.ask(f"inv {self.WASHER}").get("inventory", []))
        if not found and not held and "washer" in self.notes.trips:  # where it was used last, a room further
            if self.work.undisturbed("goto @{},{}".format(*self.notes.trips["washer"]), 2):
                found = self.game.ask(f"look 20 {self.WASHER}").get("items", [])
        if not found and not held:
            if self.WASHER not in self.game.ask(f"recipes {self.WASHER}").get("can_make", {}):
                return
            if not self.house.bright_spot() or not self.crafts.make(self.WASHER):
                return
            found = self.game.ask(f"look 20 {self.WASHER}").get("items", [])
        if not self.house.bright_spot():
            return
        if found and not held:
            look = self.game.ask(f"look 20 {self.WASHER}")
            (x, y), item = look["center"][:2], look["items"][0]
            at, here = (x + item["dx"], y + item["dy"]), self.game.state()["pos"][:2]
            if max(abs(at[0] - here[0]), abs(at[1] - here[1])) > 1:  # too big for a bag
                self.walking.haul(f"@{at[0]},{at[1]}", f"@{here[0]},{here[1]}", self.WASHER)
        self.notes.trips["washer"] = self.game.state()["pos"][:2]
        r = self.game.ask(f"use {self.WASHER}")
        if r.get("category") != "INVENTORY":
            self.game.close()
            return self.game.say(f"cannot wash: {' '.join(r.get('messages', [])) or r.get('error', '')}")
        keep, chosen = 24, []  # a quarter of a litre each: six litres stay for drinking

        def needs():
            text = "\n".join(self.game.ask("screen").get("text", []))
            return [tuple(map(int, m.groups())) if (m := re.search(what + r"\s+(\d+)/\s*(\d+)", text)) else (1, 0)
                    for what in ("Water", "Cleanser")]

        lines = self.game.ask("screen").get("text", [])
        start = next((i for i, line in enumerate(lines) if "Items worn" in line), len(lines))
        for line in lines[start + 1:]:
            if not (m := re.match(r"\W*(\w) - (.*\(filthy\))", line)):
                break
            self.game.ask(f"key {m[1]}")
            (water, there), (soap, bars) = needs()
            if water > there - keep or soap > bars:
                self.game.ask(f"key {m[1]}")
            else:
                chosen.append(m[2])
        if not chosen:
            self.game.close()
            return self.game.say("nothing washed: too little water or soap")
        self.work.activity("act CONFIRM")
        left = filthy()
        self.game.say(f"washed: {len(before) - len(left)} of {len(before)} filthy things worn" + (f", left: {', '.join(left)[:120]}" if left else ""))

    def daily(self, s):
        """Once in six hours at home, before anything goes wrong: clean clothes, and a treat for a low mood."""
        now = self.sky.hours(s)
        if self.walking.away(s) or self.sky.dark(s) or now - self.notes.trips.get("cared", -99) < 6 or self.foes.hostiles(s, 20):
            return
        self.notes.trips["cared"] = now
        self.wash()
        self.notes.at_base()
        if self.game.state().get("morale", 0) < 10:
            found, _today, r = self.kitchen.pantry()
            treats = [(joy, name) for name, kcal, _quench, joy, _soon in found
                      if joy > 0 and kcal < 50 and not re.search(f"{self.body.ALCOHOL}|{self.kitchen.STIMULANT}|{self.kitchen.TOXIC_RAW}", name, re.I)]
            if treats and self.game.choose(re.escape(max(treats)[1]), r, take=False):
                self.work.activity("act CONFIRM", other="no")
                self.game.say(f"a treat for the mood: {max(treats)[1]}")
            self.game.close()
        s = self.game.state()
        why = ", ".join(f"{k} {v:+d}" for k, v in sorted(s.get("morale_reasons", {}).items(), key=lambda a: a[1])[:5])
        self.game.say(f"mood {s.get('morale')} ({why or 'nothing weighs on it'}), focus {s.get('focus')} heading for {s.get('focus_heads_for')}")

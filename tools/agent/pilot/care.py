"""Clean, fed, rested and in good spirits."""
import re

from .part import Part
from .skills import skill
from .tables import PRECIOUS


class Care(Part):
    """Clean, fed, rested and in good spirits."""

    WASHER = "washing kit"
    WEARABLE = re.compile("helmet|vest|plate carrier|armou?r|pack|rucksack|mask", re.I)

    @skill("wash")
    def wash(self):
        """What is worn and filthy spoils the mood all day, and with it the focus: washed with soap and water, 2 L for
        each litre. So is the good armour that came from the dead: unwashed it is not worn."""
        def filthy():
            return [n for n in self.game.ask("gear").get("worn", []) if "(filthy)" in n]

        self.notes.at_base()
        stored = self.soiled_armour()
        if not (before := filthy()) and not stored:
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
        kit = self.game.ask(f"look 20 {self.WASHER}") if found and not held else {}
        if stored:  # the menu lists only what lies within reach: the kit goes to the store, not the store to the kit
            self.notes.at_base()
        if not self.house.bright_spot():
            return
        if kit:
            (x, y), item = kit["center"][:2], kit["items"][0]
            at, here = (x + item["dx"], y + item["dy"]), self.game.state()["pos"][:2]
            if max(abs(at[0] - here[0]), abs(at[1] - here[1])) > 1:  # too big for a bag
                self.walking.haul(f"@{at[0]},{at[1]}", f"@{here[0]},{here[1]}", self.WASHER)
        self.notes.trips["washer"] = self.game.state()["pos"][:2]
        r = self.game.ask(f"use {self.WASHER}")
        if r.get("category") != "INVENTORY":
            self.game.close()
            return self.game.say(f"cannot wash: {' '.join(r.get('messages', [])) or r.get('error', '')}")
        keep, chosen, short_of = 24, [], []  # a quarter of a litre each: six litres stay for drinking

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
        for name in stored:
            self.game.ask("act RESET_FILTER")  # else the next name is typed behind the last
            self.game.ask("act INVENTORY_FILTER")
            self.game.ask("type " + re.sub(r"\+\d+$", "", name))  # the filter knows no "+4"
            self.game.ask("act TEXT.CONFIRM")
            line = next((m for line in self.game.ask("screen").get("text", []) if (m := re.search(r"\| (\w) - (.*\(filthy\))", line))), None)
            if not line:
                continue
            self.game.ask(f"key {line[1]}")
            (water, there), (soap, bars) = needs()
            if water > there - keep or soap > bars:
                self.game.ask(f"key {line[1]}")
                short_of.append(name)
            else:
                chosen.append(line[2].strip())
        if not chosen:
            self.game.close()
            return self.game.say("nothing washed: too little water or soap, or nothing within reach")
        self.work.activity("act CONFIRM")
        left = filthy()
        self.game.say(f"washed: {', '.join(chosen)[:200]}" + (f"; left: {', '.join(left)[:120]}" if left else "")
                      + (f"; waiting for more water: {', '.join(waiting)[:120]}" if (waiting := sorted(set(short_of))) else ""))

    def soiled_armour(self):
        """Names of the good gear in the store that only wants a wash."""
        names = {self.foes.short(name.split(" > ")[0]) for item in self.game.ask("look 1 filthy").get("items", []) for name in item["names"]}
        return sorted(name for name in names if PRECIOUS.search(name) and self.WEARABLE.search(name))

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

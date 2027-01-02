"""Skills and how they grow."""
import re

from .part import Part, Stop
from .skills import skill
from .tables import UNLOCKS, first_match


class Learning(Part):
    """Skills and how they grow."""

    FIRST: list = []  # skills that this character trains before all others
    FOCUSED = 50  # what is learned is this share of what could be, and learning itself wears it down

    @skill("read NAME...")
    def read(self, book):
        """Read a book until there is nothing left to learn from it, or the light or the day is gone."""
        for _ in range(12):
            first = len(self.game.messages)
            done = self.work.activity(f"read {book}", other="no")
            news = [m for m in self.game.messages[first:] if re.search("learn|skill|can't|cannot|dark|too |no longer|finish|needed to", m, re.I)]
            self.game.say(f"{self.game.state()['time']}: {' '.join(news[-3:]) or 'read on'}")
            if self.body.in_need:  # food, water or sleep first
                self.body.needs()
                if "Dead" in self.game.state()["tiredness"]:
                    break
                continue
            if not done or re.search("can't|cannot|dark|no longer|already|needed to", " ".join(news), re.I):
                break

    def shelf(self):
        """The books at hand, by the game's own reading list. @return what each can teach as {name: (skill, up to, time)}, and those read for fun."""
        r = self.game.ask("act read")
        teach, fun, part = {}, [], ""
        for line in (r.get("text") or []) if r.get("category") == "INVENTORY" else []:
            line = re.sub(r"^[|\s]*(\w(?=[ ▶]))?[ ▶]*", "", line).strip()
            if re.match(r"Manuals|Books", line):
                part = line.split()[0]
            elif m := re.match(r"(.+?) \(\d+\)\s+(.+?) to (\d+) \(\d+\)\s+(.*?)[|\s]*$", line):
                teach[m[1]] = m[2], int(m[3]), m[4]
            elif part == "Books" and (m := re.match(r"(.+?) \(\d+\)", line)):
                fun.append(m[1])
        self.game.close()
        return teach, fun

    def carry_up(self, pieces):
        """Take what lies in the store along to where there is light to work by. @return whether he stands there with it."""
        names = ", ".join(dict.fromkeys(pieces))
        home = self.notes.store_tile()
        if names and self.game.state()["pos"] == home:
            self.walking.grab(names, "@{},{}".format(*home))
        try:
            return self.house.bright_spot()
        finally:
            self.walking.let_go()

    def carry_down(self, pieces):
        """What is left of it goes back into the store."""
        names = ", ".join(dict.fromkeys(pieces))
        if names and not self.foes.hostiles(self.game.state(), 20):
            self.walking.grab(names, "@{},{}".format(*self.notes.store_tile()))
        self.notes.at_base()
        self.walking.let_go()

    def lessons(self, s, store):
        """All that would teach something here and now, as (level, what it is, skill, what to do), the weakest skills first.
        @p store is what could be made of what lies in the store: the light to work by may be far from it."""
        skills = s.get("skills", {})
        r = self.game.ask("recipes practice")
        for part in ("practice", "lessons"):
            here = r.setdefault(part, {})
            for name, e in store.get(part, {}).items():
                # an exercise only the companion in the cellar knew is none up here without them
                if "time" in e and "time" not in here.get(name, {}) and (part == "lessons" or name in here):
                    here[name] = e
        found = []
        for name, e in r.get("practice", {}).items():
            level = skills.get(e["skill"], 0)
            if "time" in e and e["difficulty"] <= level < e["up_to"]:
                found.append((level, f"exercise {name}: {e['skill']}, now {level}, leads up to {e['up_to']}, takes {e['time']}"
                              + (f", uses up {e['uses']}" if e.get("uses") else ""), e["skill"], ("make", name, e.get("pieces", []))))
        for name, e in r.get("lessons", {}).items():
            level = skills.get(e["skill"], 0)
            hours = re.search(r"(\d+) hour", e["time"])
            if not hours or int(hours[1]) <= 2:
                found.append((level, f"craft {name}: {e['skill']}, now {level}, leads up to {e['up_to']}, takes {e['time']}, uses up {e['uses']}", e["skill"],
                              ("make", name, e.get("pieces", []))))
        for name, (of, up_to, chapter) in self.shelf()[0].items():
            if (level := skills.get(of, 0)) < up_to:
                found.append((level, f"read {name}: {of}, now {level}, leads up to {up_to}, a chapter takes {chapter}", of, ("read", name, [])))
        return self.choice_of(found)

    def choice_of(self, found):
        """The weakest skills first, and not all ways to get better at the same."""
        few, seen = [], {}
        first = [skill.lower() for skill in self.FIRST]
        for one in sorted(found, key=lambda a: (a[2].lower() not in first, a[0])):  # three ways to get better at a thing are enough to choose from
            seen[one[2]] = seen.get(one[2], 0) + 1
            if seen[one[2]] <= 3:
                few.append(one)
        return few[:16]

    def train(self):
        """Learn something at home while nothing else is to be done and the mind is fresh, or cheer up over a novel while
        it is not. @return whether time went by with it."""
        s = self.game.state()
        if self.walking.away(s) or self.foes.hostiles(s, 20) or self.body.bars(s["stamina"]) < 3 or self.sky.hours(s) < self.notes.trips.get("no_training", -99):
            return False
        went = None if self.sky.dark(s) else self.learn(s)
        if went is None and s["pos"][2] < 0:  # nobody sees a lamp in a cellar, and the evenings are long; behind a window it is seen from far
            self.notes.at_base()
            with self.gear.lamp_at_home():
                went = self.learn(s)
        if went is None and not (self.sky.dark(s) and s["pos"][2] >= 0):
            self.notes.trips["no_training"] = self.sky.hours(s) + 2
            self.game.say("no training: no place with light to work by")
        return bool(went)

    def learn(self, s):
        """Choose a lesson and take it. @return whether time went by with it, None if there is no light to work by."""
        if s.get("focus", 0) < self.FOCUSED:
            return s.get("morale", 0) < 10 and self.novel(s)
        self.notes.at_base()
        store = self.game.ask("recipes practice")
        taught = self.people.taught(self.game.state())
        if self.house.bright_spot():  # first of all: what can be made depends on what lies near
            found = [*taught, *self.lessons(s, store)]
        elif taught:  # words are heard in the dark
            found = taught
        else:
            return None
        now, failed = self.sky.hours(s), self.notes.trips.setdefault("failed_lessons", {})
        few = self.choice_of([one for one in found if failed.get(one[1].split(":")[0], -99) <= now])
        if not few:
            self.notes.trips["no_training"] = self.sky.hours(s) + 6  # skills rust and things come home: not the whole day
            self.game.say("no training: nothing that lies here teaches anything new")
            return False
        options = {f"learn_{i + 1}": what + (f"; {use}" if (use := first_match(UNLOCKS, skill, "")) else "")
                   for i, (_level, what, skill, _do) in enumerate(few)}
        options["rest"] = "only rest: the body needs it more"
        choice = self.mind.judge("train", f"{self.foes.describe(s, [])} The survivor is {s['hunger'] or 'fed'}, {s['thirst'] or 'not thirsty'}, "
                            f"{s['tiredness'] or 'awake'}. Focus {s['focus']} of 100: the more, the more is learned. "
                            f"Skills: {', '.join(f'{k} {v}' for k, v in s.get('skills', {}).items())}. At home behind locked doors, nobody near, an hour to spare."
                            + (f" This survivor wants above all to get better at {', '.join(self.FIRST)}." if self.FIRST else ""),
                            "What should the survivor learn in this quiet hour? What unlocks or saves most comes first; do not use up what is needed.",
                            options, next(iter(options)))
        if choice == "rest":
            self.notes.trips["no_training"] = self.sky.hours(s) + 2
            return False
        _level, what, skill, (how, name, more) = few[int(choice.split("_")[1]) - 1]
        try:
            if how == "taught":
                if not self.people.lesson(name, more):
                    self.game.say(f"{name} gave no lesson in {more}")
            elif how == "make":
                pieces = more
                carried = pieces and not re.search(re.escape(name), str(self.game.ask("recipes practice").get("can_make")))
                try:
                    if carried:
                        self.notes.at_base()
                        if not self.carry_up(pieces):
                            raise Stop(f"no light to work by for {name}")
                    self.crafts.make(name)
                finally:
                    if carried:
                        self.carry_down(pieces)
            else:
                self.work.activity(f"read {name}", other="no")
        except Stop as why:
            self.game.say(f"no training with {name}: {why}")
            failed[what.split(":")[0]] = now + 12  # that one; what was in the way of it need not be in the way of all others for the whole day
            self.notes.trips["no_training"] = now + 1
            return False
        then = self.game.state()
        self.game.say(f"learned by {name}: {skill} {s.get('skills', {}).get(skill, 0)} to {then.get('skills', {}).get(skill, 0)}, "
                 f"focus {s['focus']} to {then.get('focus')}")
        if self.sky.hours(then) > self.sky.hours(s):
            return True
        self.notes.trips["no_training"] = self.sky.hours(s) + 2
        return False

    def novel(self, s):
        """Read for fun: a low mood keeps the mind from being fresh. @return whether time went by with it."""
        if self.sky.hours(s) < self.notes.trips.get("no_novel", -99):
            return False
        fun = self.shelf()[1]
        if fun and self.house.bright_spot():
            self.work.activity(f"read {fun[0]}", other="no")
            then = self.game.state()
            self.game.say(f"read {fun[0]}: mood {s.get('morale')} to {then.get('morale')}")
            if then.get("morale", 0) > s.get("morale", 0):
                return True
        self.notes.trips["no_novel"] = self.sky.hours(s) + 12
        return False

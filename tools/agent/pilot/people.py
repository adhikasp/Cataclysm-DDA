"""Other survivors: meeting, trading, leading, nursing."""
import re

from .part import Part, Stop
from .skills import skill


class People(Part):
    """Other survivors: meeting, trading, leading, nursing."""

    STRANGERS = "judge"  # or what is always done when one is met: talk, leave, retreat

    def strangers(self, s, within=24):
        """People on this floor who neither attack nor follow."""
        return [c for c in s.get("creatures", []) if c.get("person") and not c["follows"] and c["attitude"] != "hostile" and
                c["dist"] <= within and not c.get("dz")]

    def about_us(self, s):
        """What a stranger and a companion would mean now."""
        food, with_us = self.kitchen.food_left(), sum(p["follower"] for p in self.notes.trips["people"].values())
        return (f"{self.foes.describe(s, self.foes.hostiles(s))} Food at home: {food} portions, {food / 3.5:.0f} days for one, {food / 3.5 / (with_us + 2):.0f} "
                f"with one companion more{f'; water {self.water.stock:.0f} L' if self.water.stock else ''}. Companions now: {with_us or 'none, the survivor is lonely'}.")

    def meet(self, s):
        """Somebody who is no enemy is in sight: whether to speak to them. @return whether there was a talk."""
        now = self.sky.hours(s)
        self.welcome(s)
        for c in self.strangers(s):
            known = self.notes.trips["people"][c["name"]]
            if now - known.get("met", -99) < 6 or self.foes.hostiles(s, 12):  # they think it over for six hours themselves
                continue
            known["met"] = now
            if "flee" in c["mood"].lower():  # no word gets through for a day
                known["stands"] = "Was afraid of the survivor and ran."
                self.game.say(f"{c['name']} is afraid and will not talk today")
                continue
            # to lay the weapon down first would not help: they made up their mind when they came into this world
            options = {"talk": "speak to them from here", "leave": "say nothing and carry on with what the survivor was doing"}
            if not self.walking.away(s) or s["pos"][2] == 0:
                options["retreat"] = "keep away from them: go home, or stay behind the locked door there"
            choice = self.STRANGERS if self.STRANGERS in options else self.mind.judge("meet", f"{self.about_us(s)}\n{c['name']}, a stranger, {c['dist']} m away, holds {c['wields'] or 'nothing'}, "
                                f"{c['attitude']}, {c['mood']}, health {self.body.bars(c['health'])} of 5. {known['stands']}".strip(),
                                "Another survivor is in sight. They may become a companion, who helps to fight, carry and work and eats as much "
                                "as the survivor does; they may trade, ask for help, or rob and kill. What to do?", options, "leave")
            self.game.say(f"met {c['name']}, who holds {c['wields'] or 'nothing'}: {choice}")
            if choice == "retreat":
                if self.walking.away(s):
                    raise Stop(f"keeping away from {c['name']}")
                continue
            if choice == "leave":
                continue
            self.speak_to(c["name"])
            return True
        return False

    def address(self, name):
        """Call somebody by name. @return the answer of the game: with DIALOGUE for its category a talk is open."""
        r = self.game.ask("act chat")
        for _ in range(2):  # straight to them if nobody else is near, or "Talk to NAME", or "Talk to" and then a list of names
            if not r.get("menu") or r.get("category") == "DIALOGUE":
                break
            entries = r["menu"]["entries"]
            n = next((i for i, e in enumerate(entries) if name in e), next((i for i, e in enumerate(entries) if "Talk to" in e), None))
            if n is None:
                break
            r = self.game.ask(f"pick {n}")
        return r

    def speak_to(self, name):
        r = self.address(name)
        if r.get("category") == "DIALOGUE":
            self.converse(name)
            return
        for _ in range(3):
            if self.game.ask("state").get("category", "DEFAULTMODE") == "DEFAULTMODE":
                break
            self.game.ask("act QUIT")
        why = " ".join(m for m in r.get("messages", []) if name.split()[0] in m)
        self.notes.trips["people"][name]["stands"] = f"Would not talk last time: {why or 'no answer'}"
        self.game.say(f"{name} does not talk: {why or 'no answer'}")

    def converse(self, name=None):
        """The talk that is open, to its end; every answer is the model's choice."""
        self.game.talking = True
        try:
            talks = self.answers(name)
        finally:
            self.game.talking = False
        s = self.game.state()
        for name, so_far in talks.items():
            if name != "a voice":
                self.after_talk(s, name, so_far)
        self.welcome(s)

    def welcome(self, s):
        """Take note of those who follow since the last look, whoever did the talking."""
        for c in s.get("creatures", []):
            if not c.get("person"):
                continue
            known = self.notes.trips["people"].setdefault(c["name"], {"follower": False, "stands": "", "at": s["pos"]})
            known["seen"] = self.sky.hours(s)
            known["last"] = [s["pos"][0] + c["dx"], s["pos"][1] + c["dy"], s["pos"][2] + c.get("dz", 0)]
            home = self.notes.base_tile()  # a wall between them does not matter there
            if c["dist"] <= 2 * self.BESIDE and not c.get("dz") or home and c.get("follows") and \
                    max(abs(known["last"][i] - home[i]) for i in (0, 1)) <= 15:
                known.pop("lost", None)
                known.pop("sought", None)
            if c.get("follows") and not known["follower"]:
                known["follower"] = True
                self.game.say(f"{c['name']} comes along from now on")
                self.joined(c["name"])
            elif known["follower"] and not c.get("follows"):
                known["follower"] = False
                self.game.say(f"{c['name']} does not follow any more")

    def after_talk(self, s, name, so_far):
        known = self.notes.trips["people"].setdefault(name, {"follower": False, "stands": "", "at": s["pos"]})
        known.update(met=self.sky.hours(s), stands=f"Spoken to before, the end of it: {' / '.join(so_far[-4:])}")

    def answers(self, name):
        """@return what was said, by name: when one is done the next may step up at once."""
        talks, so_far, self.mind.again, refused = {}, [], 1, set()
        for _ in range(30):
            r = self.game.ask("state")
            self.game.messages += r.get("messages", [])
            where = r.get("category", "DEFAULTMODE")
            if where == "DEFAULTMODE":
                break
            if where == "YESNO":
                asked = re.sub(r"\s+", " ", " ".join(re.findall(r"[\w',.!?-]+", self.game.question(r))))
                asked = re.sub(r"^.*'lines' | ?Case Sensitive.*$", "", asked)
                sure = self.mind.judge("talk", f"{self.about_us(r)}\nSo far: {' / '.join(so_far[-8:])}", f"The game asks about the answer just given: {asked}",
                                  {"yes": "go through with it", "no": "rather not"}, "no")
                self.game.ask("act YES" if sure == "yes" else "act NO")
                if sure == "no" and so_far:
                    refused.add(so_far[-1].removeprefix("survivor: "))
                    so_far[-1] += " (thought better of it, not said)"
                continue
            if "talk" not in r:  # a trade, or a list to choose from
                picked, _n = self.mind.handback("talk", f"a window opened while talking to {name}. Read it with `screen`. In a trade `key LETTER RIGHT` marks "
                                           "an item, `key TAB` changes sides, `act CONFIRM` and `act YES` close the deal", {"go": "it is done by hand, carry on"}, rule="close")
                if picked == "close":
                    self.game.ask("act QUIT")
                continue
            t = r["talk"]
            # what speaks out of a portal storm has no name
            if (name := t["with"].split(",")[0].strip() or "a voice") not in talks:
                talks[name], refused = [], set()
            so_far = talks[name]
            so_far.append(f"{name.split()[0]}: {t['said']}")
            answers = {f"answer_{i}": a for i, a in enumerate(t["answers"])
                       if a not in refused or len(refused) >= len(t["answers"])}
            text = (f"{self.about_us(r)}\nTalking with {t['with'].strip() or 'something that is not there'}. {t['looks']} What they think of the survivor: {' '.join(t['opinion'].split())}\n"
                    f"{next((c['mood'] + ', holds ' + (c['wields'] or 'nothing') for c in r.get('creatures', []) if c['name'] == name), '')}. "
                    f"So far: {' / '.join(so_far[-10:])}")
            choice = self.mind.judge("talk", text, "What should the survivor answer? A percentage is the chance that it works. A failed threat or lie "
                                "can turn them into an enemy. Who demands weapons and raised hands is a robber, and attacks if the talk ends "
                                "without that. A companion who agrees comes along, helps and eats.", answers, list(answers)[-1])
            if self.game.ask("state").get("talk") != t:  # played on by hand meanwhile
                continue
            so_far.append(f"survivor: {answers[choice]}")
            self.game.say("  " + " -> ".join(so_far[-2:]))
            self.game.ask(f"pick {choice.split('_')[1]}")
        else:
            self.mind.handback("talk", f"the talk with {name} does not end", {"go": "it is ended by hand, carry on"})
        return talks

    def joined(self, name):
        """Somebody new follows the survivor: nothing is ordered yet, they come along until the next trip is planned."""

    def mates(self, s, within=24):
        """Companions on this floor."""
        return [c for c in s.get("creatures", []) if c.get("person") and c["follows"] and c["dist"] <= within and not c.get("dz")]

    def beset(self, s, foes):
        """The companions who have one of these enemies upon them, by name."""
        return [m["name"] for m in self.mates(s) if any(
            not c.get("dz") and max(abs(c["dx"] - m["dx"]), abs(c["dy"] - m["dy"])) <= 2 for c in foes)]

    def along(self, s):
        """The companions who come along, by name; one on guard stays where they are, and so does one asleep at home."""
        return [c["name"] for c in self.mates(s, 60) if c.get("mood") == "Following" and not c.get("asleep")]

    def party(self, s):
        """The companions who come along from here on. Who fell asleep on the road is woken: asleep they still "follow", and stay."""
        if self.walking.away(s):
            self.wake(s)
            s = self.game.state()
        return self.along(s)

    def wake(self, s):
        """Call the companions awake who come along and sleep within hearing."""
        asleep = [c["name"] for c in self.mates(s, 24) if c.get("mood") == "Following" and c.get("asleep")]
        if asleep and not self.foes.hostiles(s, 20) and self.order("Tell .* to wake up", asleep[0]):
            self.game.say(f"woke {', '.join(asleep)}")

    BESIDE = 4  # so near a companion has caught up
    GO_BACK = 60  # tiles he walks back at once for one who fell behind; farther is a trip of its own

    def wait_for(self, names, times):
        """@return who of them has not caught up after so many times ten seconds; none when an enemy ends the waiting."""
        for _ in range(times):
            s = self.game.state()
            self.welcome(s)
            near = {c["name"]: c["dist"] for c in self.mates(s, 60)}
            late = [n for n in names if near.get(n, 99) > self.BESIDE]
            if not late or self.foes.hostiles(s, 30):
                return []
            self.game.do("act pause 10")
        return late

    def regroup(self, names):
        """A companion who comes along falls behind on a long walk, or stands before a fence: let them catch up, for two minutes
        at most, then walk back to where they were seen last. Who is not there either is noted, and fetched on a trip."""
        names = [n for n in names if "lost" not in self.notes.trips["people"][n]]  # waited for in vain, further back
        late = self.wait_for(names, 12) if names else []
        for name in late:
            s, known = self.game.state(), self.notes.trips["people"][name]
            x, y, z = known.get("last", s["pos"])
            far = max(abs(x - s["pos"][0]), abs(y - s["pos"][1]))
            if z == s["pos"][2] and self.BESIDE < far <= self.GO_BACK:
                self.game.say(f"{name} fell behind: back to where they were seen last")
                self.game.do(f"goto @{x},{y} 2")
                self.wake(self.game.state())
                back = self.wait_for([name], 3)
                self.game.do(f"goto @{s['pos'][0]},{s['pos'][1]}")
                if not back and not self.wait_for([name], 6):
                    continue
            known["lost"] = self.sky.hours(self.game.state())
            self.game.say(f"{name} fell behind and did not catch up")

    def up_the_stairs(self, names):
        """Who was with the survivor in the cellar comes up only once the stairs are free, and not at all after one who is
        gone by then: step aside, and wait for them half a minute."""
        s = self.game.state()
        rx, ry = s["map_radius"]
        free = [(x - rx, y - ry) for y, line in enumerate(s["map"]) for x, ch in enumerate(line)
                if ch == "." and max(abs(x - rx), abs(y - ry)) in (2, 3)]
        if names and any(self.game.do(f"goto {x} {y}")["ok"] for x, y in free[:4]):
            self.wait_for(names, 3)

    def fell_behind(self, r):
        """Long before the end of a walk the game stops it for a companion who drops back: to wait there still helps."""
        for name, x, y, z in re.findall(r"^(.+) falls behind, \d+ m away at @(-?\d+),(-?\d+),(-?\d+)", r.get("stopped", "")):
            if known := self.notes.trips["people"].get(name):
                s = self.game.state()
                self.welcome(s)
                known["last"] = [int(x), int(y), int(z)]
                self.regroup([name])

    def whereabouts(self, name):
        """The game's own list of followers tells on which map tile each of them is, and how they are. The place where one
        was seen last is stale soon: who fell asleep walks on alone once awake.
        @return ([x, y, z] of the middle of that tile, their condition), or None."""
        r, found = self.game.ask("act factions"), None
        for key in ["NEXT_TAB"] * 3 + ["DOWN"] * 9:  # the tabs first, then down the names
            lines = [line.strip() for w in r.get("windows", []) for line in w["lines"]]
            if f"> {name}" in lines:
                text = "\n".join(lines)
                if at := re.search(r"Location: \((-?\d+), ?(-?\d+), ?(-?\d+)\)", text):
                    how = re.search(r"Condition: \S+ \S+ (.*?)\.?$", text, re.M)
                    found = [int(at[1]) * 24 + 12, int(at[2]) * 24 + 12, int(at[3])], how[1] if how else ""
                break
            if key == "DOWN" or not any(line.startswith("> ") for line in lines):
                r = self.game.ask(f"act {key}")
        self.game.close()
        return found

    def look_up(self, name):
        """Put right where that companion was seen last, by what the game knows. @return their condition, as far as it is told."""
        known, told = self.notes.trips["people"][name], self.whereabouts(name)
        if not told:
            return ""
        at, how = told
        home = self.notes.base_tile() or at
        far = lambda place: max(abs(place[i] - home[i]) for i in (0, 1))
        if "last" not in known or [p // 24 for p in known["last"][:2]] != [p // 24 for p in at[:2]]:
            if far(at) + 24 < far(known.get("last", at)):  # every trip brings them nearer: not in vain
                known.pop("sought", None)
            known["last"] = at
        return how

    def search_round(self, name):
        """Stand about that companion's map tile for a while. In fog, in a wood or in the dark nobody is seen ten steps off, but
        who follows comes up to the survivor. @return whether they are in sight."""
        x, y = self.notes.trips["people"][name]["last"][:2]
        for dx, dy in (0, 0), (8, 8), (-8, 8), (-8, -8), (8, -8):
            if dx and not self.game.ask(f"goto @{x + dx},{y + dy} 2")["ok"]:
                continue
            for _ in range(3):
                s = self.game.state()
                self.welcome(s)
                if any(c["name"] == name for c in self.mates(s, 60)):
                    return True
                if self.foes.hostiles(s, 20):
                    return False
                self.game.do("act pause 10")
        return False

    def left_behind(self):
        """Companions who fell behind on a trip: [(what it is, how to do it)], for the errands."""
        s, out = self.game.state(), []
        now, home = self.sky.hours(s), self.notes.base_tile() or s["pos"]
        here = {c["name"] for c in self.mates(s, 60)}
        for name, known in self.notes.trips["people"].items():
            if not known["follower"] or name in here or "last" not in known:
                continue
            how = self.look_up(name)
            if known.get("sought", 0) >= 3 or "lost" not in known and not how and now - known.get("seen", now) < 3 or \
                    max(abs(known["last"][i] - home[i]) for i in (0, 1)) < 30:  # on guard upstairs
                continue
            if facts := self.places.way_facts(*(p // 24 for p in known["last"][:2])):
                out.append((f"fetch {name}, the companion who fell behind and was seen last {now - known.get('seen', now):.0f} hours ago "
                            f"(helps to fight and carry, teaches, and eats as much as the survivor){how and ', ' + how + ' now'}; {facts}",
                            lambda name=name: self.fetch_back(name)))
        return out

    def fetch_back(self, name):
        """To where a companion was seen last, and home again together."""
        known = self.notes.trips["people"][name]
        known["sought"] = known.get("sought", 0) + 1
        for _ in range(3):  # who walks about is on another map tile by the time one gets there
            self.look_up(name)
            at = known["last"]
            try:
                with self.errands.meant():  # the marks of danger beside the way were told of before this was chosen
                    self.walking.go("@{},{}".format(*at[:2]))
            except Stop as e:
                pos = self.game.state()["pos"]
                if "cannot get to" not in str(e) or max(abs(at[i] - pos[i]) for i in (0, 1)) > 60:  # nobody can be seen from there
                    raise
            if self.search_round(name) or self.foes.hostiles(self.game.state(), 20):
                break
            self.look_up(name)
            if known["last"] == at:
                break
        broke = False
        for _ in range(4):  # they walk about, or stand on that very tile, behind a fence
            s = self.game.state()
            self.welcome(s)
            c = next((c for c in self.mates(s, 60) if c["name"] == name), None)
            if not c or c["dist"] <= self.BESIDE and (broke or not self.walled(s, c)) or self.foes.hostiles(s, 12):
                break
            if not self.game.do("goto @{},{} 2".format(*known["last"][:2]))["ok"] or self.walled(s, c):
                broke = self.breach(name) or broke
                self.wait_for([name], 3)
        if not c:
            self.game.say(f"{name} is not there any more")
        elif c.get("mood") != "Following" and self.order("Tell .* to follow", name):
            self.game.say(f"{name} comes along again")
        if c and not self.foes.hostiles(self.game.state(), 20):
            self.wait_for([name], 12)  # hurt or slow: side by side before the walk home begins
        self.house.home()

    def walled(self, s, c):
        """Whether fence wire stands right beside that companion, who does not step over it."""
        (rx, ry), rows = s["map_radius"], s["map"]
        x, y = c["dx"] + rx, c["dy"] + ry
        return any(rows[j][i] == "^" for j in range(max(0, y - 2), min(len(rows), y + 3)) for i in range(max(0, x - 2), min(len(rows[0]), x + 3)))

    def breach(self, name):
        """Break the wire between the survivor and that companion, for it holds them and cuts whoever steps over. Whether it lies."""
        s = self.game.state()
        c = next((c for c in self.mates(s, 60) if c["name"] == name), None)
        if not c or self.foes.hostiles(s, 20):
            return False
        (px, py, _z), (rx, ry), rows = s["pos"], s["map_radius"], s["map"]
        wire = {(i - rx, j - ry) for j, row in enumerate(rows) for i, ch in enumerate(row) if ch == "^"}
        far = lambda x, y: max(abs(x - c["dx"]), abs(y - c["dy"]))
        sides = [(far(x, y) + max(abs(x), abs(y)) / 10, x, y, x - dx, y - dy, dx, dy) for x, y in wire if far(x, y) <= 8
                 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x - dx, y - dy) not in wire and (x + dx, y + dy) not in wire]
        for _far, x, y, a, b, dx, dy in sorted(sides)[:8]:
            at = [px + a, py + b]
            if self.game.state()["pos"][:2] != at and not self.game.do(f"goto @{at[0]},{at[1]}")["ok"] or self.game.state()["pos"][:2] != at:
                continue  # that is the side the companion is on
            for _ in range(3):
                self.game.ask("act smash")
                r = self.game.ask(f"act {self.combat.STEPS[dx, dy]}")
                if r.get("category") == "YESNO":  # "Keep smashing until destroyed?"
                    r = self.game.ask("act YES")
                self.game.close()
                s = self.game.state()
                if s["map"][ry + dy][rx + dx] != "^":
                    self.game.say(f"broke the fence @{px + x},{py + y} that kept {name}")
                    return True
        return False

    def mouths(self):
        """How many live on the stores: the survivor, and every companion seen in the last three days."""
        now = self.sky.hours(self.game.last) if self.game.last.get("date") else 0
        return 1 + sum(p["follower"] and "lost" not in p and now - p.get("seen", now) < 72 for p in self.notes.trips.get("people", {}).values())

    def eaten(self):
        """Portions a day, in words."""
        n = self.mouths()
        return "three to four" if n == 1 else f"{3 * n} to {4 * n} (by {n} people)"

    def order(self, text, name):
        """Call an order to a companion within hearing: "Tell NAME to guard" with one, or a list of names with several."""
        r = self.game.ask("act chat")
        for want in (text, re.escape(name)):
            if r.get("category") != "UILIST":
                break
            n = next((i for i, e in enumerate(r["menu"]["entries"]) if re.search(want, e) and "(disabled)" not in e), None)
            if n is None:
                break
            r = self.game.ask(f"pick {n}")
        else:
            n = 0
        done = n is not None and r.get("category", "DEFAULTMODE") == "DEFAULTMODE"
        self.game.close()
        return done

    # "Skill: rifles: 0 (0%) -> 0 (66%)", "Proficiency: Lockpicking: ( 0%) -> (12%)"
    LESSON = re.compile(r"(Skill|Proficiency): (.+?): *(\d*) *\( *(\d+)%\) -> *(\d*) *\( *(\d+)%\)")

    def off_guard(self, name):
        """One on watch teaches nothing and does not step out of a doorway. Before the next trip they are set to guard again."""
        c = next((c for c in self.mates(self.game.state(), 12) if c["name"] == name and c.get("mood") == "Ignoring"), None)
        if not c or not self.order("Tell .* to follow", name):
            return False
        self.game.say(f"{name} is off guard")
        return True

    def ask_for_lesson(self, name):
        """Ask a companion to teach. @return the answers to choose a lesson from, the talk still open; none if they will not now."""
        self.off_guard(name)
        r, said = self.address(name), ""
        for _ in range(6):
            talk = r.get("talk")
            if not talk:
                break
            said = talk["said"]
            if any(self.LESSON.search(a) for a in talk["answers"]):
                return talk["answers"]
            n = next((i for want in ("can you teach me", "want you to do", "PERSUADE.*friends") for i, a in enumerate(talk["answers"])
                      if re.search(want, a, re.I)), None)
            if n is None:
                break
            r = self.game.ask(f"pick {n}")
        self.game.close()
        self.game.say(f"no lesson from {name}: {said or 'they do not answer'}")
        return []

    def taught(self, s):
        """What the companions near would teach now, each as (level, what it is, skill, ("taught", name, label)). They want
        six hours between two lessons, so what they can teach is asked once and noted until one is taken."""
        now, found = self.sky.hours(s), []
        for c in self.mates(s, 12):
            known = self.notes.trips["people"].setdefault(c["name"], {"follower": True, "stands": "", "at": s["pos"]})
            if 0 < known.get("no_lesson", -99) - now <= 6:
                continue
            if "teaches" not in known:
                known["teaches"] = [a for a in self.ask_for_lesson(c["name"]) if self.LESSON.search(a)]
                self.game.close()
            if not known["teaches"]:
                known["no_lesson"] = now + 2  # when the last one was is not known here; asking again costs nothing
                del known["teaches"]
                continue
            for kind, label, low, part, high, more in (self.LESSON.search(a).groups() for a in known["teaches"]):
                if kind == "Skill":
                    level, after = int(low) + int(part) / 100, int(high) + int(more) / 100
                    found.append((level, f"a lesson from {c['name']} in {label}: now {level:g} in theory, leads to {after:g}, takes about an hour and costs nothing",
                                  label, ("taught", c["name"], label)))
                else:  # not a skill of its own; it never pushes the weak skills off the list
                    found.append((1 + int(part) / 100, f"a lesson from {c['name']} in {label}, a knack: {part}% known, {more}% after it, takes half an hour and costs nothing",
                                  label, ("taught", c["name"], label)))
        return found

    def lesson(self, name, label):
        """Take the lesson in that from a companion. @return whether it was given."""
        s = self.game.state()
        if not any(c["name"] == name for c in self.mates(s, 12)):  # they stayed where the survivor was before
            self.notes.at_base()
            s = self.game.state()
        known = self.notes.trips["people"][name]
        known.pop("teaches", None)  # it is another list afterwards
        known["no_lesson"] = self.sky.hours(s) + 6
        n = next((i for i, a in enumerate(self.ask_for_lesson(name)) if (m := self.LESSON.search(a)) and m[2] == label), None)
        r = self.game.ask(f"pick {n}") if n is not None else {}
        for _ in range(3):
            answers = r.get("talk", {}).get("answers", [])
            n = next((i for want in ("Sounds good", "okay here") for i, a in enumerate(answers) if want in a), None)
            if n is None:
                break
            if "Sounds good" in answers[n]:
                return self.work.activity(f"pick {n}", other="no")
            r = self.game.ask(f"pick {n}")
        self.game.close()
        return False

    def company(self, where):
        """Before a trip: who comes along, and who stays and guards the house."""
        s = self.game.state()
        for c in self.mates(s):
            guards = c["mood"] == "Ignoring"  # so the game words it
            choice = self.mind.judge("company", f"{self.about_us(s)}\n{c['name']}, a companion, holds {c['wields'] or 'nothing'}, health "
                                f"{self.body.bars(c['health'])} of 5, {c['mood']}. {'They guard the house now.' if guards else ''} "
                                f"The survivor is about to {where}.",
                                "Should the companion come along on this trip? Two fight and carry better than one, but a companion makes noise, "
                                "can be killed out there, and does not hide when told. At home they are safe behind locked doors, and eat.",
                                {"along": "they come along", "guard": "they stay and guard the house"}, "guard")
            if (choice == "guard") == guards:
                continue
            if self.order("Tell .* to guard" if choice == "guard" else "Tell .* to follow", c["name"]):
                self.game.say(f"{c['name']} {'guards the house' if choice == 'guard' else 'comes along'}")
            else:
                self.game.say(f"{c['name']} did not take the order to {choice}")
        self.wake(self.game.state())

    def hand_on(self, c):
        """Open the menu of what to do with somebody who stands beside the survivor. @return whether it is open."""
        r = self.game.ask("act examine")
        if "menu" not in r and r.get("category") not in ("YESNO", "DEFAULTMODE", None):  # which of the tiles around
            r = self.game.ask(f"act {self.combat.STEPS[c['dx'], c['dy']]}")
        if r.get("menu", {}).get("title", "").startswith("What to do with " + c["name"]):
            return True
        self.game.close()
        return False

    def swap_places(self, named=""):
        """Change places with the companion who stands in the way, and is @p named in what the game says, if it says so. @return whether it was done."""
        before = self.game.ask("state")
        for c in self.mates(before, 1):
            if (not named or c["name"] in named) and self.hand_on(c):
                self.game.ask("pick Swap positions")
                self.game.close()
                if self.game.ask("state")["pos"] != before["pos"]:
                    return True
        return False

    def nurse(self):
        """Bandage companions who are hurt and near, when nothing hostile is about: they have little of their own."""
        s = self.game.state()
        self.welcome(s)
        for c in self.mates(s, 12):
            known, now = self.notes.trips["people"][c["name"]], self.sky.hours(s)
            if self.body.bars(c["health"]) >= 4.5 or 0 <= now - known.get("nursed", -99) < 6 or self.foes.hostiles(s, 15) or self.body.carried_bandages() < 3:
                continue  # two stay for the survivor
            known["nursed"], bound = now, set()
            for _ in range(4):  # one wound each
                s = self.game.state()
                c = next((m for m in self.mates(s, 12) if m["name"] == c["name"]), None)
                if not c or self.body.carried_bandages() < 3:
                    break
                at = [s["pos"][0] + c["dx"], s["pos"][1] + c["dy"]]
                if c["dist"] > 1:
                    beside = sorted(((at[0] + dx, at[1] + dy) for dx, dy in self.combat.STEPS if dx or dy),
                                    key=lambda q: max(abs(q[0] - s["pos"][0]), abs(q[1] - s["pos"][1])))
                    if not any(self.game.do(f"goto @{x},{y}")["ok"] for x, y in beside[:4]):
                        break
                    continue
                if not self.hand_on(c):
                    break
                r = self.game.ask("pick Use item on")
                for _ in range(12):
                    if "bandage" in str(r.get("highlighted")):
                        r = self.game.ask("act CONFIRM")
                        break
                    r = self.game.ask("key DOWN")
                hurt = [(float(m[2]) / float(m[3]), i, m[1]) for i, e in enumerate(r.get("menu", {}).get("entries", []))
                        if "(disabled)" not in e and (m := re.search(r"([a-z ]+?) +\S+ +(\d+)/(\d+)", e)) and m[1] not in bound]
                if not hurt:
                    self.game.close()
                    break
                _bad, n, part = min(hurt)  # a bandaged part stays on the list, a second one on it is wasted
                bound.add(part)
                done = self.work.activity(f"pick {n}", until="INVENTORY")  # the list of items comes up again
                self.game.close()
                if not done:
                    break
                self.game.say(f"bandaged {c['name']}, {part.strip()}")

    @skill("meet")
    def meet_skill(self):
        """Speak to the survivors in sight, also if spoken to lately: invite, trade, help or keep away."""
        for known in self.notes.trips.setdefault("people", {}).values():
            known.pop("met", None)
        self.meet(self.game.state())

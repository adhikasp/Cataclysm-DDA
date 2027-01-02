"""The game itself: one command in, its answer out, with every question that comes up on the way answered."""
import json
import re
import time
from pathlib import Path

from recorder import LOOKS, recorder

from .part import Died, Part, Stop


class Game(Part):
    """The game itself: one command in, its answer out, with every question that comes up on the way answered."""

    LOOKS, CIRCLES = LOOKS, 40

    def start(self):
        self.talking = False
        self.tally_file = self.notes.state_dir / "tally.json"
        self.live_file = self.notes.state_dir / "live.log"
        try:
            self.tally = json.loads(self.tally_file.read_text())
        except (OSError, ValueError):
            self.tally = {"looks": 0, "acts": 0}
        self.log_lines, self.messages = [], []
        self.noticed = {}
        self.last = None  # the latest look around
        self.retries = {}
        self.clock, self.still = None, {}  # since when no time has passed, and what was asked for meanwhile
        self.trace = recorder(self.notes.state_dir)

    def ask(self, line):
        """One command as it is, and its plain reply. Counts how much the code does on its own, beside the decisions."""
        self.tally["looks" if self.LOOKS.match(line) else "acts"] += 1
        if line.startswith(("goto", "travel")):
            self.walking.steady()
        allowed, refused = line, self.machine.refused(line)
        if not refused and line.startswith(("goto", "travel")):
            allowed, refused = self.refuge.fenced(line)
        if refused:
            self.trace.note(f"{line} ✗ {refused}")
            r = {**self.send("state"), "ok": False, "error": refused}
        else:
            r = self.send(allowed)
        self.circling(line, r)
        return r

    def circling(self, line, r):
        """The same command over and over while no time passes is a fault of the code, and it must not run on through a night."""
        if r.get("since_start", self.clock) != self.clock:
            self.clock, self.still = r["since_start"], {}
        if self.LOOKS.match(line) or re.match(r"pick|type|key|act (UP|DOWN|LEFT|RIGHT|QUIT|CONFIRM|ANY_INPUT)", line):
            return
        self.still[line] = self.still.get(line, 0) + 1
        if self.still[line] > self.CIRCLES:
            self.still = {}
            raise Stop(f"going in circles: `{line}` came {self.CIRCLES} times and no time passed, see `cdda-agent why`")

    def tidy(self):
        """Shut a menu that was left open by hand."""
        if self.ask("state").get("category") in ("UILIST", "INVENTORY", "POPUP_WAIT"):
            self.close()

    def past_mate(self, line, r):
        """A companion in a doorway stops every walk, and one on guard may stand there all day: change places. @return the last reply."""
        for _ in range(12 if line.startswith(("goto", "travel")) else 0):
            named = r.get("error", "") if "stands in the only way" in r.get("error", "") else ""
            if not named and "NPC in the way" not in str(r.get("messages")) or not self.people.swap_places(named):
                break
            r = self.ask(line)
        return r

    def do(self, line):
        if line.startswith(("goto", "travel")):
            self.walking.gait()
        if why := self.air.no_way(line):
            return {**self.ask("state"), "ok": False, "error": why}
        r = self.ask(line)
        if "only works on the main map" in r.get("error", "") and r.get("category") in ("POPUP_WAIT", "UILIST"):
            self.dismiss()  # a notice that the command before left open would swallow all that follow
            r = self.ask(line)
        r = self.past_mate(line, r)
        self.messages += [m for m in r.get("messages", []) if "safe mode" not in m]
        for n in r.get("noticed", []):  # food and ripe plants passed on a walk
            self.noticed[n["x"], n["y"], n["z"]] = n["name"]
        if re.fullmatch(r"look \d+", line) and not self.fire.dousing:
            self.fire.fire_watch(r)
        if r.get("category") == "POPUP_WAIT":  # only news, such as an achievement
            r = {"stopped": "a popup came up", **self.dismiss()}
        for n in range(40):  # an enemy came in sight meanwhile, and maybe one more; a sheep behind trees came in sight ten times on one way home
            if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                # beside the fire he let go of all his water at the second step, and it was called brought home;
                # nor does he drop it because he is thirsty: what he drags is the water
                warm = self.walking.dragged and re.search(r"overheating|freezing|before going on", str(r.get("menu", "")) + self.question(r))
                if warm:
                    r = self.ask("act IGNORE")
                    continue
                # a slow sheep 35 tiles away ended the haul of the only clean water, three steps short of the stairs, each time
                afar = n < 39 and self.walking.dragged and "spotted" in self.question(r) and not self.guard.threats(self.ask("state"))
                r = self.ask("act NO") if afar else {"stopped": "interrupted", **self.ask("act YES")}
        for n in range(60):  # out of breath, and at a run or with a heavy load again a little further on, all the long way
            if r.get("category") == "UILIST" and not r.get("menu"):  # the answer came before the menu was up
                r = {**r, **self.ask("state")}
            if "struggle to continue" not in str((r.get("menu") or {}).get("title", "")):
                break
            now = self.ask("state").get("since_start")
            if n and now == before:  # no breath to be had here
                self.ask("act QUIT")
                r = {**self.ask("state"), "stopped": "out of breath"}
                break
            before = now
            r = {"stopped": "out of breath", **self.ask("pick Continue after a break")}
        if "Diving will destroy" in str(r.get("menu", "")):  # the way led into deep water
            self.ask("act QUIT")
            r = {**self.ask("state"), "stopped": "deep water ahead"}
        for _ in range(12):  # acid, fire, a trap; one question for each such tile
            if r.get("category") != "YESNO" or "Really step into" not in self.question(r):
                break
            r = self.step_into(r)
        if r.get("category") == "YESNO" and "rotten and smells awful" in str(r.get("menu", "")) + self.question(r):
            r = {**self.ask("act NO"), "stopped": "it is rotten"}
        if r.get("category") == "YESNO" and "full already" in self.question(r):  # the game offers the next sip by itself
            self.ask("act NO")
            self.close()
            r = self.ask(line)
        if r.get("category") in ("UILIST", "DIRECTION") and not line.startswith("act"):  # a menu that was left open
            self.ask("act QUIT")
            r = self.ask(line)
        if r.get("category") == "UILIST" and (full := re.search(r"Can't stash (.+?) while it's not empty", str(r.get("menu", "")))):
            self.ask("act QUIT")  # a bag with water in it goes into no other: it stays where it is
            r = {**self.ask("state"), "ok": False, "error": f"cannot be put away while it is not empty: {full[1]}"}
        if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY" and re.search(r"(spotted|heard|hear|see|close|attack\w*|hurt|hit|pain)\b.*Stop ", str(r.get("menu", "")) + self.question(r), re.I):
            self.ask("act YES")  # somebody came into view while catching breath: stop and look
            r = {**self.ask("state"), "stopped": "something came into view or was heard"}
        r = self.notes.theirs(r)
        if self.talking:  # converse() answers what comes up
            return r
        if r.get("category") == "DIALOGUE":  # strangers walk up and begin to talk on their own
            self.people.converse()
            r = {**self.ask("state"), "stopped": "somebody came to talk"}
        # a question or a window in the way is for the caller to answer
        if r.get("category", "DEFAULTMODE") == "DEFAULTMODE":
            return self.air.met(self.guard.settle(line, r))
        self.check_alive()
        if self.mind.breaker:
            self.mind.handback("question", f"the game asks something after `{line}`: {self.question(r) or r['category']}",
                          {"go": "it is answered by hand, carry on"})
            return {**self.ask("state"), "stopped": "sorted out by hand"}
        raise Stop("the game asks something, see `state`")

    def step_into(self, r):
        """Slime only slows, so walk on; out of anything else."""
        why = re.search(r"Really step into ([^?]*)", self.question(r))[1].strip()
        if re.fullmatch(r"(thin |thick )?sludge trail", why):
            return {**self.ask("act YES"), "stopped": f"{why} in the way"}
        self.ask("act NO")
        return self.air.met({**self.ask("state"), "stopped": f"{why} in the way"}, why)

    def dismiss(self):
        """Close a notice: some take QUIT, the others any key."""
        r = self.ask("act QUIT")
        return r if r.get("ok") else self.ask("act ANY_INPUT")

    def check_alive(self):
        """For when a window came up that nobody asked for."""
        if re.search("In memory of|The End|Watch the last moments", str(self.ask("screen"))):
            raise Died("THE SURVIVOR DIED: " + " ".join(self.messages[-6:]))

    def say(self, text):
        self.log_lines.append(text)
        self.trace.note(text)
        with self.live_file.open("a") as f:  # to follow a long skill while it runs
            f.write(text + "\n")
        self.caption(text=text)

    def caption(self, **what):
        """While the game is being filmed (`cdda-agent film`): what goes on, for the captions of film.py."""
        if (marker := self.notes.state_dir / "filming").exists():
            with (Path(marker.read_text()) / "said.jsonl").open("a") as f:
                f.write(json.dumps({"at": time.time(), **what}, ensure_ascii=False) + "\n")

    def state(self):
        s = self.do("state")
        if s.get("safe_mode_stopped"):
            # the skills watch the enemies themselves
            self.do("act ignore_enemy")
        if self.last and self.guns.plain(s["wielding"]) != self.guns.plain(self.last["wielding"]):
            self.say(f"in hand now: {s['wielding']}, before: {self.last['wielding']}")
        if self.body.bars(s["hp"].get("torso", "")):
            self.last = s
        self.foes.enemies |= {c["name"] for c in s.get("creatures", []) if c["attitude"] == "hostile"}
        for c in s.get("creatures", []):
            if re.search(r"^(chicken|domestic (duck|goose|turkey))$", c["name"]) and not c.get("dz"):
                self.notes.trips.setdefault("hens", {})[f"{(s['pos'][0] + c['dx']) // 24},{(s['pos'][1] + c['dy']) // 24}"] = self.sky.hours(s)
        self.notes.far_off(s)
        known = self.notes.trips.setdefault("people", {})
        for c in s.get("creatures", []):
            if c.get("person"):
                x, y, z = s["pos"]
                known.setdefault(c["name"], {"follower": False, "stands": ""}).update(
                    at=[x + c["dx"], y + c["dy"], z + c.get("dz", 0)], seen=round(self.sky.hours(s), 2))
        return s

    def wait(self, foes):
        """One turn, or a few while nothing is close. At two steps a long weapon strikes first; with a short one the game
        only waits a turn. Its own choice of a target would take an animal that means no harm as well."""
        first, near = foes[0], [c for c in self.state().get("creatures", []) if c["dist"] <= 2 and not c.get("dz")]
        if near and min(c["dist"] for c in near) == 2 == first["dist"] and all(c["attitude"] == "hostile" for c in near):
            self.do("act autoattack")
            return
        for _ in range(1 if first["dist"] <= 4 else 3):
            self.do("act pause")

    @staticmethod
    def question(r):
        """What the window on top says. Its name in front once kept "Heard whump!" from being known for what it was."""
        top = (r.get("windows") or [{}])[-1]
        return " ".join(top.get("lines", [])) or str(top or "")

    def close(self):
        """Close whatever menus are open."""
        for _ in range(4):
            r = self.dismiss()
            if not r.get("ok"):  # some must be answered
                r = self.ask("pick 0")
            if r.get("category", "DEFAULTMODE") == "DEFAULTMODE":
                break

    def filtered(self, name):
        """Only what has that name in the item menu that is open; the cursor is on the first of them. @return the menu"""
        for command in "act INVENTORY_FILTER", "type " + name, "act TEXT.CONFIRM":
            r = self.ask(command)
        return r

    def choose(self, text, r, take=True):
        """Put the cursor of an item menu on that line and take it; r is the answer that opened the menu."""
        first, last, rounds, still, columns = None, None, 0, 0, 0
        for _ in range(300):
            line = " ".join(r.get("highlighted") or [])
            if re.search(text, line):
                if take:
                    self.ask("act CONFIRM")
                return True
            rounds += bool(line) and line == first != last  # things of one name stand below each other
            still = still + 1 if line == last else 0
            done = rounds >= 3 or still >= 20  # the one thing of its column
            if r.get("category") != "INVENTORY" or done and columns >= 2:
                break
            if done:  # a short list stands in two or three columns: down never leaves the one it is in
                first, last, rounds, still, columns = None, None, 0, 0, columns + 1
                r = self.ask("act RIGHT")
                continue
            first, last = first or line, line
            r = self.ask("act DOWN")
        self.close()
        return False

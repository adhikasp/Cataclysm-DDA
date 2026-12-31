"""Skills that play many turns per command: code does the steps, a decider picks at the forks.

  go NAME | DX DY | @X,Y  travel to a place on the overmap, or to a tile, dealing with what comes up
  fight [RADIUS]          until nothing hostile is within it (20), staying put while they come
  search [RADIUS] [TEXT]  open the doors around, look into rooms, take what is worth having
                          (or only what has TEXT in its name)
  pulp [RADIUS]           smash the corpses around (12), or they get up again
  rest [MINUTES]          wait in short bits until stamina, pain and health are fine
  seen TEXT               where items with that name were noticed earlier
  base                    make this tile the home base, where `stash` puts things
  stash                   carry the loot home and drop all but the everyday kit
  home                    just go there
  needs                   eat, drink and take painkillers as far as needed, from what is at hand
  loot NAME | DX DY       go to a place, search it, pulp, and bring everything home
  build @X,Y NAME         build something on that tile, taking it up again after each fight
  make [N] NAME           the same for crafting, or go on with one lying half done
  haul @X,Y @X,Y NAMES    drag what fits no bag from one tile to another
  sleep                   until rested, in the den, getting up for whatever attacks
  secure                  shut the doors around
  smash @X,Y              break furniture for planks and nails
  board [RADIUS]          nail planks over the windows around (10)
  den                     make this tile the place to rest and sleep, best a room without windows
"""
import json
import re
from datetime import datetime
import sys

# How dangerous one of them is, a plain zombie being 1. First match counts.
DANGER = [("amalgamation", 8), ("hulk", 30), ("brute", 9), ("turret", 40), ("soldier", 4), ("shocker", 5), ("tough", 1.8),
          ("spitter", 2.5), ("boomer", 1.5), ("skeleton", 2), ("grabber", 2.5), ("bear", 8),
          ("moose", 6), ("cougar", 5), ("wolf", 3), ("mi-go", 20), ("child", .5), ("brainless", .7),
          ("swimmer", 1.5), ("hunter", 4), ("predator", 7), ("necro", 5), ("zombie", 1),
          ("wasp", 8), ("spider", 5), ("dog", 1.5), ("fungal", 4)]

# What a player knows about them, for the decider.
HABITS = [("feral", "throws stones from afar, so distance does not help, close in or get out of its sight"),
          ("spitter", "spits acid from afar"), ("boomer", "bursts into bile when killed next to you"),
          ("shocker", "shoots lightning"), ("runner", "fast, cannot be outrun"),
          ("dog", "fast, cannot be outrun"), ("grabber", "grabs and holds"),
          ("wasp", "flies much faster than anyone runs and its sting takes the breath, get behind a door"),
          ("amalgamation", "much faster than anyone runs, bites and jumps back, again and again; running only "
           "costs breath, so strike whenever it is next to you, best in a doorway"),
          ("crawling", "slow"), ("tough", "hits hard, takes many blows")]

# What is worth carrying home, and how much. First match counts; 0 means leave it.
WORTH = [(r"corpse|rotten|dirty|filthy|broken|used |empty|flyer|newspaper|wrapper|pamphlet", 0),
         (r"backpack|duffel|rucksack|hiking pack|gym bag|messenger bag", 9),
         (r"first aid|bandage|antiseptic|disinfect|antibiotic|aspirin|ibuprofen|painkill|codeine|"
          r"tramadol|oxycodone|vitamin|tourniquet|suture", 8),
         (r"hammer|\bsaw\b|hacksaw|screwdriver|wrench|crowbar|pliers|\baxe\b|hatchet|shovel|drill|"
          r"multitool|swiss|toolbox|tool set|solder|welder|torch|bolt cutter|sewing|tailor|scissors", 8),
         (r"pistol|rifle|shotgun|revolver|\bbow\b|crossbow|ammo|\brounds?\b(?! eye)|cartridge|magazine \(|\bshell|"
          r"machete|katana|sword|combat knife|butcher knife|hunting knife|spear|\bbat\b", 8),
         (r"\bcan\b|canned|\bjar\b|\bmre\b|\brice|flour|pasta|spaghetti|macaroni|\boat|cereal|jerky|nuts|"
          r"peanut|granola|protein|chocolate|candy|cracker|chips|sugar|\bsalt\b|honey|soup|beans|tuna|"
          r"sardine|spam|soda|juice|water|milk|cola|coffee|\btea\b|raisin|dried|pickle", 6),
         (r"\bpot\b|frying pan|\bpan\b|canteen|gallon jug|water purif|lighter|matches|knife|battery|"
          r"flashlight|lantern|thread|needle|\brope\b|duct tape|glue|nail|charcoal|sleeping bag|blanket|"
          r"radio|bottle|manual|handbook|cookbook|guide|\bplank\b|bleach|candle|cleaver|long string|copper pot", 5)]

# Worn as soon as it is found, for the room in it.
BAG = re.compile(r"backpack|duffel|rucksack|hiking pack|gym bag|messenger bag", re.I)


def first_match(table, name, other):
    name = name.lower()
    return next((v for k, v in table if re.search(k, name)), other)


# What stays in the pockets when the loot is dropped at home.
KIT = ["1 hammer", "clean water", "bandage", "first aid", "naproxen", "aspirin", "1 lighter", "matches", "1 flashlight",
       "smartphone (UPS)", "protein ration", "pocket watch", "whistle", "ear plugs", "inhaler"]
WEAPONS = ["Halligan", "axe", "machete", "crowbar", "bat", "spear", "hammer", "knife"]
# In the order to try; the plain and the perishable first.
FOOD = ["soup", "canned", "cheese spread", "protein ration", "jerky", "oatmeal", "fruit", "jam", "cereal", "cracker",
        "chips", "granola", "nuts", "chocolate", "candy"]
DRINK = ["clean water", "apple cider", "juice", "soda", "cola", "milk", "tea", "broth", "soup", "canned fruit"]

# Furniture that hides what is in it until one stands next to it.
CONTAINER = re.compile(r"locker|cupboard|dresser|fridge|refrigerator|wardrobe|desk|crate|cabinet|"
                       r"chest|oven|bookcase|counter|shelf|rack|box|freezer|safe|trunk|drawer|dishwasher|"
                       r"washing|dryer|display|entertainment|sink|bin", re.I)


class Stop(Exception):
    """Ends a skill; the text says why."""


class Died(Stop):
    """Nothing can go on after this."""


class Autopilot:
    def __init__(self, ask, decider, state_dir):
        self.ask, self.decider = ask, decider
        self.log_lines = []
        self.seen_file = state_dir / "seen.json"
        try:
            self.seen = json.loads(self.seen_file.read_text())
        except (OSError, ValueError):
            self.seen = {}
        self.messages = []
        self.turns_fought = 0
        self.lacking = set()  # needs already reported as unmet
        self.retries = {}
        self.enemies = set()  # kinds that were hostile; one that bites and backs off is "neutral" meanwhile
        self.base_file = state_dir / "base.json"
        self.den_file = state_dir / "den.json"
        self.dose_file = state_dir / "last_dose"

    # --- talking to the game

    def do(self, line):
        r = self.ask(line)
        self.messages += [m for m in r.get("messages", []) if "safe mode" not in m]
        if r.get("category") == "POPUP_WAIT":  # only news, such as an achievement
            r = self.ask("act QUIT")
        if "struggle to continue" in r.get("menu", {}).get("title", ""):  # out of breath
            r = self.ask("pick Continue after a break")
        # a question or a window in the way is for the caller to answer
        if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
            if "In memory of" in str(self.ask("screen")):
                raise Died("THE SURVIVOR DIED: " + " ".join(self.messages[-6:]))
            raise Stop("the game asks something, see `state`")
        return r

    def say(self, text):
        self.log_lines.append(text)

    def state(self):
        s = self.do("state")
        if s.get("safe_mode_stopped"):
            # the skills watch the enemies themselves
            self.do("act ignore_enemy")
        self.enemies |= {c["name"] for c in s.get("creatures", []) if c["attitude"] == "hostile"}
        return s

    def hostiles(self, s, within=60):
        return [c for c in s.get("creatures", []) if c["dist"] <= within and not c.get("dz") and
                (c["attitude"] == "hostile" or c["attitude"] == "neutral" and c["name"] in self.enemies)]

    @staticmethod
    def bars(text):
        return sum({"|": 1, "\\": .5}.get(ch, 0) for ch in text)

    def worst_hp(self, s):
        return min(self.bars(s["hp"][k]) for k in ("torso", "head") if k in s["hp"])

    def danger(self, creatures):
        """Those near count fully, those far hardly."""
        return sum(first_match(DANGER, c["name"], 2) * self.bars(c["health"]) / 5 *
                   min(1, 12 / max(c["dist"], 1)) for c in creatures)

    def describe(self, s, foes):
        return (f"Health (5 bars is full): head {self.bars(s['hp'].get('head', ''))}, torso "
                f"{self.bars(s['hp']['torso'])}. Stamina {self.bars(s['stamina'])} of 5. "
                f"{s['pain'] or 'No pain'}. Weapon: {s['wielding']}.\nEnemies: " +
                ("; ".join(f"{c['name']} {c['dist']} m away, health {self.bars(c['health'])} of 5"
                           for c in sorted(foes, key=lambda c: c["dist"])[:8]) or "none") +
                (f"; and {len(foes) - 8} more behind them" if len(foes) > 8 else "") + "." +
                "".join(f" A {c['name']}: {habit}." for name, c in {c["name"]: c for c in foes}.items()
                        if (habit := first_match(HABITS, name, ""))))

    # --- skills

    def odds(self, s, foes):
        """The enemies' strength over ours; 1 is an even fight."""
        pain = first_match([("mild", .95), ("moderate", .85), ("distract", .7), (".", .5)], s["pain"], 1)
        ours = (4.5 * self.worst_hp(s) / 5 * (.35 + .65 * self.bars(s["stamina"]) / 5) * pain *
                (.5 if s["wielding"] == "nothing" else 1))
        return self.danger(foes) / max(ours, .1)

    @staticmethod
    def pace(foe):
        """How fast it is next to us, from what the game says about it."""
        return first_match([("immobile", 0), ("much faster", 1.5), ("bit faster", 1.1), ("faster", 1.25),
                            ("as fast", 1), ("bit slower", .85), ("much slower", .45), ("slower", .7)],
                           foe.get("speed", ""), 1)

    def way_out(self, s, foes, run=False):
        """Tiles to walk to where the enemies get last, best first, as (steps gained, x, y);
        toward home if it is the same."""
        px, py, _z = s["pos"]
        rx, ry = s["map_radius"]
        home = json.loads(self.base_file.read_text())[:2] if self.base_file.exists() else (px, py)

        def far(ax, ay, bx, by):
            return max(abs(ax - bx), abs(ay - by))
        places = []
        for row, line in enumerate(s["map"]):
            for col, ch in enumerate(line):
                x, y = col - rx, row - ry
                if ch not in ".`'" or not 6 <= far(x, y, 0, 0) <= 25:
                    continue
                lead = min(far(x, y, c["dx"], c["dy"]) -
                           far(x, y, 0, 0) * self.pace(c) / (2 if run else 1) for c in foes)
                if lead > 0:
                    places.append((lead - .1 * far(px + x, py + y, *home), lead, px + x, py + y))
        places.sort(reverse=True)
        return [p[1:] for p in places[::max(1, len(places) // 40)][:5]]

    def base_tile(self):
        return json.loads(self.base_file.read_text()) if self.base_file.exists() else None

    def den(self):
        """Make this tile the place to rest and sleep: a small room without windows is best."""
        self.den_file.write_text(json.dumps(self.do("state")["pos"]))
        self.say("rests and sleeps here from now on")

    def to_den(self):
        """Go to the den if it is near, or else home, and shut the doors."""
        s = self.state()
        den = json.loads(self.den_file.read_text()) if self.den_file.exists() else self.base_tile()
        if den and den[2] == s["pos"][2] and 0 < max(abs(den[0] - s["pos"][0]), abs(den[1] - s["pos"][1])) <= 60:
            self.steps_to(s, den, 200)
        self.secure(3 if self.den_file.exists() else 12)
        if den and self.do("state")["pos"] != den:
            self.steps_to(self.state(), den, 20)

    def steps_to(self, s, pos, steps):
        r = self.do(f"goto @{pos[0]},{pos[1]} 0 {steps}")
        return r["ok"] and r["pos"] != s["pos"]

    def leave(self, s, places, run=False):
        """Six steps toward the first of @p places that can be reached."""
        if run:
            self.do("act toggle_run")
        try:
            for _lead, x, y in places:
                r = self.do(f"goto @{x},{y} 0 6")
                if r["ok"] and r["pos"] != s["pos"]:
                    return True
            return False
        finally:
            if run and self.ask("state")["move_mode"] == "run":
                self.ask("act toggle_run")

    def arm(self):
        """Take up a weapon again after losing it."""
        for weapon in WEAPONS:
            if self.ask("wield " + weapon)["ok"] and self.do("state")["wielding"] != "nothing":
                return True
        return False

    def fight(self, within=20):
        """The decider picks every move, out of those that are possible right now."""
        first = len(self.messages)
        moves, useless = [], set()
        unarmed = False  # there is no weapon that these hands can hold
        ignored, last = 0, 99  # waits in a row in which nothing came closer
        for _ in range(400):
            s = self.state()
            foes = sorted(self.hostiles(s), key=lambda c: c["dist"])
            if not foes or foes[0]["dist"] > within:
                break
            closer, last = foes[0]["dist"] < last, foes[0]["dist"]
            ignored = ignored + 1 if moves[-1:] == ["wait"] and not closer else 0
            if ignored >= 3 and last > 8 and self.bars(s["stamina"]) >= 4:
                self.say(f"left alone: {foes[0]['name']} {last} m away does not come")
                return "alone"
            near = [c for c in foes if c["dist"] <= 1]
            held = "Grabbed" in str(s["effects"])
            odds, breath = self.odds(s, foes), self.bars(s["stamina"])
            options, act = {}, {}

            def offer(key, text, call):
                if key not in useless:
                    options[key], act[key] = text, call
            for i, c in enumerate(near):
                offer(f"hit_{i + 1}", f"strike the {c['name']} next to you, its health is "
                      f"{self.bars(c['health'])} of 5", lambda c=c: self.strike(c))
            if s["wielding"] == "nothing" and not unarmed:
                offer("take_weapon", "spend a turn to take up a weapon, bare hands do little", self.arm)
            if not near:
                offer("wait", "stand still to catch breath and let them come, so that the first blow is yours",
                      lambda: self.wait(foes))
                if 2 < foes[0]["dist"] <= 12:  # at 2 m, waiting gives the first blow and climbs no window
                    offer("approach", f"walk up to the {foes[0]['name']}, {foes[0]['dist']} m away",
                          lambda: self.do(f"goto {foes[0]['dx']} {foes[0]['dy']} 1 3")["ok"])
            if not held:
                places = self.way_out(s, foes)
                home = self.base_tile()
                if home and home[2] == s["pos"][2] and not near and 3 < max(
                        abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) <= 60:
                    offer("go_home", f"ten steps toward the house, {max(abs(home[0] - s['pos'][0]), abs(home[1] - s['pos'][1]))} "
                          "m away; its walls and doors slow them down, few can reach you there at once",
                          lambda: self.steps_to(s, home, 10))
                if places:
                    offer("walk_away", f"six steps away at a walk, ending {places[0][0]:.0f} m ahead of them; "
                          "breath comes back slowly", lambda: self.leave(s, places))
                fast = self.way_out(s, foes, True) if breath >= 1.5 else []
                if fast:
                    offer("run_away", f"six steps away at a run, ending {fast[0][0]:.0f} m ahead of them; "
                          "costs breath", lambda: self.leave(s, fast, True))
            if not options:  # nothing left to try but what failed before
                raise Stop(f"no move left: {self.describe(s, foes)}")
            away = next((k for k in ("walk_away", "run_away") if k in options), None)
            hits = [k for k in options if k.startswith("hit")]
            weakest = min(hits, default=None, key=lambda k: self.bars(near[int(k[4:]) - 1]["health"]))
            if max(map(self.pace, foes[:3])) >= 1.25 and away:  # running from it only costs the breath
                away = "go_home" if "go_home" in options else None
            rule = ("take_weapon" if "take_weapon" in options else
                    away if away and (odds > 1 or (breath < 2 and not near)) else
                    weakest or next(k for k in ("wait", "approach", away, *options) if k in options))
            text = (self.describe(s, foes) + (" You are held and cannot walk." if held else "") +
                    f"\nBy strength, health and breath together the enemies are {odds:.1f} times as strong as "
                    "the survivor. A blow takes much breath, and without breath blows are slow and weak." +
                    "\nLast moves: " + (", ".join(moves[-5:]) or "none") + "." +
                    "\nJust happened: " + (" ".join(self.messages[max(first, len(self.messages) - 4):]) or "nothing"))
            choice = self.decider.pick("move", text, "Which move is best for the survivor now? Kill what can be "
                                       "beaten without much harm, and get away before it turns bad.", options, rule)
            moves.append(choice)
            if act[choice]() is False:
                useless.add(choice)
                unarmed |= choice == "take_weapon"
            else:
                useless.clear()
            self.turns_fought += 1
        else:
            raise Stop("this fight does not end")
        dead = [m for m in self.messages[first:] if re.search(r"\bdies\b|kill|destroy", m)]
        if moves:
            self.say("fight: " + "; ".join(dead[:6]) + " (" + ", ".join(
                f"{k} {moves.count(k)}x" for k in dict.fromkeys(moves)) + ")")

    def wait(self, foes):
        """One turn, or a few while nothing is close."""
        for _ in range(1 if foes[0]["dist"] <= 4 else 3):
            self.do("act pause")

    STEPS = {(0, -1): "UP", (1, -1): "RIGHTUP", (1, 0): "RIGHT", (1, 1): "RIGHTDOWN", (0, 1): "DOWN",
             (-1, 1): "LEFTDOWN", (-1, 0): "LEFT", (-1, -1): "LEFTUP"}

    def strike(self, foe):
        r = self.ask("act " + self.STEPS[foe["dx"], foe["dy"]])
        if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
            self.do("act YES")  # "will take a long time": out of breath, but it is next to us
        else:
            self.messages += [m for m in r.get("messages", []) if "safe mode" not in m]

    TOO_MANY = 2.5  # times our strength; travelling on is not worth it then

    def unfit(self, s):
        """Why the survivor should not go on, or None."""
        broken = [k for k, v in s["hp"].items() if self.bars(v) == 0]
        return ("broken " + ", ".join(broken) if broken else
                "badly hurt" if self.worst_hp(s) < 2.5 else
                "no weapon" if s["wielding"] == "nothing" and not self.arm() else
                "bleeding" if re.search("bleed|hypovol", str(s["effects"]), re.I) else
                "in pain" if re.search("distress|unmanag|severe|intense", s["pain"], re.I) else None)

    def go(self, target):
        # "DX DY" counts from where the walk begins, so an interrupted one does not start over from there
        size, goal = 24, None
        if re.fullmatch(r"-?\d+ -?\d+", target.strip()):
            goal = [p // size + int(d) for p, d in zip(self.state()["pos"], target.split())]
        for _ in range(60):
            s = self.state()
            foes = self.hostiles(s, 20)
            if foes:
                self.fight()
                s = self.state()
                if bad := self.unfit(s):
                    raise Stop(f"turning back, {bad}: {self.describe(s, [])}")
            ahead = self.hostiles(s)
            if self.odds(s, ahead) > self.TOO_MANY:
                raise Stop(f"too many on the way: {self.describe(s, ahead)}")
            if goal:
                target = " ".join(str(g - p // size) for g, p in zip(goal, self.state()["pos"]))
                if target == "0 0":
                    self.say("arrived")
                    return
            if target.startswith("@"):  # one tile, maybe rooms away: look again at each edge of sight
                before = self.state()["pos"]
                r = self.do("goto " + target)
                if (pos := self.state()["pos"])[:2] == [int(n) for n in target[1:].split(",")]:
                    self.say(f"arrived: {target}")
                    return
                if pos == before:
                    raise Stop(f"cannot get to {target}: {r.get('error') or r.get('stopped') or 'no step nearer'}")
                continue
            r = self.do("travel " + target)
            if not r["ok"]:
                if "you are there" in r["error"]:
                    return
                raise Stop(r["error"])
            if "stopped" not in r:
                self.say(f"arrived: {r.get('note', target)}")
                return
        raise Stop("too many interruptions on the way")

    BAD_PAIN = "moderate|distract|distress|unmanage|intense|severe"

    def rest(self, minutes=60, stamina=4.5, pain=True):
        """Until breath (and pain) are fine again; fights what comes close meanwhile."""
        shut, end = False, None
        for _ in range(minutes * 2):
            s = self.state()
            end = end or self.hours(s) + minutes / 60
            if self.hours(s) >= end:
                return
            if self.hostiles(s, 8) and self.fight(8) != "alone":
                continue
            tired = self.bars(s["stamina"]) < stamina
            if not tired and not (pain and re.search(self.BAD_PAIN, s["pain"], re.I)):
                return
            if tired or self.hostiles(s):
                self.do("act pause 30")
                continue
            self.needs()
            if not shut:
                shut = True
                self.to_den()
            self.ask("act wait")
            self.ask("pick Wait a while")  # asked only with a watch
            self.activity("pick 30 minutes")

    def activity(self, line, other="stop"):
        """Do something long, going on through its questions unless an enemy is close.
        Any other question is left to the caller, or refused with other="no"."""
        r = self.ask(line)
        for _ in range(60):
            self.messages += r.get("messages", [])
            where = r.get("category", "DEFAULTMODE")
            if where == "DEFAULTMODE":
                return r["ok"]
            if where == "UILIST":  # out of breath, half built already, or a step of a craft
                for choice in ("Continue after a break", "Resume", "Wait for it to finish",
                               "Put it down and start working", "Pour into a container"):
                    r = self.ask(f"pick {choice}")
                    if r["ok"]:
                        break
                else:
                    if other == "stop" and "hat to do with" in str(r.get("menu", "")):
                        raise Stop("the game asks where to put it, see `state`")
                    self.ask("act QUIT")
                    return False
            elif where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                # the reply to a question holds no creatures, and what attacks in the dark is not in sight
                if re.search("hurt|attack|bite|grab", self.question(r), re.I) or \
                        self.hostiles(self.ask("state"), 8):
                    self.ask("act YES")
                    return False
                # never IGNORE: it silences this kind of warning, attacks too, until the activity ends
                r = self.ask("act NO")
            elif where == "POPUP_WAIT":  # why it cannot go on
                text = " ".join((r.get("windows") or [{}])[-1].get("lines", []))
                r = self.ask("act QUIT")
                if "don't have the required" in text:
                    raise Stop(re.sub(r"\s+", " ", text).strip())
            elif where == "INVENTORY" and re.search(r"Pour .* into", str(self.ask("screen").get("text"))):
                r = self.ask("act CONFIRM")  # the game lists only what can hold it
            elif other == "no":
                if not self.ask("act NO")["ok"]:
                    self.ask("act QUIT")
                return False
            else:
                raise Stop(f"the game asks something ({where}), see `state`")
        return False

    def undisturbed(self, line, times=8, again=None):
        """An activity that is taken up again after each fight, with another command if given."""
        for _ in range(times):
            if self.activity(line):
                return True
            line = again or line
            if self.hostiles(self.state(), 8):
                self.fight(8)
        return False

    def build(self, tile, name):
        """Walk up to the tile @x,y and build there until it is done."""
        for _ in range(4):
            self.do(f"goto {tile} 1")
            first = len(self.messages)
            if not self.undisturbed(f"build {tile} {name}"):
                break
            if any("finished construction" in m for m in self.messages[first:]):
                self.say(f"built {name} at {tile}")
                return
        r = self.ask(f"build {tile} {name}")
        self.say(f"not built: {r.get('error') or r.get('cannot_make') or r.get('note') or 'interrupted'}")

    def smash(self, tile):
        """Break what stands on @x,y to pieces: furniture gives planks, nails and firewood."""
        x, y = (int(n) for n in tile.lstrip("@").split(","))

        def standing():
            look = self.do("look 12")
            here = {(look["center"][0] + f["dx"], look["center"][1] + f["dy"]): f["name"] for f in look["features"]}
            return look["center"], here.get((x, y))

        what = standing()[1]
        if not what:
            raise Stop(f"no furniture in sight at {tile}")
        self.do(f"goto {tile} 1")
        for _ in range(4):
            (px, py, _z), now = standing()
            if now != what:
                break
            if (x - px, y - py) not in self.STEPS:
                raise Stop(f"cannot get next to {tile}")
            self.ask("act smash")
            r = self.ask(f"act {self.STEPS[x - px, y - py]}")
            if r.get("category") == "YESNO":  # "Keep smashing until destroyed?"
                self.activity("act YES")
            if self.hostiles(self.state(), 8):
                self.fight(8)
        left = [n for i in self.do("look 2")["items"] if (px + i["dx"], py + i["dy"]) == (x, y) for n in i["names"]
                if re.search("plank|nail|wood|metal|wire|pipe|glass|sheet", n)]  # what it broke into
        self.say(f"{'still standing:' if standing()[1] == what else 'smashed'} {what}, there: {', '.join(left)}")

    def board(self, radius=10):
        """Board up every window in sight, as long as the planks within reach last."""
        tried = set()
        while True:  # the next one may come into view on the way
            look = self.do(f"look {radius} window")
            cx, cy, _z = look["center"]
            tile = next((t for t in (f"@{cx + f['dx']},{cy + f['dy']}" for f in look["features"]
                                     if "boarded" not in f["name"]) if t not in tried), None)
            if not tile:
                break
            tried.add(tile)
            self.build(tile, "board up window")
        if not tried:
            self.say("no open window in sight")

    def make(self, what):
        """Craft "[N] NAME" where you stand, or go on with one lying half done."""
        half = f"in progress {re.sub(r'^[0-9]+ +', '', what)}"
        x, y, _z = self.state()["pos"]

        def begun():
            return any(self.ask(f"look 20 {half}")["items"]) or half in str(self.ask("inv"))

        def go_on():
            self.do(f"goto @{x},{y}")  # a fight may have led away from it, and from the fire
            self.undisturbed(f"use {half}")

        if begun():
            go_on()
        else:
            r = self.ask(f"make {what}")
            if not r["ok"]:
                raise Stop(f"cannot make {what}: {r.get('error', '')}")
            self.undisturbed("state", again=f"use {half}")
        for _ in range(4):  # an interruption looks like the end of it
            if not begun():
                break
            go_on()
        self.say(f"{'not finished:' if begun() else 'made'} {what}")

    def haul(self, start, end, names):
        """Drag things that fit no bag along the floor from one tile to another, both @x,y."""
        goal = [int(n) for n in end.lstrip("@").split(",")]
        if not self.undisturbed(f"goto {start}"):
            raise Stop(f"cannot get to {start}")
        r = self.ask(f"haul {names}")
        if not r["ok"]:
            raise Stop(r["error"])
        self.undisturbed(f"goto {end}")
        there = self.state()["pos"][:2] == goal
        self.do("haul")
        self.say(f"{'hauled' if there else 'did not get there with'} {names}")

    def sleep(self):
        """Until rested, behind shut doors; gets up for whatever attacks."""
        for _ in range(12):
            s = self.state()
            if self.hostiles(s, 8) and self.fight(8) != "alone":
                continue
            if not re.search("tired|exhaust|sleep", s["tiredness"], re.I):
                return
            self.needs()
            self.to_den()
            r = self.ask("act sleep")
            for answer in ("pick Yes", "pick No", "act NO"):
                if r.get("category", "DEFAULTMODE") == "DEFAULTMODE":
                    break
                r = self.ask(answer)
            for _ in range(8):
                self.messages += r.get("messages", [])
                if "trouble sleeping" not in str(r.get("menu", "")):
                    break
                r = self.ask("pick Continue trying to fall asleep and")
            if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
                raise Stop("the game asks something, see `state`")
            self.say(f"slept until {self.state()['time']}")

    @staticmethod
    def question(r):
        """The text of the window on top."""
        windows = r.get("windows") or [{}]
        return str(windows[-1])

    def pulp(self, radius=12):
        failed = {}
        while True:
            look = self.do(f"look {radius} corpse of")
            cx, cy, _z = look["center"]
            todo = [(max(abs(i["dx"]), abs(i["dy"])), (cx + i["dx"], cy + i["dy"]))
                    for i in look["items"]
                    if any(re.search("zombie|skelet|zombear", n) and "pulped" not in n for n in i["names"])]
            todo = [t for t in todo if failed.get(t[1], 0) < 3]
            if not todo:
                break
            at = min(todo)[1]
            self.rest(20, 3, False)
            r = self.do(f"goto @{at[0]},{at[1]}")
            if r["ok"] and "stopped" not in r:
                self.ask("act smash")
                self.activity("act pause")
            failed[at] = failed.get(at, 0) + 1
        self.say(f"pulped the corpses on {len(failed)} tiles")

    def worth(self, name):
        return first_match(WORTH, name, 0)

    def note_items(self, look):
        cx, cy, cz = look["center"]
        for i in look["items"]:
            self.seen[f"{cx + i['dx']},{cy + i['dy']},{cz}"] = i["names"]

    def search(self, radius=20, text="", haul=False):
        """Goals are weighed by worth over distance, from all that was noticed so far."""
        done, taken, doors, hidden = set(), [], set(), set()
        start = None
        if self.base_file.exists():
            done.add(tuple(json.loads(self.base_file.read_text())[:2]))
        for _ in range(150):
            s = self.state()
            if self.hostiles(s, 15):
                self.fight()
            look = self.do(f"look {radius}")
            self.note_items(look)
            cx, cy, z = look["center"]
            start = start or (cx, cy)
            for f in look["features"]:
                at = (cx + f["dx"], cy + f["dy"])
                if f.get("dz"):
                    continue
                if "door" in f["name"] and "open" not in f["name"] and "locked" not in f["name"]:
                    doors.add(at)
                elif CONTAINER.search(f["name"]) and f"{at[0]},{at[1]},{z}" not in self.seen:
                    hidden.add(at)
            goals = [(4, at, None) for at in doors] + [(5, at, []) for at in hidden]
            for key, names in self.seen.items():
                x, y, iz = map(int, key.split(","))
                if iz != z:
                    continue
                names = [re.sub(r"^\d+ x ", "", n) for n in names]
                wanted = [n for n in names if (text.lower() in n.lower() if text else self.worth(n))]
                if wanted:
                    goals.append((sum(9 if text else self.worth(n) for n in wanted), (x, y), wanted))
            goals = [(value / (3 + max(abs(at[0] - cx), abs(at[1] - cy))), at, wanted)
                     for value, at, wanted in goals if at not in done
                     and max(abs(at[0] - start[0]), abs(at[1] - start[1])) <= radius]
            if not goals:
                break
            _value, at, wanted = max(goals, key=lambda g: g[:2])
            done.add(at)
            key = f"{at[0]},{at[1]},{z}"
            if wanted is not None and max(abs(at[0] - cx), abs(at[1] - cy)) <= 1:
                r = {"ok": True}
            else:
                r = self.do(f"goto @{at[0]},{at[1]}" + (" 1" if wanted is not None else ""))
            if r["ok"] and "stopped" in r:
                self.retries[at] = self.retries.get(at, 0) + 1
                if self.retries[at] < 4:
                    done.discard(at)
                continue
            if not r["ok"] or wanted is None:
                continue
            if wanted:
                def short(n):
                    return re.split(r" [>(\[]", re.sub(r"^[^\w]+", "", n))[0].replace(",", " ")
                r = self.do(f"take @{at[0]},{at[1]} " + ", ".join(sorted({short(n) for n in wanted})))
                got = [m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m]
                taken += got
                for bag in filter(BAG.search, wanted):
                    if self.do(f"wear {short(bag)}")["ok"]:
                        self.say(f"wearing the {short(bag)}")
                left = [m for m in r.get("messages", []) if "not picked up" in m]
                if left and not got:
                    self.say("no room for " + ", ".join(short(n) for n in wanted))
                if left and got:
                    # full: bring it home and come back for the rest, or leave it at that
                    if not haul:
                        self.say("pockets full")
                        break
                    here = self.do("state")["pos"]
                    self.stash()
                    self.walk_to(here)
                    done.discard(at)
                    continue
                if r["ok"] and at in hidden:
                    done.discard(at)
            self.seen[key] = []  # what is left there shows in the next look
            hidden.discard(at)
        self.say("took: " + (", ".join(taken) or "nothing"))

    # --- the base

    def base(self):
        x, y, z = self.do("state")["pos"]
        self.base_file.write_text(json.dumps([x, y, z]))
        self.say(f"the base is @{x},{y}")

    def home(self):
        if not self.base_file.exists():
            raise Stop("no base yet, set it with `auto base`")
        self.walk_to(json.loads(self.base_file.read_text()))

    def walk_to(self, pos):
        """To a tile by its absolute position, however far."""
        x, y, z = pos
        for _ in range(60):
            s = self.state()
            if self.hostiles(s, 15) and self.fight() != "alone":
                continue
            px, py, pz = s["pos"]
            if (px, py, pz) == (x, y, z):
                return
            if pz != z:
                raise Stop("that is on another floor")
            far = (x // 24 - px // 24, y // 24 - py // 24)
            r = None
            if max(abs(x - px), abs(y - py)) <= 55:
                r = self.do(f"goto @{x},{y}")
            if (not r or not r["ok"]) and far != (0, 0):
                r = self.do(f"travel {far[0]} {far[1]}")
            if not r or not r["ok"]:
                raise Stop("no way there: " + (r["error"] if r else "?"))
        raise Stop("could not get there")

    def stash(self):
        self.home()
        r = self.do("drop all but " + ", ".join(KIT))
        self.say(r.get("note", r.get("error", "")))

    @staticmethod
    def hours(s):
        """The game's clock, in hours."""
        at = datetime.strptime(f"{s['date'].split(', ')[-1]} 2000 {s['time'].replace(' ', '')}", "%B %d %Y %I:%M:%S%p")
        return at.timestamp() / 3600

    def dose_due(self, s):
        """One painkiller lasts five hours, more at once is an overdose."""
        try:
            return not 0 <= self.hours(s) - float(self.dose_file.read_text()) < 5
        except (OSError, ValueError):
            return True

    def secure(self, radius=12):
        """Shut the open doors and curtains around, so that nothing walks or looks in."""
        shut, failed = set(), set()
        for _ in range(4):  # walking to one door can open another
            look = self.do(f"look {radius} open")
            cx, cy, _z = look["center"]
            todo = [(cx + f["dx"], cy + f["dy"], f["name"]) for f in look.get("features", [])
                    if re.search("open.*(door|curtain|window)|(door|curtain|window).*open",
                                 f["name"], re.I)]
            todo = [t for t in todo if t not in failed]
            if not todo:
                break
            for x, y, name in todo:
                why = self.shut(x, y, name)
                if why:
                    failed.add((x, y, name))
                    self.say(f"could not shut: {name} @{x},{y}: {why}")
                elif (x, y) not in shut:
                    shut.add((x, y))
                    self.say(f"shut: {name} @{x},{y}")
        else:
            self.say("some doors may still be open")

    def shut(self, x, y, name):
        """Shut the thing at that tile; answers why not, or nothing if it is shut."""
        r = self.ask(f"goto @{x},{y} 1")
        pos = r.get("pos") or self.state()["pos"]
        dx, dy = x - pos[0], y - pos[1]
        if (dx, dy) not in self.STEPS:
            return r.get("error", "stopped on the way")
        r = self.ask("act close")
        if "where?" in self.question(r):  # more than one thing to shut here
            r = self.ask("act " + self.STEPS[dx, dy])
        if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
            self.ask("act QUIT")
        look = self.do("look 2")
        lx, ly, _z = look["center"]
        if any((lx + f["dx"], ly + f["dy"], f["name"]) == (x, y, name) for f in look["features"]):
            return "still open"
        return ""

    def needs(self):
        failed = set()
        self.visited = set()
        for _ in range(12):
            s = self.state()
            if self.hostiles(s, 15) and self.fight() != "alone":
                continue
            wants = []
            if re.search("thirst|dehydr|parched", s["thirst"], re.I):
                wants.append((s["thirst"], DRINK))
            if re.search("hungry|peckish|famish|starv", s["hunger"], re.I):
                wants.append((s["hunger"], FOOD))
            if re.search(self.BAD_PAIN, s["pain"], re.I) and self.dose_due(s):
                wants.append((s["pain"], ["naproxen", "aspirin", "codeine"]))
            wants = [w for w in wants if w[0] not in failed]
            if not wants:
                break
            why, options = wants[0]
            for what in options:
                if self.activity(f"eat {what}", other="no"):  # no risks
                    self.say("had " + what)
                    if options[0] == "naproxen":
                        self.dose_file.write_text(str(self.hours(s)))
                    break
            else:
                if not self.at_store(options):
                    failed.add(why)
        news = failed - self.lacking
        self.lacking |= failed
        if news:
            self.say("nothing at hand against: " + ", ".join(news))

    def at_store(self, wanted):
        """At home: walk to where such food or drink stands in the house, each place once a call."""
        home, pos = self.base_tile(), self.state()["pos"]
        if not home or home[2] != pos[2] or max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) > 25:
            return False
        for spot in ("", f"@{home[0]},{home[1]}"):
            if spot and not self.undisturbed(f"goto {spot}"):
                return False
            look = self.do("look 12")
            cx, cy, _z = look["center"]
            for i in look["items"]:
                tile = f"@{cx + i['dx']},{cy + i['dy']}"
                if tile not in self.visited and any(
                        w in n and "rotten" not in n for w in wanted for n in i["names"]):
                    self.visited.add(tile)
                    if self.undisturbed(f"goto {tile} 1"):
                        return True
        return False

    def loot(self, target):
        self.needs()
        self.rest(60, 4.5, False)
        s = self.state()
        if bad := self.unfit(s):
            raise Stop(f"not going out, {bad}: " + self.describe(s, []))
        try:
            self.go(target)
            self.search(24, haul=True)
            self.pulp(12)
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
        self.stash()
        self.to_den()

    def find_seen(self, text):
        for at, names in self.seen.items():
            hits = [n for n in names if text.lower() in n.lower()]
            if hits:
                self.say(f"@{at}: " + ", ".join(hits))

    def run(self, words):
        name, args = words[0], words[1:]
        try:
            if name == "go":
                self.go(" ".join(args))
            elif name == "fight":
                self.fight(int(args[0]) if args else 20)
            elif name == "pulp":
                self.pulp(int(args[0]) if args else 12)
            elif name == "sleep":
                self.sleep()
            elif name == "rest":
                self.rest(int(args[0]) if args else 60)
            elif name == "seen":
                self.find_seen(" ".join(args))
            elif name in ("base", "home", "stash", "needs", "secure", "den"):
                getattr(self, name)()
            elif name == "build":
                self.build(args[0], " ".join(args[1:]))
            elif name == "smash":
                self.smash(args[0])
            elif name == "board":
                self.board(int(args[0]) if args else 10)
            elif name == "make":
                self.make(" ".join(args))
            elif name == "haul":
                self.haul(args[0], args[1], " ".join(args[2:]))
            elif name == "loot":
                self.loot(" ".join(args))
            elif name == "search":
                radius = int(args.pop(0)) if args and args[0].isdigit() else 20
                self.search(radius, " ".join(args))
            else:
                sys.exit(__doc__)
        except Stop as why:
            self.say(f"STOPPED: {why}")
        self.seen_file.write_text(json.dumps(self.seen, ensure_ascii=False))
        if self.turns_fought:
            self.say(f"({self.turns_fought} turns of fighting)")
        return self.log_lines, self.messages

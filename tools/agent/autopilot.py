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
  trip [N]                pick the best place to loot by itself, save, `loot` it, and so N times over (1);
                          keeps away from where it was too strong, goes by day, rests and sleeps between
  places                  how it ranks what is on the map
  build @X,Y NAME         build something on that tile, taking it up again after each fight
  make [N] NAME           the same for crafting, or go on with one lying half done
  haul @X,Y @X,Y NAMES    drag what fits no bag from one tile to another
  sleep                   until rested, in the den, getting up for whatever attacks
  secure                  shut the doors around
  smash @X,Y              break furniture for planks and nails
  board [RADIUS]          nail planks over the windows around (10)
  recover NAME            fetch a weapon lying around and take it in hand
  den                     make this tile the place to rest and sleep, best a room without windows
"""
import json
import re
import shutil
import sys
from datetime import datetime

# How dangerous one of them is, a plain zombie being 1. First match counts.
DANGER = [("amalgamation", 4), ("hulk", 30), ("brute", 9), ("turret", 40), ("soldier", 4), ("shocker", 5), ("tough", 1.8),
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
KIT = ["1 hammer", "clean water", "bandage", "gauze", "first aid", "naproxen", "aspirin", "1 lighter", "matches", "1 flashlight",
       "smartphone (UPS)", "protein ration", "pocket watch", "whistle", "ear plugs", "inhaler"]
WEAPONS = ["Halligan", "axe", "machete", "crowbar", "baseball bat", "spear", "hammer", "knife"]
# In the order to try; the plain and the perishable first.
FOOD = ["soup", "canned", "cheese spread", "protein ration", "jerky", "oatmeal", "fruit", "jam", "cereal", "cracker",
        "chips", "granola", "nuts", "chocolate", "candy"]
DRINK = ["clean water", "apple cider", "juice", "soda", "cola", "milk", "tea", "broth", "soup", "canned fruit"]

# What a place promises, by its name on the map; 0 is not worth the walk.
PLACES = [(r"lab|microlab|military|bunker|nest|hive|crater|triffid|anthill|mine|sewer|subway|prison", 0),
          (r"hardware|home improvement|outdoors|\bgun\b|hunting|sporting|army surplus", 12),
          (r"garage|police|pawn|fire station|farm|cabin|lumber|workshop|scrap", 9),
          (r"grocer|supermarket|butcher|food|megastore|warehouse|pharmacy|library|book", 8),
          (r"^house|home|mansion|duplex|apartment|gas station|doctor|clinic|electronic", 7),
          (r"restaurant|diner|bakery|bar$|liquor|cafe|coffee|orchard (stall|proc)|station|storefront", 5),
          (r"road|field|park|pond|lake|river|court|cemetery|garden|space|trail|manhole|spring|forest|swamp|"
           r"playground|orchard|dump|roof|bridge", 0)]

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
        self.last = None  # the latest look around
        self.turns_fought = 0
        self.lacking = set()  # needs already reported as unmet
        self.retries = {}
        self.treating = False
        self.enemies = set()  # kinds that were hostile; one that bites and backs off is "neutral" meanwhile
        self.base_file = state_dir / "base.json"
        self.den_file = state_dir / "den.json"
        self.post_file = state_dir / "post.json"
        self.dose_file = state_dir / "last_dose"
        self.state_dir = state_dir
        self.trips_file = state_dir / "trips.json"
        try:
            self.trips = json.loads(self.trips_file.read_text())
        except (OSError, ValueError):
            self.trips = {"visited": {}, "hazards": []}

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
            self.check_alive()
            raise Stop("the game asks something, see `state`")
        return r

    def check_alive(self):
        """For when a window came up that nobody asked for."""
        if re.search("In memory of|The End|Watch the last moments", str(self.ask("screen"))):
            raise Died("THE SURVIVOR DIED: " + " ".join(self.messages[-6:]))

    def say(self, text):
        self.log_lines.append(text)

    def state(self):
        s = self.do("state")
        if s.get("safe_mode_stopped"):
            # the skills watch the enemies themselves
            self.do("act ignore_enemy")
        if self.bars(s["hp"].get("torso", "")):
            self.last = s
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

    def odds(self, s, foes, narrow=False):
        """The enemies' strength over ours; 1 is an even fight. In the open several at once hold, crush and
        surround, so a group is worth much more than its members; in a @p narrow place they come one by one."""
        group = sum(min(1, 15 / max(c["dist"], 1)) for c in foes)
        crowd = .7 if narrow else 1 + .25 * max(0, group - 1)
        pain = first_match([("mild", .95), ("moderate", .85), ("distract", .7), (".", .5)], s["pain"], 1)
        ours = (4.5 * self.worst_hp(s) / 5 * (.35 + .65 * self.bars(s["stamina"]) / 5) * pain *
                (.5 if s["wielding"] == "nothing" else 1))
        return self.danger(foes) * crowd / max(ours, .1)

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

    BLOCKED = "#\"+ T"  # walls, windows, shut doors, never seen, trees

    def spread(self, s, starts, wall=None):
        """Steps from the nearest of @p starts to every tile on the map around us that can be walked to."""
        rx, ry = s["map_radius"]
        steps = dict.fromkeys(starts, 0)
        todo = list(steps)
        for x, y in todo:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = x + dx, y + dy
                    if n in steps or n == wall or abs(n[0]) > rx or abs(n[1]) > ry or \
                            s["map"][n[1] + ry][n[0] + rx] in self.BLOCKED:
                        continue
                    steps[n] = steps[x, y] + 1
                    todo.append(n)
        return steps

    @staticmethod
    def sides(steps, x, y):
        """On how many sides of that tile they arrive; those with a long way round come too late to count."""
        near = [steps[x + dx, y + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and (x + dx, y + dy) in steps]
        return sum(n <= min(near) + 12 for n in near)

    def narrow(self, s, foes):
        """(on how many sides they can stand next to us here, the nearest tile where that is one, or None)"""
        rx, ry = s["map_radius"]
        starts = [(max(-rx, min(rx, c["dx"])), max(-ry, min(ry, c["dy"]))) for c in foes[:12]]
        here = self.sides(self.spread(s, starts, (0, 0)), 0, 0)
        if here <= 1:
            return here, None
        theirs, best = self.spread(s, starts), None
        for (x, y), n in self.spread(s, [(0, 0)]).items():
            if not 0 < n <= 14 or best and n >= best[0] or (x, y) in starts or \
                    s["map"][y + ry][x + rx] not in ".`',!$" or theirs.get((x, y), 99) <= n + 1:
                continue
            if self.sides(theirs, x, y) <= 4 and self.sides(self.spread(s, starts, (x, y)), x, y) == 1:
                best = n, x, y
        return here, best and (best[0], s["pos"][0] + best[1], s["pos"][1] + best[2])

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
            if self.wield(weapon):
                return True
        return False

    def wield(self, weapon):
        """Take the weapon in hand; the one held before goes to its holster or bag, else to the ground."""
        r = self.ask("wield " + weapon)
        entries = [re.sub(r"^>? *\d+: ", "", e) for e in r.get("menu", {}).get("entries", []) if "(disabled)" not in e]
        put = next((e for start in ("Store in ++", "Store", "Drop") for e in entries if e.startswith(start)), None)
        if put:
            self.do("pick " + put.split("|")[0].strip())
        elif entries:
            self.ask("act QUIT")
        return weapon.lower() in self.do("state")["wielding"].lower()

    def recover(self, weapon):
        """Fetch the weapon that a fight took out of the hands."""
        look = self.ask(f"look 25 {weapon}")
        for i in look.get("items", []):
            x, y = look["center"][0] + i["dx"], look["center"][1] + i["dy"]
            try:
                self.do(f"goto @{x},{y}")
            except Died:
                raise
            except Stop:
                continue
            if self.wield(weapon):
                self.say(f"got the {weapon} back")
                return True
        self.say(f"LOST: {weapon}")
        return False

    def fight(self, within=20):
        """The decider picks every move, out of those that are possible right now."""
        first = len(self.messages)
        moves, useless = [], set()
        unarmed = False  # there is no weapon that these hands can hold
        weapon = None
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
            if s["wielding"] != "nothing":
                weapon = weapon or s["wielding"]
            elif weapon and not unarmed and moves[-1:] != ["take_weapon"]:
                self.say(f"the {weapon} is out of our hands: " + " ".join(self.messages[-8:]))
            near = [c for c in foes if c["dist"] <= 1]
            held = "Grabbed" in str(s["effects"])
            sides, gap = self.narrow(s, foes)
            odds, breath = self.odds(s, foes, sides <= 1), self.bars(s["stamina"])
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
            if not held and gap:
                offer("narrow_place", f"{gap[0]} steps to a narrow place where only one of them can reach you at a "
                      "time", lambda: self.steps_to(s, gap[1:], 15))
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
                    "narrow_place" if "narrow_place" in options and len(foes) > 1 and odds > .5 else
                    away if away and (odds > 1 or (breath < 2 and not near)) else
                    weakest or next(k for k in ("wait", "approach", away, *options) if k in options))
            text = (self.describe(s, foes) + (" You are held and cannot walk." if held else "") +
                    f"\nBy strength, health and breath together the enemies are {odds:.1f} times as strong as "
                    "the survivor. A blow takes much breath, and without breath blows are slow and weak." +
                    (" You stand in a narrow place, only one of them can reach you at a time." if sides <= 1 else
                     f" They can stand on {sides} sides of you; several at once hold and crush.") +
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
            if weapon and self.state()["wielding"] != weapon:
                self.recover(weapon)
            self.treat()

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

    TOO_MANY = 1.5  # times our strength; travelling on is not worth it then

    def unfit(self, s):
        """Why the survivor should not go on, or None."""
        broken = [k for k, v in s["hp"].items() if self.bars(v) == 0]
        return ("broken " + ", ".join(broken) if broken else
                "badly hurt" if self.worst_hp(s) < 2.5 else
                "no weapon" if s["wielding"] == "nothing" and not self.arm() else
                "bleeding" if self.bleeding(s) or "hypovol" in str(s["effects"]).lower() else
                "in pain" if re.search("distress|unmanag|severe|intense", s["pain"], re.I) else None)

    @staticmethod
    def bleeding(s):
        return [w for w in s.get("wounds", []) if w.get("bleeding")]

    def treat(self):
        """Stop the bleeding, then clean and bandage the other wounds, with what is at hand."""
        if self.treating:  # making bandages may lead to a fight, and that back to here
            return
        self.treating = True
        failed = set()
        try:
            for _ in range(15):
                s = self.state()
                todo = sorted((w for w in s["wounds"] if w["can_treat"] and w["part"] not in failed),
                              key=lambda w: not w.get("bleeding"))
                if not todo or self.hostiles(s, 6):
                    return
                part, bleeds = todo[0]["part"], bool(todo[0].get("bleeding"))
                r = self.ask(f"treat {part}")
                can = [re.sub(r"^>? *\d+: | \(x\d+\)$", "", e.strip()) for e in r.get("menu", {}).get("entries", [])
                       if "(disabled)" not in e]
                best = next((e for word in (("staunch",) if bleeds else ("bandage ", "")) for e in can
                             if word in e.lower()), None)
                if best:
                    if self.activity(f"pick {best}"):
                        self.say(f"treated {part}: {best}")
                    continue
                self.ask("act QUIT")
                try:
                    if "bandages" in failed:
                        raise Stop("no more bandages to make")
                    self.make("makeshift bandage")
                except Died:
                    raise
                except Stop:
                    failed |= {"bandages", part}
                    if bleeds:
                        self.say(f"BLEEDING ({part}) and nothing to stop it with")
        finally:
            self.treating = False

    def turn_back_from(self, s, foes):
        """Not on against such odds, and remember where that was."""
        if self.odds(s, foes) <= self.TOO_MANY:
            return
        x, y, _z = s["pos"]
        near = min(foes, key=lambda c: c["dist"])
        self.trips["hazards"].append([(x + near["dx"]) // 24, (y + near["dy"]) // 24,
                                      round(self.danger(foes), 1), round(self.hours(s)), near["name"]])
        raise Stop(f"too many on the way: {self.describe(s, foes)}")

    def go(self, target):
        # "DX DY" counts from where the walk begins, so an interrupted one does not start over from there
        size, goal = 24, None
        if re.fullmatch(r"-?\d+ -?\d+", target.strip()):
            goal = [p // size + int(d) for p, d in zip(self.state()["pos"], target.split())]
        for _ in range(60):
            s = self.state()
            foes = self.hostiles(s, 20)
            if foes:
                if min(c["dist"] for c in foes) > 6:  # there is still time to leave
                    self.turn_back_from(s, self.hostiles(s))
                self.fight()
                s = self.state()
                if bad := self.unfit(s):
                    raise Stop(f"turning back, {bad}: {self.describe(s, [])}")
            ahead = self.hostiles(s)
            self.turn_back_from(s, ahead)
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
        self.treat()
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
                self.check_alive()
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
            for _ in range(40):
                self.messages += r.get("messages", [])
                where = r.get("category", "DEFAULTMODE")
                if where == "DEFAULTMODE":
                    break
                if "trouble sleeping" in str(r.get("menu", "")):
                    r = self.ask("pick Continue trying to fall asleep and")
                elif where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                    close = self.hostiles(self.ask("state"), 8)
                    r = self.ask("act YES" if close else "act NO")
                else:  # sleep now? set the alarm?
                    r = next((r for r in map(self.ask, ("pick Yes", "pick No", "act NO")) if r["ok"]), r)
            else:
                raise Stop("the game asks something, see `state`")
            self.say(f"slept until {self.state()['time']}")

    @staticmethod
    def question(r):
        """The text of the window on top."""
        windows = r.get("windows") or [{}]
        return str(windows[-1])

    def hunt(self, target, times=3):
        """Thin out what roams near the house: go and be seen, then meet them one by one in the doorway."""
        for _ in range(times):
            self.needs()
            self.rest(60, 4.5, False)
            if bad := self.unfit(self.state()):
                raise Stop(f"no hunting, {bad}")
            x, y, _z = self.state()["pos"]
            dx, dy = (int(n) for n in target.split())
            foes = []
            for i in range(1, 9):
                s = self.state()
                if foes := self.hostiles(s, 32):
                    break
                self.do(f"goto @{x + dx * i // 8},{y + dy * i // 8} 1 40")
            if not foes:
                self.say("nobody there")
                return
            self.say(f"seen: {self.describe(self.state(), foes)}")
            self.yell()
            post = self.base_tile() if not self.post_file.exists() else json.loads(self.post_file.read_text())
            for _step in range(12):
                s = self.state()
                if self.hostiles(s, 1) or not self.steps_to(s, post, 15) or self.state()["pos"] == post:
                    break
            for waited in range(24):
                if self.hostiles(self.state(), 12):
                    self.fight(12)
                    continue
                if waited in (0, 8):
                    self.yell()
                elif waited > 12 and not self.hostiles(self.state(), 45):
                    break
                self.do("act pause 5")
            s = self.state()
            self.say(f"after it: {self.describe(s, self.hostiles(s))}")

    def yell(self):
        self.ask("act chat")
        self.messages += self.ask("pick 0").get("messages", [])

    def post(self):
        """Fight from this tile when hunting: just inside a door is best."""
        self.post_file.write_text(json.dumps(self.do("state")["pos"]))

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
                s = self.state()
                if bad := self.unfit(s):
                    raise Stop(f"leaving, {bad}: {self.describe(s, [])}")
                self.turn_back_from(s, self.hostiles(s))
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
        self.treat()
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

    # --- trips

    def options(self):
        """Places worth looting as (score, name, x, y, distance, risk), best first, x and y in map tiles."""
        s = self.state()
        here = [p // 24 for p in s["pos"][:2]]
        home = [p // 24 for p in (self.base_tile() or s["pos"])[:2]]
        now = self.hours(s)
        found = [(name, here[0] + dx, here[1] + dy) for name, dx, dy in self.do("overmap 15")["places"]]
        built = [(x, y) for name, x, y in found if first_match(PLACES, name, 3)]
        out = []
        for name, x, y in found:
            worth = first_match(PLACES, name, 3)
            if not worth or f"{x},{y}" in self.trips["visited"] or [x, y] == home:
                continue
            dist = max(abs(x - home[0]), abs(y - home[1]))
            # the way there passes by what was met before; they wander off with the days
            way = [(home[0] + (x - home[0]) * i / max(dist, 1), home[1] + (y - home[1]) * i / max(dist, 1))
                   for i in range(dist + 1)]
            met = sum(power / 2 ** (abs(now - at) / 48) for hx, hy, power, at, *_ in self.trips["hazards"]
                      if min(max(abs(hx - wx), abs(hy - wy)) for wx, wy in way) <= 1.5)
            town = sum(max(abs(x - bx), abs(y - by)) <= 2 for bx, by in built) - 1
            risk = met / 3 + town / 6
            out.append((worth / (3 + dist) / (1 + risk), name, x, y, dist, risk))
        return sorted(out, reverse=True)

    def places(self):
        home = [p // 24 for p in (self.base_tile() or self.state()["pos"])[:2]]
        self.say("score, place, map tiles from home, risk: " + "; ".join(
            f"{score:.2f} {name} ({x - home[0]:+d},{y - home[1]:+d}) {risk:.1f}"
            for score, name, x, y, _d, risk in self.options()[:15]))

    def keep_save(self):
        """The way back if a trip ends badly: before-trip-1 is the newest of three."""
        r = self.ask("save")
        if not r["ok"]:
            raise Stop(f"not saved: {r.get('error', '')}")
        old = [self.state_dir / f"before-trip-{i}" for i in (1, 2, 3)]
        shutil.rmtree(old[2], ignore_errors=True)
        for a, b in ((old[1], old[2]), (old[0], old[1])):
            if a.exists():
                a.rename(b)
        shutil.copytree(self.state_dir / "user" / "save", old[0])

    def bandages(self, enough=6):
        """Some to take along: a wound that bleeds does not wait until home."""
        for _ in range(10):
            have = sum(int(n or 1) for n in re.findall(
                r"(?:(\d+) x )?(?:makeshift |adhesive |bleached |boiled )*bandage", str(self.ask("inv")["inventory"])))
            if have >= enough:
                return
            look = self.ask("look 6 bandage")
            lying = [i for i in look["items"] if any("progress" not in n for n in i["names"])]
            if lying:
                cx, cy, _z = look["center"]
                self.do(f"take @{cx + lying[0]['dx']},{cy + lying[0]['dy']} bandage")
                continue
            try:
                self.make("makeshift bandage")
            except Died:
                raise
            except Stop as why:
                self.say(f"only {have} bandages: {why}")
                return

    def fit_for_trip(self):
        """Sleep, heal and wait for daylight at home."""
        for _ in range(48):
            self.needs()
            s = self.state()
            night = not 5 <= self.clock(s) <= 19
            if re.search("tired|exhaust|sleep" if night else "dead|exhaust|sleep", s["tiredness"], re.I):
                self.sleep()  # by night if it can wait that long, or the days turn round
            elif not 5.5 <= self.clock(s) <= 17.5 or self.worst_hp(s) < 3.5 or \
                    re.search(self.BAD_PAIN, s["pain"], re.I):
                self.to_den()
                self.pass_time(60)
            else:
                self.rest(60, 4.5, False)
                self.bandages()
                return
        s = self.state()
        if self.worst_hp(s) < 3 or not 5.5 <= self.clock(s) <= 17.5:
            raise Stop("still not fit to go out: " + self.describe(s, []))

    @staticmethod
    def clock(s):
        at = datetime.strptime(s["time"].replace(" ", ""), "%I:%M:%S%p")
        return at.hour + at.minute / 60

    def pass_time(self, minutes):
        end = self.hours(self.state()) + minutes / 60
        self.treat()
        while self.hours(s := self.state()) < end:
            if self.hostiles(s, 8) and self.fight(8) != "alone":
                continue
            self.ask("act wait")
            self.ask("pick Wait a while")
            if not self.activity("pick 1 hour" if minutes >= 60 else "pick 30 minutes"):
                self.do("act pause 30")

    def trip(self, times=1):
        for _ in range(times):
            self.home()
            self.fit_for_trip()
            best = self.options()[:4]
            if not best:
                raise Stop("nothing left on the map that is worth a trip")
            options = {f"place_{i + 1}": f"{name}, {dist} map tiles away, risk {risk:.1f} (0 is quiet, over 2 is bad)"
                       for i, (_v, name, _x, _y, dist, risk) in enumerate(best)}
            s = self.state()
            choice = self.decider.pick("trip", self.describe(s, []) + " The house is safe and has food for some days; "
                                       "a gun, a saw, a wrench, books and more food are wanted.",
                                       "Where should the survivor go looting next, and come back alive?",
                                       options, "place_1")
            _v, name, x, y, dist, risk = best[int(choice[6:]) - 1]
            self.say(f"--- {s['date'].split(', ')[-1]} {s['time']}: to the {name}, {dist} map tiles, risk {risk:.1f}")
            self.keep_save()
            before = len(self.log_lines)
            hx, hy = (p // 24 for p in s["pos"][:2])
            self.loot(f"{x - hx} {y - hy}")
            if not any("cut short" in line for line in self.log_lines[before:]):
                self.trips["visited"][f"{x},{y}"] = name
            else:  # a place that cannot be reached is not tried for ever
                tries = self.trips.setdefault("tries", {})
                tries[f"{x},{y}"] = tries.get(f"{x},{y}", 0) + 1
                if tries[f"{x},{y}"] >= 2:
                    self.trips["visited"][f"{x},{y}"] = name + " (given up)"
            self.trips_file.write_text(json.dumps(self.trips))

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
            elif name in ("base", "home", "stash", "needs", "secure", "den", "places", "treat", "bandages", "post"):
                getattr(self, name)()
            elif name == "build":
                self.build(args[0], " ".join(args[1:]))
            elif name == "smash":
                self.smash(args[0])
            elif name == "board":
                self.board(int(args[0]) if args else 10)
            elif name == "make":
                self.make(" ".join(args))
            elif name == "recover":
                self.recover(" ".join(args))
            elif name == "haul":
                self.haul(args[0], args[1], " ".join(args[2:]))
            elif name == "hunt":
                self.hunt(" ".join(args[:2]))
            elif name == "trip":
                self.trip(int(args[0]) if args else 1)
            elif name == "loot":
                self.loot(" ".join(args))
            elif name == "search":
                radius = int(args.pop(0)) if args and args[0].isdigit() else 20
                self.search(radius, " ".join(args))
            else:
                sys.exit(__doc__)
        except Died as why:
            self.say(f"STOPPED: {why}")
            if self.last:  # a place to keep away from
                x, y = (p // 24 for p in self.last["pos"][:2])
                foes = self.hostiles(self.last, 12)
                self.trips["hazards"].append([x, y, round(2 * self.danger(foes), 1), round(self.hours(self.last)),
                                              "died here"])
                self.say(f"at map tile {x},{y}: {self.describe(self.last, foes)}")
        except Stop as why:
            self.say(f"STOPPED: {why}")
        self.seen_file.write_text(json.dumps(self.seen, ensure_ascii=False))
        self.trips_file.write_text(json.dumps(self.trips))
        with open(self.state_dir / "messages.log", "a") as log:
            log.write(f"--- {' '.join(words)}\n" + "\n".join(self.messages) + "\n")
        if self.turns_fought:
            self.say(f"({self.turns_fought} turns of fighting)")
        return self.log_lines, self.messages
